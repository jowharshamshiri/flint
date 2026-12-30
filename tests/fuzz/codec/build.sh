#!/bin/bash
# Builds the codec helper and its libraries with the address and undefined-behaviour sanitizers and coverage, into a
# folder of its own: build.sh TARGET PREFIX BUILD_LIBRARIES CODEC_C COVERAGE_C COMMON... LIBRARY_INPUT...
#
# BUILD_LIBRARIES is the product's own crates/flint/native/codec/build_libraries.sh, which gets the eleven LIBRARY_INPUTs. It takes every compiler
# from PATH by its target's name, so that one that adds the flags before it in PATH is all that differs. The product's
# libraries are another target's, and nothing here reaches them.
#
# PREFIX gets bin/flint_codec, and in run/ the toolchain's own loader and shared libraries, which it is run with, from PREFIX as the
# folder: AddressSanitizer is no part of a static program.
set -euo pipefail
target=$1 prefix=$(realpath -m "$2") script=$(realpath "$3") codec=$(realpath "$4") coverage=$(realpath "$5")
shift 5
common=() includes=()
while [ $# -gt 11 ]; do
  case $1 in
    *.c) common+=("$(realpath "$1")") ;;
    *) includes+=("-I$(dirname "$(realpath "$1")")") ;;
  esac
  shift
done
libraries=()
for input; do libraries+=("$(realpath "$input")"); done
gcc=$(command -v "$target-gcc") gxx=$(command -v "$target-g++")
work=$(mktemp -d "${TMPDIR:-/tmp}/flint-fuzz-codec.XXXXXX")
trap 'rm -rf "$work"' EXIT

# What comes last counts: over the product's -O2 and its _FORTIFY_SOURCE, whose checks hide what AddressSanitizer sees.
sanitizers="-fsanitize=address,undefined -fno-sanitize=vptr -fno-sanitize-recover=undefined"
flags="$sanitizers -fsanitize-coverage=trace-pc -U_FORTIFY_SOURCE -O1 -g1 -fno-omit-frame-pointer"
mkdir "$work/bin"
# The toolchain's loader and shared libraries, which every program that is linked here runs with: the libraries' own builds run some, and the
# host's AddressSanitizer may be one that ends at random where Linux spreads addresses over 32 bits.
mkdir -p "$prefix/run"
cp -L "$("$gcc" -print-file-name=ld-linux-x86-64.so.2)" "$prefix/run/loader"
for library in libasan.so.8 libubsan.so.1 libstdc++.so.6 libgcc_s.so.1 libm.so.6 libc.so.6 libpthread.so.0 libdl.so.2 librt.so.1; do
  file=$("$gcc" -print-file-name="$library")
  [ "$file" != "$library" ] && cp -L "$file" "$prefix/run/$library"
done
"$gcc" -O2 -fPIC -c "$coverage" -o "$work/coverage.o"
for compiler in gcc g++; do
  real=$gcc
  [ "$compiler" = gcc ] || real=$gxx
  # A program that a library's build makes and runs is linked static (crates/flint/native/codec/build_libraries.sh), and is no part of what is fuzzed. Of the
  # rest, a link needs what coverage calls. Preprocessing and compiling alone do not.
  cat > "$work/bin/$target-$compiler" <<END
#!/bin/bash
for argument; do
  [ "\$argument" != -static ] || exec "$real" "\$@"
done
for argument; do
  case \$argument in -c | -E | -S | -M | -MM) exec "$real" "\$@" $flags ;; esac
done
exec "$real" "\$@" $flags "$work/coverage.o" -Wl,--dynamic-linker=$prefix/run/loader -Wl,-rpath,$prefix/run
END
  chmod +x "$work/bin/$target-$compiler"
done
PATH=$work/bin:$PATH
bash "$script" "$target" "$prefix" "${libraries[@]}"

mkdir -p "$prefix/bin"
archives=()
for archive in harfbuzz freetype fribidi png16 jpeg lcms2 woff2dec brotlidec z; do archives+=("$prefix/lib/lib$archive.a"); done
objects=()
for source in "$codec" "${common[@]}"; do
  object=$work/$(basename "$source" .c).o
  "$target-gcc" -std=c11 -Wall -Wextra "${includes[@]}" -I"$prefix/include" -I"$prefix/include/freetype2" -I"$prefix/include/fribidi" -c "$source" -o "$object"
  objects+=("$object")
done
# Both paths are below PREFIX: Linux finds the loader from the folder that the program is started in.
"$gxx" $sanitizers "${objects[@]}" "$work/coverage.o" "${archives[@]}" -lm -Wl,--dynamic-linker=run/loader -Wl,-rpath,'$ORIGIN/../run' \
  -o "$prefix/bin/flint_codec"
"$prefix/run/loader" --list "$prefix/bin/flint_codec" > "$work/list" || { cat "$work/list" >&2; exit 1; }
! grep -v 'bin/../run/\|linux-vdso\|loader' "$work/list" | grep -q . || { echo "the program takes what is not the toolchain's:" >&2; cat "$work/list" >&2; exit 1; }
