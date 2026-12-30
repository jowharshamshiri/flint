#!/bin/bash
# The release's version is bazel/release.bzl's, and scripts/release.sh writes it wherever else it is said: the programs say it, and so do the
# schema of `info`'s answer and the documents, and none of them says another.
#
#   release_test.sh RUNTIME_FLINT RELEASE SCHEMA SPECIFICATION DOCUMENT...
set -euo pipefail
fail() { echo "FAIL: $*" >&2; exit 1; }
flint=$1 release=$2 schema=$3 specification=$4 documents=("${@:4}")
[[ $release =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "bazel/release.bzl's RELEASE is \"$release\""
said=$("$flint" --version)
[ "$said" = "flint $release protocol=1" ] || fail "--version says \"$said\", and bazel/release.bzl $release: run scripts/release.sh"
echo "PASS version"
# What the page's worker says it is, which script and servers read.
for program in supervisor worker; do
  said=$(grep -aoE 'flint/[0-9]+(\.[0-9]+)+' "$(dirname "$flint")/flint_$program" | sort -u) || fail "flint_$program has no User-Agent"
  [ "$said" = "flint/$release" ] || fail "flint_$program has the User-Agent $said, not flint/$release"
done
echo "PASS User-Agent"
grep -qF "\"version\": { \"const\": \"$release\" }" "$schema" || fail "the schema's info has another version than $release"
echo "PASS schema"
for text in "flint $release protocol=1" "dist/flint-$release-linux-x86_64.tar.zst"; do
  grep -qF "$text" "$specification" || fail "the specification does not have \"$text\""
done
echo "PASS specification"
others=$(grep -noE '(flint(-relink)?[ /-](relink-)?|--branch v)[0-9]+\.[0-9]+\.[0-9]+' "${documents[@]}" | grep -vE "[ /v-]${release//./\\.}\$" || true)
[ -z "$others" ] || fail "documents name another version than $release:
$others"
echo "PASS documents"
