#!/bin/bash
# Runs a Python test script with deps.lock's Python: run_python.sh PYTHON SCRIPT ARGUMENTS..., each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
paths=()
for argument in "$@"; do
  paths+=("$runfiles/$argument")
done
exec "${paths[0]}" -I "${paths[@]:1}"
