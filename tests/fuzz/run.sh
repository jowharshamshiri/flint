#!/bin/bash
# Runs fuzz.py with deps.lock's Python: run.sh PYTHON FUZZ_PY NAME=PATH... -- [fuzz.py's options]. The first two and each PATH are
# runfiles paths, of a file in the folder where NAME is wpt, test262, schemas or fonts; the options go to fuzz.py as they are,
# from the folder that `bazel run` was started in.
set -euo pipefail
runfiles=$(realpath "${RUNFILES_DIR:-$0.runfiles}")
python=$runfiles/$1 script=$runfiles/$2
shift 2
paths=()
while [ "$1" != -- ]; do
  name=${1%%=*} path=$runfiles/${1#*=}
  case $name in
    wpt) path=${path%/images/green.png} ;;
    test262) path=${path%/features.txt} ;;
    schemas | fonts) path=$(dirname "$path") ;;
  esac
  paths+=("$name=$path")
  shift
done
cd "${BUILD_WORKING_DIRECTORY:-.}"
exec "$python" -I "$script" "${paths[@]}" "$@"
