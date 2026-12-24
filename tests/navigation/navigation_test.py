"""flint's navigations against the fixture server, through `flint run` (docs/specification.md T01, T05, T06).

    NAVIGATION_GROUP=GROUP navigation_test.py FLINT FIXTURE_SERVER FIXTURE_CA

GROUP is one of:

    transport   T01: 200, 404, redirect chains and their limit, a redirect to an origin that is not allowed refused
                before any request for it, refused TLS, gzip and chunked bodies, back, forward and reload
    state       T05: cookies set by responses and sent by requests (host-only, Path, Secure, HttpOnly, expiry),
                a snapshot that round-trips exactly, and invalid snapshots refused with nothing changed
    safety      T06: a name that resolves to loopback refused, a literal address only at its own port, link-local
                never, other schemes and credentials refused, and no proxy from the environment

Each case checks flint's responses and, from the fixture's request log, what reached the server and what never
did. FLINT is the launcher of a flint_runtime folder; flint runs with the fixture CA as its caBundle.
"""

import json
import os
import subprocess
import sys
import tempfile
import urllib.parse

FAILURES = []


def check(condition, what):
    print(("ok   " if condition else "FAIL ") + what)
    if not condition:
        FAILURES.append(what)


class Fixture:
    def __init__(self, server, tls, folder):
        self.log = os.path.join(folder, "requests.log")
        self.process = subprocess.Popen([sys.executable, "-I", server, tls, self.log],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.ports = json.loads(self.process.stdout.readline())

    def origin(self, name="https", host="127.0.0.1"):
        scheme = "http" if name == "http" else "https"
        return f"{scheme}://{host}:{self.ports[name]}"

    def requests(self):
        with open(self.log, encoding="utf-8") as lines:
            return [json.loads(line) for line in lines if line.strip()]

    def stop(self):
        self.process.stdin.close()
        self.process.wait(timeout=10)


class Flint:
    def __init__(self, runtime, folder, allow, ca, env=None, name="flint.json"):
        config = os.path.join(folder, name)
        with open(config, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": allow, "caBundle": ca, "timeoutMs": 10000}, out)
        self.process = subprocess.Popen([os.path.join(runtime, "flint"), "run", "--config", config],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        env=env if env is not None else {})
        self.ready = json.loads(self.process.stdout.readline())
        self.next = 0

    def ask(self, method, params=None):
        self.next += 1
        line = json.dumps({"id": str(self.next), "method": method, "params": params or {}})
        self.process.stdin.write(line.encode() + b"\n")
        self.process.stdin.flush()
        answer = json.loads(self.process.stdout.readline())
        assert answer["id"] == str(self.next), answer
        return answer

    def close(self):
        self.ask("close")
        return self.process.wait(timeout=10)


def code(answer):
    return None if answer["ok"] else answer["error"]["code"]


def paths(fixture, server=None):
    return [r["path"] for r in fixture.requests() if server is None or r["server"] == server]


def cookie_sent(fixture, path):
    """The Cookie header of the last request for `path`, or None."""
    for request in reversed(fixture.requests()):
        if request["path"] == path:
            for name, value in request["headers"]:
                if name.lower() == "cookie":
                    return value
            return None
    raise AssertionError(f"no request for {path}")


def transport(fixture, flint):
    https = fixture.origin()
    answer = flint.ask("navigate", {"url": f"{https}/ok"})
    check(answer["ok"] and answer["result"] == {"url": f"{https}/ok", "generation": "1", "status": 200},
          "200: committed with its URL, generation and status")
    answer = flint.ask("navigate", {"url": f"{https}/missing"})
    check(answer["ok"] and answer["result"]["status"] == 404, "404: the error document is still a document")
    answer = flint.ask("navigate", {"url": f"{https}/redirect/10"})
    check(answer["ok"] and answer["result"]["url"] == f"{https}/redirect/0", "a chain of 10 redirects is followed")
    before = len(fixture.requests())
    answer = flint.ask("navigate", {"url": f"{https}/redirect/11"})
    check(code(answer) == "NETWORK_ERROR" and len(fixture.requests()) == before + 11,
          "an 11th redirect is not followed")
    check(flint.ask("info")["result"]["state"] == "Failed", "a failed navigation leaves the session Failed")

    # A redirect to an origin that is not allowed is refused before anything is sent for it.
    target = f"https://[::1]:{fixture.ports['https6']}"
    location = urllib.parse.quote(f"{target}/ok", safe="")
    before = len(fixture.requests())
    answer = flint.ask("navigate", {"url": f"{https}/to?location={location}"})
    check(code(answer) == "POLICY_DENIED", "a redirect to an origin that is not allowed is POLICY_DENIED")
    check(len(fixture.requests()) == before + 1 and not [r for r in fixture.requests() if r["server"] == "https6"],
          "no request reaches the origin that is not allowed")
    answer = flint.ask("navigate", {"url": f"{https}/to?location=%2Fok&status=307"})
    check(answer["ok"] and answer["result"]["url"] == f"{https}/ok", "a relative Location resolves against the URL")
    answer = flint.ask("navigate", {"url": f"{https}/to?location=x%3Ay%3A%2F%2F"})
    check(code(answer) == "POLICY_DENIED", "a redirect to another scheme is POLICY_DENIED")

    # TLS: an untrusted chain and another host's certificate, both on allowed origins.
    answer = flint.ask("navigate", {"url": f"{fixture.origin('untrusted')}/ok"})
    check(code(answer) == "TLS_ERROR", "an untrusted chain is TLS_ERROR")
    answer = flint.ask("navigate", {"url": f"{fixture.origin('wrongHost')}/ok"})
    check(code(answer) == "TLS_ERROR", "a certificate for another host is TLS_ERROR")
    check(not [r for r in fixture.requests() if r["server"] in ("untrusted", "wrongHost")],
          "no request is sent over refused TLS")

    for path in ("/gzip", "/chunked"):
        answer = flint.ask("navigate", {"url": f"{https}{path}"})
        check(answer["ok"] and answer["result"]["status"] == 200, f"{path[1:]} body: the document arrives")
    answer = flint.ask("navigate", {"url": f"http://127.0.0.1:{fixture.ports['http']}/ok"})
    check(answer["ok"] and answer["result"]["status"] == 200, "loopback HTTP that the operator allowed")

    # History: back and forward reload their entries, reload the current one; each is a new generation.
    flint.ask("navigate", {"url": f"{https}/ok?one"})
    flint.ask("navigate", {"url": f"{https}/ok?two"})
    back = flint.ask("navigate", {"url": f"{https}/ok?three"}) and flint.ask("back")
    check(back["ok"] and back["result"]["url"] == f"{https}/ok?two", "back reloads the entry before")
    forward = flint.ask("forward")
    check(forward["ok"] and forward["result"]["url"] == f"{https}/ok?three", "forward reloads the entry after")
    check(code(flint.ask("forward")) == "NO_HISTORY", "forward at the end is NO_HISTORY")
    reload = flint.ask("reload")
    check(reload["ok"] and reload["result"]["url"] == f"{https}/ok?three" and
          int(reload["result"]["generation"]) > int(forward["result"]["generation"]), "reload is a new generation")
    check(paths(fixture)[-1] == "/ok?three", "reload asked the server again")
    info = flint.ask("info")["result"]
    check(info["state"] == "Ready" and info["url"] == f"{https}/ok?three" and info["generation"] == reload["result"]["generation"],
          "info names the committed document")

    # A response without a document to show leaves the page, its generation and the history as they are.
    for path, wanted in (("/empty/204", "NO_DOCUMENT"), ("/empty/205", "NO_DOCUMENT"), ("/download", "UNSUPPORTED"), ("/archive", "UNSUPPORTED")):
        answer = flint.ask("navigate", {"url": f"{https}{path}"})
        check(code(answer) == wanted and paths(fixture)[-1] == path, f"{path} is asked for, and answered as {wanted}")
        check(flint.ask("info")["result"] == info, f"{path} leaves the page that is there")
    check(code(flint.ask("forward")) == "NO_HISTORY", "and adds no entry to the history")
    back = flint.ask("back")
    check(back["ok"] and back["result"]["url"] == f"{https}/ok?two" and cookie_sent(fixture, "/ok?two") == "empty=1",
          "the entry before is still the one before, and the response's cookie was kept")


def state(fixture, flint, folder, runtime, ca):
    https = fixture.origin()
    http = fixture.origin("http")

    def set_cookies(url, *headers):
        query = "&".join("set=" + urllib.parse.quote(h, safe="") for h in headers)
        return flint.ask("navigate", {"url": f"{url}/cookies?{query}"})

    set_cookies(https, "host=1", "deep=2; Path=/ok", "secure=3; Secure", "http=4; HttpOnly", "gone=5; Max-Age=0")
    flint.ask("navigate", {"url": f"{https}/echo"})
    check(cookie_sent(fixture, "/echo") == "host=1; secure=3; http=4", "a request carries its cookies, in order")
    flint.ask("navigate", {"url": f"{https}/ok"})
    check(cookie_sent(fixture, "/ok") == "deep=2; host=1; secure=3; http=4", "a Path cookie goes under its path, first")
    flint.ask("navigate", {"url": f"{http}/echo"})
    check(cookie_sent(fixture, "/echo") == "host=1; http=4", "a Secure cookie is not sent over HTTP")
    set_cookies(http, "plain=6; Secure", "secure=7")
    flint.ask("navigate", {"url": f"{https}/echo"})
    check(cookie_sent(fixture, "/echo") == "host=1; secure=3; http=4",
          "HTTP sets no Secure cookie and cannot shadow one")
    set_cookies(https, "host=; Max-Age=0")
    flint.ask("navigate", {"url": f"{https}/echo"})
    check(cookie_sent(fixture, "/echo") == "secure=3; http=4", "Max-Age=0 deletes a cookie")
    set_cookies(https, "wide=8; Domain=127.0.0.1", "other=9; Domain=example.com")
    flint.ask("navigate", {"url": f"{https}/echo"})
    check(cookie_sent(fixture, "/echo") == "secure=3; http=4; wide=8",
          "a Domain the host is not under is refused; the host's own is taken")

    # A snapshot round-trips exactly.
    exported = flint.ask("exportState")
    check(exported["ok"], "exportState answers")
    snapshot = exported["result"]["snapshot"]
    names = [c["name"] for c in snapshot["cookies"]]
    check(names == ["http", "secure", "wide", "deep"] and snapshot["origins"] == [],
          "the snapshot holds the jar, by domain, path and name")
    check(code(flint.ask("importState", {"snapshot": snapshot})) == "INVALID_REQUEST",
          "importState is refused while a document is Ready")
    fresh = Flint(runtime, folder, [https, http], ca, name="fresh.json")
    snapshot["origins"] = [{"origin": https, "localStorage": [["k", "v"], ["a", "\u00e9"]]}]
    answer = fresh.ask("importState", {"snapshot": snapshot})
    check(answer["ok"], "a valid snapshot imports in Idle")
    again = fresh.ask("exportState")["result"]["snapshot"]
    snapshot["origins"][0]["localStorage"] = [["a", "\u00e9"], ["k", "v"]]
    check(again == snapshot, "exporting gives back exactly what was imported (keys sorted)")
    fresh.ask("navigate", {"url": f"{https}/echo"})
    check(cookie_sent(fixture, "/echo") == "secure=3; http=4; wide=8", "imported cookies are sent")

    # Invalid snapshots are refused, and change nothing.
    fresh.ask("navigate", {"url": f"{https}/redirect/11"})
    check(fresh.ask("info")["result"]["state"] == "Failed", "a Failed session accepts importState")
    before = fresh.ask("exportState")["result"]["snapshot"]
    bad = [
        dict(before, version=2),
        dict(before, origins=[{"origin": "https://example.com", "localStorage": []}]),
        dict(before, cookies=before["cookies"] + [dict(before["cookies"][0], domain="example.com", name="x")]),
        dict(before, cookies=before["cookies"] + [dict(before["cookies"][0], name="y")]),
        dict(before, history=[]),
        dict(before, origins=[{"origin": https, "localStorage": [["k", "x" * (5 * 1024 * 1024)]]}]),
    ]
    for n, snapshot in enumerate(bad):
        answer = fresh.ask("importState", {"snapshot": snapshot})
        check(code(answer) == "INVALID_REQUEST", f"invalid snapshot {n} is INVALID_REQUEST")
    check(fresh.ask("exportState")["result"]["snapshot"] == before, "a refused snapshot changes nothing")
    fresh.close()


def safety(fixture, runtime, folder, ca):
    port = fixture.ports["https"]
    # A domain that resolves to loopback is refused, though the operator allowed its origin.
    flint = Flint(runtime, folder, [f"https://localhost:{port}", f"https://127.0.0.1:{port}", "https://169.254.169.254",
                                    f"https://[::1]:{fixture.ports['https6']}"], ca, name="safety.json")
    before = len(fixture.requests())
    answer = flint.ask("navigate", {"url": f"https://localhost:{port}/ok"})
    check(code(answer) == "POLICY_DENIED", "a name that resolves to loopback is POLICY_DENIED")
    check(len(fixture.requests()) == before, "nothing reaches the server for it")
    # A literal address works at its own port only.
    answer = flint.ask("navigate", {"url": f"https://127.0.0.1:{port}/ok"})
    check(answer["ok"], "an allowed literal address at its port")
    other = fixture.ports["untrusted"]
    answer = flint.ask("navigate", {"url": f"https://127.0.0.1:{other}/ok"})
    check(code(answer) == "POLICY_DENIED", "the same address at another port is POLICY_DENIED")
    answer = flint.ask("navigate", {"url": f"https://[::1]:{fixture.ports['https6']}/ok"})
    check(answer["ok"], "an allowed IPv6 literal at its port")
    answer = flint.ask("navigate", {"url": f"https://127.0.0.2:{port}/ok"})
    check(code(answer) == "POLICY_DENIED", "another loopback address is POLICY_DENIED")
    answer = flint.ask("navigate", {"url": "https://169.254.169.254/latest/meta-data/"})
    check(code(answer) == "POLICY_DENIED", "a link-local address is POLICY_DENIED, even allowed")
    for url in (f"https://user:pass@127.0.0.1:{port}/ok", "file:///etc/passwd", "javascript:alert(1)",
                f"data:text/html,hi", f"ftp://127.0.0.1:{port}/"):
        check(code(flint.ask("navigate", {"url": url})) == "POLICY_DENIED", f"{url.split(':')[0]} URL is POLICY_DENIED")
    check(code(flint.ask("navigate", {"url": "/relative"})) == "INVALID_REQUEST", "a relative URL is INVALID_REQUEST")
    flint.close()

    # No proxy or credential from the environment is used: the "proxy" is the fixture's HTTP server, which would log
    # any request sent to it.
    proxy = f"http://127.0.0.1:{fixture.ports['http']}"
    env = {name: proxy for name in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY")}
    env.update(NO_PROXY="", CURL_CA_BUNDLE="/nonexistent", SSL_CERT_FILE="/nonexistent", HOME=folder)
    flint = Flint(runtime, folder, [f"https://127.0.0.1:{port}"], ca, env=env, name="proxied.json")
    before = len([r for r in fixture.requests() if r["server"] == "http"])
    answer = flint.ask("navigate", {"url": f"https://127.0.0.1:{port}/echo"})
    check(answer["ok"], "a navigation with proxy variables set goes straight to its server")
    check(len([r for r in fixture.requests() if r["server"] == "http"]) == before, "nothing goes to the proxy")
    flint.close()


def main():
    group, server, ca = os.environ["NAVIGATION_GROUP"], sys.argv[2], os.path.abspath(sys.argv[3])
    runtime = os.path.dirname(os.path.abspath(sys.argv[1]))
    folder = tempfile.mkdtemp(dir=os.environ.get("TEST_TMPDIR"))
    fixture = Fixture(server, os.path.dirname(ca), folder)
    try:
        if group == "transport":
            allow = [fixture.origin(), fixture.origin("http"), fixture.origin("untrusted"), fixture.origin("wrongHost")]
            flint = Flint(runtime, folder, allow, ca)
            transport(fixture, flint)
            check(flint.close() == 0, "close ends flint with 0")
        elif group == "state":
            flint = Flint(runtime, folder, [fixture.origin(), fixture.origin("http")], ca)
            state(fixture, flint, folder, runtime, ca)
            check(flint.close() == 0, "close ends flint with 0")
        elif group == "safety":
            safety(fixture, runtime, folder, ca)
        else:
            raise SystemExit(f"no group {group}")
    finally:
        fixture.stop()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
