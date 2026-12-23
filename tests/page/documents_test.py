"""What a navigation's document is, by the type of its response, through `flint run` (docs/specification.md §2, §7, F03, F14).

    documents_test.py FLINT [PART...]

`types`: only what is HTML goes to the HTML parser. The scripts in a document of another type never run, whether the page itself goes there
or a frame does. The pages are served by this driver on loopback. FLINT is the launcher of a flint_runtime folder.
"""

import base64
import http.server
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

MARKUP = b"<!doctype html><title>T</title><script>window.ran = 1; fetch('/told');</script><p id=p>x &amp; y</p>"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC")
NOSNIFF = {"X-Content-Type-Options": "nosniff"}

# What each path is answered with: its headers and its body.
PAGES = {
    "/": ({"Content-Type": "text/html"}, b"<!doctype html><p>home"),
    "/html": ({"Content-Type": "Text/HTML; charset=utf-8"}, MARKUP),
    "/plain": ({"Content-Type": "text/plain"}, MARKUP),
    "/json": ({"Content-Type": "application/json"}, b'{"a": "<script>window.ran = 1; fetch(\'/told\')</script>"}'),
    "/problem": ({"Content-Type": "application/problem+json"}, MARKUP),
    "/script": ({"Content-Type": "text/javascript"}, b"window.ran = 1; fetch('/told'); // <script>window.ran = 1</script>"),
    "/style": ({"Content-Type": "text/css"}, MARKUP),
    "/image": ({"Content-Type": "image/png"}, PNG),
    "/not-an-image": ({"Content-Type": "image/png"}, MARKUP),
    "/untyped": ({}, MARKUP),
    "/untyped-text": ({}, b"text, then <script>window.ran = 1; fetch('/told')</script>"),
    "/untyped-image": ({}, PNG),
    "/nosniff": (NOSNIFF, MARKUP),
    "/xhtml": ({"Content-Type": "application/xhtml+xml"}, b"<html xmlns='http://www.w3.org/1999/xhtml'><script>fetch('/told')</script></html>"),
    "/svg": ({"Content-Type": "image/svg+xml"}, b"<svg xmlns='http://www.w3.org/2000/svg'><script>fetch('/told')</script></svg>"),
    "/binary": ({"Content-Type": "application/octet-stream"}, MARKUP),
    "/untyped-binary": ({}, b"\x00\x01\x02" + MARKUP),
}
ASKED = []


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ASKED.append(self.path)
        headers, body = PAGES.get(self.path, ({"Content-Type": "text/plain"}, b""))
        self.send_response(200)
        for name, value in {"Content-Length": str(len(body)), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Page:
    def __init__(self, launcher, origin):
        self.folder = tempfile.TemporaryDirectory()
        self.origin = origin
        self.flint = Flint(launcher, [origin], self.folder.name)

    def go(self, path):
        return self.flint.ask("navigate", url=self.origin + path)

    def run(self, source):
        answer = self.flint.ask("evaluate", source=source)
        return answer["value"] if isinstance(answer, dict) else answer

    def state(self):
        return self.flint.ask("info")["state"]

    def end(self):
        check(self.flint.close() == 0, "flint ends with 0")
        self.folder.cleanup()


SHOWN = "() => [typeof window.ran, document.contentType, document.body.children.length, document.body.firstElementChild.localName, document.body.textContent]"


def types(launcher, origin):
    page = Page(launcher, origin)
    for path in ["/html", "/untyped"]:
        ASKED.clear()
        page.go(path)
        check(page.run("() => [window.ran, document.contentType, document.getElementById('p').textContent]") == [1, "text/html", "x & y"]
              and "/told" in ASKED, f"{path} is HTML, and its script runs", ASKED)
    for path, kind in [("/plain", "text/plain"), ("/json", "application/json"), ("/problem", "application/problem+json"), ("/script", "text/javascript"),
                       ("/style", "text/css"), ("/nosniff", "text/plain"), ("/untyped-text", "text/plain")]:
        ASKED.clear()
        answer = page.go(path)
        seen = page.run(SHOWN)
        check(answer["status"] == 200 and seen == ["undefined", kind, 1, "pre", PAGES[path][1].decode()] and "/told" not in ASKED,
              f"{path} is text, whatever markup is in it, and no script of it runs", (answer, seen, ASKED))
    for path in ["/image", "/not-an-image", "/untyped-image"]:
        ASKED.clear()
        page.go(path)
        seen = page.run("() => [typeof window.ran, document.contentType, document.body.children.length, document.images.length, document.images[0].src, document.images[0].naturalWidth]")
        check(seen == ["undefined", "image/png", 1, 1, origin + path, 0 if path == "/not-an-image" else 1] and "/told" not in ASKED,
              f"{path} is an image, and no script of it runs", (seen, ASKED))
    for path in ["/xhtml", "/svg", "/binary", "/untyped-binary"]:
        ASKED.clear()
        answer = page.go(path)
        check(answer == "UNSUPPORTED" and page.state() == "Failed" and "/told" not in ASKED, f"{path} is no document that Flint shows: UNSUPPORTED", (answer, ASKED))
        page.go("/")
    page.end()

    page = Page(launcher, origin)
    page.go("/")
    for path in ["/plain", "/json", "/nosniff", "/not-an-image", "/binary"]:
        ASKED.clear()
        seen = page.run("""() => new Promise(done => { const f = document.createElement('iframe'); f.src = '%s'; f.onload = () => {
            const d = f.contentDocument; done([typeof f.contentWindow.ran, d.contentType, d.scripts.length, d.body.children.length]); f.remove(); }; document.body.append(f); })""" % path)
        check(seen == ["undefined", PAGES[path][0].get("Content-Type", "text/plain"), 0, 1] and "/told" not in ASKED, f"nor does one of {path} in a frame", (seen, ASKED))
    page.end()


def main():
    launcher = launcher_of(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in [types]:
        if len(sys.argv) < 3 or part.__name__ in sys.argv[2:]:
            part(launcher, origin)
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
