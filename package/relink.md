# Linking flint's native programs again

flint's launcher and helpers have two libraries under the GNU Lesser General Public License 2.1 or later linked into them: glibc into all
three, and FriBidi into the codec helper. This archive has what you need to use flint with a changed version of either.

| Folder | What it holds |
|---|---|
| `objects/` | The object files of each program |
| `lib/` | The static libraries that each program is linked with, `libfribidi.a` among them |
| `sources/` | The source of the glibc and of the FriBidi that the release has |
| `licenses/` | The licences of every library |
| `programs.tsv` | Each program's path in flint's package, and what it is linked from, in order |

## Link them

1. For another FriBidi, build it as a static library and put it in place of `lib/flint-codec/libfribidi.a`.
2. For another glibc, have a compiler that links statically with it.
3. Have GNU ld 2.45 or later behind the compiler; `relink.sh` refuses an older one. The objects mark instructions that push an address
   (`R_X86_64_GOTPCRELX` on `push`), which the linker may shorten. An older linker does not know the mark on a push: it writes a call in its
   place, without an error, and the network helper crashes as it starts. The release itself was linked by [this toolchain](@TOOLCHAIN@).
4. Link the programs into a new folder, with that compiler or your own `gcc`:

   ```sh
   ./relink.sh /tmp/relinked my-gcc
   ```

   The linker warns that `dlopen`, `getaddrinfo` and `gethostbyname` are linked statically. That is so in the release too.

5. Copy the programs over those of an unpacked flint, and check it:

   ```sh
   cp -r /tmp/relinked/. flint-@RELEASE@-linux-x86_64/
   flint-@RELEASE@-linux-x86_64/flint --self-test
   ```

`verify.sh` and `manifest.json` tell of the release's own programs, and so not of yours.
