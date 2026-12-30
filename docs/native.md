# Building the native programs

flint's launcher, `flint`, and its helpers `flint_network` and `flint_codec` are C. `crates/flint/native/build.sh` builds them and the libraries that they
have in them, with the pinned C toolchain of `deps.lock`. It is the one place that says how: flint's Bazel runs it (`bazel/native.bzl`), and
you can run it in a shell, on a computer that has no compiler and neither Bazel nor rack. The programs are the same bytes either way.

This page is about the shell. To build all of flint, see [bootstrap.md](bootstrap.md).

## Before you start

You need x86-64 Linux with glibc 2.30 or later, 1.5 GB of free memory, 1 GB of disk, Bash 4.4 or later, and these tools. On Ubuntu 24.04:

```sh
sudo apt-get install --no-install-recommends make cmake pkg-config patch perl xz-utils
```

Without `--no-install-recommends`, `cmake` brings gcc along, which is not needed. `perl` has to be the whole package, since `perl-base` lacks
modules that OpenSSL's build loads. To fetch the sources as below, you need `curl`, `jq` and `git` too.

`crates/flint/native/build.sh tools` says which tools are missing. The build asks the same before it begins.

## Fetch the toolchain and the sources

In a checkout of flint, fetch what `deps.lock` names, each file by its name there, and check it:

```sh
mkdir -p build/sources build/toolchain
jq -r '.entries[] | select(.name == "c-toolchain" or (.kind == "library" and .repository == null and .name != "glibc"))
  | "\(.name) \(.sha256) \(.url)"' deps.lock |
while read -r name sha256 url; do
  curl --fail --silent --show-error --location --output "build/sources/$name" "$url"
  echo "$sha256  build/sources/$name" | sha256sum --check
done
scripts/source-tars.sh build/sources
tar -xf build/sources/c-toolchain -C build/toolchain --strip-components=1
```

brotli and woff2 publish no archives. `scripts/source-tars.sh` makes a tar of each from its Git repository, and checks it.

## Build

```sh
s=build/sources
crates/flint/native/build.sh all build/programs build/toolchain \
  zlib=$s/zlib openssl=$s/openssl nghttp2=$s/nghttp2 curl=$s/curl \
  libpng=$s/libpng libjpeg-turbo=$s/libjpeg-turbo lcms2=$s/lcms2 freetype=$s/freetype harfbuzz=$s/harfbuzz fribidi=$s/fribidi \
  brotli=$(echo $s/brotli-*.tar) woff2=$(echo $s/woff2-*.tar)
```

It takes about four minutes on 4 processors, and leaves `flint`, `flint_network` and `flint_codec` in `build/programs/`. They run beside
`flint_supervisor` and `flint_worker`, which rack builds ([rack.md](rack.md)), and the data of `crates/flint/resources/`
([interfaces.md](interfaces.md#processes)).

The script takes no flag from your environment. Each program is linked statically, and is refused if it holds code of another compiler or C
library than the toolchain's.

## What rack does with them

`rack install --path crates/flint` runs the package's `build.rt`, which has the same script build the programs from the files that
`crates/flint/native/sources.txt` names. `scripts/native-sources.sh` writes that list from `deps.lock`, and `tests/deps/members_test.sh` fails where the two differ.

## Change how they are built

| What | Where |
|---|---|
| A program's sources, flags and libraries | `describe` in `crates/flint/native/build.sh` |
| A library's configuration and flags | `crates/flint/native/network/build_libraries.sh`, `crates/flint/native/codec/build_libraries.sh`, and its entry in `deps.lock`, which records them |
| A library's version | Its entry in `deps.lock`, then `scripts/native-sources.sh` |
| A tool that the build needs | `tools` in `crates/flint/native/build.sh` |

`//tests/build:all` checks the refusals.
