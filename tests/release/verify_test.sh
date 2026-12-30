#!/bin/bash
# scripts/verify.sh takes a signed archive that is whole, and refuses every other, saying what is wrong.
#
#   verify_test.sh VERIFY
#
# The archive is a small one made here. It is signed with the keys that RFC 8032 publishes for its tests (§7.1, TEST 1 and TEST 2), which are
# no secret and sign no release.
set -euo pipefail
verify=$(realpath "$1") work=${TEST_TMPDIR:?Bazel sets TEST_TMPDIR}
unset FLINT_PUBLIC_KEY
fail() { echo "FAIL: $*" >&2; exit 1; }
name=flint-2.1.0-linux-x86_64

# key FILE SECRET PUBLIC: writes FILE.pem and FILE.pub.pem from RFC 8032's hexadecimal keys, and holds OpenSSL to its public key.
key() {
  printf '%b' "$(sed 's/../\\x&/g' <<< "302e020100300506032b657004220420$2")" | openssl pkey -inform DER -out "$work/$1.pem"
  openssl pkey -in "$work/$1.pem" -pubout -out "$work/$1.pub.pem"
  local public
  public=$(openssl pkey -in "$work/$1.pem" -pubout -outform DER | od -An -v -tx1 | tr -d ' \n')
  [ "$public" = "302a300506032b6570032100$3" ] || fail "OpenSSL makes another public key of $1 than RFC 8032"
}
key maintainer 9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60 d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a
key stranger 4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb 3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c

# fresh: a folder of a release, not packed yet, in $work/new.
fresh() {
  rm -rf "$work/new"
  mkdir -p "$work/new/$name/resources"
  cd "$work/new"
  echo launcher > "$name/flint"
  echo worker > "$name/flint-worker"
  echo roots > "$name/resources/ca-bundle.pem"
  echo read me > "$name/README.md"
  chmod 755 "$name" "$name/resources" "$name/flint" "$name/flint-worker"
  chmod 644 "$name/README.md" "$name/resources/ca-bundle.pem"
  {
    echo '{"name":"flint","release":"2.1.0","build":"1","commit":"0123456789012345678901234567890123456789","platform":"linux-x86_64","files":['
    entry README.md 0644 ,
    entry flint 0755 ,
    entry flint-worker 0755 ,
    entry resources/ca-bundle.pem 0644 ''
    echo ']}'
  } > "$name/manifest.json"
  chmod 644 "$name/manifest.json"
}
entry() {
  printf '{"path":"%s","mode":"%s","size":%d,"sha256":"%s"}%s\n' "$1" "$2" "$(stat -c %s "$name/$1")" "$(sha256sum < "$name/$1" | cut -d ' ' -f 1)" "$3"
}
# pack [TAR_ARGUMENT...]: the archive with its digest and signature, of the folder or of what the arguments name.
pack() {
  rm -f "$name".tar.zst*
  tar -cf - "${@:-$name}" | zstd -q -o "$name.tar.zst"
  digest
}
digest() {
  sha256sum "$name.tar.zst" > "$name.tar.zst.sha256"
  openssl pkeyutl -sign -inkey "$work/maintainer.pem" -rawin -in "$name.tar.zst.sha256" -out "$name.tar.zst.sig"
}
taken() {
  local what=$1 said
  shift
  said=$("$@" 2>&1) || fail "$what: refused: $said"
  grep -q '^verified: flint 2.1.0' <<< "$said" || fail "$what: it does not say what it verified: $said"
  echo "PASS $what"
}
# refused WHAT MESSAGE COMMAND...: the command has to fail with MESSAGE.
refused() {
  local what=$1 message=$2 said
  shift 2
  ! said=$("$@" 2>&1) || fail "$what: taken"
  grep -qF -- "$message" <<< "$said" || fail "$what: refused, but it says: $said"
  echo "PASS $what"
}
signed=(env FLINT_PUBLIC_KEY="$work/maintainer.pub.pem" "$verify" "$name.tar.zst")
unsigned=("$verify" --unsigned "$name.tar.zst")

fresh; pack
taken signed "${signed[@]}"
refused no_key "FLINT_PUBLIC_KEY does not name" "$verify" "$name.tar.zst"
refused another_key "is not a signature" env FLINT_PUBLIC_KEY="$work/stranger.pub.pem" "$verify" "$name.tar.zst"
refused not_a_key "is no Ed25519 public key" env FLINT_PUBLIC_KEY="$name/README.md" "$verify" "$name.tar.zst"
rm "$name.tar.zst.sig"
refused unsigned "the archive is not signed" "${signed[@]}"
taken unsigned_by_flag "${unsigned[@]}"

# The archive changed after it was signed, and then its digest too.
fresh; pack
printf x >> "$name.tar.zst"
refused changed_archive "has SHA-256" "${signed[@]}"
sha256sum "$name.tar.zst" > "$name.tar.zst.sha256"
refused changed_digest "is not a signature" "${signed[@]}"

# Archives that are signed and yet not what their manifest says.
fresh; echo Worker > "$name/flint-worker"; pack
refused changed_file "the files are not those of the manifest" "${signed[@]}"
fresh; echo Roots > "$name/resources/ca-bundle.pem"; pack
refused changed_file_in_a_folder "the files are not those of the manifest" "${signed[@]}"
fresh; rm "$name/README.md"; pack
refused missing_file "README.md" "${signed[@]}"
fresh; echo more > "$name/more"; chmod 644 "$name/more"; pack
refused unlisted_file "more" "${signed[@]}"
fresh; chmod 644 "$name/flint"; pack
refused changed_mode "0755" "${signed[@]}"
fresh; ln -s /etc/passwd "$name/link"; pack
refused link "neither a file nor a folder" "${signed[@]}"
fresh; echo outside > outside; pack "$name" outside
refused outside_the_folder "outside its folder" "${signed[@]}"
fresh; pack --transform "s,README.md,../README.md," "$name"
refused parent_folder "a name that is not plain" "${signed[@]}"
fresh; pack --hard-dereference "$name" "$name/README.md"
refused twice "holds a file twice" "${signed[@]}"
fresh; sed -i 's/"release":"2.1.0"/"release":"2.1.1"/' "$name/manifest.json"; pack
refused another_release "is not the manifest of flint 2.1.0" "${signed[@]}"
