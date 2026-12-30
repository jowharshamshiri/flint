#!/bin/bash
# Builds the codec helper's libraries from deps.lock's archives, with deps.lock's build flags, into one install
# prefix: build_libraries.sh TARGET PREFIX ZLIB LIBPNG LIBJPEG LCMS2 FREETYPE HARFBUZZ FRIBIDI BROTLI WOFF2 SHIM SHIM_H,
# where SHIM and SHIM_H are native/codec/woff2_decode.cc and .h, the C interface of woff2's decoder, which goes into
# libwoff2dec.a with it.
# native/build.sh runs it with the pinned C toolchain (deps.lock: c-toolchain) first in PATH, and each build is told
# to cross-compile for TARGET, the toolchain's prefix, so that it takes every compiler, archiver and linker from the
# toolchain and links against the toolchain's glibc. Each is a static library only.
#
# Nothing the libraries hold depends on the host or the folder they are built in: each is configured for the prefix
# /flint-native and installed into PREFIX through DESTDIR, the compiler is named by TARGET, not by its path, and
# every object is compiled with -ffile-prefix-map, so that no build folder is recorded in it.
set -euo pipefail
target=$1
prefix=$(realpath -m "$2")
zlib=$(realpath "$3") libpng=$(realpath "$4") libjpeg=$(realpath "$5") lcms2=$(realpath "$6")
freetype=$(realpath "$7") harfbuzz=$(realpath "$8") fribidi=$(realpath "$9") brotli=$(realpath "${10}")
woff2=$(realpath "${11}") shim=$(realpath "${12}") shim_header=$(realpath "${13}")
jobs=4
configured=/flint-native
work=$(mktemp -d "${TMPDIR:-/tmp}/flint_codec.XXXXXX")
trap 'rm -rf "$work"' EXIT
hardening="-O2 -fPIC -fstack-protector-strong -D_FORTIFY_SOURCE=2 -fno-plt -ffile-prefix-map=$work=/flint-build"
stage=$work/stage
installed=$stage$configured
log="$work/build.log"
run() {
  if ! "$@" >> "$log" 2>&1; then
    tail -n 60 "$log" >&2
    [ ! -f config.log ] || tail -n 30 config.log >&2
    echo "failed: $*" >&2
    exit 1
  fi
}
unpack() {
  mkdir -p "$work/$1"
  tar --no-same-owner -xf "$2" -C "$work/$1" --strip-components=1
}
command -v "$target-gcc" > /dev/null || { echo "build_libraries.sh: $target-gcc is not in PATH" >&2; exit 1; }
mkdir -p "$prefix" "$installed/lib" "$installed/include"
# FriBidi and FreeType build a program that runs during their build, and look for a compiler of the host for it. It is the toolchain's here,
# and static, since the host may have an older C library than the toolchain's.
export CC_FOR_BUILD="$target-gcc -static" CC_BUILD="$target-gcc -static"

# A CMake build for TARGET with the toolchain's programs, finding libraries only in the stage.
cat > "$work/toolchain.cmake" <<EOF
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR x86_64)
set(CMAKE_C_COMPILER $target-gcc)
set(CMAKE_CXX_COMPILER $target-g++)
set(CMAKE_FIND_ROOT_PATH $installed)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
EOF

# Compiles the sources named (relative to the current folder) with COMPILER and FLAGS, and archives them as LIBRARY.
archive() {
  local library=$1 compiler=$2 flags=$3 objects=() source object
  shift 3
  mkdir -p objects
  for source in "$@"; do
    object=objects/$(basename "${source%.*}").o
    # shellcheck disable=SC2086
    run "$compiler" $flags -c "$source" -o "$object"
    objects+=("$object")
  done
  run "$target-ar" rcsD "$installed/lib/$library" "${objects[@]}"
}

unpack zlib "$zlib"
cd "$work/zlib"
run env CHOST="$target" CFLAGS="$hardening" ./configure --static --prefix="$configured" --libdir="$configured/lib"
run make -j"$jobs"
run make install DESTDIR="$stage"

unpack libpng "$libpng"
cd "$work/libpng"
run ./configure --host="$target" --disable-shared --enable-static --disable-tools --disable-tests \
  --prefix="$configured" --libdir="$configured/lib" CFLAGS="$hardening" CPPFLAGS="-I$installed/include" \
  LDFLAGS="-L$installed/lib"
