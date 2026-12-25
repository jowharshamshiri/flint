"""The hard caps of a session, each reached through `flint run` (docs/specification.md §11).

    limits_test.py FLINT [PART...]

The caps whose tests are elsewhere: rules and declarations in style_test, a resource's and its headers' size in errors_test, storage in
storage_test, steps of a task in commands_test and states_test, memory in memory_test. The pages are served by this driver on
loopback. FLINT is the launcher of a flint_runtime folder.
"""

import gzip
import http.server
import json
import os
import random
import resource
import sys
import struct
import tempfile
import threading
import time
import urllib.parse
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

MIB = 1024 * 1024


def picture(side, noise=False):
    """A PNG `side` pixels each way, of one color or of noise."""
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\0" + (random.Random(y).randbytes(4 * side) if noise else b"\x80" * (4 * side)) for y in range(side))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")


PLAIN = "<!doctype html><p id=p>home</p>"
# Its last half comes only once the requests of its script have been seen: the document's own request is one of those at once.
# Elements that are not displayed and the text in each. With the document, its type, html, head and body they are 100,000 nodes.
MOST_NODES = "<!doctype html><body>" + "<i hidden>x</i>" * 49997 + "<i hidden></i>"
SLOW = "<!doctype html><script>for (let i = 0; i < 12; i++) fetch('/wait?' + i);</script>"


class Handler(http.server.BaseHTTPRequestHandler):
    lock = threading.Lock()
    now = most = seen = 0

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        with Handler.lock:
            Handler.now += 1
            Handler.seen += 1
            Handler.most = max(Handler.most, Handler.now)
        self.over = False
        try:
            self.answer(url)
        except (BrokenPipeError, ConnectionResetError):
            pass
        self.ended()

    def ended(self):
        """Said before the answer's last byte, after which the client may ask for more."""
        with Handler.lock:
            Handler.now -= not self.over
            self.over = True

    def answer(self, url):
        self.send_response(200)
        kind = {"/picture": "image/png", "/noise": "image/png", "/bytes": "text/plain", "/script": "text/javascript", "/module": "text/javascript"}.get(url.path)
        self.send_header("Content-Type", kind or "text/html; charset=utf-8")
        if url.path == "/cookies":
            low, high = (int(n) for n in url.query.split("-"))
            for n in range(low, high):
                self.send_header("Set-Cookie", f"c{n}=secret{n}")
        if url.path == "/long":
            self.send_header("Set-Cookie", "long=" + "s" * 4093)
        if url.path in ("/picture", "/noise"):
            return self.whole(PICTURE if url.path == "/picture" else NOISE)
        if url.path in ("/bytes", "/script", "/module"):
            size = int(url.query.split("&")[0])
            text = b"globalThis.ran = (globalThis.ran || 0) + 1;/*" + b"x" * (size - 47) + b"*/"
            return self.whole(text, zipped=url.path == "/bytes")
        body = {"/slow": SLOW, "/most-nodes": MOST_NODES, "/too-many-nodes": MOST_NODES + "<i hidden></i>", "/deep": "<!doctype html>" + "<div>" * 300,
                "/boxes": "<!doctype html>" + "<div style='display: table-cell'><span style='display: inline-block'>" * 122 + "x"}.get(url.path, PLAIN).encode()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if url.path == "/slow":
            self.wfile.write(body[:-1])
            self.wfile.flush()
        if url.path in ("/slow", "/wait"):
            time.sleep(0.1)
        self.ended()
        self.wfile.write(body[-1:] if url.path == "/slow" else body)

    def whole(self, body, zipped=False):
        self.send_header("Content-Length", str(len(gzip.compress(body)) if zipped else len(body)))
        if zipped:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.ended()
        self.wfile.write(gzip.compress(body) if zipped else body)

    def log_message(self, *args):
        pass

    @classmethod
    def fresh(cls):
        """Counts anew, once what was asked for before is answered."""
        while cls.now:
            time.sleep(0.01)
        with cls.lock:
            cls.most = cls.seen = 0


def errors(flint):
    return [entry["message"] for entry in flint.ask("console")["entries"] if entry["severity"] == "error"]


