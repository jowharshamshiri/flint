#!/bin/bash
# Measures the workloads of docs/specification.md §11 on this host, N02 to N09, through `flint run` (docs/workloads.md):
#
#   scripts/workloads.sh [--runs N] FLINT OUT [WORKLOAD...]
#
# FLINT is the `flint` of an unpacked release, OUT a folder for the measurements, and without a WORKLOAD all are measured. It fails if a
# figure is over its bound. N01, the sizes of the archive, is scripts/verify.sh's.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
usage="usage: scripts/workloads.sh [--runs N] FLINT OUT [WORKLOAD...]"
options=()
if [ "${1:-}" = --runs ]; then
  [ $# -ge 2 ] || fail "$usage"
  options=(--runs "$2")
  shift 2
fi
[ $# -ge 2 ] || fail "$usage"
need systemd-run
ready_to_build
flint=$(realpath -e -- "$1") || fail "there is no $1"
out=$(realpath -m -- "$2")
bazel_in "$FLINT_ROOT" run --ui_event_filters=-info --noshow_progress //tests/budgets:workloads -- "${options[@]}" "$flint" "$out" "${@:3}"
