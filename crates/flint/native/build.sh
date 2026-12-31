#!/bin/bash
# Builds flint's native programs with the pinned C toolchain (deps.lock: c-toolchain) and no compiler of the host: the launcher `flint`, and
# its helpers `flint_network` and `flint_codec`. docs/native.md says how to use it. Every flag that they are compiled and linked with is here,
# and those of their libraries in native/*/build_libraries.sh, for flint's Bazel (bazel/native.bzl) as for a shell.
#
#   native/build.sh all OUT TOOLCHAIN NAME=FILE...   builds the three programs into the folder OUT. NAME is each library of `libraries_of`
#                                                    below, by its name in deps.lock, and FILE its source archive
#   native/build.sh tools                            fails, naming them, if tools that a build needs are not installed
#
# TOOLCHAIN is the unpacked toolchain's folder. What flint's Bazel and its tests run, a part at a time:
#
#   native/build.sh libraries TOOLCHAIN PREFIX SCRIPT FILE...
#                    runs the libraries build script SCRIPT with the toolchain first in PATH: SCRIPT TARGET PREFIX FILE...
#   native/build.sh program TOOLCHAIN OUT PROGRAM PREFIX OBJECTS LINK [SOURCE.c | -FLAG]...
#                    compiles PROGRAM (`describe` below) to the folder OBJECTS and links it as OUT with the libraries in PREFIX, which is
#                    empty if it has none. LINK gets what it is linked from, one a line: objects/FILE, lib/ARCHIVE, or a flag. A test's
#                    variant adds a SOURCE of its own, and a FLAG for linking
#   native/build.sh other TOOLCHAIN OUT FLAG... -- SOURCE.c... -- [FLAG...]
#                    compiles and links another program, such as a test's child, with the flags for each
#   native/build.sh check TOOLCHAIN PROGRAM
#                    refuses PROGRAM unless the toolchain alone built it, statically. Every build of a program ends with this
#
# The check reads the .comment section, where GCC records its own name and version in every object it compiles, and
# a C library's objects record the compiler that built them: a program holds code of the pinned GCC and glibc only
# if its .comment holds the pinned GCC's record and no other. It also refuses an interpreter or a needed shared
# library, which would run the host's C library.
set -euo pipefail

# Nothing of the caller's environment but PATH and TMPDIR reaches a build, since configure scripts, make and the compiler take flags from it.
# What records a time records 1970-01-01, so that one commit builds the same bytes on every host.
while read -r name; do
  case $name in PATH | TMPDIR | PWD) ;; *) unset "$name" ;; esac
done < <(compgen -e)
while read -r name; do unset -f "$name"; done < <(compgen -A function)
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=0

# The prefix of the toolchain's programs: the target that autoconf, zlib and OpenSSL are told to build for.
target=x86_64-buildroot-linux-gnu

# The package's folder, which the sources are named from: relative where this script is, as in Bazel's sandbox, so that no program records
# where the checkout is.
package=$(dirname "$(dirname "${BASH_SOURCE[0]}")")

# The tools of the host that the builds run beside the pinned toolchain, and the modules of Perl that OpenSSL's build loads.
tools=(awk basename cat chmod cmake cmp cp cut date dd diff dirname env expr find grep gzip head id install ln ls make mkdir mktemp mv paste
  patch perl pkg-config realpath rm rmdir sed sh sleep sort tail tar tee touch tr uname uniq wc xargs xz)
perl_modules=(File::Compare File::Copy FindBin Getopt::Std IPC::Cmd Pod::Usage)

fail() {
  echo "flint: $*" >&2
  exit 1
}

need_tools() {
  local tool module list missing=()
  for tool in "${tools[@]}"; do
    command -v "$tool" > /dev/null || missing+=("$tool")
  done
  ! command -v perl > /dev/null || for module in "${perl_modules[@]}"; do
    perl -M"$module" -e 1 2> /dev/null || missing+=("perl's module $module")
  done
  [ ${#missing[@]} = 0 ] || {
    list=$(printf '%s, ' "${missing[@]}")
    fail "a build of the native programs needs what is not installed: ${list%, }. https://github.com/jowharshamshiri/flint/blob/main/crates/flint/docs/operator-guide.md#install names the packages"
  }
}

# The libraries of PROGRAM, by their names in deps.lock, in the order in which its build_libraries.sh takes their archives.
libraries_of() {
  case $1 in
    network) echo zlib openssl nghttp2 curl ;;
    codec) echo zlib libpng libjpeg-turbo lcms2 freetype harfbuzz fribidi brotli woff2 ;;
    *) fail "$1 has no libraries" ;;
  esac
}

