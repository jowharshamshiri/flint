# Shared by the scripts of scripts/. Source it; it defines functions and the paths below, and does nothing else.
#
# FLINT_CACHE holds what the scripts acquire and build outside the checkout. By default it is under the user's
# cache folder; set it to a folder on a disk with room (the toolchain's bootstrap wants tens of GB).

FLINT_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
FLINT_CACHE=${FLINT_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/flint}
# The files that the scripts acquired, each checked against its SHA-256 before it is put there, in the layout of Bazel's
# repository cache: content_addressable/sha256/HASH/file. Every checkout with this FLINT_CACHE shares them, and nothing is
# removed, since another's deps.lock may record what this one's does not. So no build reads them here.
FILE_STORE=$FLINT_CACHE/repository
# The repository cache that this checkout's builds read: links to the files of its own deps.lock in FILE_STORE, and nothing else.
REPOSITORY_CACHE=$FLINT_ROOT/.flint/repository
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

# The oldest released rack that builds the members of rack-workspace.toml (docs/rack.md): it knows `large`, and gives a build 32 GiB of memory
# and 16 GiB of scratch.
RACK=0.344

# need_rack: fails if rack is not installed, or is older than RACK.
need_rack() {
  local version
  command -v rack > /dev/null || fail "rack is not installed, and builds flint's crates: https://rattlerack.com/install"
  version=$(rack --version | sed -En 's/^rack ([0-9]+\.[0-9]+\.[0-9]+)$/\1/p')
  [ -n "$version" ] || fail "rack --version does not say a version"
  [ "$(printf '%s\n' "$RACK" "$version" | sort -V | sed -n 1p)" = "$RACK" ] || fail "rack is $version, and flint needs $RACK or newer: rack self update"
}

# each_member COMMAND: has rack do COMMAND, `build` or `test`, for each member of rack-workspace.toml, those that others use first. It fails at the
# first that rack fails, naming it, and goes no further. The order is that of the dependencies that rack gives.
#
# It is not `rack COMMAND --all`, which has all members in one build, with one scratch of at most 16 GiB: from nothing, flint's need more
# (docs/rack.md). A member by itself takes the kept proof results of those below it. Only `build` keeps any, so it goes before `test`.
each_member() (
  # A person's shell, which may call this, has it off, and tsort succeeds on nothing.
  set -o pipefail
  cd "$FLINT_ROOT" || exit
  members=$(rack --offline --json deps | jq -er 'select(.type == "result") | .result.members | map(.name) as $all | .[] |
    .name as $name | "\($name) \($name)", (.dependencies + .testDependencies | keys[] | select(IN($all[])) | "\(.) \($name)")' | tsort) ||
    fail "rack.lock does not give an order of the workspace's members: rack deps says why"
  for member in $members; do
    echo "== rack $1 --member $member"
    rack "$1" --member "$member" || fail "rack $1 failed for the member $member, and does no more of them"
  done
)

# lock QUERY...: runs jq on deps.lock.
lock() {
  jq -er "$@" "$DEPS_LOCK"
}

# The kinds of entry. A kind that is built from source needs build flags; the others record [] there.
BUILT_KINDS='["library", "crate"]'
KINDS='["toolchain", "tool", "rust-toolchain", "rust-dist", "crate", "bazel-archive", "bazel-patch",
  "bazel-registry-file", "library", "data", "standard", "test-suite"]'
# The kinds that are snapshots of a Git repository, with its commit and tree.
SNAPSHOT_KINDS='["standard", "test-suite"]'

