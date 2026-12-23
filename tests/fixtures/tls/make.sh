#!/bin/bash
# Makes the TLS fixtures of flint's tests and of its example, examples/ (§12 S03: an isolated fixture CA, used by these and
# nowhere else). They are committed, as tests run with no network and no OpenSSL tool; run this again only to replace them:
#   tests/fixtures/tls/make.sh
# with an OpenSSL command-line tool on PATH. Every key here is a test fixture's and protects nothing.
#
#   ca.pem, ca.key               the fixture CA, which tests give flint as its caBundle
#   server.pem, server.key       127.0.0.1, ::1 and localhost, signed by the CA
#   wrong-host.pem, .key         wrong-host.invalid only, signed by the CA: a host mismatch for 127.0.0.1
#   sites.pem, sites.key         two sites by name, and the names under the first (tests/page/samesite_test.py), signed by the CA
#   untrusted.pem, .key          127.0.0.1, ::1 and localhost, self-signed: a chain flint does not trust
set -euo pipefail
cd "$(dirname "$0")"
days=3650
ec=(-newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes)
openssl req -x509 "${ec[@]}" -keyout ca.key -out ca.pem -days "$days" -subj "/CN=flint fixture CA" \
  -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign"
leaf() {
  local name=$1 subject=$2 names=$3
  openssl req "${ec[@]}" -keyout "$name.key" -out "$name.csr" -subj "/CN=$subject"
  openssl x509 -req -in "$name.csr" -CA ca.pem -CAkey ca.key -CAcreateserial -out "$name.pem" -days "$days" \
    -extfile <(printf 'subjectAltName=%s\nbasicConstraints=CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n' "$names")
  rm -f "$name.csr"
}
leaf server 127.0.0.1 "IP:127.0.0.1,IP:::1,DNS:localhost"
leaf wrong-host wrong-host.invalid "DNS:wrong-host.invalid"
leaf sites web-platform.test "DNS:web-platform.test,DNS:*.web-platform.test,DNS:not-web-platform.test"
openssl req -x509 "${ec[@]}" -keyout untrusted.key -out untrusted.pem -days "$days" -subj "/CN=127.0.0.1" \
  -addext "subjectAltName=IP:127.0.0.1,IP:::1,DNS:localhost" -addext "basicConstraints=CA:FALSE"
rm -f ca.srl
