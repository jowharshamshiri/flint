# Shared by the scripts of scripts/. Source it; it defines functions and the paths below, and does nothing else.
#
# FLINT_CACHE holds what the scripts acquire and build outside the checkout. By default it is under the user's
# cache folder; set it to a folder on a disk with room (the toolchain's bootstrap wants tens of GB).

FLINT_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
FLINT_CACHE=${FLINT_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/flint}
# Bazel's repository cache, in its own layout: content_addressable/sha256/HASH/file. It holds exactly the files of
# deps.lock, each checked against its SHA-256 before it is put there.
REPOSITORY_CACHE=$FLINT_CACHE/repository
TOOLS=$FLINT_CACHE/tools
DEPS_LOCK=$FLINT_ROOT/deps.lock
RATTLE=$FLINT_ROOT/toolchain/rattle

fail() {
  echo "error: $*" >&2
  exit 1
}

# need COMMAND...: fails naming the first command that is not installed.
need() {
  local command
  for command; do
    command -v "$command" > /dev/null || fail "$command is not installed, and scripts/ need it"
  done
}

# lock QUERY...: runs jq on deps.lock.
lock() {
  jq -er "$@" "$DEPS_LOCK"
}

# The kinds of entry. A kind that is built from source needs build flags; the others record [] there.
BUILT_KINDS='["library", "crate"]'
KINDS='["toolchain", "tool", "rust-toolchain", "rust-dist", "crate", "bazel-archive", "bazel-patch",
  "bazel-registry-file", "library", "data", "standard", "test-suite"]'