def requests(launcher, origin):
    """maxParallelRequests, 8 where the configuration says nothing: no more are at the server at once, and every one is made."""
    ask = """n => Promise.all([...Array(n).keys()].map(i => fetch('/wait?' + i).then(r => r.text()))).then(all => all.length)"""
    for given, most in [(1, 1), (2, 2), (5, 5), (None, 8)]:
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launcher, [origin], folder, 20000, {} if given is None else {"maxParallelRequests": given})
            flint.ask("navigate", url=origin + "/")
            Handler.fresh()
            answer = flint.ask("evaluate", source=ask, args=[16])
            check(answer == {"value": 16} and Handler.seen == 16, f"with maxParallelRequests {given} a page makes 16 requests", (answer, Handler.seen))
            check((Handler.most == most) if given else (2 < Handler.most <= most), f"  at most {most} at once", Handler.most)
            Handler.fresh()
            answer = flint.ask("navigate", url=origin + "/slow")
            check(isinstance(answer, dict), "  a document that is on its way beside its script's requests arrives", answer)
            flint.ask("evaluate", source="() => fetch('/')" + ".then(() => 1)")
            check(Handler.most <= most, f"  and is one of the {most} itself", Handler.most)
            flint.ask("evaluate", source="() => { for (let i = 0; i < 12; i++) fetch('/wait?' + i); }")
            began = time.monotonic()
            answer = flint.ask("navigate", url=origin + "/")
            check(isinstance(answer, dict) and time.monotonic() - began < 1, "  and a navigation does not wait for those of the page that it leaves", (answer, time.monotonic() - began))
            check(flint.close() == 0, "  close ends flint with 0")


def cookies(launcher, origin):
    """300 cookies, of 4 KiB each: one that is not kept is told in the console, without what it holds."""
    full = f"A cookie of {origin} was not stored: the session holds 300, the most it may"
    long = f"A cookie of {origin} was not stored: its name and value are longer than 4096 bytes, or its path than 1024"
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, [origin], folder)
        for low in range(0, 300, 100):
            flint.ask("navigate", url=f"{origin}/cookies?{low}-{low + 100}")
        count = lambda: len(flint.ask("exportState")["snapshot"]["cookies"])  # noqa: E731
        check(count() == 300 and errors(flint) == [], "a session holds 300 cookies", (count(), errors(flint)))
        flint.ask("navigate", url=origin + "/cookies?300-301")
        check(count() == 300 and errors(flint) == [full], "the document's cookie past them is told", errors(flint))
        flint.ask("evaluate", source="() => fetch('/cookies?301-302').then(() => 1)")
        check(errors(flint) == [full] * 2, "and that of a request of the page's", errors(flint))
        flint.ask("evaluate", source="() => { document.cookie = 'mine=secret'; }")
        check(errors(flint) == [full] * 3 and count() == 300, "and that of a script", errors(flint))
        flint.ask("evaluate", source="() => { document.cookie = 'c7=2'; }")
        check(len(errors(flint)) == 3, "one in the place of another is kept")
        flint.close()
        flint = Flint(launcher, [origin], folder)
        flint.ask("navigate", url=origin + "/long")
        check(errors(flint) == [long] and count() == 0, "a cookie longer than 4096 bytes is told", errors(flint))
        flint.ask("evaluate", source="() => { document.cookie = 'long=' + 's'.repeat(4093); }")
        check(errors(flint) == [long] * 2 and count() == 0, "and one of a script", errors(flint))
        flint.ask("evaluate", source="() => { document.cookie = 'long=' + 's'.repeat(4092); }")
        check(len(errors(flint)) == 2 and count() == 1, "one of 4096 is kept", errors(flint))
        check("secret" not in json.dumps(flint.ask("console")), "none of it says what a cookie holds")
        check(flint.close() == 0, "close ends flint with 0")


