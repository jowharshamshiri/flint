#!/bin/bash
# Builds flint's toolchain from a checkout (§13): validates deps.lock, acquires the pinned inputs, bootstraps Rattle
# from toolchain/rattle, and runs the toolchain's checks and flint's compatibility probes.
#
#   scripts/bootstrap.sh
#
# Only acquisition uses the network: Git fetches the submodule, and the files of deps.lock are downloaded and
# checked by their SHA-256 into FLINT_CACHE's repository cache, from which every Bazel build then takes them with
# downloads blocked. Cargo runs offline after it has fetched antt's locked crates.
#
# The log, under FLINT_CACHE/logs, records the commits, the compiler's SHA-256, the checks' output, and the run's
# wall time, peak memory and disk. FLINT_CPUS caps the processors that Bazel uses, and CARGO_BUILD_JOBS Cargo's;
# the bootstrap's compilers use every processor that the run may (taskset limits them). Bootstrapping wants about 32 GiB of memory and takes hours (toolchain/rattle/rattle/README.md).

set -euo pipefail
source "$(dirname "$0")/lib.sh"

started=$(date +%s)
mkdir -p "$FLINT_CACHE/logs"
log=$FLINT_CACHE/logs/bootstrap-$(date -u +%Y%m%dT%H%M%SZ).log
exec > >(tee -a "$log") 2>&1
echo "flint bootstrap, $(date -u +%FT%TZ), log $log"

phase() {
  echo
  echo "== $* ($(( $(date +%s) - started )) s)"
}

# Bazel's servers end with the run, so that nothing of it stays behind.
stop_bazel() {
  [ ! -x "$TOOLS/bazel" ] || for folder in "$FLINT_ROOT" "$RATTLE/rattle"; do
    [ ! -f "$folder/MODULE.bazel" ] || bazel_in "$folder" shutdown 2> /dev/null || true
  done
}
trap stop_bazel EXIT

phase "host"
need git jq curl sha256sum tar gcc qrust awk sed
[ "$(uname -s)" = Linux ] && [ "$(uname -m)" = x86_64 ] || fail "the toolchain builds only on x86-64 Linux"
grep -qw avx2 /proc/cpuinfo || fail "the processor lacks AVX2, which Rattle's toolchain needs"
((BASH_VERSINFO[0] > 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] >= 4))) || fail "Bash 4.4 or later is needed"
coreutils=$(ls --version | sed -En '1s/.* ([0-9]+)\.([0-9]+)$/\1 \2/p')
read -r major minor <<< "$coreutils"
((major > 8 || (major == 8 && minor >= 31))) || fail "GNU coreutils 8.31 or later is needed"
# Git 2.42 or later is needed, for git archive --mtime. On a host whose Git is older, the run uses deps.lock's git,
# built once from its release tarball into FLINT_CACHE/tools/git.
if ! git_is_recent; then
  echo "host $(git --version) is older than 2.42; using deps.lock's git from $TOOLS/git"
  use_built_git
fi
echo "$(command -v git): $(git --version)"
echo "$(uname -srm), $(nproc) processors, $(awk '/^MemTotal/ { printf "%.1f GiB", $2 / 1048576 }' /proc/meminfo)"
echo "gcc: $(gcc --version | sed -n 1p)"
echo "flint: $(git -C "$FLINT_ROOT" rev-parse HEAD)$(git -C "$FLINT_ROOT" diff --quiet HEAD -- . ':!toolchain/rattle' || echo ' (with changes)')"

phase "deps.lock"
validate_lock
commit=$(lock '.entries[] | select(.name == "rattle") | .commit')
tree=$(lock '.entries[] | select(.name == "rattle") | .tree')
echo "valid: $(lock '.entries | length') entries; rattle $commit"

phase "the toolchain's source"
git -C "$FLINT_ROOT" submodule update --init toolchain/rattle
[ "$(git -C "$RATTLE" rev-parse HEAD)" = "$commit" ] || fail "toolchain/rattle is not at $commit"
[ "$(git -C "$RATTLE" rev-parse 'HEAD^{tree}')" = "$tree" ] || fail "toolchain/rattle's tree is not deps.lock's $tree"
[ -z "$(git -C "$RATTLE" status --porcelain --untracked-files=no)" ] ||
  fail "toolchain/rattle has changes to its tracked files; a change to Rattle is a commit on the fork, pinned here"
echo "toolchain/rattle at $commit, tree $tree, unchanged"

