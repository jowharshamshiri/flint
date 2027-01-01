#!/bin/bash
# Compiles deps.lock's Time Zone Database with its own compiler: zones.sh TOOLCHAIN TZCODE TZDATA OUT. OUT gets a file for each name, in
# the form of RFC 9636, with the rule for the years after the last change that is listed (`-b slim`).
#
# TOOLCHAIN is the folder of deps.lock's c-toolchain, and TZCODE and TZDATA are the two archives of one release.
set -euo pipefail
[ $# = 4 ] || { echo "usage: $0 TOOLCHAIN TZCODE TZDATA OUT" >&2; exit 2; }
work=$(mktemp -d)
trap 'rm -r "$work"' EXIT
mkdir "$work/code" "$work/data" "$4"
tar -xzf "$2" -C "$work/code"
tar -xzf "$3" -C "$work/data"
version=$(cat "$work/code/version")
[ "$version" = "$(cat "$work/data/version")" ] || { echo "zones.sh: the code is $version and the data $(cat "$work/data/version")" >&2; exit 1; }
# The two headers that the release's Makefile writes. The places are not used: -d names another.
printf 'static char const PKGVERSION[]="(tzcode) ";\nstatic char const TZVERSION[]="%s";\nstatic char const REPORT_BUGS_TO[]="tz@iana.org";\n' \
  "$version" > "$work/code/version.h"
printf '#define TZDEFAULT "/etc/localtime"\n#define TZDIR "/zoneinfo"\n' > "$work/code/tzdir.h"
"$1/bin/x86_64-buildroot-linux-gnu-gcc" -static -O1 -o "$work/zic" "$work/code/zic.c"
out=$(realpath "$4")
# Every region's file, and the names that zones had before. `factory` is no place.
(cd "$work/data" && "$work/zic" -b slim -d "$out" africa antarctica asia australasia europe northamerica southamerica etcetera backward)
