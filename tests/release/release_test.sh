#!/bin/bash
# The release's version has one definition, bazel/release.bzl: the programs say it, and so do the schema of `info`'s answer and the
# specification.
#
#   release_test.sh RUNTIME_FLINT RELEASE SCHEMA SPECIFICATION
set -euo pipefail
fail() { echo "FAIL: $*" >&2; exit 1; }
flint=$1 release=$2 schema=$3 specification=$4
[[ $release =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "bazel/release.bzl's RELEASE is \"$release\""
said=$("$flint" --version)
[ "$said" = "flint $release protocol=1" ] || fail "--version says \"$said\", and bazel/release.bzl $release: say that in the macro release! of crates/transport/src/exchange.rt"
echo "PASS version"
grep -qF "\"version\": { \"const\": \"$release\" }" "$schema" || fail "the schema's info has another version than $release"
echo "PASS schema"
for text in "flint $release protocol=1" "dist/flint-$release-linux-x86_64.tar.zst"; do
  grep -qF "$text" "$specification" || fail "the specification does not have \"$text\""
done
echo "PASS specification"
