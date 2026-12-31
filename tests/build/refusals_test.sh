#!/bin/bash
# crates/flint/native/build.sh says what is missing before it builds anything: a tool of the host, a module of Perl, the toolchain, or a library's archive.
#
#   refusals_test.sh BUILD_SH GCC
set -euo pipefail
build=$(realpath -s "$1") toolchain=$(dirname "$(dirname "$2")")
work=${TEST_TMPDIR:?Bazel sets TEST_TMPDIR}
fail() { echo "FAIL: $*" >&2; exit 1; }

# The host's tools, as links that the test takes away one by one.
mkdir "$work/tools" "$work/tmp"
for folder in /usr/bin /bin; do ln -s -t "$work/tools" "$folder"/* 2> /dev/null || true; done
bash=$(command -v bash)
libraries=()
for name in zlib openssl nghttp2 curl libpng libjpeg-turbo lcms2 freetype harfbuzz fribidi brotli woff2; do
  echo "$name" > "$work/$name.tar"
  libraries+=("$name=$work/$name.tar")
done

# refused WHAT MESSAGE ARGUMENT...: `build.sh all` with the arguments fails with MESSAGE, and has begun nothing.
refused() {
  local what=$1 message=$2 status=0 said
  shift 2
  said=$(PATH=$work/tools TMPDIR=$work/tmp "$bash" "$build" all "$work/out" "$@" 2>&1) || status=$?
  [ "$status" = 1 ] || fail "$what: it exits with $status: $said"
  [ "$said" = "flint: $message" ] || fail "$what: it says: $said"
  [ ! -e "$work/out" ] && [ -z "$(ls -A "$work/tmp")" ] || fail "$what: it began to build"
  echo "PASS $what"
}

lacks="a build of the native programs needs what is not installed:"
names="https://github.com/jowharshamshiri/flint/blob/main/crates/flint/docs/operator-guide.md#install names the packages"
for tool in make cmake pkg-config patch perl xz awk find; do
  mv "$work/tools/$tool" "$work/kept"
  refused "no_$tool" "$lacks $tool. $names" "$toolchain" "${libraries[@]}"
  mv "$work/kept" "$work/tools/$tool"
done
mv "$work/tools/make" "$work/make" && mv "$work/tools/cmake" "$work/cmake"
refused no_two_tools "$lacks cmake, make. $names" "$toolchain" "${libraries[@]}"
mv "$work/make" "$work/cmake" "$work/tools"

# Debian's and Ubuntu's perl-base is a perl without most of its modules.
perl=$(realpath "$work/tools/perl")
rm "$work/tools/perl"
printf '#!%s\n[ "$1" != -MIPC::Cmd ] || exit 2\nexec %s "$@"\n' "$bash" "$perl" > "$work/tools/perl"
chmod +x "$work/tools/perl"
refused no_perl_module "$lacks perl's module IPC::Cmd. $names" "$toolchain" "${libraries[@]}"
ln -sf "$perl" "$work/tools/perl"

refused no_toolchain "$work is not the pinned C toolchain's folder: it has no bin/x86_64-buildroot-linux-gnu-gcc" "$work" "${libraries[@]}"
refused no_archive "no source archive is given for woff2 zlib" "$toolchain" "${libraries[@]:1:10}"
refused no_file "zlib=$work/none: there is no such file" "$toolchain" "zlib=$work/none" "${libraries[@]:1}"
refused unknown_library "bzip2=$work/zlib.tar: no native program has a library named \"bzip2\"" "$toolchain" "${libraries[@]}" "bzip2=$work/zlib.tar"
refused given_twice "zlib=$work/zlib.tar: zlib is given twice" "$toolchain" "${libraries[@]}" "zlib=$work/zlib.tar"