def nodes(launcher, origin):
    """100,000 nodes that are live, by the parser and by script. A page of them loads in time that grows as its length does."""
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, [origin], folder, 20000)
        answer = flint.ask("navigate", url=origin + "/most-nodes")
        check(isinstance(answer, dict), "a page may have 100,000 nodes", answer)
        check(flint.ask("evaluate", source="() => document.querySelectorAll('i').length") == {"value": 49998}, "  which are all there")
        check(flint.ask("evaluate", source="() => { document.createTextNode('x'); }") == "RESOURCE_LIMIT", "script's one more ends the page with RESOURCE_LIMIT")
        answer = flint.ask("navigate", url=origin + "/too-many-nodes")
        check(answer == "RESOURCE_LIMIT", "a page of 100,001 is RESOURCE_LIMIT", answer)
        check(isinstance(flint.ask("navigate", url=origin + "/"), dict) and flint.close() == 0, "and the next is shown")


def made(launcher, origin, folder, timeout=20000):
    flint = Flint(launcher, [origin], folder, timeout)
    flint.ask("navigate", url=origin + "/")
    return flint


def decoded(launcher, origin):
    """64 MiB of decoded resources for a document: what would pass them fails, and the console says so. The next has them anew."""
    told = "A resource was not loaded: with it the page's would be more than 64 MiB, the most they may"
    get = "async sizes => { const out = []; for (const [n, size] of sizes.entries()) out.push(await fetch(`/bytes?${size}&${n}`, {cache: 'no-store'}).then(r => r.text()).then(t => t.length, e => e.name)); return out; }"
    show = "n => Promise.all([...Array(n).keys()].map(i => new Promise(done => { const p = new Image; p.onload = () => done(p.width); p.onerror = () => done('error'); p.src = '/picture?' + i; })))"
    with tempfile.TemporaryDirectory() as folder:
        flint = made(launcher, origin, folder)
        fifth = 13 * MIB
        answer = flint.ask("evaluate", source=get, args=[[fifth] * 4 + [11 * MIB]])
        check(answer == {"value": [fifth] * 4 + [11 * MIB]} and errors(flint) == [], "a page may have 63 MiB, which came as much less", answer)
        answer = flint.ask("evaluate", source=get, args=[[2 * MIB, 512 * 1024]])
        check(answer == {"value": ["TypeError", 512 * 1024]} and errors(flint) == [told], "what would pass 64 MiB fails, and the console says why; what does not is there", (answer, errors(flint)))
        flint.ask("navigate", url=origin + "/")
        answer = flint.ask("evaluate", source=show, args=[5])
        check(isinstance(answer, dict) and answer["value"].count(1900) == 4 and answer["value"].count("error") == 1, "the pixels of pictures count: the fifth of 14 MiB has none", answer)
        check(errors(flint) == [told] * 2, "  and the console says so", errors(flint))
        flint.ask("navigate", url=origin + "/")
        held = """async n => { const url = await (await fetch('/picture')).blob().then(b => b.arrayBuffer()).then(b => btoa(String.fromCharCode(...new Uint8Array(b))));
            return Promise.all([...Array(n).keys()].map(i => new Promise(done => { const p = new Image; p.onload = () => done(p.width); p.onerror = () => done('error');
                p.src = `data:image/png;n=${i};base64,${url}`; }))); }"""
        answer = flint.ask("evaluate", source=held, args=[5])
        check(isinstance(answer, dict) and answer["value"].count(1900) == 4 and answer["value"].count("error") == 1, "and those of data: URLs, which are no requests", answer)
        check(isinstance(flint.ask("screenshot"), dict) and flint.close() == 0, "  and the page is shown")


def sources(launcher, origin):
    """16 MiB of scripts and modules for a document."""
    load = "kind => new Promise(done => { const s = document.createElement('script'); if (kind[0] === 'module') s.type = 'module'; s.onload = () => done(globalThis.ran); s.onerror = () => done('error'); s.src = `/${kind[0]}?${kind[1]}&${Math.random()}`; document.head.append(s); })"
    with tempfile.TemporaryDirectory() as folder:
        for kinds in [("script", "module"), ("module", "script")]:
            flint = made(launcher, origin, folder)
            answers = [flint.ask("evaluate", source=load, args=[[kind, 5 * MIB]]) for kind in (*kinds, kinds[0])]
            check(answers == [{"value": 1}, {"value": 2}, {"value": 3}], f"a page may have 15 MiB of source, {kinds[0]}s and {kinds[1]}s together", answers)
            check(isinstance(flint.ask("evaluate", source="() => { eval('1'); }"), dict), "  and what it evaluates, and the caller does, is none of it")
            answer = flint.ask("evaluate", source=load, args=[[kinds[1], 2 * MIB]])
            check(answer == "RESOURCE_LIMIT", f"a {kinds[1]} past 16 MiB ends the page with RESOURCE_LIMIT", answer)
            check(isinstance(flint.ask("navigate", url=origin + "/"), dict) and flint.close() == 0, "and the next is shown")