phase "acquiring deps.lock's files"
# A file that deps.lock does not record leaves the cache, so that no build can take it from there.
mkdir -p "$REPOSITORY_CACHE/content_addressable/sha256"
recorded=$(lock '.entries[].sha256')
for entry in "$REPOSITORY_CACHE"/content_addressable/sha256/*; do
  [ -e "$entry" ] || continue
  grep -qx "$(basename "$entry")" <<< "$recorded" || { echo "removing $(basename "$entry"), which deps.lock does not record"; rm -rf "$entry"; }
done
acquire_all
mkdir -p "$TOOLS"
install -m 755 "$(stored "$(lock '.entries[] | select(.name == "bazelisk") | .sha256')")" "$TOOLS/bazel"
write_machine_bazelrc
bazel_in "$FLINT_ROOT" version | sed -n 1p
echo "$(lock '[.entries[] | select(.kind != "toolchain")] | length') files, in $REPOSITORY_CACHE"

phase "the Rust toolchain of antt, through QuickRust"
export PATH=$FLINT_ROOT/toolchain/cargo:$PATH
env -C "$RATTLE/antt" qrust toolchain target add x86_64-unknown-linux-musl
# Each tool names the commit and date it was built from, as the channel's manifest does (whose version numbers
# for Cargo differ from what Cargo prints).
built_from() {
  grep -oE '\([0-9a-f]+ [0-9]{4}-[0-9]{2}-[0-9]{2}\)' <<< "$1" || fail "no commit and date in \"$1\""
}
for tool in rustc cargo; do
  want=$(lock ".entries[] | select(.name == \"rust-toolchain/$tool-x86_64-unknown-linux-gnu\") | .version")
  case $tool in
    rustc) got=$(env -C "$RATTLE/antt" rustc --version) ;;
    cargo) got=$(env -C "$RATTLE/antt" qrust upstream --version) ;;
  esac
  [ "$(built_from "$got")" = "$(built_from "$want")" ] || fail "QuickRust's $tool is $got, but deps.lock records $want"
  echo "$got"
done
sysroot=$(env -C "$RATTLE/antt" rustc --print sysroot)
[ -d "$sysroot/lib/rustlib/x86_64-unknown-linux-musl" ] || fail "the toolchain has no x86_64-unknown-linux-musl standard library"
# Cargo checks each crate against antt's Cargo.lock; each of those has to be recorded too.
while read -r sum; do
  grep -qx "$sum" <<< "$recorded" || fail "antt's Cargo.lock has a crate with SHA-256 $sum, which deps.lock does not record"
done < <(sed -En 's/^checksum = "([0-9a-f]{64})"$/\1/p' "$RATTLE/antt/Cargo.lock")
env -C "$RATTLE/antt" cargo fetch --locked
export CARGO_NET_OFFLINE=true

phase "bootstrapping Rattle (toolchain/rattle/rattle/bootstrap.sh)"
# What the bootstrap reads: every file of the toolchain but its tests, examples, documents and the recheck, by Git's
# ids. A compiler that this checkout bootstrapped from the same inputs is kept.
compiler=$RATTLE/rattle/build/rattle
inputs=$(git -C "$RATTLE" ls-tree -r HEAD | grep -vE $'\t(rattle/(tests|examples|docs|bootstrap/recheck)|skills)/' |
  sha256sum | cut -d' ' -f1)
if [ -x "$compiler" ] && [ "$(cat "$compiler.inputs" 2> /dev/null)" = "$inputs" ]; then
  echo "build/rattle was bootstrapped in this checkout from the same inputs ($inputs); keeping it"
else
  rm -f "$compiler.inputs"
  env -C "$RATTLE/rattle" ./bootstrap.sh
  echo "$inputs" > "$compiler.inputs"
fi
echo "compiler: $(sha256sum "$compiler" | cut -d' ' -f1)  build/rattle"

phase "the toolchain's checks (§13)"
said=$(echo hello | bazel_in "$RATTLE/rattle" run //tests/programs/cat)
echo "echo hello | bazel run //tests/programs/cat: $said"
[ "$said" = hello ] || fail "//tests/programs/cat printed \"$said\", not hello"
bazel_in "$RATTLE/rattle" test //tests/runner/stack:stack_test

phase "flint's build refuses an unrecorded dependency"
"$FLINT_ROOT/tests/deps/unrecorded_test.sh"

phase "flint's crates"
bazel_in "$FLINT_ROOT" build //crates/...

phase "what the bootstrap took"
echo "wall time: $(( $(date +%s) - started )) s"
cgroup=/sys/fs/cgroup$(sed -n 's/^0:://p' /proc/self/cgroup)
if [ -r "$cgroup/memory.peak" ]; then
  echo "peak memory of this run's cgroup ($cgroup): $(( $(cat "$cgroup/memory.peak") / 1048576 )) MiB"
else
  echo "peak memory: this run has no cgroup of its own with memory.peak; run it under systemd-run --scope to measure"
fi
du -sh "$RATTLE/rattle/build" "$FLINT_CACHE/bazel" "$REPOSITORY_CACHE" 2> /dev/null || true
du -sh "$(env -C "$RATTLE/antt" qrust path)" 2> /dev/null || true
echo "bootstrap complete"
