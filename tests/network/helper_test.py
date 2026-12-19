"""The network helper's transport cases against the fixture server (docs/specification.md T01, S02).

    helper_test.py HELPER FIXTURE_SERVER FIXTURE_CA

Runs native/network's helper directly, outside the launcher's sandbox (the sandbox's own tests are flint's), and
speaks its frames: trust roots, resolving, and fetches of 200, 404 and redirect responses, gzip and chunked bodies,
POST bodies, TLS that must fail, a body over its limit, connections only to the given addresses, and cancelling.
Each case checks the helper's frames and, from the fixture's request log, what reached the server.
"""

import base64
import json
import os
import struct
import subprocess
import sys
import tempfile
import time

FAILURES = []


def check(condition, what):
    if not condition:
        FAILURES.append(what)
        print(f"FAIL {what}")
    else:
        print(f"ok   {what}")


class Helper:
    def __init__(self, path):
        self.process = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={})
        self.next_id = 1

    def send(self, kind, payload, id_=None):
        if id_ is None:
            id_ = self.next_id
            self.next_id += 1
        body = json.dumps({"v": 1, "kind": kind, "id": str(id_), "generation": "0", "payload": payload}).encode()
        self.process.stdin.write(struct.pack(">I", len(body)) + body)
        self.process.stdin.flush()
        return id_

    def frame(self):
        header = self.process.stdout.read(4)
        if len(header) < 4:
            return None
        (length,) = struct.unpack(">I", header)
        return json.loads(self.process.stdout.read(length))

    def exchange(self, payload):
        """Sends a request and gathers its reply and chunks: (reply payload, body, final chunk's error)."""
        id_ = self.send("request", payload)
        reply = self.frame()
        assert reply["id"] == str(id_) and reply["kind"] == "reply", reply
        body = b""
        error = None
        if reply["payload"].get("ok") and reply["payload"]["streamed"]:
            sequence = 0
            while True:
                chunk = self.frame()
                assert chunk["kind"] == "chunk" and chunk["id"] == str(id_), chunk
                assert chunk["payload"]["sequence"] == str(sequence), chunk
                sequence += 1
                body += base64.b64decode(chunk["payload"]["bytes"])
                if chunk["payload"]["eof"]:
                    error = chunk["payload"].get("error")
                    break
        return reply["payload"], body, error

    def close(self):
        self.process.stdin.close()
        return self.process.wait(timeout=10)


def fetch(url, addresses, method="GET", headers=(), body=b"", limit=16 * 1024 * 1024, deadline_ms=10000):
    return {"fetch": {
        "sourceOrigin": "https://127.0.0.1:1",
        "url": url,
        "method": method,
        "headers": [list(h) for h in headers],
        "body": base64.b64encode(body).decode(),
        "destination": "document",
        "redirectCount": 0,
        "deadlineMs": str(int(time.monotonic() * 1000) + deadline_ms),
        "addresses": addresses,
        "maxBodyBytes": limit,
    }}


def requests(log, path=None):
    with open(log, encoding="utf-8") as lines:
        entries = [json.loads(line) for line in lines if line.strip()]
    return [e for e in entries if path is None or e["path"] == path]


def header(pairs, name):
    for key, value in pairs:
        if key.lower() == name.lower():
            return value
    return None


