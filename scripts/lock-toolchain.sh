#!/bin/bash
# Writes the entries of deps.lock whose origin is "toolchain": every file that the pinned Rattle toolchain and
# flint's own build download, as the toolchain's lock files fix them.
#
#   scripts/lock-toolchain.sh
#
# It is for a maintainer, after changing the toolchain's commit or MODULE.bazel; it needs the network. Bazel fetches
# what the builds need into an empty repository cache, and each file there becomes an entry, with the URL that the
# repository's definition, Bazel's lock file or antt's Cargo.lock gives for its SHA-256. It fails on any file it
# cannot account for. Cargo's crates (antt's Cargo.lock) and the Rust toolchain that QuickRust installs for antt's
# rust-toolchain.toml are entries too. The chosen entries of deps.lock are kept as they are.

set -euo pipefail
source "$(dirname "$0")/lib.sh"
need jq curl sha256sum tar git

# What the builds fetch: the toolchain's own checks (§13), and all of flint.
INNER_TARGETS=(//tests/programs/cat //tests/runner/stack:stack_test)
FLINT_TARGETS=(//...)

[ -x "$TOOLS/bazel" ] || fail "run scripts/bootstrap.sh first, which installs the pinned Bazelisk"
discovery=$FLINT_CACHE/lock-discovery
rm -rf "$discovery"
mkdir -p "$discovery/cache"
# Bazel runs with an output root of its own, so that it downloads every file again rather than reuse what an earlier
# build extracted.
output_root=$discovery/bazel
finish() {
  bazel_in "$inner" --output_user_root="$output_root" shutdown 2> /dev/null || true
  bazel_in "$FLINT_ROOT" --output_user_root="$output_root" shutdown 2> /dev/null || true
  rm -rf "$discovery"
}
trap finish EXIT

inner=$RATTLE/rattle
write_machine_bazelrc

# Fetches with downloads allowed (an empty downloader configuration), into the empty cache.
allow=$discovery/allow.cfg
: > "$allow"
fetch() {
  bazel_in "$1" --output_user_root="$output_root" fetch --repository_cache="$discovery/cache" --downloader_config="$allow" \
    --lockfile_mode="$2" "${@:3}"
  bazel_in "$1" --output_user_root="$output_root" mod show_repo --repository_cache="$discovery/cache" --downloader_config="$allow" \
    --lockfile_mode="$2" --all_repos --output=streamed_jsonproto 2> /dev/null >> "$discovery/repos.jsonl" || true
}
fetch "$inner" error "${INNER_TARGETS[@]}"
fetch "$FLINT_ROOT" update "${FLINT_TARGETS[@]}"
[ -s "$discovery/repos.jsonl" ] || fail "Bazel showed no repository definitions"

# hex BASE64: an SRI digest's bytes in hex.
hex() {
  base64 -d <<< "$1" | od -An -vtx1 | tr -d ' \n'
}

# Every (SHA-256, URL, kind, repository) that the definitions and lock files state, one per line, tab-separated.
{
  jq -r '
    def attr($n): (.attribute // [])[] | select(.name == $n);
    . as $repo | .canonicalName as $name |
    ([attr("urls").stringListValue // [] | .[]] + [attr("url").stringValue // empty | select(. != "")]) as $urls |
    (
      (attr("sha256").stringValue // "" | select(. != "") | [., $urls[0], "bazel-archive", $name]),
      (attr("integrity").stringValue // "" | select(startswith("sha256-")) | ["sri:" + ltrimstr("sha256-"), $urls[0], "bazel-archive", $name]),
      (attr("remote_patches").stringDictValue // [] | .[] | ["sri:" + (.value | ltrimstr("sha256-")), .key, "bazel-patch", $name]),
      ((attr("remote_module_file_urls").stringListValue // [])[0] as $u | attr("remote_module_file_integrity").stringValue // ""
        | select(. != "") | ["sri:" + ltrimstr("sha256-"), $u, "bazel-registry-file", $name]),
      # rules_rust names each archive by its path with the extension, and puts the path without it into the URL.
      (attr("sha256s").stringDictValue // [] | .[] as $file | [$file.value, ($urls[0] | sub("\\{\\}"; $file.key | sub("\\.tar\\.(gz|xz)$"; ""))), "rust-dist", $name])
    ) | @tsv' "$discovery/repos.jsonl"
  for lockfile in "$inner/MODULE.bazel.lock" "$FLINT_ROOT/MODULE.bazel.lock"; do
    jq -r '.registryFileHashes | to_entries[] | select(.value | test("^[0-9a-f]{64}$")) | [.value, .key, "bazel-registry-file", "registry"] | @tsv' "$lockfile"
  done
} | while IFS=$'\t' read -r sum url kind repository; do
  [[ $sum == sri:* ]] && sum=$(hex "${sum#sri:}")
  printf '%s\t%s\t%s\t%s\n' "$sum" "$url" "$kind" "$repository"
done | sort -u -k1,1 > "$discovery/known.tsv"

# antt's crates, which both Bazel (antt_src) and Cargo fetch.
awk '/^\[\[package\]\]/ { name = ""; version = ""; source = "" }
  /^name = / { gsub(/"/, "", $3); name = $3 }
  /^version = / { gsub(/"/, "", $3); version = $3 }
  /^source = / { source = $3 }
  /^checksum = / && source ~ /registry\+https:\/\/github.com\/rust-lang\/crates.io-index/ {
    gsub(/"/, "", $3); printf "%s\thttps://static.crates.io/crates/%s/%s-%s.crate\tcrate\t%s %s\n", $3, name, name, version, name, version }' \
  "$RATTLE/antt/Cargo.lock" | sort -u -k1,1 > "$discovery/crates.tsv"

# A crate's license is its manifest's.
crate_license() {
  tar -xzOf "$1" --wildcards '*/Cargo.toml' 2> /dev/null | sed -En 's/^license *= *"(.*)"/\1/p' | sed -n 1p
}

# The license of each archive that Bazel's modules and extensions fetch. A new one fails until it is added here.
archive_license() {
  case "$1" in
    rules_cc+ | rules_rust+ | bazel_skylib+ | platforms | rules_shell+ | rules_java+ | rules_license+ | bazel_features+ | \
      apple_support+ | rules_apple+ | rules_swift+ | rules_python+ | rules_proto+ | rules_pkg+ | package_metadata+ | \
      rules_kotlin+ | stardoc+ | rules_jvm_external+ | rules_android+ | buildozer+ | abseil-cpp+ | \
      rules_rust++i+rrra | rules_rust++i+rrra__*) echo Apache-2.0 ;;
    protobuf+ | re2+ | googletest+ | pybind11_bazel+) echo BSD-3-Clause ;;
    rules_rust++i+rules_rust_tinyjson) echo "MIT OR Apache-2.0" ;;
    rules_rust++rust+*) echo "MIT OR Apache-2.0 (LLVM tools: Apache-2.0 WITH LLVM-exception)" ;;
    zlib+) echo Zlib ;;
    *) return 1 ;;
  esac
}

# The flags with which Bazel builds antt's crates (bazel/antt_src.bzl and bazel/rust.bzl), and Cargo's release
# profile for the bootstrap's own build of antt.
crate_flags=$(jq -nc --arg flags "$(grep -o -- '-C[^"]*' "$inner/bazel/rust.bzl" | paste -sd' ')" \
  '[$flags + " --cap-lints=allow -Copt-level=3", "Cargo: antt'"'"'s release profile for x86_64-unknown-linux-musl"]')

entries=$discovery/entries.jsonl
: > "$entries"
unlicensed=()
for file in "$discovery"/cache/content_addressable/sha256/*/file; do
  sum=$(basename "$(dirname "$file")")
  line=$(grep -m1 "^$sum	" "$discovery/known.tsv" "$discovery/crates.tsv" -h || true)
  [ -n "$line" ] || fail "Bazel fetched $sum ($(file -b "$file" | cut -c1-60)), which no definition or lock file names"
  IFS=$'\t' read -r _ url kind repository <<< "$line"
  # rules_rust fetches crates of its own from crates.io; a crate states its license in its manifest.
  [[ $url != https://static.crates.io/crates/* && $url != https://crates.io/api/v1/crates/* ]] || kind=crate
  case "$kind" in
    crate) license=$(crate_license "$file"); flags=$crate_flags ;;
    bazel-archive | rust-dist)
      license=$(archive_license "$repository") || { unlicensed+=("$repository ($url)"); continue; }
      flags='[]' ;;
    bazel-patch | bazel-registry-file) license="Apache-2.0 (the Bazel Central Registry)"; flags='[]' ;;
  esac
  [ -n "$license" ] || fail "$url states no license"
  jq -nc --arg name "$kind/$(sed -E 's|^https://[^/]+/||' <<< "$url")" --arg kind "$kind" --arg url "$url" --arg sum "$sum" --arg license "$license" \
    --arg repository "$repository" --argjson flags "$flags" \
    '{name: $name, kind: $kind, origin: "toolchain", version: $repository, url: $url, sha256: $sum, license: $license,
      build_flags: $flags}' >> "$entries"
done

[ ${#unlicensed[@]} = 0 ] ||
  fail "no license is recorded for these; add each to archive_license in $0: $(printf '\n  %s' "${unlicensed[@]}")"

# Cargo fetches all of antt's crates, and some are not Bazel's.
while IFS=$'\t' read -r sum url kind crate; do
  grep -q "\"sha256\":\"$sum\"" "$entries" && continue
  part=$(mktemp "$discovery/crate.XXXXXX")
  curl --fail --silent --show-error --location --proto '=https' --output "$part" "$url"
  [ "$(sha256sum "$part" | cut -d' ' -f1)" = "$sum" ] || fail "$url does not have the SHA-256 that antt's Cargo.lock records"
  license=$(crate_license "$part")
  [ -n "$license" ] || fail "$url states no license"
  jq -nc --arg name "crate/$(sed -E 's|^https://[^/]+/||' <<< "$url")" --arg url "$url" --arg sum "$sum" --arg license "$license" \
    --arg crate "$crate" --argjson flags "$crate_flags" \
    '{name: $name, kind: "crate", origin: "toolchain", version: $crate, url: $url, sha256: $sum, license: $license,
      build_flags: $flags}' >> "$entries"
done < "$discovery/crates.tsv"

# The Rust toolchain that QuickRust installs for antt's rust-toolchain.toml, from that night's channel manifest.
channel=$(sed -En 's/^channel = "nightly-([0-9-]+)"/\1/p' "$RATTLE/antt/rust-toolchain.toml")
[ -n "$channel" ] || fail "antt's rust-toolchain.toml names no nightly channel"
manifest=$discovery/channel.toml
curl --fail --silent --show-error --location --proto '=https' --output "$manifest" \
  "https://static.rust-lang.org/dist/$channel/channel-rust-nightly.toml"
for component in rustc:x86_64-unknown-linux-gnu cargo:x86_64-unknown-linux-gnu rust-std:x86_64-unknown-linux-gnu \
  rust-std:x86_64-unknown-linux-musl clippy-preview:x86_64-unknown-linux-gnu rustfmt-preview:x86_64-unknown-linux-gnu; do
  package=${component%%:*} target=${component#*:}
  read -r url sum < <(awk -v section="[pkg.$package.target.$target]" '
    $0 == section { inside = 1; next } /^\[/ { inside = 0 }
    inside && /^url = / { gsub(/"/, "", $3); url = $3 } inside && /^hash = / { gsub(/"/, "", $3); hash = $3 }
    END { print url, hash }' "$manifest")
  version=$(awk -v section="[pkg.$package]" '$0 == section { inside = 1; next } /^\[/ { inside = 0 }
    inside && /^version = / { sub(/^version = "/, ""); sub(/"$/, ""); print; exit }' "$manifest")
  [ -n "$url" ] && [ -n "$sum" ] && [ -n "$version" ] || fail "the $channel manifest has no $package for $target"
  jq -nc --arg name "rust-toolchain/$package-$target" --arg url "$url" --arg sum "$sum" --arg version "$version" \
    '{name: $name, kind: "rust-toolchain", origin: "toolchain", version: $version, url: $url, sha256: $sum,
      license: "MIT OR Apache-2.0", build_flags: [],
      role: "The Rust toolchain of antt'"'"'s rust-toolchain.toml: QuickRust installs it for Cargo, and scripts/bootstrap.sh checks the installed version; rules_rust takes the same archives for Bazel."}' >> "$entries"
done

# Keeps the chosen entries, and replaces the toolchain's.
jq --slurpfile generated <(jq -s 'reverse | unique_by(.sha256) | sort_by(.kind, .name)' "$entries") \
  '.entries = ([.entries[] | select(.origin == "chosen")] + $generated[0])' "$DEPS_LOCK" > "$discovery/deps.lock"
mv "$discovery/deps.lock" "$DEPS_LOCK"
echo "deps.lock: $(jq '[.entries[] | select(.origin == "toolchain")] | length' "$DEPS_LOCK") toolchain entries"
