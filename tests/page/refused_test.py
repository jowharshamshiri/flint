"""The origins that `allowOrigins` refuses to a session's pages, as `info` lists them (docs/specification.md §8.2), through `flint run`.

    refused_test.py FLINT

The pages are served by this driver on a port of loopback, which is allowed. Every other port is an origin that is not. FLINT is the launcher
of a flint_runtime folder.
"""

import http.server
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402
import opened_test  # noqa: E402
from view_test import Host  # noqa: E402

NONE = {"origins": [], "more": 0}
at = "http://127.0.0.1:{}".format
PAGES = {
    "/plain": "<!doctype html><p>plain</p>",
    "/all": f"""<!doctype html><style>@font-face {{ font-family: f; src: url({at(2004)}/f.ttf) }} p {{ font-family: f }}</style><p>text</p>
<link rel=stylesheet href={at(2002)}/a.css><script src={at(2001)}/a.js></script><script src={at(2003)}/b.js></script><img src={at(2003)}/c.png><iframe src={at(2006)}/></iframe>
<script>fetch('{at(2005)}/d').catch(() => {{}}); fetch('/away').catch(() => {{}});</script>""",
    "/many": "<!doctype html>" + "".join(f"<img src={at(3000 + i)}/a.png>" for i in range(70)) + f"<img src={at(3000)}/b.png>",
    # It goes on by itself, and then to where it may not.
    "/goes": f"<!doctype html><img src={at(2003)}/c.png><script>onload = () => {{ location.href = '/gone'; }}</script>",
    "/gone": f"<!doctype html><p id=there>there</p><script>setTimeout(() => {{ location.href = '{at(2008)}/sign-in'; }}, 50)</script>",
    "/typed": f"<!doctype html><input id=i><script>setInterval(() => fetch('{at(2009)}/' + i.value).catch(() => {{}}), 30)</script>",
    "/opens": "<!doctype html><button id=b onclick=\"window.open('/opened')\">open</button>",
    # A press opens a window, and the next one works for long, and only then opens another and sends the first elsewhere.
    "/late": f"""<!doctype html><title>late</title><style>body {{ margin: 0 }} button {{ position: absolute; left: 0; top: 0; width: 100px; height: 50px }}</style><button id=b>press</button><script>
let first; b.onclick = () => {{ if (!first) {{ first = window.open('/plain'); return; }} const end = Date.now() + 800; while (Date.now() < end);
window.open('{at(2013)}/typed'); first.location = '{at(2014)}/typed'; document.title = 'done'; fetch('{at(2015)}/typed').catch(() => {{}}); }};</script>""",
    "/opened": f"<!doctype html><img src={at(2010)}/c.png>",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/away":
            self.send_response(302)
            self.send_header("Location", at(2007) + "/e")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = PAGES.get(self.path, "").encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def kinds(refused):
    return {each["origin"]: each["kinds"] for each in refused["origins"]}


def until(ask, wanted, longest=5):
    """What `info` lists, once it is as `wanted` says or the time is over."""
    end = time.monotonic() + longest
    while not wanted(refused := ask()) and time.monotonic() < end:
        time.sleep(0.05)
    return refused


def listed(launcher, origin):
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, [origin], folder, 10000)
        now = lambda: flint.ask("info")["refused"]
        check(now() == NONE, "a session that went nowhere has an empty list", now())
        flint.ask("navigate", url=origin + "/plain")
        check(now() == NONE, "and so has a page that asked for nothing else", now())
        flint.ask("navigate", url=origin + "/all")
        # A frame of another origin is shown in no case, so that to allow its origin would not help: it is not there.
        wanted = {at(2001): ["script"], at(2002): ["style"], at(2003): ["script", "image"], at(2004): ["font"], at(2005): ["fetch"], at(2007): ["fetch"]}
        seen = until(now, lambda refused: kinds(refused) == wanted)
        check(kinds(seen) == wanted and seen["more"] == 0 and len(seen["origins"]) == len(wanted), "each origin is there once, with all that asked for it, where a redirect leads too", seen)
        before = now()
        check(flint.ask("navigate", url=at(2011) + "/") == "POLICY_DENIED" and now() == before, "what the program itself may not go to changes nothing", now())
        flint.ask("navigate", url=origin + "/many")
        seen = until(now, lambda refused: refused["more"] >= 6)
        check([each["origin"] for each in seen["origins"]] == [at(3000 + i) for i in range(64)] and seen["more"] == 6, "64 are kept, in the order in which they were asked for, and the requests to others counted", (len(seen["origins"]), seen["more"]))
        flint.ask("navigate", url=origin + "/goes")
        flint.ask("wait", selector="#there", state="attached", timeoutMs=5000)
        seen = until(now, lambda refused: at(2008) in kinds(refused))
        check(kinds(seen) == {at(2003): ["image"], at(2008): ["document"]}, "it goes on where the page goes by itself, and has where that may not go", seen)
        flint.ask("reload")
        seen = until(now, lambda refused: at(2008) in kinds(refused))
        check(kinds(seen) == {at(2008): ["document"]}, "and begins anew where the program goes", seen)
        check(flint.close() == 0, "close ends flint with 0")


