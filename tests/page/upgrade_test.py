"""What a page whose policy says `upgrade-insecure-requests` asks for, through `flint run` (Upgrade Insecure Requests §3 and §4).

    upgrade_test.py FLINT CA CERTIFICATE KEY [PART...]

This driver serves https alone, with CERTIFICATE and KEY, which CA signed, for 127.0.0.1 and [::1]: two hosts at one port. What a page
names by an http: URL comes to this server only if it was upgraded, and the server notes it. A second server is of an origin that the
session may not reach. FLINT is the launcher of a flint_runtime folder.
"""

import http.server
import os
import socket
import ssl
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

UPGRADE = "upgrade-insecure-requests"
# The policy of each page: its header's, that of its meta element, one that is only monitored, and none.
POLICIES = {"/header": ("Content-Security-Policy", UPGRADE), "/monitored": ("Content-Security-Policy-Report-Only", UPGRADE + "; img-src https:")}
PAGES = {"/meta": f"<!doctype html><title>Page</title><meta http-equiv=Content-Security-Policy content='{UPGRADE}'><body>",
         "/inner": "<!doctype html><title>Inner</title><body>", "/next": "<!doctype html><title>Next</title><body>"}
KINDS = {".js": "text/javascript", ".css": "text/css", ".txt": "text/plain"}
CAME = []


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        CAME.append((self.headers["Host"].rsplit(":", 1)[0], path, self.command, self.headers.get("Upgrade-Insecure-Requests")))
        if path == "/away":
            self.send_response(307)
            self.send_header("Location", self.path.split("?to=")[1])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = PAGES.get(path, "" if os.path.splitext(path)[1] else "<!doctype html><title>Page</title><body>").encode()
        self.send_response(200)
        if path in POLICIES:
            self.send_header(*POLICIES[path])
        self.send_header("Content-Type", KINDS.get(os.path.splitext(path)[1], "text/html"))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.do_GET()

    def log_message(self, *args):
        pass


class Six(http.server.ThreadingHTTPServer):
    address_family = socket.AF_INET6