def main():
    helper_path, server_path, tls = sys.argv[1], sys.argv[2], os.path.dirname(sys.argv[3])
    log = os.path.join(os.environ.get("TEST_TMPDIR", tempfile.mkdtemp()), "requests.log")
    server = subprocess.Popen([sys.executable, "-I", server_path, tls, log], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    ports = json.loads(server.stdout.readline())
    https = f"https://127.0.0.1:{ports['https']}"
    helper = Helper(helper_path)
    try:
        # Before trust roots, no HTTPS fetch.
        reply, _, _ = helper.exchange(fetch(f"{https}/ok", ["127.0.0.1"]))
        check(not reply["ok"], "an HTTPS fetch before trust roots fails")
        with open(f"{tls}/ca.pem", "rb") as ca:
            reply, _, _ = helper.exchange({"trust": {"bundle": base64.b64encode(ca.read()).decode()}})
        check(reply == {"ok": True, "streamed": False, "result": {}}, "trust roots are taken")

        reply, _, _ = helper.exchange({"resolve": {"host": "localhost"}})
        check(reply["ok"] and "127.0.0.1" in reply["result"]["addresses"], "localhost resolves to 127.0.0.1")
        reply, _, _ = helper.exchange({"resolve": {"host": "no-such-host.invalid"}})
        check(not reply["ok"] and reply["error"]["code"] == "NETWORK_ERROR", "an unknown name does not resolve")

        reply, body, error = helper.exchange(fetch(f"{https}/ok", ["127.0.0.1"]))
        check(reply["ok"] and reply["result"]["status"] == 200 and body == b"hello" and error is None, "200 with its body")
        check(reply["result"]["url"] == f"{https}/ok", "the reply names the URL")
        check(header(reply["result"]["headers"], "Content-Type") == "text/html", "the response's headers come in order")
        reply, body, _ = helper.exchange(fetch(f"{https}/missing", ["127.0.0.1"]))
        check(reply["result"]["status"] == 404 and body == b"not here", "404 with its body")

        # A redirect is a response: the helper does not follow it.
        before = len(requests(log))
        reply, body, _ = helper.exchange(fetch(f"{https}/redirect/3", ["127.0.0.1"]))
        check(reply["result"]["status"] == 302 and header(reply["result"]["headers"], "Location") == "/redirect/2",
              "a 302 comes back with its Location")
        check(len(requests(log)) == before + 1, "a redirect is not followed")

        reply, body, _ = helper.exchange(fetch(f"{https}/gzip", ["127.0.0.1"]))
        check(body == b"<!doctype html><p>" + b"compressed " * 400 + b"</p>",
              "a gzip body arrives decoded")
        check("gzip" in (header(requests(log, "/gzip")[-1]["headers"], "Accept-Encoding") or ""), "gzip is offered")
        reply, body, _ = helper.exchange(fetch(f"{https}/chunked", ["127.0.0.1"]))
        check(body == b"".join(b"chunk %d;" % n for n in range(200)), "a chunked body arrives whole")

        reply, body, _ = helper.exchange(fetch(f"{https}/echo", ["127.0.0.1"], method="POST",
                                               headers=[("Content-Type", "application/octet-stream"), ("X-Test", "1")],
                                               body=bytes(range(256))))
        echoed = json.loads(body)
        check(echoed["method"] == "POST" and base64.b64decode(echoed["body"]) == bytes(range(256)),
              "a POST body arrives byte for byte")
        check(header(echoed["headers"], "X-Test") == "1", "the supervisor's headers are sent")
        check(header(echoed["headers"], "Accept") is None and header(echoed["headers"], "User-Agent") is None,
              "no header of curl's own but those of the exchange")
        reply, body, _ = helper.exchange(fetch(f"{https}/echo", ["127.0.0.1"], method="HEAD"))
        check(reply["result"]["status"] == 200 and body == b"", "HEAD has no body")

        # TLS: an untrusted chain, and a certificate for another host.
        before = len(requests(log))
        reply, _, _ = helper.exchange(fetch(f"https://127.0.0.1:{ports['untrusted']}/ok", ["127.0.0.1"]))
        check(not reply["ok"] and reply["error"]["code"] == "TLS_ERROR", "an untrusted chain is TLS_ERROR")
        reply, _, _ = helper.exchange(fetch(f"https://127.0.0.1:{ports['wrongHost']}/ok", ["127.0.0.1"]))
        check(not reply["ok"] and reply["error"]["code"] == "TLS_ERROR", "a certificate for another host is TLS_ERROR")
        check(len(requests(log)) == before, "no request is sent over refused TLS")

        # The helper connects only to the addresses it is given, whatever the name resolves to. (A connection already
        # made to an address the supervisor checked may be used again, so the wrong address goes first.)
        before = len(requests(log))
        reply, _, _ = helper.exchange(fetch(f"https://localhost:{ports['https']}/ok", ["127.0.0.2"]))
        check(not reply["ok"] and len(requests(log)) == before, "a name goes nowhere but its given address")
        reply, body, _ = helper.exchange(fetch(f"https://localhost:{ports['https']}/ok", ["127.0.0.1"]))
        check(reply["ok"] and body == b"hello", "a name connects to its given address, with TLS for the name")
        reply, body, _ = helper.exchange(fetch(f"https://[::1]:{ports['https6']}/ok", ["::1"]))
        check(reply["ok"] and body == b"hello", "an IPv6 literal")

        # A body over its limit ends with RESOURCE_LIMIT after the reply.
        reply, body, error = helper.exchange(fetch(f"{https}/big?size=100000", ["127.0.0.1"], limit=1000))
        # A body that is over its limit in its first block fails before the reply; one that grows over it, after.
        refused = (not reply["ok"] and reply["error"]["code"] == "RESOURCE_LIMIT") or (
            reply["ok"] and error is not None and error["code"] == "RESOURCE_LIMIT" and len(body) <= 1000)
        check(refused, "a body over maxBodyBytes ends in RESOURCE_LIMIT")
        reply, body, error = helper.exchange(fetch(f"{https}/big?size=3000000", ["127.0.0.1"]))
        check(error is None and len(body) == 3000000, "a 3 MB body arrives in chunks")

        reply, _, _ = helper.exchange(fetch(f"http://127.0.0.1:{ports['http']}/ok", ["127.0.0.1"]))
        check(reply["ok"] and reply["result"]["status"] == 200, "plain HTTP")
        reply, _, _ = helper.exchange(fetch(f"{https}/ok", ["127.0.0.1"], deadline_ms=-1))
        check(not reply["ok"] and reply["error"]["code"] == "TIMEOUT", "a passed deadline is TIMEOUT")
        reply, _, _ = helper.exchange(fetch(f"{https}/ok", ["127.0.0.1"], headers=[("X-Bad", "a\r\nInjected: 1")]))
        check(not reply["ok"] and reply["error"]["code"] == "INVALID_REQUEST", "a header with CR or LF is refused")

        # A POST is never sent twice: over a connection that is closed without a response it fails, where curl would
        # send it again on a fresh connection had it gone over a reused one (F02).
        helper.exchange(fetch(f"{https}/ok", ["127.0.0.1"]))
        reply, _, _ = helper.exchange(fetch(f"{https}/drop", ["127.0.0.1"], method="POST", body=b"once"))
        check(not reply["ok"] and reply["error"]["code"] == "NETWORK_ERROR", "a POST that gets no response fails")
        check(len(requests(log, "/drop")) == 1, "a POST that gets no response is not sent again")

        # Cancelling a fetch ends it with one last frame.
        id_ = helper.send("request", fetch(f"{https}/big?size=16000000", ["127.0.0.1"]))
        helper.send("cancel", {}, id_)
        last = None
        while True:
            frame = helper.frame()
            if frame["kind"] == "reply" and not frame["payload"]["ok"]:
                last = frame
                break
            if frame["kind"] == "chunk" and frame["payload"]["eof"]:
                last = frame
                break
        check(last is not None and last["id"] == str(id_), "a cancelled fetch ends with one last frame")
    finally:
        status = helper.close()
        server.stdin.close()
        server.wait(timeout=10)
    check(status == 0, "the helper ends with 0 at the end of its input")
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
