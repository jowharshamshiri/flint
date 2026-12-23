"""What a navigation's document is, by the type of its response, through `flint run` (docs/specification.md §2, §7, F03, F14).

    documents_test.py FLINT [PART...]

`types`: only what is HTML goes to the HTML parser. The scripts in a document of another type never run, whether the page itself goes there
or a frame does. `pieces`: a document is parsed as its bytes come. The server holds each piece back until the page has asked for it by /go,
which only a script in the piece before it does. `ends`: what cuts one short, and what is left then. `framed`: the same in a frame. The
pages are served by this driver on loopback. FLINT is the launcher of a flint_runtime folder.
"""

import base64
import http.server
import os
import select
import sys
import tempfile
import threading
import time
import zlib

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
    "/slow.js": ({"Content-Type": "text/javascript"}, b"log.push('external');"),
    "/go": ({"Content-Type": "text/plain"}, b"go"),
    "/binary": ({"Content-Type": "application/octet-stream"}, MARKUP),
    "/untyped-binary": ({}, b"\x00\x01\x02" + MARKUP),
}
ASKED = []

GO = "<script>fetch('/go')</script>"
PAD = "<!--" + "x" * 1024 + "-->"
HTML = "text/html; charset=utf-8"


def zipped(*parts):
    """These parts as pieces of one gzip stream, the first of each flushed but the last cut in two."""
    press = zlib.compressobj(wbits=31)
    out = [press.compress(part) + press.flush(zlib.Z_SYNC_FLUSH) for part in parts[:-1]]
    last = press.compress(parts[-1]) + press.flush()
    return out + [last[:7], last[7:]]


LATE = "<p id=b>late</p><script>window.log = [...(window.log || []), document.readyState, document.querySelectorAll('p').length]</script>"
FIRST = "<!doctype html><title>Pieces</title><p id=a>first</p><script>window.log = [document.querySelectorAll('p').length]</script>"
KEPT = "<script>localStorage.setItem('left', 'yes'); document.cookie = 'left=yes'; fetch('/hang'); fetch('/go')</script>"

