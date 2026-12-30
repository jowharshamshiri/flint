"""The network helper's transport cases against the fixture server (docs/specification.md T01, S02).

    helper_test.py HELPER FIXTURE_SERVER FIXTURE_CA

Runs crates/flint/native/network's helper directly, outside the launcher's sandbox (the sandbox's own tests are flint's), and
speaks its frames: trust roots, resolving, and fetches of 200, 404 and redirect responses, gzip and chunked bodies,
responses ended by a clean or an unclean TLS close (RFC 9112 §9.8), POST bodies, TLS that must fail, a body over
its limit, connections only to the given addresses, and cancelling.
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


def fetch(url, addresses, method="GET", headers=(), body=b"", limit=16 * 1024 * 1024, deadline_ms=10000, redirects=0):
    return {"fetch": {
        "sourceOrigin": "https://127.0.0.1:1",
        "url": url,
        "method": method,
        "headers": [list(h) for h in headers],
        "body": base64.b64encode(body).decode(),
        "destination": "document",
        "redirectCount": redirects,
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


def dropped_again(helper, plain, log):
    """A GET that the server drops on a connection it reused is sent once more, on a fresh one, though others are idle, and then fails: an
    automatic retry that failed is not tried again (RFC 9110 §9.2.2)."""
    helper.exchange(fetch(f"{plain}/ok", ["127.0.0.1"]))
    for _ in range(3):
        helper.send("request", fetch(f"{plain}/ok", ["127.0.0.1"]))
    ended = 0
    while ended < 3:
        frame = helper.frame()
        ended += frame["kind"] == "chunk" and frame["payload"]["eof"]
    idle = {entry["from"] for entry in requests(log, "/ok")[-3:]}
    check(len(idle) == 3, "three connections are idle")
    reply, _, _ = helper.exchange(fetch(f"{plain}/drop?get", ["127.0.0.1"]))
    sent = [entry["from"] for entry in requests(log, "/drop?get")]
    check(not reply["ok"] and reply["error"]["code"] == "NETWORK_ERROR", "a GET that gets no response fails")
    for method in ["PUT", "DELETE", "POST"]:
        helper.exchange(fetch(f"{plain}/ok", ["127.0.0.1"]))
        reply, _, _ = helper.exchange(fetch(f"{plain}/drop?{method}", ["127.0.0.1"], method=method, body=b"x"))
        check(not reply["ok"] and len(requests(log, f"/drop?{method}")) == 1, f"a {method} is sent once, since it may have changed something")
    check(len(sent) == 2 and sent[0] in idle and sent[1] not in idle, f"it is sent once more, on a fresh connection: {sent}, idle {sorted(idle)}")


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
        check(reply["result"]["statusText"] == "Not Found", "a response's reason phrase is its statusText")
        reply, _, _ = helper.exchange(fetch(f"{https}/reason", ["127.0.0.1"]))
        check(reply["result"]["status"] == 200 and reply["result"]["statusText"] == "Fine Indeed",
              "a reason phrase of the server's own, spaces and all, is passed on")

        # A redirect is a response: the helper does not follow it.
        before = len(requests(log))
        reply, body, _ = helper.exchange(fetch(f"{https}/redirect/3", ["127.0.0.1"]))
        check(reply["result"]["status"] == 302 and header(reply["result"]["headers"], "Location") == "/redirect/2",
              "a 302 comes back with its Location")
        check(len(requests(log)) == before + 1, "a redirect is not followed")
        # A request may come after as many as Fetch's 20 redirects, and no more.
        reply, _, _ = helper.exchange(fetch(f"{https}/ok", ["127.0.0.1"], redirects=20))
        check(reply["ok"], "a request after 20 redirects is sent")
        reply, _, _ = helper.exchange(fetch(f"{https}/ok", ["127.0.0.1"], redirects=21))
        check(not reply["ok"] and reply["error"]["code"] == "INVALID_REQUEST", "a request after 21 redirects is refused")

        reply, body, _ = helper.exchange(fetch(f"{https}/gzip", ["127.0.0.1"]))
        check(body == b"<!doctype html><p>" + b"compressed " * 400 + b"</p>",
              "a gzip body arrives decoded")
        check("gzip" in (header(requests(log, "/gzip")[-1]["headers"], "Accept-Encoding") or ""), "gzip is offered")
        reply, body, _ = helper.exchange(fetch(f"{https}/chunked", ["127.0.0.1"]))
        check(body == b"".join(b"chunk %d;" % n for n in range(200)), "a chunked body arrives whole")

        # RFC 9112 §9.8: after an unclean TLS close, a response is whole once its Content-Length or its terminal
        # chunk has arrived; one with neither is whole only after a closure alert.
        closing = b"closing " * 64
        for kind, whole in [("length", True), ("chunked", True), ("clean-delimited", True), ("short", False),
                            ("delimited", False)]:
            reply, body, error = helper.exchange(fetch(f"{https}/closing/{kind}", ["127.0.0.1"]))
            if whole:
                check(reply["ok"] and error is None and body == closing,
                      f"closing/{kind}: the response is whole after the connection's close")
            else:
                code = error["code"] if error else (reply.get("error") or {}).get("code")
                check(code == "NETWORK_ERROR", f"closing/{kind}: an unclean close before the end is NETWORK_ERROR")

        reply, body, _ = helper.exchange(fetch(f"{https}/echo", ["127.0.0.1"], method="POST",
                                               headers=[("Content-Type", "application/octet-stream"), ("X-Test", "1")],
                                               body=bytes(range(256))))
        echoed = json.loads(body)
        check(echoed["method"] == "POST" and base64.b64decode(echoed["body"]) == bytes(range(256)),
              "a POST body arrives byte for byte")
        check(header(echoed["headers"], "X-Test") == "1", "the supervisor's headers are sent")
        check(header(echoed["headers"], "Accept") is None and header(echoed["headers"], "User-Agent") is None,
              "no header of curl's own but those of the exchange")
        reply, body, _ = helper.exchange(fetch(f"{https}/echo", ["127.0.0.1"], method="POST", body=b"x"))
        check(header(json.loads(body)["headers"], "Content-Type") is None, "a body without a type is sent without one")
        reply, body, _ = helper.exchange(fetch(f"{https}/echo", ["127.0.0.1"], method="HEAD"))
        check(reply["result"]["status"] == 200 and body == b"", "HEAD has no body")

        # The limit is of the body as it is decoded.
        reply, body, error = helper.exchange(fetch(f"{https}/gzip", ["127.0.0.1"], limit=1000))
        check(error is not None and error["code"] == "RESOURCE_LIMIT" and len(body) <= 1000, "a gzip body over maxBodyBytes once decoded ends in RESOURCE_LIMIT")

        # A body in a coding that the helper does not ask for is given as it came; a gzip one that does not decode, or that ends
        # early, fails after its head.
        for kind, whole in [("br", True), ("gzip-br", True), ("bad-gzip", False), ("cut-gzip", False)]:
            reply, body, error = helper.exchange(fetch(f"{https}/coded/{kind}", ["127.0.0.1"]))
            check(reply["ok"] and reply["result"]["status"] == 200, f"coded/{kind}: the head comes")
            if whole:
                check(error is None and body == b"not decoded", f"coded/{kind}: the body is as it came")
            else:
                check(error is not None and error["code"] == "NETWORK_ERROR", f"coded/{kind}: the body fails")
        reply, body, _ = helper.exchange(fetch(f"{https}/echo", ["127.0.0.1"], headers=[("Accept-Encoding", "identity")]))
        check([v for k, v in json.loads(body)["headers"] if k == "Accept-Encoding"] == ["identity"], "the supervisor's Accept-Encoding goes alone")

        # Any method that is a token goes as it is, case and all; a forbidden one or a non-token never goes.
        for method, sent in [("PROPFIND", b"<propfind/>"), ("patch", b"lower"), ("DELETE", b"")]:
            reply, body, _ = helper.exchange(fetch(f"{https}/echo", ["127.0.0.1"], method=method, body=sent))
            echoed = json.loads(body) if reply["ok"] else {}
            check(echoed.get("method") == method and base64.b64decode(echoed.get("body", "")) == sent,
                  f"a {method} request goes with its method as given and its body")
        before = len(requests(log))
        for method in ["TRACE", "connect", "TrAcK", "GET POST", "G(T", "", "M" * 65]:
            reply, _, _ = helper.exchange(fetch(f"{https}/echo", ["127.0.0.1"], method=method))
            check(not reply["ok"] and reply["error"]["code"] == "INVALID_REQUEST", f"the method {method!r} is refused")
        check(len(requests(log)) == before, "a refused method sends nothing")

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

        # HTTP allows any byte from 0x80 on in a field value (RFC 9110 §5.5): each is one code point of the frame's text.
        every = "".join(map(chr, range(0x80, 0x100)))
        reply, body, _ = helper.exchange(fetch(f"{https}/echo", ["127.0.0.1"], headers=[("X-Bytes", f"a{every}")]))
        check(reply["ok"] and header(json.loads(body)["headers"], "X-Bytes") == f"a{every}", "a request's header has any byte from 0x80 on")
        reply, _, _ = helper.exchange(fetch(f"{https}/cookies?set=a%C2%80%C3%A9%C3%BF", ["127.0.0.1"]))
        check(reply["ok"] and header(reply["result"]["headers"], "Set-Cookie") == "a\x80\xe9\xff", "and a response's")
        reply, _, _ = helper.exchange(fetch(f"{https}/ok", ["127.0.0.1"], headers=[("X-Wide", "\u0100")]))
        check(not reply["ok"] and reply["error"]["code"] == "INVALID_REQUEST", "a code point past U+00FF is refused")

        # Bytes that a server left on a connection belong to no response: a GET that meets them is sent again on another.
        for n in range(3):
            helper.exchange(fetch(f"http://127.0.0.1:{ports['http']}/stray", ["127.0.0.1"]))
            time.sleep(0.02 * n)
            reply, body, error = helper.exchange(fetch(f"http://127.0.0.1:{ports['http']}/ok", ["127.0.0.1"]))
            check(reply["ok"] and body == b"hello" and error is None, "a GET is answered though the last response left bytes behind")

        # Fetch's "extract a length": values compared as text, and one that is not all digits is no length, so that the body runs to
        # the close and the next request goes on another connection. A head that ends inside a line, a lone CR among them, is no
        # response; one that the close ends after a line is one without a body over HTTP, and none over TLS.
        plain = f"http://127.0.0.1:{ports['http']}"
        for kind, taken in [("letters", True), ("negative", True), ("empty", True), ("twice", True), ("differ", False), ("lone-cr", False), ("last-cr", False),
                            ("unended", None), ("cut", False)]:
            reply, body, error = helper.exchange(fetch(f"{plain}/raw/{kind}", ["127.0.0.1"]))
            if taken is None:
                check(reply["ok"] and header(reply["result"]["headers"], "X") == "1" and body == b"" and error is None, f"raw/{kind}: a head alone")
            elif taken:
                check(reply["ok"] and body == b"to the close" and error is None, f"raw/{kind}: the body runs to the close")
            else:
                check(not reply["ok"] and reply["error"]["code"] == "NETWORK_ERROR", f"raw/{kind}: no response")
            if taken is None:
                # Over TLS such a head may lack a policy or a part of a cookie.
                reply, _, _ = helper.exchange(fetch(f"https://127.0.0.1:{ports['https']}/raw/{kind}", ["127.0.0.1"]))
                check(not reply["ok"] and reply["error"]["message"] == "a response's head ends before its empty line", f"raw/{kind}: no response over TLS")
            reply, body, _ = helper.exchange(fetch(f"{plain}/ok?after={kind}", ["127.0.0.1"]))
            ports_used = [requests(log, path)[-1]["from"] for path in (f"/raw/{kind}", f"/ok?after={kind}")]
            check(body == b"hello" and ports_used[0] != ports_used[1], f"raw/{kind}: the connection is not used again")

        # A POST is never sent twice: over a connection that is closed without a response it fails, where curl would
        # send it again on a fresh connection had it gone over a reused one (F02).
        helper.exchange(fetch(f"{https}/ok", ["127.0.0.1"]))
        reply, _, _ = helper.exchange(fetch(f"{https}/drop", ["127.0.0.1"], method="POST", body=b"once"))
        check(not reply["ok"] and reply["error"]["code"] == "NETWORK_ERROR", "a POST that gets no response fails")
        check(len(requests(log, "/drop")) == 1, "a POST that gets no response is not sent again")
        helper.exchange(fetch(f"{https}/ok", ["127.0.0.1"]))
        reply, _, _ = helper.exchange(fetch(f"{https}/drop?again", ["127.0.0.1"], method="PROPFIND"))
        check(not reply["ok"] and len(requests(log, "/drop?again")) == 1,
              "a request of a method that flint does not know to change nothing is not sent again")

        dropped_again(helper, f"http://127.0.0.1:{ports['http']}", log)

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
