#!/bin/bash
# recheck.sh PROBE...: rechecks each probe's proofs with AnTT alone, and has Rattle's bootstrap backend compile the
# MIR that was proved, so the probe's claim holds even if the compiler that made the proofs is wrong. Then it runs
# the probe's test against that executable.
#
# A probe's claim is tests/probes/recheck/PROBE.antt, and PROBE.same names the proof of it. The proofs are the
# caches that `scripts/bazel build //tests/probes/PROBE` leaves; this script builds them first. Rattle's
# bootstrap/recheck/README.md says what a recheck shows and what it trusts.
#
# It writes under $FLINT_CACHE/recheck: PROBE, the executable, and PROBE.work, the recheck's own files.
set -euo pipefail
shopt -s inherit_errexit
source "$(dirname "$0")/lib.sh"

[ $# -gt 0 ] || fail "usage: scripts/recheck.sh PROBE..."
[ -x "$RATTLE/rattle/build/rattle" ] || fail "the toolchain's compiler is not installed: run scripts/bootstrap.sh"
need qrust
export PATH=$FLINT_ROOT/toolchain/cargo:$PATH CARGO_NET_OFFLINE=true

# antt as the toolchain's own Bazel builds it from the submodule's source; the recheck runs it on the proofs.
bazel_in "$RATTLE/rattle" build @antt_src//:antt
root=$(bazel_in "$RATTLE/rattle" info execution_root)
built=$(bazel_in "$RATTLE/rattle" cquery --output=files @antt_src//:antt 2> /dev/null)
[ "$(wc -l <<< "$built")" = 1 ] && [ -x "$root/$built" ] || fail "Bazel's @antt_src//:antt is not one executable: $built"
export ANTT=$root/$built

bin=$(bazel_in "$FLINT_ROOT" info bazel-bin)
rattle_bin=$bin/external/rattle+
out=$FLINT_CACHE/recheck
mkdir -p "$out"

# caches CRATE...: each crate's checked files, as `bazel build` left them, in the order given.
caches() {
  local crate own step
  for crate; do
    own=$crate/$(basename "$crate")
    # A verdict checks its own part of each crate of the library.
    for step in contracts theorem $([[ $crate = "$rattle_bin"/library/* ]] || echo typing) verdict; do
      [ ! -d "$own.$step.cache" ] || echo "$own.$step.cache"
    done
  done
}

for probe; do
  folder=$FLINT_ROOT/tests/probes/$probe
  [ -f "$FLINT_ROOT/tests/probes/recheck/$probe.antt" ] || fail "tests/probes/recheck/$probe.antt: $probe has no claim"
  echo "== $probe: proving it with the compiler"
  bazel_in "$FLINT_ROOT" build "//tests/probes/$probe"

  # The claims folder: the claim, and the crates whose specs it cites, by this checkout's paths.
  claims=$out/$probe.claims
  rm -rf "$claims"
  mkdir -p "$claims"
  cp "$FLINT_ROOT/tests/probes/recheck/$probe."{antt,same} "$claims"
  printf '%s %s\n' "$probe" "$folder" frame "$FLINT_ROOT/tests/probes/frame" std library/std > "$claims/$probe.crates"

  # The library's crates come in the order that Rattle's own recheck lists them; flint's follow.
  library=$(cd "$RATTLE/rattle" && source bootstrap/steps.sh && crates library/std)
  # A program's proof rests on the checked logic of Linux; the compiler's own logic is only for rechecking it.
  mapfile -t cached < <(
    echo "$rattle_bin/bazel/checked_linux_logic"
    caches $(sed "s|^|$rattle_bin/|" <<< "$library") "$bin/tests/probes/frame" "$bin/tests/probes/$probe"
  )
  [ "${cached[-1]}" = "$bin/tests/probes/$probe/$probe.verdict.cache" ] ||
    fail "$probe has no verdict cache at $bin/tests/probes/$probe/$probe.verdict.cache"

  echo "== $probe: rechecking it with antt, and compiling its proved MIR"
  rm -rf "$out/$probe.work"
  CLAIMS=$claims WORK=$out/$probe.work JOBS=${JOBS:-4} \
    "$RATTLE/rattle/bootstrap/recheck/recheck.sh" "$probe" "$out/$probe" "${cached[@]}"

  echo "== $probe: its test, against the rechecked executable"
  launcher=
  [ "$probe" != isolated_child ] || launcher=$bin/native/probe_launcher/probe_launcher
  scratch=$(mktemp -d -p "$out")
  TEST_TMPDIR=$scratch "$FLINT_ROOT/tests/probes/check.sh" "$probe" "$out/$probe" $launcher
  rm -rf "$scratch"
done
