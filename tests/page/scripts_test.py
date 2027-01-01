"""What the scripts of large pages do as they start, through `flint run`: marks and measures, and how the page says that it was come to;
requests and listeners that a signal ends; the sizes that observers are told of; and
what is read from a Blob and parsed from a string.

    scripts_test.py FLINT [PART...]

The pages are served by this driver on loopback. FLINT is the launcher of a flint_runtime folder.
"""

import http.server
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

# A bundle marks its start, and a later script measures from there; an observer that comes last is told of all.
MARKED = """<!doctype html><title>Marked</title><p id=p>marked</p>
<script>performance.mark('start', { detail: { part: 'shell' } });</script>
<script src=late.js defer></script>"""
LATE = """performance.mark('end');
const shell = performance.measure('shell', 'start', 'end'), told = [];
new PerformanceObserver((list, observer) => { told.push(...list.getEntries().map(entry => entry.name)); observer.disconnect(); }).observe({ type: 'measure', buffered: true });
class t { #t = 1; static one() { return new t().#t; } }
document.getElementById('p').textContent = `${performance.getEntriesByName('start')[0].detail.part} ${shell.duration >= 0} ${t.one()}`;"""
SIZES = """<!doctype html><title>Sizes</title><style>body { margin: 0 } #box { width: 200px; height: 50px; padding: 5px 7px; border: 2px solid }</style>
<div id=box><p id=in>a</p></div><span id=line>text</span><svg width=40 height=30><rect id=shape width=20 height=10 /></svg>
<script>var log = [], errors = []; addEventListener('error', e => { errors.push(e.message); e.preventDefault(); });
const say = e => { const s = l => [l[0].inlineSize, l[0].blockSize]; return [e.target.id, e.contentRect.x, e.contentRect.y, e.contentRect.width, e.contentRect.height, ...s(e.borderBoxSize), ...s(e.contentBoxSize), ...s(e.devicePixelContentBoxSize)]; };
const $ = id => document.getElementById(id), frame = () => new Promise(r => requestAnimationFrame(() => setTimeout(r)));</script>"""
PAGES = {
    "/": ("text/html", "<!doctype html><title>Home</title><p>home</p>"),
    "/marked": ("text/html", MARKED),
    "/sizes": ("text/html", SIZES),
    "/late.js": ("text/javascript", LATE),
}

# The requests that the page gave up.
LEFT = []


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        if self.path == "/slow":
            # A body that never ends, until the page gives it up.
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", "1000000")
            self.end_headers()
            try:
                for _ in range(400):
                    self.wfile.write(b"x" * 100)
                    time.sleep(0.05)
            except OSError:
                LEFT.append(self.path)
            return
        kind, text = PAGES.get(self.path, ("text/plain", ""))
        body = text.encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Page:
    def __init__(self, flint, origin):
        self.flint, self.origin = flint, origin

    def go(self, path):
        return self.flint.ask("navigate", url=self.origin + path)

    def run(self, source, *args):
        answer = self.flint.ask("evaluate", source=source, args=list(args))
        return answer["value"] if isinstance(answer, dict) else answer


def performance(page):
    page.go("/marked")
    shown = page.run("() => document.getElementById('p').textContent")
    check(shown == "shell true 1", "a page marks, measures and goes on", shown)
    check(page.run("() => told") == ["shell"], "  and its observer is told of what was there", page.run("() => told"))
    entry = "() => { const e = performance.getEntriesByType('navigation')[0]; return [e.type, performance.navigation.type, e.name, e.responseStatus, e.loadEventEnd >= e.domInteractive]; }"
    here = page.origin + "/marked"
    check(page.run(entry) == ["navigate", 0, here, 200, True], "a page that was gone to says so", page.run(entry))
    page.flint.ask("reload")
    check(page.run(entry) == ["reload", 1, here, 200, True], "  and one that was loaded again", page.run(entry))
    page.go("/")
    page.flint.ask("back")
    check(page.run(entry) == ["back_forward", 2, here, 200, True], "  and one that was gone back to", page.run(entry))
    page.run("() => { location.reload(); }")
    page.flint.ask("wait", selector="#p", state="attached", timeoutMs=4000)
    check(page.run(entry)[:2] == ["reload", 1], "  and one that loaded itself again", page.run(entry))
    framed = page.run("""async () => { const f = document.createElement('iframe'), comes = () => new Promise(r => { f.onload = r; }); const type = () => f.contentWindow.performance.getEntriesByType('navigation')[0].type;
        f.src = '/'; let come = comes(); document.body.append(f); await come; const seen = [type()]; come = comes(); f.contentWindow.location.reload(); await come; seen.push(type()); return seen; }""")
    check(framed == ["navigate", "reload"], "  and a frame says the same of itself", framed)


def signals(page):
    page.go("/")
    got = page.run("""async () => { const c = new AbortController(), log = []; const r = await fetch('/slow', { signal: c.signal }); log.push(r.status);
        const body = r.text().catch(e => log.push(e.name, e === c.signal.reason)); document.body.addEventListener('click', () => log.push('click'), c); c.abort(); document.body.click(); await body; return log; }""")
    check(got == [200, "AbortError", True], "a signal ends the body of a response, and a listener", got)
    for _ in range(50):
        if LEFT:
            break
        time.sleep(0.1)
    check(LEFT == ["/slow"], "  and the connection is given up", LEFT)
    got = page.run("async () => { const began = performance.now(); try { await fetch('/slow', { signal: AbortSignal.timeout(200) }).then(r => r.text()); } catch (e) { return [e.name, performance.now() - began >= 199]; } }")
    check(got == ["TimeoutError", True], "a request has a time of its own", got)


