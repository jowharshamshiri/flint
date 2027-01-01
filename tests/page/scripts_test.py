"""What the scripts of large pages do as they start, through `flint run`: marks and measures, and how the page says that it was come to.

    scripts_test.py FLINT [PART...]

The pages are served by this driver on loopback. FLINT is the launcher of a flint_runtime folder.
"""

import http.server
import os
import sys
import tempfile
import threading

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
PAGES = {
    "/": ("text/html", "<!doctype html><title>Home</title><p>home</p>"),
    "/marked": ("text/html", MARKED),
    "/late.js": ("text/javascript", LATE),
}


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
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
        f.src = '/marked'; let come = comes(); document.body.append(f); await come; const seen = [type()]; come = comes(); f.contentWindow.location.reload(); await come; seen.push(type()); return seen; }""")
    check(framed == ["navigate", "reload"], "  and a frame says the same of itself", framed)


def main():
    launcher = launcher_of(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in [performance]:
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