def sheets(launcher, origin):
    """100 style sheets that apply at once: of elements, imported and adopted."""
    fill = "n => { for (let i = 0; i < n; i++) document.head.append(Object.assign(document.createElement('style'), {textContent: `p { top: ${i}px }`})); return document.styleSheets.length; }"
    more = {
        "of an element": "() => { document.head.append(Object.assign(document.createElement('style'), {textContent: 'p { left: 1px }'})); }",
        "that is adopted": "() => { document.adoptedStyleSheets = [new CSSStyleSheet]; }",
        "that is imported": "() => { document.styleSheets[0].insertRule('@import \"data:text/css,p{left:1px}\";', 0); return new Promise(r => setTimeout(r, 200)); }",
        "that applies again": "() => { document.styleSheets[7].disabled = true; document.head.append(document.createElement('style')); document.styleSheets[7].disabled = false; }",
    }
    with tempfile.TemporaryDirectory() as folder:
        flint = made(launcher, origin, folder)
        for what, source in more.items():
            answer = flint.ask("evaluate", source=fill, args=[100])
            check(answer == {"value": 100}, "a page may have 100 style sheets", answer)
            answer = flint.ask("evaluate", source=source)
            check(answer == "RESOURCE_LIMIT", f"one more {what} ends the page with RESOURCE_LIMIT", answer)
            check(isinstance(flint.ask("navigate", url=origin + "/"), dict), "and the next is shown")
        check(flint.close() == 0, "close ends flint with 0")


def depth(launcher, origin):
    """A tree 256 deep, by the parser and by script."""
    grow = "n => { let at = document.body, depth = 2; while (depth < n) { at = at.appendChild(document.createElement('b')); depth++; } return depth; }"
    with tempfile.TemporaryDirectory() as folder:
        flint = made(launcher, origin, folder)
        check(flint.ask("evaluate", source=grow, args=[256]) == {"value": 256}, "a tree may be 256 deep")
        answer = flint.ask("evaluate", source="() => { let at = document.body; while (at.lastElementChild) at = at.lastElementChild; at.append('x'); }")
        check(answer == "RESOURCE_LIMIT", "one node deeper ends the page with RESOURCE_LIMIT", answer)
        answer = flint.ask("navigate", url=origin + "/deep")
        check(answer == "RESOURCE_LIMIT", "a page that is deeper is RESOURCE_LIMIT", answer)
        check(isinstance(flint.ask("navigate", url=origin + "/"), dict) and flint.close() == 0, "and the next is shown")


def boxes(launcher, origin):
    """Boxes nested deeper than layout goes, in a tree that the DOM takes: a cell alone has a table and a row around it."""
    grow = """count => { document.body.innerHTML = '<div style="display: table-cell"><span style="display: inline-block">'.repeat(count) + 'x';
        return document.querySelectorAll('span').length; }"""
    with tempfile.TemporaryDirectory() as folder:
        flint = made(launcher, origin, folder)
        flint.ask("evaluate", source="() => { document.body.innerHTML = ''; }")
        blank = flint.ask("screenshot")
        check(flint.ask("evaluate", source=grow, args=[100]) == {"value": 100}, "a page may have 100 cells within one another")
        shown = flint.ask("screenshot")
        check(isinstance(shown, dict) and shown["base64"] != blank["base64"], "and the text in the last is shown", shown if isinstance(shown, str) else "blank")
        check(flint.ask("evaluate", source=grow, args=[122]) == {"value": 122}, "the DOM takes 122")
        answer = flint.ask("screenshot")
        check(answer == "RESOURCE_LIMIT", "but a picture of them is RESOURCE_LIMIT", answer if isinstance(answer, str) else "a picture")
        check(flint.ask("evaluate", source=grow, args=[100]) == {"value": 100} and flint.ask("screenshot") == shown, "the page stays, and is shown again with 100")
        answer = flint.ask("navigate", url=origin + "/boxes")
        check(answer == "RESOURCE_LIMIT", "a page that comes with 122 is RESOURCE_LIMIT", answer)
        check(isinstance(flint.ask("navigate", url=origin + "/"), dict) and flint.close() == 0, "and the next is shown")