def serve(certificate, key, kind=http.server.ThreadingHTTPServer, at=("127.0.0.1", 0)):
    server = kind(at, Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    # Each connection's own thread shakes hands: a client that speaks no TLS holds up no other.
    server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    server.handle_error = lambda *args: None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def came(path, seconds=2):
    ends = time.monotonic() + seconds
    while time.monotonic() < ends:
        for host, at, method, says in CAME:
            if at == path:
                return host, method, says
        time.sleep(0.01)
    return None


# How a page asks for a URL that is no navigation of its own.
ASKS = {
    "a script": ("/s.js", "url => { document.body.append(Object.assign(document.createElement('script'), {src: url})); }"),
    "a style sheet": ("/s.css", "url => { document.body.append(Object.assign(document.createElement('link'), {rel: 'stylesheet', href: url})); }"),
    "an image": ("/i.png", "url => { new Image().src = url; }"),
    "fetch": ("/f.txt", "url => { fetch(url); }"),
    "XMLHttpRequest": ("/x.txt", "url => { const x = new XMLHttpRequest; x.open('GET', url); x.send(); }"),
    "an image in a frame": ("/framed.png", "url => { const f = document.body.appendChild(document.createElement('iframe')); f.onload = () => { new f.contentWindow.Image().src = url; }; f.srcdoc = 'x'; }"),
    "a redirected image": ("/r.png", "url => { new Image().src = '/away?to=' + url; }"),
}
LINK = "url => { const a = document.body.appendChild(document.createElement('a')); a.href = url; a.click(); }"
FORM = "(url, method) => { const f = document.body.appendChild(document.createElement('form')); f.action = url; f.method = method; f.submit(); }"


class Session:
    def __init__(self, flint, port, closed):
        self.flint, self.port, self.closed = flint, port, closed
        self.here, self.there, self.plain = f"https://127.0.0.1:{port}", f"http://[::1]:{port}", f"http://127.0.0.1:{port}"

    def ask(self, page, source, *args):
        self.flint.ask("navigate", url=self.here + page)
        CAME.clear()
        return self.run(source, *args)

    def run(self, source, *args):
        return self.flint.ask("evaluate", source=source, args=list(args))

    def at(self):
        return self.flint.ask("info")["url"]


def requests(session):
    for page in ["/header", "/meta"]:
        for how, (path, source) in ASKS.items():
            for host, base in [("127.0.0.1", session.plain), ("[::1]", session.there)]:
                session.ask(page, source, base + path)
                check(came(path) == (host, "GET", None), f"{page}: {how} of {host} comes over https", CAME)
        session.ask(page, ASKS["an image"][1], f"http://127.0.0.1:{session.closed}/closed.png")
        check(came("/closed.png", 0.3) is None, f"{page}: what is upgraded to an origin that the session may not reach is not asked for", CAME)


def frames(session):
    for page in ["/header", "/meta"]:
        session.ask(page, "url => new Promise(r => { const f = document.createElement('iframe'); f.onload = r; f.src = url; document.body.append(f); }).then(() => 1)", session.plain + "/inner")
        check(came("/inner") == ("127.0.0.1", "GET", "1"), f"{page}: a frame's document comes over https, and its request says that flint upgrades", CAME)
        check(session.run("() => document.querySelector('iframe').contentDocument.title") == {"value": "Inner"}, "  and is shown")
        session.run("url => { new (document.querySelector('iframe').contentWindow.Image)().src = url; }", session.there + "/within.png")
        check(came("/within.png") is not None, "  whose own requests are upgraded, though its response has no policy", CAME)


def navigations(session):
    here, there, plain = session.here, session.there, session.plain
    for page in ["/header", "/meta"]:
        session.ask(page, LINK, plain + "/next?q")
        check(session.at() == here + "/next?q" and came("/next") == ("127.0.0.1", "GET", "1"), f"{page}: a link to the page's own host goes over https", (session.at(), CAME))
        session.ask(page, LINK, f"{here}/away?to={plain}/next")
        check(session.at() == here + "/next", "  and so does a redirect to it", session.at())
        session.ask(page, "url => { location = url; }", plain + "/next")
        check(session.at() == here + "/next", "  and location", session.at())
        answer = session.ask(page, LINK, there + "/next")
        check(answer == "POLICY_DENIED" and session.at() == here + page and not CAME, "a link to another host stays as it is, which the session may not reach", (answer, CAME))
        for method in ["get", "post"]:
            session.ask(page, FORM, there + "/sent", method)
            check(session.at().startswith(f"https://[::1]:{session.port}/sent") and came("/sent") == ("[::1]", method.upper(), "1"), f"{page}: a form goes to another host over https, by {method}", (session.at(), CAME))
        session.ask(page, FORM, f"{here}/away?to={there}/sent", "post")
        check(session.at() == f"https://[::1]:{session.port}/sent", "  and so does its redirect", session.at())


def others(session):
    for page in ["/monitored", "/none"]:
        session.ask(page, ASKS["an image"][1], session.plain + "/i.png")
        check(came("/i.png", 0.3) is None, f"{page}: an image is not upgraded", CAME)
        answer = session.ask(page, LINK, session.plain + "/next")
        check(answer == "POLICY_DENIED" and session.at() == session.here + page, f"{page}: nor is a link", answer)


def main():
    launcher, bundle, certificate, key = launcher_of(sys.argv[1]), *sys.argv[2:5]
    server, closed = serve(certificate, key), serve(certificate, key)
    port = server.server_port
    six = serve(certificate, key, Six, ("::1", port))
    for part in [requests, frames, navigations, others]:
        if len(sys.argv) > 5 and part.__name__ not in sys.argv[5:]:
            continue
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launcher, [f"https://127.0.0.1:{port}", f"https://[::1]:{port}"], folder, more={"caBundle": os.path.abspath(bundle)})
            try:
                part(Session(flint, port, closed.server_port))
            except (AssertionError, KeyError, TypeError, ValueError) as error:
                check(False, f"{part.__name__} went to its end", repr(error))
            check(flint.close() == 0, f"{part.__name__}: flint ends with 0")
    server.shutdown()
    closed.shutdown()
    six.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
