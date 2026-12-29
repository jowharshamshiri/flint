#!/bin/bash
# Sets up flint's toolchain in a checkout (§13): validates deps.lock, acquires the pinned inputs, among them Rattle's
# compiler as the fork's release built from the pinned commit, and runs the toolchain's checks and flint's
# compatibility probes.
#
#   scripts/bootstrap.sh
#
# Only acquisition uses the network: Git fetches the submodule, and the files of deps.lock are downloaded and
# checked by their SHA-256 into FLINT_CACHE, which other checkouts may share. Every Bazel build then takes them from
# the checkout's own repository cache, which has those of its deps.lock alone, with downloads blocked. Cargo runs offline after it has fetched antt's locked crates.
#
# The log, under FLINT_CACHE/logs, records the commits, the compiler's SHA-256, the checks' output, and the run's
# wall time, peak memory and disk. FLINT_CPUS caps the processors that Bazel uses, and CARGO_BUILD_JOBS Cargo's;
# the compiler uses every processor that the run may (taskset limits them).

set -euo pipefail
source "$(dirname "$0")/lib.sh"

started=$(date +%s)
mkdir -p "$FLINT_CACHE/logs"
log=$FLINT_CACHE/logs/bootstrap-$(date -u +%Y%m%dT%H%M%SZ).log
exec > >(tee -a "$log") 2>&1
echo "flint bootstrap, $(date -u +%FT%TZ), log $log"

# The run's memory: every 5 s, the anon memory of this run's cgroup, which is its processes' own; the page cache that
# the cgroup also counts is left out, since the kernel takes it back under a limit. Each line names the phase.
# Run the bootstrap in a cgroup of its own (systemd-run --user --scope) for these to be the run's alone. rack starts itself in a scope
# of its own, beside this one, so what its builds take is not among them (docs/bootstrap.md).
cgroup=/sys/fs/cgroup$(sed -n 's/^0:://p' /proc/self/cgroup)
memory_log=${log%.log}.memory
current_phase=${log%.log}.phase
sampler=
sample_memory() {
  while :; do
    printf '%s\t%s\n' "$(cat "$current_phase")" "$(awk '$1 == "anon" { print $2 }' "$cgroup/memory.stat")"
    sleep 5
  done >> "$memory_log"
}

phase() {
  echo
  echo "== $* ($(( $(date +%s) - started )) s)"
  echo "$*" > "$current_phase"
}

# Bazel's servers and the sampler end with the run, so that nothing of it stays behind.
stop_run() {
  [ -z "$sampler" ] || kill "$sampler" 2> /dev/null || true
  [ ! -x "$TOOLS/bazel" ] || for folder in "$FLINT_ROOT" "$RATTLE/rattle"; do
    [ ! -f "$folder/MODULE.bazel" ] || (bazel_in "$folder" shutdown) 2> /dev/null || true
  done
}
trap stop_run EXIT
echo start > "$current_phase"
if [ -r "$cgroup/memory.stat" ]; then
  sample_memory &
  sampler=$!
fi

phase "host"
need git jq curl sha256sum tar gcc qrust awk sed make perl cmake
need_rack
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

phase "rack.lock's toolchain and cans"
env -C "$FLINT_ROOT" rack fetch
link_cans

phase "acquiring deps.lock's files"
acquire_all
mkdir -p "$TOOLS"
install -m 755 "$(stored "$(lock '.entries[] | select(.name == "bazelisk") | .sha256')")" "$TOOLS/bazel"
write_machine_bazelrc
bazel_in "$FLINT_ROOT" version | sed -n 1p
echo "$(lock '[.entries[] | select(.kind != "toolchain")] | length') files, in $FILE_STORE; this checkout's builds read them through $REPOSITORY_CACHE"

phase "the Rust toolchain of antt's kernel for the recheck, through QuickRust"
export PATH=$FLINT_ROOT/toolchain/cargo:$PATH
recorded=$(lock '.entries[].sha256')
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
# Cargo checks each crate against antt's Cargo.lock; each of those has to be recorded too.
while read -r sum; do
  grep -qx "$sum" <<< "$recorded" || fail "antt's Cargo.lock has a crate with SHA-256 $sum, which deps.lock does not record"
