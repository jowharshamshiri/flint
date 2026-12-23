#!/bin/bash
# Builds the network helper's libraries from deps.lock's release archives, with deps.lock's build flags, into one
# install prefix: build_libraries.sh TARGET PREFIX ZLIB OPENSSL NGHTTP2 CURL CURL_PATCH. bazel/native.sh runs it with the pinned
# C toolchain (deps.lock: c-toolchain) first in PATH, and each build is told to cross-compile for TARGET, the
# toolchain's prefix, so that it takes every compiler, archiver and linker from the toolchain, runs none of the
# programs it builds, and links against the toolchain's glibc. Each is a static library only; curl has no trust
# store, proxy, cookie, HSTS, alt-svc or DNS-over-HTTPS support of its own (deps.lock, curl's role).
#
# Nothing the libraries hold depends on the host or the folder they are built in: each is configured for the prefix
# /flint-native and installed into PREFIX through DESTDIR, OpenSSL records its build time from SOURCE_DATE_EPOCH,
# and the compiler is named by TARGET, not by its path.
set -euo pipefail
target=$1
prefix=$(realpath -m "$2")
zlib=$(realpath "$3") openssl=$(realpath "$4") nghttp2=$(realpath "$5") curl=$(realpath "$6")
curl_patch=$(realpath "$7")
jobs=4
hardening="-O2 -fPIC -fstack-protector-strong -D_FORTIFY_SOURCE=2 -fno-plt"
configured=/flint-native
work=$(mktemp -d "${TMPDIR:-/tmp}/flint-native.XXXXXX")
trap 'rm -rf "$work"' EXIT
stage=$work/stage
installed=$stage$configured
log="$work/build.log"
run() {
  if ! "$@" >> "$log" 2>&1; then
    tail -n 60 "$log" >&2
    [ ! -f configure.log ] || tail -n 30 configure.log >&2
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
mkdir -p "$prefix" "$stage"

unpack zlib "$zlib"
cd "$work/zlib"
run env CHOST="$target" CFLAGS="$hardening" ./configure --static --prefix="$configured" --libdir="$configured/lib"
run make -j"$jobs"
run make install DESTDIR="$stage"

unpack openssl "$openssl"
cd "$work/openssl"
run ./Configure linux-x86_64 --cross-compile-prefix="$target-" no-shared no-module no-legacy no-comp no-ssl3 \
  no-tls1 no-tls1_1 no-dtls no-srp no-weak-ssl-ciphers no-autoload-config no-apps no-docs no-tests \
  -fstack-protector-strong -D_FORTIFY_SOURCE=2 --prefix="$configured" --libdir=lib --openssldir=/nonexistent
run make -j"$jobs" build_libs
run make install_dev DESTDIR="$stage"

unpack nghttp2 "$nghttp2"
cd "$work/nghttp2"
run ./configure --host="$target" --enable-lib-only --disable-shared --enable-static --disable-python-bindings \
  --disable-hpack-tools --disable-examples --prefix="$configured" --libdir="$configured/lib" CFLAGS="$hardening"
run make -j"$jobs"
run make install DESTDIR="$stage"

unpack curl "$curl"
cd "$work/curl"
# flint's one change to curl (deps.lock, curl's patches): the build stops if it does not apply as it is written.
run patch -p1 --fuzz=0 --batch --forward -i "$curl_patch"
run env PKG_CONFIG_PATH="$installed/lib/pkgconfig" PKG_CONFIG_LIBDIR="$installed/lib/pkgconfig" \
  PKG_CONFIG_SYSROOT_DIR="$stage" ./configure --host="$target" \
  --disable-shared --enable-static --with-openssl="$installed" --with-nghttp2="$installed" --with-zlib="$installed" \
  --without-libpsl --without-brotli --without-zstd --without-libidn2 --without-libssh --without-libssh2 \
  --without-nghttp3 --without-ngtcp2 \
  --without-ca-bundle --without-ca-path --without-ca-fallback --disable-ca-native --disable-ca-search \
  --disable-proxy --disable-cookies --disable-netrc --disable-alt-svc --disable-hsts --disable-doh --disable-httpsrr \
  --disable-ech \
  --disable-ftp --disable-file --disable-ldap --disable-ldaps --disable-rtsp --disable-dict --disable-telnet \
  --disable-tftp --disable-pop3 --disable-imap --disable-smtp --disable-gopher --disable-mqtt --disable-ipfs \
  --disable-websockets --disable-unix-sockets \
  --disable-manual --disable-docs --disable-verbose --disable-libcurl-option --disable-openssl-auto-load-config \
  --prefix="$configured" --libdir="$configured/lib" CFLAGS="$hardening"
run make -j"$jobs" -C lib
run make -C lib install DESTDIR="$stage"
run make -C include install DESTDIR="$stage"

# Only what linking needs: the libraries and the headers.
mv "$installed/lib" "$installed/include" "$prefix/"
rm -rf "$prefix/lib/pkgconfig" "$prefix/lib/cmake"
find "$prefix/lib" -name '*.la' -delete