def stack(launcher, origin):
    """The deepest page that layout takes, laid out from as deep as a script's calls go, where the caller allows a program 4 MiB of stack."""
    ask = """() => {
        document.body.innerHTML = '<div style="display: table-cell"><span>'.repeat(125) + 'x';
        let width;
        const call = () => {
            try { 'a'.replace(/a/, call); } catch (e) { if (width === undefined) width = document.body.offsetWidth; }
            return '';
        };
        call();
        return width > 0;
    }"""
    soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    resource.setrlimit(resource.RLIMIT_STACK, (4 * MIB, hard))
    try:
        with tempfile.TemporaryDirectory() as folder:
            flint = made(launcher, origin, folder)
            answer = flint.ask("evaluate", source=ask)
            check(answer == {"value": True}, "the deepest page is laid out from the deepest call with a caller's stack of 4 MiB", answer)
            check(isinstance(flint.ask("screenshot"), dict) and flint.close() == 0, "and is shown")
    finally:
        resource.setrlimit(resource.RLIMIT_STACK, (soft, hard))


def layers(launcher, origin):
    """Clips and layers within one another, and the pixels of the layers, as painting has them open at once."""
    fill = """(count, style) => { document.body.innerHTML = `<div style="${style}">`.repeat(count) + 'x';
        return document.querySelectorAll('div').length; }"""
    with tempfile.TemporaryDirectory() as folder:
        flint = made(launcher, origin, folder)
        for what, style, most, over in [("translucent boxes", "opacity: .99", 128, 129), ("boxes that clip", "overflow: hidden", 230, None),
                                        ("translucent boxes as large as the viewport", "opacity: .99; width: 1280px; height: 720px; position: absolute; top: 0; left: 0", 18, 19)]:
            check(flint.ask("evaluate", source=fill, args=[most, style]) == {"value": most}, f"a page may have {most} {what} within one another")
            shown = flint.ask("screenshot")
            check(isinstance(shown, dict), "  and is shown", shown if isinstance(shown, str) else "a picture")
            if over:
                flint.ask("evaluate", source=fill, args=[over, style])
                answer = flint.ask("screenshot")
                check(answer == "RESOURCE_LIMIT", f"  but a picture of {over} is RESOURCE_LIMIT", answer if isinstance(answer, str) else "a picture")
                flint.ask("evaluate", source=fill, args=[most, style])
                check(flint.ask("screenshot") == shown, "  and the page stays, and is shown again")
        check(flint.close() == 0, "close ends flint with 0")


def heap(launcher, origin):
    """128 MiB of JavaScript's objects."""
    hold = "n => { globalThis.held = []; for (let i = 0; i < n; i++) held.push(new Uint8Array(1048576)); return held.length; }"
    with tempfile.TemporaryDirectory() as folder:
        flint = made(launcher, origin, folder)
        check(flint.ask("evaluate", source=hold, args=[100]) == {"value": 100}, "a page may hold 100 MiB")
        check(flint.ask("evaluate", source=hold, args=[100]) == {"value": 100}, "  and as much again once it has let go of that")
        answer = flint.ask("evaluate", source=hold, args=[130])
        check(answer == "RESOURCE_LIMIT" and flint.ask("info")["state"] == "Failed", "130 MiB end it with RESOURCE_LIMIT", answer)
        check(isinstance(flint.ask("navigate", url=origin + "/"), dict) and flint.close() == 0, "and the next is shown")


