#!/bin/bash
# The actions of bazel/native.bzl, each with the pinned C toolchain (deps.lock: c-toolchain), whose programs are in
# BIN under the prefix TARGET:
#
#   native.sh objects BIN TARGET FOLDER FLAG... -- SOURCE...
#                                                    compiles each SOURCE with FLAG... to an object in FOLDER
#   native.sh binary BIN TARGET OUT FOLDER FLAG...   links OUT statically from FOLDER's objects with FLAG..., then checks it
#   native.sh libraries BIN TARGET SCRIPT PREFIX ARCHIVE...
#                                                    runs a libraries build script with the toolchain first in PATH
#   native.sh check BIN TARGET PROGRAM               refuses PROGRAM unless the toolchain alone built it, statically
#
# The check reads the .comment section, where GCC records its own name and version in every object it compiles, and
# a C library's objects record the compiler that built them: a program holds code of the pinned GCC and glibc only
# if its .comment holds the pinned GCC's record and no other. It also refuses an interpreter or a needed shared
# library, which would run the host's C library.
set -euo pipefail

fail() {
  echo "flint: $*" >&2
  exit 1
}

# The records of .comment, one a line.
comments() {
  "$readelf" --string-dump=.comment "$1" 2> /dev/null | sed -En 's/^ *\[ *[0-9a-f]+\] +//p' | sort -u
}

check() {
  local program=$1 headers expected found stranger work
  headers=$("$readelf" --file-header --program-headers --dynamic --wide "$program" 2> /dev/null) ||
    fail "$program is not an ELF program"
  ! grep -qE '^ +INTERP ' <<< "$headers" ||
    fail "$program is dynamically linked: it would run with the host's C library, not the pinned toolchain's"
  ! grep -q '(NEEDED)' <<< "$headers" ||
    fail "$program needs shared libraries: it would run with the host's, not the pinned toolchain's"
  # The pinned GCC's record, from an object it compiles now.
  work=$(mktemp -d "${TMPDIR:-/tmp}/flint-check.XXXXXX")
  trap 'rm -rf "$work"' RETURN
  echo 'int flint_check;' > "$work/empty.c"
  "$gcc" -c "$work/empty.c" -o "$work/empty.o"
  expected=$(comments "$work/empty.o")
  [ -n "$expected" ] || fail "the pinned toolchain's GCC records nothing in .comment"
  found=$(comments "$program")
  grep -qxF "$expected" <<< "$found" || fail "$program holds no code of the pinned toolchain ($expected)"
  stranger=$(grep -vxF "$expected" <<< "$found" || true)
  [ -z "$stranger" ] ||
    fail "$program holds code that another compiler or C library built, not the pinned toolchain ($expected): $(paste -sd ';' <<< "$stranger")"
}

[ $# -ge 3 ] || fail "usage: native.sh objects|binary|libraries|check BIN TARGET ..."
# The toolchain runs from the real folder that its gcc is in, not from Bazel's sandbox, whose folders hold links to
# its files: GCC finds its sysroot from where it runs, and ld follows the paths in glibc's linker scripts (libc.so,
# libm.a) in that sysroot only if the script's real path lies inside the sysroot's.
action=$1 target=$3
[ -e "$2/$target-gcc" ] || fail "$2 holds no $target-gcc"
bin=$(dirname "$(realpath "$2/$target-gcc")")
shift 3
gcc=$bin/$target-gcc readelf=$bin/$target-readelf
[ -x "$gcc" ] && [ -x "$readelf" ] || fail "$bin holds no $target-gcc and $target-readelf"

case $action in
  objects)
    # native.sh objects BIN TARGET OUT_FOLDER FLAG... -- SOURCE...
    out=$1
    shift
    flags=()
    while [ "$1" != -- ]; do
      flags+=("$1")
      shift
    done
    shift
    mkdir -p "$out"
    for source; do
      object=$out/$(basename "$source" .c).o
      [ ! -e "$object" ] || fail "two sources are named $(basename "$source")"
      "$gcc" "${flags[@]}" -c "$source" -o "$object"
    done
    ;;
  binary)
    out=$1 objects=$2
    shift 2
    "$gcc" -static "$objects"/*.o "$@" -o "$out"
    check "$out"
    ;;
  libraries)
    script=$1
    shift
    PATH=$bin:$PATH bash "$script" "$target" "$@"
    # The archivers that the libraries' own builds run record the time of each symbol table and who built it, by default.
    for library in "$1"/lib/*.a; do
      "$bin/$target-objcopy" --enable-deterministic-archives --preserve-dates "$library"
      "$bin/$target-ranlib" -D "$library"
    done
    ;;
  check)
    check "$1"
    ;;
  *)
    fail "unknown action $action"
    ;;
esac
