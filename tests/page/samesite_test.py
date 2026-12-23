"""Which SameSite cookies go with what a page asks for, through `flint run` (docs/specification.md F13; RFC 6265bis §5.2).

    samesite_test.py FLINT CA CERTIFICATE KEY

The pages are of web-platform.test, a name under it, and not-web-platform.test: a subdomain and another site. FLINT is a runtime
whose network helper finds those names on loopback (wpt_names.c); all else of it is what Flint ships. This driver serves them over
https with CERTIFICATE and KEY, which CA signed, and notes the cookies that come with each request.
"""

import http.server
import os
import ssl
import sys
import tempfile
import threading
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

NAMES = {"same": "web-platform.test", "subdomain": "www.web-platform.test", "other": "not-web-platform.test"}
ALL = ["lax", "none", "strict", "unspecified"]
CAME = []


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        cookies = sorted(one.split("=")[0] for one in (self.headers.get("Cookie") or "").split("; ") if one)
        CAME.append((self.headers["Host"].split(":")[0], url.path, self.command, cookies))
        self.send_response(307 if "to" in query else 200)
        if "to" in query:
            self.send_header("Location", query["to"])
        if url.path == "/set":
            for name, rest in [("strict", "; SameSite=Strict"), ("lax", "; SameSite=Lax"), ("none", "; SameSite=None"), ("unspecified", "")]:
                self.send_header("Set-Cookie", f"{name}=1; Secure; Path=/{rest}")
        body = b"<!doctype html><body>"
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.do_GET()

    def log_message(self, *args):
        pass


# How a page asks for a URL, whether what it asks for takes its place, and the method.
ASKS = {
    "fetch": ("url => { fetch(url, { mode: 'no-cors', credentials: 'include' }); }", False, "GET"),
    "an image": ("url => { new Image().src = url; }", False, "GET"),
    "a frame": ("url => { const f = document.createElement('iframe'); f.src = url; document.body.append(f); }", False, "GET"),
    "a link": ("url => { const a = document.createElement('a'); a.href = url; document.body.append(a); a.click(); }", True, "GET"),
    "a GET form": ("""url => { const f = document.createElement('form'), at = new URL(url); f.action = at.origin + at.pathname;
        for (const [name, value] of at.searchParams) { const i = document.createElement('input'); i.name = name; i.value = value; f.append(i); }
        document.body.append(f); f.submit(); }""", True, "GET"),
    "a POST form": ("url => { const f = document.createElement('form'); f.method = 'post'; f.action = url; document.body.append(f); f.submit(); }", True, "POST"),
}


def wanted(top, method, crosses):
    if not crosses:
        return ALL
    # Lax cookies go with a navigation of the page itself from another site, if its method is safe.
    return ["lax", "none", "unspecified"] if top and method == "GET" else ["none"]


def cookies(flint, origins):
    count = 0
    for name in origins:
        flint.ask("navigate", url=origins[name] + "/set")
    for how, (source, top, method) in ASKS.items():
        for by in [None, "subdomain", "other"]:
            for to in ["same", "subdomain", "other"]:
                # A frame of another origin is not asked for.
                if how == "a frame" and to != "same":
                    continue
                count += 1
                path = f"/at{count}"
                target = origins[to] + path
                asked = target if by is None else origins[by] + "/by?" + urllib.parse.urlencode({"to": target})
                if how == "a frame" and by is not None:
                    # Nor is one that is sent through another origin asked for there, so its own origin sends it on.
                    asked = origins["same"] + "/by?" + urllib.parse.urlencode({"to": asked})
                flint.ask("navigate", url=origins["same"] + "/")
                flint.ask("evaluate", source=source, args=[asked])
                found = None
                for _ in range(100):
                    found = next(((verb, sent) for host, at, verb, sent in CAME if at == path and host == NAMES[to]), None)
                    if found is not None:
                        break
                    time.sleep(0.01)
                crosses = "other" in (by, to)
                way = "" if by is None else f" by way of the {'subdomain' if by == 'subdomain' else 'other site'}"
                place = {"same": "its own origin", "subdomain": "a subdomain", "other": "another site"}[to]
                check(found == (method, wanted(top, method, crosses)), f"{how} to {place}{way} sends {', '.join(wanted(top, method, crosses))}", found)


def main():
    launcher, bundle, certificate, key = launcher_of(sys.argv[1]), *sys.argv[2:5]
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origins = {name: f"https://{host}:{server.server_port}" for name, host in NAMES.items()}
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, list(origins.values()), folder, more={"caBundle": os.path.abspath(bundle)})
        try:
            cookies(flint, origins)
        except (AssertionError, KeyError, TypeError, ValueError) as error:
            check(False, "every request was made", repr(error))
        check(flint.close() == 0, "flint ends with 0")
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