def shown(launcher, origin):
    """Of a page that is handed over nothing is listed; of one that a page opened it is."""
    with tempfile.TemporaryDirectory() as folder:
        host = Host(launcher, origin, folder)
        now = lambda: host.ask("info")["result"]["refused"]
        host.show(400, 300, pages=True)
        host.ask("navigate", url=origin + "/plain")
        check(host.until(lambda: host.page and host.page["failed"] is None) and host.ask("handOver")["ok"], "a page is handed over", host.page)
        host.ask("takeBack")
        host.ask("navigate", url=origin + "/typed")
        check(kinds(until(now, lambda refused: refused["origins"])) == {at(2009): ["fetch"]}, "what a page asks is listed", now())
        # The same origin again would not show: the page asks for another from here on, and only while it is its user's.
        host.ask("evaluate", source=f"() => {{ window.more = n => fetch('{at('')}'.replace(/:$/, ':' + n) + '/' + i.value).catch(() => {{}}); setInterval(() => more(window.port || 2009), 30); setTimeout(() => {{ window.port = 2012; }}, 300); }}", args=[])
        host.ask("handOver")
        time.sleep(1)
        check(kinds(now()) == {at(2009): ["fetch"]}, "and nothing of what it asks while it is its user's", now())
        host.ask("takeBack")
        check(at(2012) in kinds(until(now, lambda refused: at(2012) in kinds(refused))), "and again once it is taken back", now())
        host.ask("navigate", url=origin + "/opens")
        host.ask("click", node=host.ask("query", selector="#b")["result"]["node"])
        check(kinds(until(now, lambda refused: refused["origins"])) == {at(2010): ["image"]}, "what an opened page asks is listed too", now())
        host.close()


def late(launcher, origin):
    """What a page asks under its user's hands is his, also where it comes once the page was taken back."""
    with tempfile.TemporaryDirectory() as folder:
        host = opened_test.Host(launcher, [origin], folder)
        now = lambda: host.ask("info")["refused"]
        host.ask("navigate", url=origin + "/late")
        check(host.at(0, "late"), "the host has the page", host.pages)
        host.click(0, 20, 20)
        check(host.until(lambda: host.pages.get(1, {}).get("loaded")) and now() == NONE, "which opens a window, and lacks nothing", (host.pages, now()))
        check(host.ask("handOver") == {}, "it is handed over", None)
        host.click(0, 20, 20)
        host.until(lambda: False, 0.3)
        check(host.ask("takeBack") == {} and host.run("() => document.title") == "done", "and taken back while it does what its user wants", None)
        time.sleep(0.5)
        check(now() == NONE, "neither the window that it opens then, nor where it sends another, nor what it asks for is listed", now())
        host.run(f"() => {{ first.location = '{at(2016)}/'; }}")
        check(kinds(until(now, lambda refused: refused["origins"])) == {at(2016): ["document"]}, "where the page sends another without him is", now())
        host.close()


def main():
    launcher = launcher_of(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = at(server.server_port)
    for part in [listed, shown, late]:
        if len(sys.argv) < 3 or part.__name__ in sys.argv[2:]:
            part(launcher, origin)
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