# The documents that come in pieces: the headers, the pieces, and what comes after them: "end", "hang" for nothing, ever, and "cut" for the
# end of the connection before the body's. A number among the pieces is a time to wait in place of the page's word.
PIECES = {
    "/two-pieces": ({"Content-Type": HTML}, [FIRST + GO, LATE], "end"),
    "/character": ({"Content-Type": HTML}, [(FIRST + GO + "<p id=c>caf").encode() + b"\xc3", b"\xa9 \xe2\x82", 0.05, b"\xac</p>"], "end"),
    "/gzip": ({"Content-Type": HTML, "Content-Encoding": "gzip"}, [*zipped((FIRST + GO).encode(), LATE.encode())], "end"),
    "/text": ({"Content-Type": "text/plain"}, ["<b>one</b>", 0.05, " two"], "end"),
    "/unlabeled": ({"Content-Type": "text/html"}, [FIRST + GO, LATE], "end"),
    "/padded": ({"Content-Type": "text/html"}, [PAD + FIRST + GO, LATE], "end"),
    "/blocked": ({"Content-Type": HTML}, [FIRST + "<script src=/slow.js></script>", 0, "<script>log.push('inline')</script>", 0.05, LATE], "end"),
    "/stops": ({"Content-Type": HTML}, [FIRST + "<script>localStorage.setItem('stop', '1'); setTimeout(stop, 50)</script>"], "hang"),
    "/leaves": ({"Content-Type": HTML}, [FIRST + "<script>location.href = '/two-pieces'</script>"], "hang"),
    "/reloads": ({"Content-Type": HTML}, [FIRST + "<script>if (sessionStorage.again) stop(); else { sessionStorage.again = 1; location.reload(); }</script>"], "hang"),
    "/denied": ({"Content-Type": HTML}, [FIRST + "<script>location.href = 'https://not-allowed.example/'</script>", 0.2, LATE], "end"),
    "/hangs": ({"Content-Type": HTML}, [FIRST + KEPT], "hang"),
    "/breaks": ({"Content-Type": HTML}, [FIRST + KEPT, "<p>more"], "cut"),
    "/swells": ({"Content-Type": HTML}, [FIRST + KEPT, "<!--" + "x" * (17 << 20)], "end"),
    "/late-meta": ({"Content-Type": "text/html"}, [FIRST + GO + "<meta charset=koi8-r>"], "end"),
    "/later-meta": ({"Content-Type": "text/html"}, [PAD + FIRST + GO, "<meta charset=koi8-r>" + LATE], "end"),
    "/latin-hangs": ({"Content-Type": "text/html; charset=latin1"}, [FIRST + GO], "hang"),
    "/binary-hangs": ({"Content-Type": "application/octet-stream"}, [FIRST + GO], "hang"),
    "/sandbox-hangs": ({"Content-Type": HTML, "Content-Security-Policy": "sandbox"}, [FIRST + GO], "hang"),
    "/frame": ({"Content-Type": HTML}, [FIRST + "<script>parent.told('first')</script>", LATE], "end"),
    "/frame-hangs": ({"Content-Type": HTML}, [FIRST + "<script>parent.told('first')</script>"], "hang"),
    "/head-first": ({"Content-Type": HTML}, [0.2, "<!doctype html><title>Late</title><p>one<p>two"], "end"),
    "/frame-breaks": ({"Content-Type": HTML}, [FIRST + "<script>parent.told('first')</script>", "<p>more"], "cut"),
}
GOES = threading.Event()
# The paths whose client went away before the end.
DROPPED = []


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ASKED.append(self.path)
        if self.path == "/go":
            GOES.set()
        elif self.path == "/slow.js":
            time.sleep(0.3)
        elif self.path == "/hang":
            self.gone(20)
            return
        if self.path in PIECES:
            self.send_pieces(*PIECES[self.path])
            return
        headers, body = PAGES.get(self.path, ({"Content-Type": "text/plain"}, b""))
        self.send_response(200)
        for name, value in {"Content-Length": str(len(body)), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def gone(self, seconds):
        """Whether the client goes away in that time."""
        if select.select([self.connection], [], [], seconds)[0] and self.connection.recv(1) == b"":
            DROPPED.append(self.path)
            return True
        return False

    def send_pieces(self, headers, pieces, last):
        self.close_connection = True
        self.send_response(200)
        for name, value in headers.items():
            self.send_header(name, value)
        length = sum(len(piece) for piece in pieces if not isinstance(piece, (int, float)))
        if last != "end":
            self.send_header("Content-Length", str(length + 100))
        self.end_headers()
        waits = False
        try:
            for piece in pieces:
                if isinstance(piece, (int, float)):
                    time.sleep(piece)
                    waits = False
                    continue
                if waits:
                    if not GOES.wait(10):
                        return
                self.wfile.write(piece.encode() if isinstance(piece, str) else piece)
                self.wfile.flush()
                waits = True
            if last == "hang":
                self.gone(20)
        except (BrokenPipeError, ConnectionResetError):
            DROPPED.append(self.path)

    def log_message(self, *args):
        pass


class Page:
    def __init__(self, launcher, origin, timeout=5000):
        self.folder = tempfile.TemporaryDirectory()
        self.origin = origin
        self.flint = Flint(launcher, [origin], self.folder.name, timeout)

    def go(self, path):
        GOES.clear()
        ASKED.clear()
        DROPPED.clear()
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


def until(what, seconds=2):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        time.sleep(0.01)
    return what()


def timed(page, path):
    began = time.monotonic()
    return page.go(path), time.monotonic() - began


def pieces(launcher, origin):
    page = Page(launcher, origin)
    both = "() => [document.title, log, document.getElementById('b').textContent, document.readyState]"
    for path in ["/two-pieces", "/gzip", "/unlabeled", "/padded"]:
        answer, took = timed(page, path)
        seen = page.run(both)
        check(isinstance(answer, dict) and seen == ["Pieces", [1, "loading", 2], "late", "complete"], f"{path}: the script of the first piece runs before the next has come", (answer, seen))
        # What says nothing of its encoding in fewer than 1,024 bytes is waited for, for half a second.
        check((0.4 < took < 1.5) if path == "/unlabeled" else took < 0.4, f"{path}: in its time", took)
    page.go("/character")
    check(page.run("() => document.getElementById('c').textContent") == "café €", "a character that is cut comes whole")
    page.go("/text")
    check(page.run("() => [document.body.innerHTML, document.querySelector('pre').childNodes.length]") == ["<pre>&lt;b&gt;one&lt;/b&gt; two</pre>", 1], "so does a text")
    page.go("/blocked")
    seen = page.run("() => log")
    check(seen == [1, "external", "inline", "loading", 2], "the pieces wait for a script that blocks the parser", seen)
    check(page.go("/late-meta") == "UNSUPPORTED" and "/go" not in ASKED, "a meta in the first 1,024 bytes refuses a document before its scripts run", ASKED)
    check(page.go("/later-meta") == "UNSUPPORTED" and page.state() == "Failed", "a later one does where the parser meets it")
    for path in ["/latin-hangs", "/binary-hangs", "/sandbox-hangs"]:
        answer, took = timed(page, path)
        check(answer == "UNSUPPORTED" and took < 0.5 and "/go" not in ASKED, f"{path} is refused by its head, though the rest never comes", (answer, took, ASKED))
        check(until(lambda: path in DROPPED), "and is asked for no longer", DROPPED)
    page.end()


def ends(launcher, origin):
    page = Page(launcher, origin)
    answer, took = timed(page, "/stops")
    seen = page.run("() => [document.readyState, document.body.children.length, log]")
    check(isinstance(answer, dict) and took < 1 and seen == ["complete", 3, [1]] and page.state() == "Ready", "stop() ends the load where it is", (answer, took, seen))
    check(until(lambda: "/stops" in DROPPED), "and the rest is asked for no longer", DROPPED)
    check(page.run("() => { document.title = 'on'; return document.title; }") == "on", "and the page goes on")
    for path, last in [("/leaves", "/two-pieces"), ("/reloads", "/reloads")]:
        answer, took = timed(page, path)
        check(isinstance(answer, dict) and answer["url"] == origin + last and took < 1.5, f"{path}: a page that goes elsewhere before all of it has come is followed", (answer, took))
        check(until(lambda: path in DROPPED), "and the rest of it is asked for no longer", DROPPED)
    page.go("/denied")
    check(page.run("() => log") == [1, "loading", 2], "one that may not go there keeps all of its document", page.state())
    page.end()

    # What a document that fails after its first scripts ran leaves: no page, but what it stored stays, as what was sent does.
    for path, code, limit in [("/hangs", "TIMEOUT", 1.25), ("/breaks", "NETWORK_ERROR", 1), ("/swells", "RESOURCE_LIMIT", 2.5)]:
        page = Page(launcher, origin, timeout=1000 if path == "/hangs" else 5000)
        page.go("/")
        page.go("/html")
        answer, took = timed(page, path)
        info = page.flint.ask("info")
        check(answer == code and took <= limit and [info["state"], info["url"], info["generation"]] == ["Failed", None, None],
              f"{path}: a document that fails after its head is {code}, and leaves Failed, with no page", (answer, took, info))
        check("/hang" in ASKED and until(lambda: "/hang" in DROPPED), "what it asked for is given up", (ASKED, DROPPED))
        check(page.flint.ask("text", node={"generation": "3", "nodeId": "1"}) == "NO_DOCUMENT", "a command has no document")
        page.go("/")
        check(page.run("() => [localStorage.getItem('left'), document.cookie]") == ["yes", "left=yes"], "what it stored is there for the next")
        back = page.flint.ask("back")
        check(isinstance(back, dict) and back["url"] == origin + "/html", "and it has no entry in the history", back)
        page.end()

    page = Page(launcher, origin)
    page.go("/")
    page.run("() => { setTimeout(() => { location.href = '/two-pieces'; }, 20); }")
    until(lambda: "/two-pieces" in ASKED)
    seen = page.run("() => [document.title, document.getElementById('b').textContent, log]")
    check(seen == ["Pieces", "late", [1, "loading", 2]], "a command that comes with the pieces has the whole document", seen)
    page.end()


HOST = """(path) => new Promise(done => { window.heard = []; const f = window.f = document.createElement('iframe'); f.src = path;
    window.told = what => { heard.push([what, f.contentDocument.querySelectorAll('p').length, f.contentDocument.readyState]); done(heard); };
    f.onload = () => heard.push(['load', f.contentDocument.querySelectorAll('p').length, f.contentDocument.readyState]); document.body.append(f); })"""


def framed(launcher, origin):
    page = Page(launcher, origin)
    page.go("/")

    def show(path):
        answer = page.flint.ask("evaluate", source=HOST, args=[path])
        return answer["value"] if isinstance(answer, dict) else answer

    check(show("/frame") == [["first", 1, "loading"]], "the page around a frame sees the first piece of its document")
    page.run("() => { fetch('/go'); }")
    check(until(lambda: page.run("() => heard.length") == 2) and page.run("() => heard[1]") == ["load", 2, "complete"], "and hears its load once the rest has come")

    page.go("/")
    show("/frame-hangs")
    seen = page.run("() => { f.contentWindow.stop(); return [f.contentDocument.readyState, f.contentDocument.body.children.length]; }")
    check(seen == ["complete", 3] and until(lambda: "/frame-hangs" in DROPPED), "stop() in a frame ends its load where it is", (seen, DROPPED))
    for what, source in [("a frame that is taken away", "() => { f.remove(); }"), ("a frame that goes elsewhere", "() => { f.src = '/html'; }")]:
        page.go("/")
        show("/frame-hangs")
        page.run(source)
        check(until(lambda: "/frame-hangs" in DROPPED), f"{what} asks for the rest no longer", DROPPED)
        check(page.run("() => document.readyState") == "complete", "and the page goes on")
    # The frame's old document asks for the new one, and is gone when that has its head; or another frame does, which goes meanwhile.
    for what, asks in [("sets its own location", "f.contentWindow.eval(`location = '/head-first'`)"), ("follows a link of its own", "f.contentDocument.links[0].click()"),
                       ("goes where a frame that is then taken away has it go", "g.contentWindow.eval(`parent.f.contentWindow.location = '/head-first'`); g.remove()")]:
        page.go("/")
        seen = page.run("""() => new Promise(done => { const [f, g] = [1, 2].map(() => document.createElement('iframe')); window.f = f; f.srcdoc = g.srcdoc = '<a href=/head-first>x</a>'; let left = 2;
            f.onload = g.onload = () => { if (--left) return; f.onload = () => done([f.contentDocument.title, f.contentDocument.querySelectorAll('p').length, f.contentDocument.readyState]);
            setTimeout(() => done('no load'), 1500); %s; }; document.body.append(f, g); })""" % asks)
        check(seen == ["Late", 2, "complete"], f"a frame that {what} has its document, though the head comes long before the rest", seen)
    page.go("/")
    show("/frame-breaks")
    page.run("() => { fetch('/go'); }")
    check(until(lambda: page.run("() => heard.length") == 2) and page.run("() => heard[1]") == ["load", 2, "complete"], "a frame's document that breaks off is shown as far as it came",
          page.run("() => heard"))
    page.end()


def main():
    launcher = launcher_of(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in [types, pieces, ends, framed]:
        if len(sys.argv) < 3 or part.__name__ in sys.argv[2:]:
            part(launcher, origin)
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
