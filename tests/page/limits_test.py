"""The hard caps of a session, each reached through `flint run` (docs/specification.md §11).

    limits_test.py FLINT [PART...]

The caps whose tests are elsewhere: rules and declarations in style_test, a resource's and its headers' size in errors_test, storage in
storage_test, steps of a task in commands_test and states_test, memory in memory_test. The pages are served by this driver on
loopback. FLINT is the launcher of a flint_runtime folder.
"""

import http.server
import json
import os
import sys
import tempfile
import threading
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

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
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if url.path == "/cookies":
            low, high = (int(n) for n in url.query.split("-"))
            for n in range(low, high):
                self.send_header("Set-Cookie", f"c{n}=secret{n}")
        if url.path == "/long":
            self.send_header("Set-Cookie", "long=" + "s" * 4093)
        body = {"/slow": SLOW, "/most-nodes": MOST_NODES, "/too-many-nodes": MOST_NODES + "<i hidden></i>"}.get(url.path, PLAIN).encode()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if url.path == "/slow":
            self.wfile.write(body[:-1])
            self.wfile.flush()
        if url.path in ("/slow", "/wait"):
            time.sleep(0.1)
        self.ended()
        self.wfile.write(body[-1:] if url.path == "/slow" else body)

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
    long = f"A cookie of {origin} was not stored: its name and value are longer than 4096 bytes"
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


PARTS = [requests, cookies, nodes]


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