# Checks deps.lock's form, and fails naming the entry and the field that is wrong.
validate_lock() {
  [ -f "$DEPS_LOCK" ] || fail "there is no deps.lock at $DEPS_LOCK"
  jq empty "$DEPS_LOCK" 2> /dev/null || fail "deps.lock is not JSON"
  local problems
  problems=$(jq -r --argjson kinds "$KINDS" --argjson built "$BUILT_KINDS" --argjson snapshots "$SNAPSHOT_KINDS" '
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
      field_problem($e; "commit"; (.commit == null) or (.commit | test("^[0-9a-f]{40}$")); "must be a full commit id"),
      field_problem($e; "repository"; (.kind as $k | $snapshots | index($k)) == null or .repository != null;
        "must name the Git repository of a snapshot"),
      field_problem($e; "repository"; .repository == null or (.repository | test("^https://[^ ]+\\.git$"));
        "must be an https Git URL"),
      field_problem($e; "url"; .repository == null or .url == .repository; "of a Git snapshot must be its repository"),
      field_problem($e; "tree"; .repository == null or (.commit != null and (.tree | type) == "string" and (.tree | test("^[0-9a-f]{40}$")));
        "of a Git snapshot must be its commit'"'"'s full tree id")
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

# The path of a file in FILE_STORE.
stored() {
  echo "$FILE_STORE/content_addressable/sha256/$1/file"
}

# acquire URL SHA256: puts the file into FILE_STORE, unless it is there. It downloads into a scratch file,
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

# snapshot NAME REPOSITORY COMMIT TREE OUTPUT: writes a Git snapshot as a tar file. A host's generated archives of a
# commit are not stable (export-subst expands names of branches that move), so a snapshot is the commit's tree,
# fetched with Git, checked against its id, and written by git archive with no commit (so nothing is substituted)
# and modification time 0. Git 2.42 or later is needed for --mtime.
snapshot() {
  local name=$1 repository=$2 commit=$3 tree=$4 output=$5 mirror attempt
  mirror=$(mktemp -d "$FLINT_CACHE/downloads/git.XXXXXX")
  git -C "$mirror" init --quiet --bare
  for attempt in 1 2 3 4 5; do
    git -C "$mirror" fetch --quiet --depth 1 --no-tags "$repository" "$commit" && break
    [ "$attempt" != 5 ] || { rm -rf "$mirror"; fail "could not fetch $commit from $repository"; }
    sleep $((attempt * 60))
  done
  [ "$(git -C "$mirror" rev-parse --verify "$commit^{commit}")" = "$commit" ] ||
    { rm -rf "$mirror"; fail "$repository has no commit $commit"; }
  [ "$(git -C "$mirror" rev-parse "$commit^{tree}")" = "$tree" ] ||
    { rm -rf "$mirror"; fail "$repository's commit $commit does not have the tree $tree that deps.lock records"; }
  git -C "$mirror" archive --format=tar --mtime='1970-01-01 00:00:00 +0000' --prefix="$name/" "$tree" > "$output" ||
    { rm -rf "$mirror"; fail "could not write the snapshot of $name"; }
  rm -rf "$mirror"
}

# acquire_snapshot NAME REPOSITORY COMMIT TREE SHA256: puts the snapshot into FILE_STORE, unless it is there,
# and fails if its SHA-256 is another.
acquire_snapshot() {
  local name=$1 sha256=$5 target part got
  target=$(stored "$sha256")
  if [ -f "$target" ]; then
    echo "$sha256  $target" | sha256sum --check --status || fail "the cached snapshot of $name is corrupt: $target"
    return
  fi
  mkdir -p "$(dirname "$target")" "$FLINT_CACHE/downloads"
  part=$(mktemp "$FLINT_CACHE/downloads/part.XXXXXX")
  snapshot "$1" "$2" "$3" "$4" "$part"
  got=$(sha256sum "$part" | cut -d' ' -f1)
  [ "$got" = "$sha256" ] || { rm -f "$part"; fail "the snapshot of $name has SHA-256 $got, but deps.lock records $sha256"; }
  mv "$part" "$target"
}

# ---- The cans of rack.lock, for flint's Bazel (docs/cans.md). rack resolves, fetches and checks them for its own builds. Bazel takes the
# same archives, unpacked: MODULE.bazel overrides each can's module with its folder in CANS, and so names no version.

RACK_LOCK=$FLINT_ROOT/rack.lock
# Where rack keeps the archives that `rack fetch` checked, each named by its SHA-256 (rack's reference, "Files").
RACK_ARCHIVES=${XDG_CACHE_HOME:-$HOME/.cache}/rattlerack/cas/sha256
# The unpacked cans, each in a folder named by its archive's SHA-256. As in FILE_STORE, checkouts share them and nothing is removed.
CAN_STORE=$FLINT_CACHE/cans
# This checkout's links to them, by name.
CANS=$FLINT_ROOT/.flint/cans

# rack.lock's cans, a line each: NAME<TAB>SHA256<TAB>VERSION.
locked_cans() {
  jq -r '.cans[] | "\(.name)\t\(.archiveSha256)\t\(.version)"' "$RACK_LOCK" || fail "rack.lock does not list its cans"
}

# link_cans: unpacks the archive of each can of rack.lock into CAN_STORE, unless it is there, and makes CANS anew.
link_cans() {
  local cans name sha256 version archive part
  cans=$(locked_cans) || exit 1
  rm -rf "$CANS"
  mkdir -p "$CANS" "$CAN_STORE"
  while IFS=$'\t' read -r name sha256 version; do
    [ -n "$name" ] || continue
    if [ ! -d "$CAN_STORE/$sha256" ]; then
      archive=$RACK_ARCHIVES/$sha256
      [ -f "$archive" ] || fail "rack has no archive of the can $name $version ($archive): run rack fetch"
      echo "$sha256  $archive" | sha256sum --check --status || fail "the archive of the can $name does not have rack.lock's SHA-256: $archive"
      part=$(mktemp -d "$CAN_STORE/part.XXXXXX")
      tar -xzf "$archive" -C "$part" --strip-components=1 --no-same-owner || { rm -rf "$part"; fail "could not unpack the can $name from $archive"; }
      find "$part" -type f -exec chmod a-w {} +
      # Another checkout may have put it there meanwhile.
      mv -T "$part" "$CAN_STORE/$sha256" 2> /dev/null || { rm -rf "$part"; [ -d "$CAN_STORE/$sha256" ] || fail "could not write $CAN_STORE/$sha256"; }
    fi
    ln -s "$CAN_STORE/$sha256" "$CANS/$name"
  done <<< "$cans"
  check_cans
}

# check_cans: fails unless CANS has the cans that rack.lock says.
check_cans() {
  local cans name sha256 _
  cans=$(locked_cans) || exit 1
  while IFS=$'\t' read -r name sha256 _; do
    [ -n "$name" ] || continue
    [ -d "$CANS/$name" ] && [ "$(readlink "$CANS/$name")" = "$CAN_STORE/$sha256" ] ||
      fail "$CANS/$name is not the can $name of rack.lock ($sha256): run scripts/bootstrap.sh"
  done <<< "$cans"
}

# Whether the git on PATH is 2.42 or later, which git archive --mtime needs.
git_is_recent() {
  local major minor
  read -r major minor < <(git --version | sed -En 's/^git version ([0-9]+)\.([0-9]+).*/\1 \2/p')
  ((major > 2 || (major == 2 && minor >= 42)))
}

# Puts deps.lock's git first on PATH, building it into TOOLS/git from its release tarball (checked by its SHA-256)
# with deps.lock's build flags, unless TOOLS/git holds that build already. Fails if the result is not 2.42 or later.
use_built_git() {
  local entry='.entries[] | select(.name == "git" and .kind == "tool")' sha256 version work
  sha256=$(lock "$entry | .sha256") || fail "deps.lock has no tool entry named git"
  version=$(lock "$entry | .version")
  if [ "$(cat "$TOOLS/git/.sha256" 2> /dev/null)" != "$sha256" ]; then
    need make xz
    acquire "$(lock "$entry | .url")" "$sha256"
    local flags
    mapfile -t flags < <(lock "$entry | .build_flags[]")
    mkdir -p "$FLINT_CACHE/downloads"
    work=$(mktemp -d "$FLINT_CACHE/downloads/git-build.XXXXXX")
    tar -xJf "$(stored "$sha256")" -C "$work" || { rm -rf "$work"; fail "could not unpack git $version"; }
    rm -rf "$TOOLS/git"
    if ! make -C "$work/git-$version" -j"$(nproc)" prefix="$TOOLS/git" "${flags[@]}" install > "$work/build.log" 2>&1; then
      tail -n 40 "$work/build.log" >&2
      rm -rf "$work" "$TOOLS/git"
      fail "building git $version failed"
    fi
    rm -rf "$work"
    echo "$sha256" > "$TOOLS/git/.sha256"
  fi
  export PATH=$TOOLS/git/bin:$PATH
  git_is_recent || fail "$TOOLS/git/bin/git is $(git --version), not 2.42 or later"
}

# Acquires every entry of deps.lock that has a file to fetch, a Git snapshot by its tree, any other by its URL, and makes
# this checkout's repository cache of them.
acquire_all() {
  local name url sha256 repository commit tree
  # Fields are split at the unit separator, not at tabs: Bash folds a run of tabs, which would shift a field past
  # an empty one (an entry that has a commit but no repository).
  while IFS=$'\x1f' read -r name url sha256 repository commit tree; do
    if [ -n "$repository" ]; then
      acquire_snapshot "$name" "$repository" "$commit" "$tree" "$sha256"
    else
      acquire "$url" "$sha256"
    fi
  done < <(lock '.entries[] | select(.kind != "toolchain")
    | [.name, .url, .sha256, .repository // "", .commit // "", .tree // ""] | join("\u001f")')
  link_recorded
}

# Makes REPOSITORY_CACHE anew: a link for each file that deps.lock records, so that a build can take no other, whatever
# FILE_STORE holds.
link_recorded() {
  local files=$REPOSITORY_CACHE/content_addressable/sha256 recorded
  mapfile -t recorded < <(lock '.entries[] | select(.kind != "toolchain") | .sha256')
  rm -rf "$REPOSITORY_CACHE"
  mkdir -p "$files"
  ln -s -t "$files" "${recorded[@]/#/$FILE_STORE/content_addressable/sha256/}"
}

# Writes the machine's Bazel settings: the repository cache, the download policy, Bazel's output root and the
# shares of the processors and the memory. FLINT_CPUS caps the processors a build uses (by default, all), and FLINT_MEMORY_MB the memory that
# its steps reserve together (by default, two thirds of the machine's); a step that reserves more than that runs alone. flint's .bazelrc imports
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
    # The repository cache holds each file under its SHA-256 alone. By default Bazel's http rules also key an
    # entry by its URLs (a canonical id, kept beside the file as id-HASH), which only a download through Bazel
    # writes, so a file that the bootstrap acquired would be a miss; the SHA-256 that deps.lock records is the key.
    echo "common --repo_env=BAZEL_HTTP_RULES_URLS_AS_DEFAULT_CANONICAL_ID=0"
    [ -z "${FLINT_CPUS:-}" ] || echo "common --local_resources=cpu=$FLINT_CPUS"
    [ -z "${FLINT_MEMORY_MB:-}" ] || echo "common --local_resources=memory=$FLINT_MEMORY_MB"
  )
  echo "$settings" > "$FLINT_ROOT/.flint/bazelrc"
  {
    echo "$settings"
    echo "common --lockfile_mode=error"
  } > "$RATTLE/rattle/user.bazelrc"
}

# The pinned Bazelisk, in folder FOLDER: it runs the Bazel of that folder's .bazelversion, which it fetches from
# Bazel's releases and refuses unless it has deps.lock's SHA-256 for it. In FLINT_ROOT, it checks rack.lock's cans first.
bazel_in() {
  local folder=$1 sum
  [ "$folder" != "$FLINT_ROOT" ] || check_cans
  sum=$(lock '.entries[] | select(.name == "bazel") | .sha256')
  env -C "$folder" BAZELISK_BASE_URL=https://github.com/bazelbuild/bazel/releases/download BAZELISK_VERIFY_SHA256="$sum" \
    "$TOOLS/bazel" "${@:2}"
}

# The release that this checkout builds, from its one definition.
release_version() {
  local version
  version=$(sed -En 's/^RELEASE = "([0-9]+\.[0-9]+\.[0-9]+)"$/\1/p' "$FLINT_ROOT/bazel/release.bzl")
  [ -n "$version" ] || fail "bazel/release.bzl defines no RELEASE of the form 1.2.3"
  echo "$version"
}

# ready_to_build: checks deps.lock, and that scripts/bootstrap.sh has set this checkout up.
ready_to_build() {
  need git jq
  validate_lock
  [ -x "$TOOLS/bazel" ] && [ -f "$FLINT_ROOT/.flint/bazelrc" ] && [ -x "$RATTLE/rattle/build/rattle" ] ||
    fail "this checkout is not set up: run scripts/bootstrap.sh first"
}

# unchanged: fails if the checkout has a change that is not committed, since what is built of it names its commit.
unchanged() {
  local changes
  changes=$(git -C "$FLINT_ROOT" status --porcelain) || fail "$FLINT_ROOT is no Git checkout, and a release names its commit"
  [ -z "$changes" ] || fail "the checkout has changes that are not committed, and a release names its commit:
$changes"
}
