#!/bin/bash
# recheck.sh [--from BIN] PROGRAM...: checks each program's proofs again with AnTT alone, and has Rattle's bootstrap backend compile the MIR
# that was proved, so the program's claim holds even if the compiler that made the proofs is wrong. Then it runs that executable.
#
# PROGRAM is the folder of a proved program, such as crates/flint/src/bin/flint_supervisor or tests/probes/entropy. Its claim is tests/recheck/NAME.antt,
# NAME.same names the proof of it, and NAME.crates lists the crates whose specs it cites, each with its folder. The proofs are the caches that
# flint's Bazel leaves, and this script builds them first. With --from they are those in BIN, the bazel-bin of another build
# of these sources, which is only read. Rattle's bootstrap/recheck/README.md says what a recheck shows and what it trusts.
#
# KERNEL=both has AnTT's proved kernel check them too, as a release needs. JOBS caps the threads.
#
# It writes under $FLINT_CACHE/recheck: NAME, the executable; NAME.log, what the recheck said; NAME.work, its own files; and rattle, the
# copy of Rattle's sources that it runs in. Once the supervisor or the worker is there, `runtime` is flint's runtime with the rechecked ones in
# place of the proved ones.
set -euo pipefail
shopt -s inherit_errexit
source "$(dirname "$0")/lib.sh"

from=
if [ "${1:-}" = --from ]; then
  from=$(realpath -e -- "${2:?--from needs a folder}") || fail "there is no $2"
  shift 2
fi
[ $# -gt 0 ] || fail "usage: scripts/recheck.sh [--from BIN] PROGRAM..."
[ -x "$RATTLE/rattle/build/rattle" ] || fail "the toolchain's compiler is not installed: run scripts/bootstrap.sh"
need qrust jq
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

own=$(bazel_in "$FLINT_ROOT" info bazel-bin)
bin=${from:-$own}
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
  # Bazel has a crate that rack builds in a repository of its own (docs/rack.md), and its proofs there.
  label=//$program own_folder=$program
  # A program of a package's src/bin has one too, that bazel/programs.bzl makes.
  case $program in
    */src/bin/*) label=@$name//:$name own_folder=external/+program_crate+$name ;;
    *) [ ! -f "$FLINT_ROOT/$program/rack.toml" ] || label=@$name//:$name own_folder=external/can.$name+ ;;
  esac
  for file in "$name".{antt,same,crates}; do
    [ -f "$claims/$file" ] || fail "tests/recheck/$file: $program has no claim"
  done
  if [ -z "$from" ]; then
    echo "== $name: proving it with the compiler"
    bazel_in "$FLINT_ROOT" build "$label"
  fi

  # The claim, with its crates' folders as the copy has them.
  cp "$claims/$name".{antt,same} "$recheck/claims"
  sed 's|\$RATTLE/||; t; s| | flint/|' "$claims/$name.crates" > "$recheck/claims/$name.crates"

  # Each crate's checked files, after those of the crates below it; the program's verdict is the last.
  bazel_in "$FLINT_ROOT" build "//tests/recheck:$name"
  caches=("$bin/external/rattle+/bazel/checked_linux_logic")
  # Split at the unit separator, since Bash folds an empty first field with tabs.
  while IFS=$'\x1f' read -r repository package crate; do
    folder=${repository:+external/$repository/}$package folder=${folder%/}
    # A program has no steps for other crates to share, so what lies there of them is an older build's. A verdict checks its own part of
    # each crate of Rattle's library, so it reads no typing step of one. It reads that of every other crate, a pinned one's too.
    steps=(contracts theorem typing)
    [ "$repository" != rattle+ ] || steps=(contracts theorem)
    [ "$folder" != "$own_folder" ] || steps=(theorem verdict)
    for step in "${steps[@]}"; do
      [ -d "$bin/$folder/$crate.$step.cache" ] || fail "$bin/$folder/$crate.$step.cache: there is no such proof of $crate"
      caches+=("$bin/$folder/$crate.$step.cache")
    done
  done < <(jq -r '.[] | [.repository, .package, .name] | join("\u001f")' "$own/tests/recheck/$name.json")
  [ "${caches[-1]}" = "$bin/$own_folder/$name.verdict.cache" ] || fail "tests/recheck:$name does not end with $program"

  echo "== $name: checking it again with antt, and compiling its proved MIR"
  rm -rf "$out/$name.work"
  WORK=$out/$name.work JOBS=${JOBS:-4} \
    "$recheck/recheck.sh" "$name" "$out/$name" "${caches[@]}" 2>&1 | tee "$out/$name.log"

  echo "== $name: running the rechecked executable"
  case $program in
    tests/probes/*)
      launcher=
      [ "$name" != isolated_child ] || launcher=$bin/crates/flint/native/probe_launcher/probe_launcher
      scratch=$(mktemp -d -p "$out")
      TEST_TMPDIR=$scratch "$FLINT_ROOT/tests/probes/check.sh" "$name" "$out/$name" $launcher
      rm -rf "$scratch"
      ;;
    crates/flint/src/bin/*)
      if [ ! -d "$out/runtime" ]; then
        [ -n "$from" ] || bazel_in "$FLINT_ROOT" build //runtime:flint
        cp -r "$bin/runtime/flint" "$out/runtime"
        chmod -R u+w "$out/runtime"
      fi
      install -m 755 "$out/$name" "$out/runtime/$name"
      "$out/runtime/flint" --self-test
      ;;
    *) fail "$program: this script knows no run of it" ;;
  esac
done
