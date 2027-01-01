#!/bin/bash
# The runtime's archive is what an operator needs and no more: verify.sh takes it, it runs from where it is unpacked, and its example works.
#
#   package_test.sh VERIFY PYTHON ARCHIVE MANIFEST
#
# The example takes port 8443 of loopback, so the test has a network namespace of its own.
set -euo pipefail
verify=$(realpath "$1") python=$(realpath "$2") archive=$3 manifest=$4 work=${TEST_TMPDIR:?Bazel sets TEST_TMPDIR}
fail() { echo "FAIL: $*" >&2; exit 1; }
name=$(basename "$archive")
folder=$work/${name%.tar.zst}
cp "$archive" "$work/$name"
(cd "$work" && sha256sum "$name" > "$name.sha256")
"$verify" --unsigned "$work/$name"
echo "PASS verified"

tar --zstd -xf "$work/$name" -C "$work"
cmp "$manifest" "$folder/manifest.json" || fail "the manifest beside the archive is another than the one in it"
for file in flint{,_supervisor,_worker,_network,_codec} resources/ca-bundle.pem resources/intl.dat schemas/wire-v1.json examples/greeting.py \
  docs/{getting-started,embedding,api-reference,operator-guide,supported-profile}.md README.md LICENSE THIRD-PARTY-NOTICES.md sbom.spdx.json; do
  [ -f "$folder/$file" ] || fail "the package has no $file"
done
# Each link of the documents to a file, and not to the web, is to one that the package has.
while IFS=: read -r document link; do
  [ -e "$(dirname "$document")/$link" ] || fail "${document#"$folder/"} links to $link, which the package does not have"
done < <(grep -oE '\]\([^)#]+' "$folder"/*.md "$folder"/docs/*.md | sed 's/\](//' | grep -vE ':https?://')
! grep -rl '@[A-Z]*@' "$folder"/*.md "$folder"/docs || fail "a document has a name that was not filled in"
echo "PASS contents"

"$folder/flint" --self-test > "$work/self-test" || fail "the self-test: $(cat "$work/self-test")"
echo "PASS self_test"
cd "$work"
said=$("$python" -I "$folder/examples/greeting.py" "$folder/flint") || fail "the example: $said"
[ "$said" = "success: Hello, Ada, in result.png of 1280 x 720" ] || fail "the example says: $said"
[ "$(od -An -tx1 -N8 result.png | tr -d ' ')" = 89504e470d0a1a0a ] || fail "the example's picture is no PNG"
echo "PASS example"