# Checks deps.lock's form, and fails naming the entry and the field that is wrong.
validate_lock() {
  [ -f "$DEPS_LOCK" ] || fail "there is no deps.lock at $DEPS_LOCK"
  jq empty "$DEPS_LOCK" 2> /dev/null || fail "deps.lock is not JSON"
  local problems
  problems=$(jq -r --argjson kinds "$KINDS" --argjson built "$BUILT_KINDS" '
    def field_problem($e; $f; test; $what): if ($e | test) then empty else "\($e.name // "an entry"): \($f) \($what)" end;
    (if .lock_version != 1 then "lock_version must be 1" else empty end),
    (if (.locked_on | type) != "string" or (.locked_on | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}$") | not)
       then "locked_on must be a date, YYYY-MM-DD" else empty end),
    (if (.rule | type) != "string" or .rule == "" then "rule must say how versions were chosen" else empty end),
    (.entries | if type != "array" or length == 0 then "entries must be a list of entries" else empty end),
    ((.entries // []) | group_by(.name)[] | select(length > 1) | "\(.[0].name): named by \(length) entries"),
    ((.entries // []) | group_by(.sha256)[] | select(length > 1) | "\(map(.name) | join(", ")): share one sha256"),
    ((.entries // [])[] as $e |
      field_problem($e; "name"; (.name | type) == "string" and (.name | test("^[A-Za-z0-9][A-Za-z0-9._+@/-]*$")); "must be a plain name"),
      field_problem($e; "kind"; .kind as $k | $kinds | index($k) != null; "must be one of \($kinds | join(", "))"),
      field_problem($e; "version"; (.version | type) == "string" and .version != ""; "must be the version that was chosen"),
      field_problem($e; "url"; (.url | type) == "string" and (.url | test("^https://[^ ]+$")); "must be an https URL"),
      field_problem($e; "sha256"; (.sha256 | type) == "string" and (.sha256 | test("^[0-9a-f]{64}$")); "must be 64 lowercase hex digits"),
      field_problem($e; "license"; (.license | type) == "string" and .license != ""; "must name the license"),
      field_problem($e; "build_flags"; (.build_flags | type) == "array" and all(.build_flags[]; type == "string"); "must be a list of strings"),
      field_problem($e; "build_flags"; (.kind as $k | $built | index($k)) == null or (.build_flags | length) > 0; "must say how a \(.kind) is built"),
      field_problem($e; "origin"; .origin == "chosen" or .origin == "toolchain"; "must be chosen or toolchain"),
      field_problem($e; "commit"; (.commit == null) or (.commit | test("^[0-9a-f]{40}$")); "must be a full commit id")
    )' "$DEPS_LOCK")
  [ -z "$problems" ] || fail "deps.lock is not valid:
$problems"

  # The toolchain is the fork's commit that the submodule and MODULE.bazel name.
  local commit module submodule
  commit=$(lock '.entries[] | select(.kind == "toolchain" and .name == "rattle") | .commit') ||
    fail "deps.lock has no toolchain entry named rattle with its commit"
  module=$(sed -En 's/^RATTLE_COMMIT = "([0-9a-f]{40})"$/\1/p' "$FLINT_ROOT/MODULE.bazel")
  [ "$module" = "$commit" ] || fail "MODULE.bazel's RATTLE_COMMIT ($module) is not deps.lock's rattle commit ($commit)"
  submodule=$(git -C "$FLINT_ROOT" ls-tree HEAD toolchain/rattle | awk '{ print $3 }')
  [ "$submodule" = "$commit" ] || fail "the checkout pins toolchain/rattle at $submodule, but deps.lock records $commit"
}

# The path of a file in the repository cache.
stored() {
  echo "$REPOSITORY_CACHE/content_addressable/sha256/$1/file"
}

# acquire URL SHA256: puts the file into the repository cache, unless it is there. It downloads into a scratch file,
# checks it, and fails if its SHA-256 is another.
acquire() {
  local url=$1 sha256=$2 target part
  target=$(stored "$sha256")
  if [ -f "$target" ]; then
    echo "$sha256  $target" | sha256sum --check --status || fail "the cached copy of $url is corrupt: $target"
    return
  fi
  mkdir -p "$(dirname "$target")" "$FLINT_CACHE/downloads"
  part=$(mktemp "$FLINT_CACHE/downloads/part.XXXXXX")
  # A host that limits its rate (GitHub's archives answer 429) says when to come back; curl waits that long, or
  # backs off, for up to 15 minutes.
  curl --fail --silent --show-error --location --proto '=https' --tlsv1.2 --retry 10 --retry-max-time 900 \
    --output "$part" "$url" ||
    { rm -f "$part"; fail "could not download $url"; }
  local got
  got=$(sha256sum "$part" | cut -d' ' -f1)
  [ "$got" = "$sha256" ] || { rm -f "$part"; fail "$url has SHA-256 $got, but deps.lock records $sha256"; }
  mv "$part" "$target"
}

# Acquires every entry of deps.lock that has a file to fetch.
acquire_all() {
  local name url sha256
  while IFS=$'\t' read -r name url sha256; do
    acquire "$url" "$sha256"
  done < <(lock '.entries[] | select(.kind != "toolchain") | [.name, .url, .sha256] | @tsv')
}

# Writes the machine's Bazel settings: the repository cache, the download policy, Bazel's output root and the
# processor share. FLINT_CPUS caps the processors a build uses (by default, all). flint's .bazelrc imports
# .flint/bazelrc; the toolchain's own workspace reads user.bazelrc, which also forbids a changed lock file.
write_machine_bazelrc() {
  mkdir -p "$FLINT_ROOT/.flint" "$FLINT_CACHE/bazel"
  local settings
  settings=$(
    echo "# Written by scripts/bootstrap.sh for this machine."
    echo "startup --output_user_root=$FLINT_CACHE/bazel"
    echo "common --repository_cache=$REPOSITORY_CACHE"
    # Extracted repositories are not kept between builds, so each comes from a file that deps.lock records now.
    echo "common --repo_contents_cache="
    # No download at all; Bazel expands no %workspace% here, so the policy is named by its whole path.
    echo "common --downloader_config=$FLINT_ROOT/bazel/downloads.cfg"
    [ -z "${FLINT_CPUS:-}" ] || echo "common --local_resources=cpu=$FLINT_CPUS"
  )
  echo "$settings" > "$FLINT_ROOT/.flint/bazelrc"
  {
    echo "$settings"
    echo "common --lockfile_mode=error"
  } > "$RATTLE/rattle/user.bazelrc"
}

# The pinned Bazelisk, in folder FOLDER: it runs the Bazel of that folder's .bazelversion, which it fetches from
# Bazel's releases and refuses unless it has deps.lock's SHA-256 for it.
bazel_in() {
  local folder=$1 sum
  sum=$(lock '.entries[] | select(.name == "bazel") | .sha256')
  env -C "$folder" BAZELISK_BASE_URL=https://github.com/bazelbuild/bazel/releases/download BAZELISK_VERIFY_SHA256="$sum" \
    "$TOOLS/bazel" "${@:2}"
}
