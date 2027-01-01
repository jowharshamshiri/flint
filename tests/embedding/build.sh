#!/bin/bash
# Builds the tests of the library flint_view with the address and undefined-behaviour sanitizers, each to PREFIX/bin:
# build.sh TARGET PREFIX FLINT_VIEW_C FLINT_VIEW_H TEST_C...
# The library is in PREFIX/lib.
#
# The library is compiled as an application may: as plain C11 with every warning, and its header as C++ too. PREFIX/run has the
# toolchain's own loader and shared libraries, and the tests are run from PREFIX as the folder: AddressSanitizer is no part of a static program.
set -euo pipefail
target=$1 prefix=$(realpath -m "$2") library=$3 header=$4
shift 4
gcc=$(command -v "$target-gcc") gxx=$(command -v "$target-g++")
work=$(mktemp -d "${TMPDIR:-/tmp}/flint-view.XXXXXX")
trap 'rm -rf "$work"' EXIT
mkdir -p "$prefix/bin" "$prefix/lib" "$prefix/run"
cp -L "$("$gcc" -print-file-name=ld-linux-x86-64.so.2)" "$prefix/run/loader"
for name in libasan.so.8 libubsan.so.1 libstdc++.so.6 libgcc_s.so.1 libm.so.6 libc.so.6; do
  cp -L "$("$gcc" -print-file-name="$name")" "$prefix/run/$name"
done

include=-I$(dirname "$header")
warnings="-Wall -Wextra -Wpedantic -Wshadow -Wconversion -Werror"
"$gxx" -std=c++11 $warnings -fsyntax-only -x c++ "$header"
"$gcc" -std=c11 $warnings -O2 "$include" -c "$library" -o "$work/plain.o"

flags="-fsanitize=address,undefined -fno-sanitize-recover=all -O1 -g1 -fno-omit-frame-pointer"
"$gcc" -std=c11 $warnings $flags "$include" -c "$library" -o "$work/library.o"
"$target-ar" rcs "$prefix/lib/libflint_view.a" "$work/library.o"
for test; do
  # Linux finds the loader from the folder that the program is started in.
  "$gcc" -std=gnu11 -Wall -Wextra -Werror $flags "$include" "$test" "$prefix/lib/libflint_view.a" -lm -Wl,--dynamic-linker=run/loader -Wl,-rpath,'$ORIGIN/../run' \
    -o "$prefix/bin/$(basename "$test" .c)"
done