def sizes(page):
    page.go("/sizes")
    first = page.run("async () => { window.o = new ResizeObserver(function (l, self) { log.push(...l.map(say), this === o && self === o); }); o.observe($('box')); await frame(); await frame(); return log; }")
    check(first == [["box", 7, 5, 200, 50, 218, 64, 200, 50, 200, 50], True], "an observer is told of the size that an element has", first)
    later = page.run("async () => { log = []; $('box').style.padding = '0'; await frame(); await frame(); const none = log.length; $('box').style.width = '120.5px'; await frame(); await frame(); return [none, log.map(l => l[3])]; }")
    check(later == [0, [120.5, None]], "  and of another, but not of a border box when it asked for the content", later)
    gone = page.run("async () => { log = []; $('box').style.display = 'none'; await frame(); await frame(); o.disconnect(); $('box').style.display = ''; await frame(); await frame(); return log.map(l => l && l.length ? l.slice(0, 5) : l); }")
    check(gone == [["box", 0, 0, 0, 0], True], "  and of none, until it lets go", gone)
    others = page.run("""async () => { log = []; const p = new ResizeObserver(l => log.push(...l.map(e => say(e).slice(0, 5)))); p.observe($('line')); p.observe($('shape')); await frame(); await frame(); p.disconnect(); return log; }""")
    check(others == [["line", 0, 0, 0, 0], ["shape", 0, 0, 20, 10]], "a line of text has no box to observe, and a shape the one around it", others)
    border = page.run("""async () => { log = []; const p = new ResizeObserver(l => log.push(l[0].borderBoxSize[0].inlineSize)); p.observe($('box'), { box: 'border-box' }); await frame(); await frame();
        $('box').style.borderWidth = '10px'; await frame(); await frame(); p.disconnect(); return log; }""")
    check(border == [124.5, 140.5], "a border box is observed where that is asked for", border)
    same = page.run("""async () => { let n = 0; errors = []; const p = new ResizeObserver(() => { n++; p.observe($('box')); }); p.observe($('box')); await frame(); await frame(); await frame(); p.disconnect(); return [n, errors.length]; }""")
    check(same == [1, 0], "an element that is observed already goes on as it is", same)
    # What a callback makes deeper is told of in the same frame, and what is as deep or less in the next, with an error.
    loops = page.run("""async () => { log = []; errors = []; let n = 0; const p = new ResizeObserver(l => { for (const e of l) { log.push(e.target.id + n); } if (n++ === 0) { $('box').style.width = '300px'; $('in').style.width = '100px'; } });
        p.observe($('box')); p.observe($('in')); await frame(); await frame(); await frame(); p.disconnect(); return [log, errors]; }""")
    check(loops == [["box0", "in0", "in1", "box2"], ["ResizeObserver loop completed with undelivered notifications."]], "a frame ends though what observers do changes sizes", loops)
    order = page.run("""async () => { log = []; const p = new ResizeObserver(() => log.push('resize')); p.observe($('box')); requestAnimationFrame(() => log.push('frame')); const i = new IntersectionObserver(() => log.push('seen')); i.observe($('box'));
        await frame(); await frame(); p.disconnect(); i.disconnect(); return log; }""")
    check(order == ["frame", "resize", "seen"], "sizes are told after the frame's callbacks and before what is seen", order)


def reading(page):
    page.go("/")
    got = page.run("""async () => { const r = new FileReader(), log = []; for (const t of ['loadstart', 'load', 'loadend']) r.addEventListener(t, () => log.push(t));
        await new Promise(done => { r.onloadend = done; r.readAsDataURL(new Blob(['<svg xmlns="http://www.w3.org/2000/svg" width="3" height="2"/>'], { type: 'image/svg+xml' })); });
        const i = new Image(); i.src = r.result; await new Promise(done => { i.onload = i.onerror = done; }); return [log, i.naturalWidth, i.naturalHeight]; }""")
    check(got == [["loadstart", "load", "loadend"], 3, 2], "a reader gives an address that an image shows", got)
    got = page.run("""() => { const d = new DOMParser().parseFromString('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8" width="8" height="8"><rect width="8" height="4"/></svg>', 'image/svg+xml');
        document.body.append(document.adoptNode(d.documentElement)); const b = document.querySelector('rect').getBoundingClientRect(); return [b.width, b.height]; }""")
    check(got == [8, 4], "an icon that is parsed from a string is shown in the page", got)


def main():
    launcher = launcher_of(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in [performance, signals, sizes, reading]:
        if len(sys.argv) > 2 and part.__name__ not in sys.argv[2:]:
            continue
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launcher, [origin], folder)
            try:
                part(Page(flint, origin))
            except (AssertionError, KeyError, TypeError, ValueError) as error:
                check(False, f"{part.__name__} went to its end", repr(error))
            check(flint.close() == 0, f"{part.__name__}: flint ends with 0")
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
