#!/bin/bash
# Runs workloads.py with deps.lock's Python: run.sh PYTHON WORKLOADS_PY ARGUMENT..., of which the first two are runfiles paths.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
python=$runfiles/$1 script=$runfiles/$2
shift 2
exec "$python" -I -B "$script" "$@"