# What that script takes after them.
own_inputs_of() {
  case $1 in
    network) echo native/network/patches/curl-content-length.patch ;;
    codec) echo native/codec/woff2_decode.cc native/codec/woff2_decode.h ;;
  esac
}

# How PROGRAM is built: its sources; the flags that compile them; the folders of its libraries' include folder to search too; the archives of
# their lib folder that it is linked with, in order; and the flags after those.
describe() {
  flags=(-std=c11 -Wall -Wextra -Werror -O2 -fstack-protector-strong -D_FORTIFY_SOURCE=2)
  includes=() archives=() after=()
  case $1 in
    launcher) sources=("$package/native/launcher/launcher.c") ;;
    network)
      sources=("$package"/native/{network/network,common/frames,common/json}.c)
      flags+=(-DCURL_STATICLIB "-I$package/native/common")
      archives=(libcurl.a libnghttp2.a libssl.a libcrypto.a libz.a)
      after=(-lpthread -ldl)
      ;;
    codec)
      sources=("$package"/native/{codec/codec,common/frames,common/json}.c)
      flags+=("-I$package/native/common")
      includes=(freetype2 fribidi)
      archives=(libharfbuzz.a libfreetype.a libfribidi.a libpng16.a libjpeg.a liblcms2.a libwoff2dec.a libbrotlidec.a libz.a)
      after=(-lstdc++ -lm)
      ;;
    # The compatibility probes' launcher, which is no part of the runtime.
    probe_launcher) sources=("$package/native/probe_launcher/probe_launcher.c") ;;
    *) fail "unknown program $1" ;;
  esac
}

# use_toolchain FOLDER: sets bin, gcc and readelf. The toolchain runs from the real folder that its gcc is in, not from Bazel's sandbox, whose
# folders hold links to its files: GCC finds its sysroot from where it runs, and ld follows the paths in glibc's linker scripts (libc.so,
# libm.a) in that sysroot only if the script's real path lies inside the sysroot's.
use_toolchain() {
  [ -e "$1/bin/$target-gcc" ] || fail "$1 is not the pinned C toolchain's folder: it has no bin/$target-gcc"
  bin=$(dirname "$(realpath "$1/bin/$target-gcc")")
  gcc=$bin/$target-gcc readelf=$bin/$target-readelf
  [ -x "$gcc" ] && [ -x "$readelf" ] || fail "$bin holds no $target-gcc and $target-readelf"
}

# A folder that ends with this run.
scratch=
make_scratch() {
  scratch=$(mktemp -d "${TMPDIR:-/tmp}/flint-native.XXXXXX")
  trap 'rm -rf "$scratch"' EXIT
}

# The records of .comment, one a line.
comments() {
  "$readelf" --string-dump=.comment "$1" 2> /dev/null | sed -En 's/^ *\[ *[0-9a-f]+\] +//p' | sort -u
}

check() {
  local program=$1 headers expected found stranger
  headers=$("$readelf" --file-header --program-headers --dynamic --wide "$program" 2> /dev/null) ||
    fail "$program is not an ELF program"
  ! grep -qE '^ +INTERP ' <<< "$headers" ||
    fail "$program is dynamically linked: it would run with the host's C library, not the pinned toolchain's"
  ! grep -q '(NEEDED)' <<< "$headers" ||
    fail "$program needs shared libraries: it would run with the host's, not the pinned toolchain's"
  # The pinned GCC's record, from an object it compiles now.
  echo 'int flint_check;' > "$scratch/check.c"
  "$gcc" -c "$scratch/check.c" -o "$scratch/check.o"
  expected=$(comments "$scratch/check.o")
  [ -n "$expected" ] || fail "the pinned toolchain's GCC records nothing in .comment"
  found=$(comments "$program")
  grep -qxF "$expected" <<< "$found" || fail "$program holds no code of the pinned toolchain ($expected)"
  stranger=$(grep -vxF "$expected" <<< "$found" || true)
  [ -z "$stranger" ] ||
    fail "$program holds code that another compiler or C library built, not the pinned toolchain ($expected): $(paste -sd ';' <<< "$stranger")"
}

# compile FOLDER FLAG... -- SOURCE...: each source to an object in FOLDER.
compile() {
  local folder=$1 options=() source object
  shift
  while [ "$1" != -- ]; do
    options+=("$1")
    shift
  done
  shift
  mkdir -p "$folder"
  for source; do
    object=$folder/$(basename "$source" .c).o
    [ ! -e "$object" ] || fail "two sources are named $(basename "$source")"
    "$gcc" "${options[@]}" -c "$source" -o "$object"
  done
}