run make -j"$jobs" libpng16.la
run make install-libLTLIBRARIES install-pkgincludeHEADERS install-nodist_pkgincludeHEADERS install-header-links \
  install-library-links DESTDIR="$stage"

unpack libjpeg "$libjpeg"
mkdir -p "$work/libjpeg/build"
cd "$work/libjpeg/build"
run cmake .. -DCMAKE_TOOLCHAIN_FILE="$work/toolchain.cmake" -DCMAKE_INSTALL_PREFIX="$configured" \
  -DCMAKE_INSTALL_LIBDIR=lib -DENABLE_SHARED=OFF -DENABLE_STATIC=ON -DWITH_TURBOJPEG=OFF -DWITH_JAVA=OFF \
  -DWITH_TOOLS=OFF -DWITH_TESTS=OFF -DWITH_SIMD=OFF -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_FLAGS_RELEASE="$hardening -DNDEBUG"
run make -j"$jobs" jpeg-static
# Only the static library and its headers: its install target holds more.
cp jconfig.h ../src/jerror.h ../src/jmorecfg.h ../src/jpeglib.h "$installed/include/"
cp libjpeg.a "$installed/lib/"

# Little CMS's library alone, without its utilities, and without pthreads: the helper is one thread. Its interpolation lets sums of
# signed integers overflow and takes what wraps (lcms2_internal.h, CMS_NO_SANITIZE), which C leaves undefined and -fwrapv defines.
unpack lcms2 "$lcms2"
cd "$work/lcms2"
run ./configure --host="$target" --disable-shared --enable-static --without-zlib --without-jpeg --without-tiff \
  --without-pthreads --prefix="$configured" --libdir="$configured/lib" CFLAGS="$hardening -fwrapv"
run make -j"$jobs" -C src liblcms2.la
cp src/.libs/liblcms2.a "$installed/lib/"
cp include/lcms2.h "$installed/include/"

unpack freetype "$freetype"
cd "$work/freetype"
run ./configure --host="$target" --disable-shared --enable-static --with-zlib=yes --with-bzip2=no --with-png=no \
  --with-harfbuzz=no --with-brotli=no --prefix="$configured" --libdir="$configured/lib" CFLAGS="$hardening" \
  ZLIB_CFLAGS="-I$installed/include" ZLIB_LIBS="-L$installed/lib -lz" PKG_CONFIG=false
run make -j"$jobs"
run make install DESTDIR="$stage"

unpack harfbuzz "$harfbuzz"
cd "$work/harfbuzz"
archive libharfbuzz.a "$target-g++" "-std=c++17 -DHAVE_FREETYPE=1 -I$installed/include/freetype2 $hardening \
  -fno-exceptions -fno-rtti -fno-threadsafe-statics -fvisibility-inlines-hidden" src/harfbuzz.cc
mkdir -p "$installed/include/harfbuzz"
cp src/hb.h src/hb-*.h "$installed/include/harfbuzz/"

unpack fribidi "$fribidi"
cd "$work/fribidi"
run ./configure --host="$target" --disable-shared --enable-static --disable-docs --prefix="$configured" \
  --libdir="$configured/lib" CFLAGS="$hardening"
run make -j"$jobs" -C lib
run make -C lib install DESTDIR="$stage"

# brotli and woff2 publish no release archives; their snapshots are compiled directly, decoders only. woff2's has exceptions, by which
# woff2_decode.cc learns that memory ran out.
unpack brotli "$brotli"
cd "$work/brotli"
archive libbrotlidec.a "$target-gcc" "-std=c99 -Ic/include $hardening" c/common/*.c c/dec/*.c
mkdir -p "$installed/include/brotli"
cp c/include/brotli/*.h "$installed/include/brotli/"

unpack woff2 "$woff2"
cd "$work/woff2"
cp "$shim" "$shim_header" .
archive libwoff2dec.a "$target-g++" "-std=c++11 -Iinclude -I$installed/include $hardening" \
  src/table_tags.cc src/variable_length.cc src/woff2_common.cc src/woff2_dec.cc src/woff2_out.cc woff2_decode.cc
cp woff2_decode.h "$installed/include/"

# Only what linking needs: the libraries and the headers.
mv "$installed/lib" "$installed/include" "$prefix/"
rm -rf "$prefix/lib/pkgconfig" "$prefix/lib/cmake"
find "$prefix/lib" -name '*.la' -delete