done < <(sed -En 's/^checksum = "([0-9a-f]{64})"$/\1/p' "$RATTLE/antt/Cargo.lock")
env -C "$RATTLE/antt" cargo fetch --locked
export CARGO_NET_OFFLINE=true

phase "the toolchain's compiler (deps.lock's rattle-compiler)"
# The fork's release of the pinned commit: its compiler, which knows that commit's logic. acquire_all checked it
# against deps.lock's SHA-256; it goes where the toolchain's rules take it, and is checked again there.
entry='.entries[] | select(.name == "rattle-compiler" and .kind == "tool")'
sum=$(lock "$entry | .sha256") || fail "deps.lock has no tool entry named rattle-compiler"
release_commit=$(lock "$entry | .commit") || fail "deps.lock's rattle-compiler names no commit"
[ "$release_commit" = "$commit" ] || fail "deps.lock's rattle-compiler was built from $release_commit, not the rattle commit $commit"
compiler=$RATTLE/rattle/build/rattle
mkdir -p "$RATTLE/rattle/build"
install -m 755 "$(stored "$sum")" "$compiler"
echo "$sum  $compiler" | sha256sum --check --status || fail "$compiler's SHA-256 is not deps.lock's rattle-compiler $sum"
echo "compiler: $sum  build/rattle, the release of rattle $commit"

phase "the toolchain's checks (§13)"
said=$(echo hello | bazel_in "$RATTLE/rattle" run //tests/programs/cat)
echo "echo hello | bazel run //tests/programs/cat: $said"
[ "$said" = hello ] || fail "//tests/programs/cat printed \"$said\", not hello"
bazel_in "$RATTLE/rattle" test //tests/runner/stack:stack_test

phase "flint's build refuses an unrecorded dependency"
"$FLINT_ROOT/tests/deps/unrecorded_test.sh"

phase "checkouts that share a cache keep each other's files"
"$FLINT_ROOT/tests/deps/shared_files_test.sh"

phase "a snapshot that is not what deps.lock says is refused"
"$FLINT_ROOT/tests/deps/snapshots_test.sh"

phase "a can of rack.lock that is not what flint's Bazel has is refused"
"$FLINT_ROOT/tests/deps/rack_cans_test.sh"

phase "the crates that rack builds"
"$FLINT_ROOT/tests/deps/members_test.sh"

phase "rack's members are built in the order of their use"
"$FLINT_ROOT/tests/deps/each_member_test.sh"

phase "programs that are not of the checkout's sources are refused"
"$FLINT_ROOT/tests/deps/programs_test.sh"

phase "the third-party notices list every derived file"
"$FLINT_ROOT/tests/notices/notices_test.sh"

phase "flint's crates and programs"
each_member build
"$FLINT_ROOT/scripts/programs.sh"

phase "the compatibility probes"
# Each is a proved Rattle program; its test runs it and checks what it reports (tests/probes/check.sh).
probes=(entropy file_io framed_io isolated_child memory_accounting monotonic_clock)
tests=()
for probe in "${probes[@]}"; do tests+=("//tests/probes/$probe:${probe}_test"); done
bazel_in "$FLINT_ROOT" test --test_output=all "${tests[@]}"

phase "what the bootstrap took"
echo "wall time: $(( $(date +%s) - started )) s"
if [ -n "$sampler" ]; then
  echo "peak anon memory of each phase, in cgroup $cgroup, without rack's builds, which rack runs in scopes of their own:"
  awk -F '\t' '{ if (!($1 in peak)) order[++n] = $1; if ($2 > peak[$1]) peak[$1] = $2 }
    END { for (i = 1; i <= n; i++) printf "  %s: %d MiB\n", order[i], peak[order[i]] / 1048576 }' "$memory_log"
  echo "peak memory of the cgroup, page cache included: $(( $(cat "$cgroup/memory.peak") / 1048576 )) MiB"
else
  echo "peak memory: $cgroup has no memory.stat; run the bootstrap under systemd-run --user --scope to measure it"
fi
du -sh "$RATTLE/rattle/build" "$FLINT_CACHE/bazel" "$FILE_STORE" 2> /dev/null || true
du -sh "$(env -C "$RATTLE/antt" qrust path)" 2> /dev/null || true
echo "bootstrap complete"
