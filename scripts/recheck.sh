#!/bin/bash
# recheck.sh PROGRAM...: checks each program's proofs again with AnTT alone, and has Rattle's bootstrap backend compile the MIR
# that was proved, so the program's claim holds even if the compiler that made the proofs is wrong. Then it runs that executable.
#
# PROGRAM is the folder of a proved program, such as crates/flint/src/bin/flint_supervisor or tests/probes/entropy. Its claim is tests/recheck/NAME.antt,
# NAME.same names the proof of it, and NAME.crates lists the crates whose specs it cites, each with its folder. The proofs are those that
# `rack verify --proof-files` leaves as it proves the program from nothing (docs/rack.md), which this script has it do first.
# Rattle's bootstrap/recheck/README.md says what a recheck shows and what it trusts.
#
# KERNEL=both has AnTT's proved kernel check them too, as a release needs. JOBS caps the threads.
#
# It writes under $FLINT_CACHE/recheck: NAME, the executable; NAME.log, what the recheck said; NAME.proofs, rack's proof files, which stay only if
# the program fails; NAME.work, the recheck's own files; and rattle, the copy of Rattle's sources that it runs in. Once the supervisor or the worker
# is there, `runtime` is flint's runtime with the rechecked ones in place of the proved ones.
set -euo pipefail
shopt -s inherit_errexit
source "$(dirname "$0")/lib.sh"

[ $# -gt 0 ] || fail "usage: scripts/recheck.sh PROGRAM..."
[ -x "$RATTLE/rattle/build/rattle" ] || fail "the toolchain's compiler is not installed: run scripts/bootstrap.sh"
need qrust jq
need_rack
export PATH=$FLINT_ROOT/toolchain/cargo:$PATH CARGO_NET_OFFLINE=true

# antt as the toolchain's own Bazel builds it from the submodule's source; the recheck runs it on the proofs.
bazel_in "$RATTLE/rattle" build @antt_src//:antt
root=$(bazel_in "$RATTLE/rattle" info execution_root)
built=$(bazel_in "$RATTLE/rattle" cquery --output=files @antt_src//:antt 2> /dev/null)
[ "$(wc -l <<< "$built")" = 1 ] && [ -x "$root/$built" ] || fail "Bazel's @antt_src//:antt is not one executable: $built"
export ANTT=$root/$built

# AnTT's proved kernel, by Cargo. QuickRust chooses the build folder, so Cargo's messages say where the executable is.
ANTT_CORE=$(env -C "$RATTLE/antt" cargo build --release --locked --package antt-core --message-format=json-render-diagnostics |
  jq -r 'select(.reason == "compiler-artifact" and .target.name == "antt-core" and .executable != null) | .executable')
[ -x "$ANTT_CORE" ] || fail "Cargo built no executable named antt-core: $ANTT_CORE"
export ANTT_CORE

out=$FLINT_CACHE/recheck claims=$FLINT_ROOT/tests/recheck
mkdir -p "$out"

# Rattle's recheck reads a claim and the crates' specs below its own tree, and writes there. So it runs in a copy of the pinned commit,
# where `flint` is this checkout, and the submodule stays as it is.
tree=$out/rattle
rm -rf "$tree"
mkdir "$tree"
git -C "$RATTLE" archive HEAD | tar -x -C "$tree"
ln -s "$FLINT_ROOT" "$tree/rattle/flint"
recheck=$tree/rattle/bootstrap/recheck

for program; do
  program=${program%/} name=$(basename "$program")
  for file in "$name".{antt,same,crates}; do
    [ -f "$claims/$file" ] || fail "tests/recheck/$file: $program has no claim"
  done
  echo "== $name: proving it with rack, from nothing"
  proofs=$out/$name.proofs
  rm -rf "$proofs"
  # A program of a package that has several is in the package's src/bin (docs/rack.md).
  member=$name bin=()
  case $program in
    */src/bin/*) member=$(basename "${program%/src/bin/*}") bin=(--bin "$name") ;;
  esac
  env -C "$FLINT_ROOT" rack verify --member "$member" "${bin[@]}" --proof-files "$proofs"

  # The claim, with its crates' folders as the copy has them.
  cp "$claims/$name".{antt,same} "$recheck/claims"
  sed 's|\$RATTLE/||; t; s| | flint/|' "$claims/$name.crates" > "$recheck/claims/$name.crates"

  # Each crate's checked files, after those of the crates below it; the program's verdict is the last.
  mapfile -t caches < <(sed "s|^|$proofs/|" "$proofs/$name.order")
  [ ${#caches[@]} -gt 0 ] && [ "${caches[-1]}" = "$proofs/$name/$name.verdict.cache" ] || fail "$proofs/$name.order does not end with the verdict of $program"

  echo "== $name: checking it again with antt, and compiling its proved MIR"
  rm -rf "$out/$name.work"
  WORK=$out/$name.work JOBS=${JOBS:-4} \
    "$recheck/recheck.sh" "$name" "$out/$name" "${caches[@]}" 2>&1 | tee "$out/$name.log"

  echo "== $name: running the rechecked executable"
  case $program in
    tests/probes/*)
      launcher=
      if [ "$name" = isolated_child ]; then
        bazel_in "$FLINT_ROOT" build //crates/flint/native/probe_launcher
        launcher=$FLINT_ROOT/bazel-bin/crates/flint/native/probe_launcher/probe_launcher
      fi
      scratch=$(mktemp -d -p "$out")
      TEST_TMPDIR=$scratch "$FLINT_ROOT/tests/probes/check.sh" "$name" "$out/$name" $launcher
      rm -rf "$scratch"
      ;;
    crates/flint/src/bin/*)
      if [ ! -d "$out/runtime" ]; then
        bazel_in "$FLINT_ROOT" build //runtime:flint
        cp -r "$FLINT_ROOT/bazel-bin/runtime/flint" "$out/runtime"
        chmod -R u+w "$out/runtime"
      fi
      install -m 755 "$out/$name" "$out/runtime/$name"
      "$out/runtime/flint" --self-test
      ;;
    *) fail "$program: this script knows no run of it" ;;
  esac
  rm -rf "$proofs"
done
