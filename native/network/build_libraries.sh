#!/bin/bash
# Builds the network helper's libraries from deps.lock's release archives, with deps.lock's build flags, into one
# install prefix: build_libraries.sh PREFIX ZLIB OPENSSL NGHTTP2 CURL. Each is a static library only; curl has no
# trust store, proxy, cookie, HSTS, alt-svc or DNS-over-HTTPS support of its own (deps.lock, curl's role).
set -euo pipefail
prefix=$(realpath -m "$1")
zlib=$(realpath "$2") openssl=$(realpath "$3") nghttp2=$(realpath "$4") curl=$(realpath "$5")
jobs=4
hardening="-O2 -fPIC -fstack-protector-strong -D_FORTIFY_SOURCE=2 -fno-plt"
work=$(mktemp -d "${TMPDIR:-/tmp}/flint-native.XXXXXX")
trap 'rm -rf "$work"' EXIT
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
mkdir -p "$prefix"

unpack zlib "$zlib"
cd "$work/zlib"
run env CFLAGS="$hardening" ./configure --static --prefix="$prefix" --libdir="$prefix/lib"
run make -j"$jobs"
run make install

unpack openssl "$openssl"
cd "$work/openssl"
run ./Configure linux-x86_64 no-shared no-module no-legacy no-comp no-ssl3 no-tls1 no-tls1_1 no-dtls no-srp \
  no-weak-ssl-ciphers no-autoload-config no-apps no-docs no-tests -fstack-protector-strong -D_FORTIFY_SOURCE=2 \
  --prefix="$prefix" --libdir=lib --openssldir=/nonexistent
run make -j"$jobs" build_libs
run make install_dev

unpack nghttp2 "$nghttp2"
cd "$work/nghttp2"
run ./configure --enable-lib-only --disable-shared --enable-static --disable-python-bindings --disable-hpack-tools \
  --disable-examples --prefix="$prefix" --libdir="$prefix/lib" CFLAGS="$hardening"
run make -j"$jobs"
run make install

unpack curl "$curl"
cd "$work/curl"
run env PKG_CONFIG_PATH="$prefix/lib/pkgconfig" PKG_CONFIG_LIBDIR="$prefix/lib/pkgconfig" ./configure \
  --disable-shared --enable-static --with-openssl="$prefix" --with-nghttp2="$prefix" --with-zlib="$prefix" \
  --without-libpsl --without-brotli --without-zstd --without-libidn2 --without-libssh --without-libssh2 \
  --without-nghttp3 --without-ngtcp2 \
  --without-ca-bundle --without-ca-path --without-ca-fallback --disable-ca-native --disable-ca-search \
  --disable-proxy --disable-cookies --disable-netrc --disable-alt-svc --disable-hsts --disable-doh --disable-httpsrr \
  --disable-ech \
  --disable-ftp --disable-file --disable-ldap --disable-ldaps --disable-rtsp --disable-dict --disable-telnet \
  --disable-tftp --disable-pop3 --disable-imap --disable-smtp --disable-gopher --disable-mqtt --disable-ipfs \
  --disable-websockets --disable-unix-sockets \
  --disable-manual --disable-docs --disable-verbose --disable-libcurl-option --disable-openssl-auto-load-config \
  --prefix="$prefix" --libdir="$prefix/lib" CFLAGS="$hardening"
run make -j"$jobs" -C lib
run make -C lib install
run make -C include install

# Only what linking needs: the libraries and the headers.
rm -rf "$prefix/share" "$prefix/bin" "$prefix/lib/pkgconfig" "$prefix/lib/cmake"
find "$prefix/lib" -name '*.la' -delete