def canvases(launcher, origin):
    """32 MiB for a canvas's bitmap, and 64 MiB for all of them: one past that has none, as HTML has it, and the console says so."""
    told = "A canvas past the limit of a canvas's pixels, or of all canvases', has no bitmap"
    draw = """sizes => sizes.map(([w, h]) => { const c = document.createElement('canvas'); c.width = w; c.height = h; (globalThis.kept ||= []).push(c);
        const x = c.getContext('2d'); x.fillStyle = 'red'; x.fillRect(0, 0, 1, 1); return x.getImageData(0, 0, 1, 1).data[0]; })"""
    with tempfile.TemporaryDirectory() as folder:
        flint = made(launcher, origin, folder)
        check(flint.ask("evaluate", source=draw, args=[[[4096, 2048], [4096, 2048]]]) == {"value": [255, 255]} and errors(flint) == [], "a page may have two canvases of 32 MiB")
        answer = flint.ask("evaluate", source=draw, args=[[[1, 1]]])
        check(answer == {"value": [0]} and errors(flint) == [told], "one more has no bitmap, and the console says so", (answer, errors(flint)))
        flint.ask("navigate", url=origin + "/")
        answer = flint.ask("evaluate", source=draw, args=[[[4097, 2048]]])
        check(answer == {"value": [0]} and errors(flint) == [told] * 2, "nor has one of more than 32 MiB", (answer, errors(flint)))
        check(isinstance(flint.ask("screenshot"), dict) and flint.close() == 0, "and the page goes on")


def many(launcher, origin):
    """512 requests of a document."""
    told = "A request was not made: the page has made 512, the most it may"
    ask = "async n => { let made = 0, failed = 0; for (let i = 0; i < n; i++) await fetch('/?' + i, {cache: 'no-store'}).then(() => made++, () => failed++); return [made, failed]; }"
    with tempfile.TemporaryDirectory() as folder:
        flint = made(launcher, origin, folder)
        Handler.fresh()
        answer = flint.ask("evaluate", source=ask, args=[512])
        check(answer == {"value": [512, 0]} and errors(flint) == [] and Handler.seen == 512, "a page may make 512 requests", (answer, Handler.seen))
        answer = flint.ask("evaluate", source=ask, args=[3])
        check(answer == {"value": [0, 3]} and errors(flint) == [told] and Handler.seen == 512, "more fail and are not sent, and the console says why once", (answer, errors(flint), Handler.seen))
        flint.ask("navigate", url=origin + "/")
        check(flint.ask("evaluate", source=ask, args=[1]) == {"value": [1, 0]} and flint.close() == 0, "the next page has as many anew")


def files(launcher, origin):
    """A picture and a font of nearly 16 MiB, whose bytes as text would pass a frame of the internal protocol."""
    with tempfile.TemporaryDirectory() as folder:
        flint = made(launcher, origin, folder)
        check(12 * MIB < len(NOISE) < 16 * MIB, "a picture's file has more than 12 MiB", len(NOISE))
        answer = flint.ask("evaluate", source="() => new Promise(done => { const p = new Image; p.onload = () => done(p.width); p.onerror = () => done('error'); p.src = '/noise'; document.body.append(p); })")
        check(answer == {"value": 1900} and isinstance(flint.ask("screenshot"), dict), "and is shown", answer)
        flint.ask("evaluate", source="() => { document.head.insertAdjacentHTML('beforeend', '<style>@font-face { font-family: f; src: url(/noise?font) } p { font-family: f }</style>'); }")
        check(isinstance(flint.ask("screenshot"), dict), "a file as large that is no font leaves the page its others")
        check(flint.close() == 0, "close ends flint with 0")