# link OUT FOLDER ARGUMENT...: the program of FOLDER's objects and what the arguments name, and checks it.
link() {
  local out=$1 folder=$2
  shift 2
  "$gcc" -static "$folder"/*.o "$@" -o "$out"
  check "$out"
}

build_libraries() {
  local prefix=$1 script=$2 library
  shift 2
  need_tools
  PATH=$bin:$PATH bash "$script" "$target" "$prefix" "$@"
  # The archivers that the libraries' own builds run record the time of each symbol table and who built it, by default.
  for library in "$prefix"/lib/*.a; do
    "$bin/$target-objcopy" --enable-deterministic-archives --preserve-dates "$library"
    "$bin/$target-ranlib" -D "$library"
  done
}

build_program() {
  local out=$1 prefix=$3 objects=$4 recipe=$5 sources flags includes archives after argument folder object
  describe "$2"
  shift 5
  for argument; do
    case $argument in -*) after+=("$argument") ;; *) sources+=("$argument") ;; esac
  done
  if [ -n "$prefix" ]; then
    flags+=("-I$prefix/include")
    for folder in "${includes[@]}"; do flags+=("-I$prefix/include/$folder"); done
  fi
  compile "$objects" "${flags[@]}" -- "${sources[@]}"
  link "$out" "$objects" "${archives[@]/#/$prefix/lib/}" "${after[@]}"
  {
    for object in "$objects"/*.o; do echo "objects/${object##*/}"; done
    [ ${#archives[@]} = 0 ] || printf 'lib/%s\n' "${archives[@]}"
    [ ${#after[@]} = 0 ] || printf '%s\n' "${after[@]}"
  } > "$recipe"
}

build_all() {
  local out=$1 argument name program prefix inputs missing=()
  local -A files=() known=()
  shift
  for program in network codec; do
    for name in $(libraries_of "$program"); do known[$name]=1; done
  done
  for argument; do
    name=${argument%%=*}
    [[ $argument == *=* ]] || fail "\"$argument\" is not NAME=FILE"
    [ -n "$name" ] && [ -n "${known[$name]:-}" ] || fail "$argument: no native program has a library named \"$name\""
    [ -z "${files[$name]:-}" ] || fail "$argument: $name is given twice"
    [ -f "${argument#*=}" ] || fail "$argument: there is no such file"
    files[$name]=$(realpath "${argument#*=}")
  done
  for name in "${!known[@]}"; do [ -n "${files[$name]:-}" ] || missing+=("$name"); done
  [ ${#missing[@]} = 0 ] || fail "no source archive is given for $(printf '%s\n' "${missing[@]}" | sort | paste -sd ' ')"

  mkdir "$scratch/built"
  export TMPDIR=$scratch
  for program in launcher network codec; do
    prefix=
    if [ "$program" != launcher ]; then
      echo "the libraries of the $program helper"
      prefix=$scratch/$program.libraries inputs=()
      for name in $(libraries_of "$program"); do inputs+=("${files[$name]}"); done
      # shellcheck disable=SC2046
      build_libraries "$prefix" "native/$program/build_libraries.sh" "${inputs[@]}" $(own_inputs_of "$program")
    fi
    name=flint_$program
    [ "$program" != launcher ] || name=flint
    echo "$name"
    build_program "$scratch/built/$name" "$program" "$prefix" "$scratch/$program.objects" "$scratch/$program.link"
  done
  mkdir -p "$out"
  install -m 755 "$scratch"/built/* "$out"
}

usage() {
  fail "usage: native/build.sh all OUT TOOLCHAIN NAME=FILE... | tools (native/build.sh says the rest)"
}

[ $# -ge 1 ] || usage
action=$1
shift
case $action in
  tools)
    [ $# = 0 ] || usage
    need_tools
    ;;
  all)
    [ $# -ge 2 ] || usage
    need_tools
    use_toolchain "$2"
    make_scratch
    out=$(realpath -m "$1")
    arguments=()
    # A file is named from the caller's folder, and the sources from the package's folder.
    for argument in "${@:3}"; do
      [[ $argument != *=* ]] || argument=${argument%%=*}=$(realpath -m "${argument#*=}")
      arguments+=("$argument")
    done
    cd "$package"
    package=.
    build_all "$out" "${arguments[@]}"
    ;;
  libraries | program | other | check)
    [ $# -ge 2 ] || usage
    use_toolchain "$1"
    make_scratch
    shift
    case $action in
      libraries) build_libraries "$@" ;;
      program) build_program "$@" ;;
      check) check "$1" ;;
      other)
        out=$1
        shift
        compiling=()
        while [ "$1" != -- ]; do
          compiling+=("$1")
          shift
        done
        shift
        given=()
        while [ "$1" != -- ]; do
          given+=("$1")
          shift
        done
        shift
        compile "$scratch/objects" "${compiling[@]}" -- "${given[@]}"
        link "$out" "$scratch/objects" "$@"
        ;;
    esac
    ;;
  *) usage ;;
esac
