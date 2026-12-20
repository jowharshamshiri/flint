#!/bin/bash
# Runs run.py with deps.lock's Python: run.sh PYTHON RUN_PY RUNNER FEATURES MANIFEST [RESULTS and run.py's options].
# The first five are runfiles paths; the rest go to run.py as they are, from the folder `bazel run` was started in.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
python=$runfiles/$1 script=$runfiles/$2 runner=$runfiles/$3 features=$runfiles/$4 manifest=$runfiles/$5
shift 5
cd "${BUILD_WORKING_DIRECTORY:-.}"
exec "$python" -I "$script" "$runner" "$features" "$manifest" "$@"