def lines(launcher, origin):
    """Paragraphs of more characters than the codec helper takes in one job."""
    with tempfile.TemporaryDirectory() as folder:
        flint = made(launcher, origin, folder)
        wide = "async ([word, count, style]) => { const p = document.querySelector('p'); p.style.cssText = 'font: 10px monospace; ' + style; p.textContent = word.repeat(count); return p.getBoundingClientRect().height; }"
        one = flint.ask("evaluate", source="() => { const p = document.querySelector('p'); p.style.cssText = 'font: 10px monospace; display: inline'; p.textContent = 'abcd '.repeat(10) + '|'; return p.getBoundingClientRect().width / 51; }")["value"]
        for word, count, what in [("abcd ", 20000, "100,000 characters"), ("abcdefghi", 10000, "90,000 characters without a space"), ("\u05d0\u05d1\u05d2\u05d3 ", 20000, "100,000 characters from right to left")]:
            answer = flint.ask("evaluate", source=wide, args=[[word, count, "display: inline; white-space: pre"]])
            check(isinstance(answer, dict) and isinstance(flint.ask("screenshot"), dict), f"a line of {what} is shown", answer)
        answer = flint.ask("evaluate", source="() => { const p = document.querySelector('p'); p.style.cssText = 'font: 10px monospace; display: inline; white-space: pre'; p.textContent = 'abcd '.repeat(20000) + '|'; return p.getBoundingClientRect().width; }")
        check(isinstance(answer, dict) and abs(answer["value"] - 100001 * one) < 2, "  as wide as its characters", (answer, 100001 * one))
        # A long run is shaped in pieces, and no seam shows: a text without spaces, over and over, is as much wider as it is longer than
        # one that is shaped whole, though 65,536 falls within the pair that is kerned, the ligature or the letter with its accent.
        width = """([unit, count, style]) => { const p = document.querySelector('p'); p.style.cssText = 'font: 20px sans-serif; display: inline; white-space: pre; ' + style;
            p.textContent = unit.repeat(count); return p.getBoundingClientRect().width; }"""
        for unit, style, what in [("xAVxyzw", "", "a kerned pair"), ("xe\u0301xyzw", "", "a letter with an accent"), ("xffixyz", "font-family: serif", "a ligature"),
                                  ("\u05d0\u05e9\u05c1\u05d2\u05d3\u05d4\u05d5", "", "a letter with a point, from right to left")]:
            whole, parted = (flint.ask("evaluate", source=width, args=[[unit, count, style]])["value"] for count in (9000, 14000))
            check(whole > 0 and abs(parted - whole * 14 / 9) < 0.01, f"pieces are shaped as the whole is, with {what} where 65,536 falls", (whole * 14 / 9, parted))
        answer = flint.ask("evaluate", source="() => { document.querySelector('p').textContent = '\u05d0'.repeat(1100000); }")
        answer = flint.ask("screenshot")
        check(answer == "RESOURCE_LIMIT", "a line of 1,100,000 characters from right to left is RESOURCE_LIMIT", answer)
        flint.ask("evaluate", source="() => { document.querySelector('p').textContent = 'x'; }")
        check(isinstance(flint.ask("screenshot"), dict) and flint.close() == 0, "and the page is shown again without it")


def console(launcher, origin):
    """4 KiB for a message of the console, in UTF-8: a longer one is cut, and never within a character."""
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, [origin], folder)
        flint.ask("navigate", url=origin + "/")
        for what, text, kept in [("4096 bytes", "a" * 4096, 4096), ("4097 bytes", "a" * 4097, 4096), ("characters of two bytes", "\u00e9" * 3000, 2048),
                                 ("the same after one byte", "a" + "\u00e9" * 3000, 2048), ("characters of four bytes after three", "aaa" + "\U0001f600" * 2000, 1026)]:
            flint.ask("evaluate", source="text => { console.log(text); }", args=[text])
            message = flint.ask("console")["entries"][-1]["message"]
            check(message == text[:kept] and len(message.encode()) <= 4096, f"a console message of {what} has at most 4 KiB", (len(message), len(message.encode())))
        check(flint.close() == 0, "close ends flint with 0")


PARTS = [console, files, lines, requests, cookies, nodes, decoded, sources, sheets, depth, boxes, layers, stack, heap, canvases, many]
PICTURE = picture(1900)
NOISE = picture(1900, noise=True)


def main():
    launcher = launcher_of(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in PARTS:
        if len(sys.argv) < 3 or part.__name__ in sys.argv[2:]:
            part(launcher, origin)
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
