#!/bin/bash
# The relink archive has all that linking flint's native programs again needs (LGPL-2.1, glibc's and FriBidi's): with the release's own
# toolchain it gives the release's programs, byte for byte.
#
#   relink_test.sh GCC ARCHIVE RELINK_ARCHIVE
set -euo pipefail
# Its real folder has the rest of the toolchain; the driver itself is a link to a wrapper that goes by the name it is called.
gcc=$(dirname "$(realpath "$1")")/$(basename "$1") archive=$2 relink=$3 work=${TEST_TMPDIR:?Bazel sets TEST_TMPDIR}
fail() { echo "FAIL: $*" >&2; exit 1; }
tar --zstd -xf "$archive" -C "$work"
tar --zstd -xf "$relink" -C "$work"
release=$work/$(basename "$archive" .tar.zst) kit=$work/$(basename "$relink" .tar.zst)

"$kit/relink.sh" "$work/linked" "$gcc" > "$work/log" 2>&1 || fail "linking: $(cat "$work/log")"
for program in flint libexec/flint-network libexec/flint-codec; do
  cmp "$work/linked/$program" "$release/$program" || fail "$program is another when it is linked again"
done
echo "PASS programs"

# FriBidi comes from the archive in lib/: with that of an empty one the codec helper does not link.
cp "$kit/lib/flint-codec/libfribidi.a" "$work/kept.a"
rm "$kit/lib/flint-codec/libfribidi.a"
"${gcc%gcc}ar" rc "$kit/lib/flint-codec/libfribidi.a"
! "$kit/relink.sh" "$work/without" "$gcc" > "$work/log" 2>&1 || fail "the codec helper links without FriBidi: this check sees nothing"
grep -q "undefined reference to .fribidi_" "$work/log" || fail "linking without FriBidi failed otherwise: $(cat "$work/log")"
echo "PASS fribidi"

# An older linker makes programs of these objects that crash, so it is refused.
printf '#!/bin/bash\necho "GNU ld (GNU Binutils) 2.44"\n' > "$work/old-gcc"
chmod +x "$work/old-gcc"
! "$kit/relink.sh" "$work/old" "$work/old-gcc" > "$work/log" 2>&1 || fail "a linker older than 2.45 is taken"
grep -q "need GNU ld 2.45 or later" "$work/log" || fail "the refusal does not say why: $(cat "$work/log")"
echo "PASS old_linker"

for source in fribidi.tar.xz glibc.tar; do
  tar -tf "$kit/sources/$source" > /dev/null || fail "sources/$source is no whole archive"
done
echo "PASS sources"
