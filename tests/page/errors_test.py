"""The error codes of the protocol's methods, through `flint run` (docs/specification.md §8.2).

    errors_test.py FLINT

`parameters` gives every method what it does not take: each is INVALID_REQUEST and changes nothing. `documents` goes to what is none that
the page shows, by each way there is to it. `pictures` asks for the largest picture that there is, and for one whose PNG is
too large. `crashes` ends the page worker while each
method waits for it. The codes that rest on a page's own state are in commands_test, input_test and forms_test, and those of time in
states_test. The pages are served by this driver on loopback. FLINT is the launcher of a flint_runtime folder.
"""

import base64
import gzip
import http.server
import os
import signal
import sys
import tempfile
import threading
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

MIB = 1024 * 1024
HTML = "text/html"
# Noise that a PNG makes no smaller: its rows repeat only past what deflate looks back on.
NOISE = """<!doctype html><style>body { margin: 0 } canvas { display: block }</style><canvas id=c width=1920 height=2560></canvas><script>
const context = c.getContext('2d'), strip = context.createImageData(1920, 64), data = strip.data;
for (let i = 0, x = 1; i < data.length; i += 4) { x = (x * 48271) % 2147483647; data[i] = x & 255; data[i + 1] = x >> 8 & 255; data[i + 2] = x >> 16 & 255; data[i + 3] = 255; }
for (let y = 0; y < 2560; y += 64) context.putImageData(strip, 0, y);</script>"""

# What each path is answered with: its Content-Type, more headers, and its body.
PAGES = {
    "/": (HTML, {}, b"<!doctype html><title>Home</title><p id=p>home</p><input id=field><a id=latin href=/latin>l</a><a id=huge href=/huge>h</a>"),
    "/latin": (HTML + "; charset=windows-1252", {}, b"<!doctype html><p>\xe9"),
    "/meta": (HTML, {}, b"<!doctype html><meta charset=koi8-r><p>x"),
    "/utf-16": (HTML, {}, "\ufeff<!doctype html><p>x".encode("utf-16-le")),
    "/sandbox": (HTML, {"Content-Security-Policy": "sandbox"}, b"<!doctype html><p>x"),
    "/trusted": (HTML, {"Content-Security-Policy": "script-src *, require-trusted-types-for 'script'"}, b"<!doctype html><p>x"),
    "/trusted-meta": (HTML, {}, b"<!doctype html><meta http-equiv=Content-Security-Policy content=\"require-trusted-types-for 'script'\"><p id=p>x"),
    "/huge": (HTML, {}, b"<!doctype html><!--" + b"x" * (17 * MIB) + b"-->"),
    "/bomb": (HTML, {"Content-Encoding": "gzip"}, gzip.compress(b"<!doctype html><!--" + b"x" * (17 * MIB) + b"-->")),
    "/headers": (HTML, {f"X-{n}": "y" * 8000 for n in range(9)}, b"<!doctype html><p>x"),
    "/noise": (HTML, {}, NOISE.encode()),
    "/tall": (HTML, {}, b"<!doctype html><style>body { margin: 0; background: #abc } div { height: 4095px } p { margin: 0; height: 1px; background: #123 }</style><div></div><p></p>"),
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        kind, headers, body = PAGES.get(self.path, (HTML, {}, b""))
        try:
            self.send_response(200)
            for name, value in {"Content-Type": kind, "Content-Length": str(len(body)), **headers}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        pass


class Session:
    def __init__(self, launcher, origin):
        self.folder = tempfile.TemporaryDirectory()
        self.origin = origin
        self.flint = Flint(launcher, [origin], self.folder.name)
        self.go("/")

    def go(self, path):
        return self.flint.ask("navigate", url=self.origin + path)

    def node(self, selector):
        return self.flint.ask("query", selector=selector)["node"]

    def state(self):
        return self.flint.ask("info")["state"]

    def worker(self):
        for name in os.listdir("/proc"):
            if name.isdigit():
                try:
                    with open(f"/proc/{name}/stat", encoding="utf-8") as stat:
                        command, rest = stat.read().split("(", 1)[1].rsplit(")", 1)
                except (FileNotFoundError, ProcessLookupError):
                    continue
                if command == "flint_worker" and self.is_ours(int(rest.split()[1])):
                    return int(name)
        raise AssertionError("there is no page worker")

    def is_ours(self, pid):
        while pid > 1:
            if pid == self.flint.process.pid:
                return True
            with open(f"/proc/{pid}/stat", encoding="utf-8") as stat:
                pid = int(stat.read().rsplit(")", 1)[1].split()[1])
        return False

    def end(self):
        status = self.flint.close()
        self.folder.cleanup()
        return status


def parameters(launcher, origin):
    session = Session(launcher, origin)
    node = session.node("#p")
    flint, url = session.flint, origin + "/"
    selector = {"required": {"selector": "p"}, "bad": {"selector": [1, None, "p" * 4097]}}
    handle = [None, "18", {"generation": "1"}, {"generation": 1, "nodeId": "1"}, {"generation": "01", "nodeId": "1"}, {**node, "more": 1}]
    # Each method: the parameters that it asks for, those it may be given, and values that none of them takes.
    table = {
        "info": {}, "back": {}, "forward": {}, "reload": {}, "console": {}, "exportState": {}, "takeBack": {}, "close": {},
        "navigate": {"required": {"url": url}, "bad": {"url": [1, "", "/relative", "nothing"], "wait": ["idle", None]}},
        "viewport": {"required": {"width": 800, "height": 600}, "bad": {"width": [0, 1921, 1.5, "800"], "height": [0, 4097, None]}},
        "query": selector, "queryAll": selector,
        "text": {"required": {"node": node}, "bad": {"node": handle}}, "rect": {"required": {"node": node}, "bad": {"node": handle}},
        "click": {"required": {"node": node}, "bad": {"node": handle}},
        "attribute": {"required": {"node": node, "name": "id"}, "bad": {"node": handle, "name": [1, None]}},
        "type": {"required": {"text": "x"}, "bad": {"text": [1, None, "x" * (64 * 1024 + 1), "é" * (32 * 1024 + 1)]}},
        "key": {"required": {"key": "Tab"}, "bad": {"key": ["a", "tab", 9]}},
        "input": {"required": {"events": [{"type": "out"}]}, "bad": {"events": [[], {}, "out", [{"type": "off"}], [{"type": "move", "x": 0}]]}},
        "scroll": {"required": {"x": 0, "y": 0}, "bad": {"x": ["1", None], "y": [True]}},
        "evaluate": {"required": {"source": "() => 1"}, "bad": {"source": [1, "x" * (256 * 1024 + 1)], "args": [{}, 1, ["x" * MIB]]}},
        "wait": {"required": {"selector": "p", "state": "attached"},
                 "bad": {"selector": ["p" * 4097], "state": ["gone"], "timeoutMs": [0, "1", 1.5]}},
        "collect": {"required": {"filters": []}, "bad": {"filters": [None, {}, [1], [{}], [{"name": "a", "url": ""}]]}},
        "take": {"bad": {"timeoutMs": [-1, 60001, "1", 1.5]}},
        "screenshot": {"bad": {"fullPage": [1, "true", None]}},
        "importState": {"required": {"snapshot": {"version": 1, "cookies": [], "origins": []}}, "bad": {"snapshot": [None, {}, {"version": 2, "cookies": [], "origins": []}]}},
    }
    before = flint.ask("info")
    for method, takes in table.items():
        required = takes.get("required", {})
        wrong = [("a parameter it does not have", {**required, "extra": 1})]
        wrong += [(f"no {name}", {k: v for k, v in required.items() if k != name}) for name in required]
        wrong += [(f"{name}: {str(value)[:24]}", {**required, name: value}) for name, values in takes.get("bad", {}).items() for value in values]
        answers = [(what, flint.ask(method, **params)) for what, params in wrong]
        check(all(answer == "INVALID_REQUEST" for _, answer in answers), f"{method} refuses what it does not take ({len(wrong)})",
              [(what, str(answer)[:60]) for what, answer in answers if answer != "INVALID_REQUEST"])
    check(flint.ask("info") == before and flint.ask("text", node=node) == {"text": "home"}, "and nothing has changed")
    check(session.end() == 0, "flint ends with 0")


def documents(launcher, origin):
    for path, code in [("/latin", "UNSUPPORTED"), ("/meta", "UNSUPPORTED"), ("/utf-16", "UNSUPPORTED"), ("/sandbox", "UNSUPPORTED"),
                       ("/trusted", "UNSUPPORTED"), ("/trusted-meta", "UNSUPPORTED"),
                       ("/huge", "RESOURCE_LIMIT"), ("/bomb", "RESOURCE_LIMIT"), ("/headers", "RESOURCE_LIMIT")]:
        session = Session(launcher, origin)
        answer = session.go(path)
        check(answer == code and session.state() == "Failed", f"navigate to {path} is {code}, and leaves Failed", answer)
        check(session.go("/")["status"] == 200, "from which a navigation goes on")
        session.end()
    for selector, code in [("#latin", "UNSUPPORTED"), ("#huge", "RESOURCE_LIMIT")]:
        session = Session(launcher, origin)
        answer = session.flint.ask("click", node=session.node(selector))
        check(answer == code and session.state() == "Failed", f"a click that leads to {selector[1:]} is {code}", answer)
        session.end()
    # A policy that comes once the page is there ends it.
    session = Session(launcher, origin)
    session.go("/")
    add = """() => document.head.insertAdjacentHTML('beforeend', '<meta http-equiv=Content-Security-Policy content=trusted-types>')"""
    answer = session.flint.ask("evaluate", source=add)
    check(answer == "UNSUPPORTED" and session.state() == "Failed", "a script that gives its page a policy that is not enforced ends it with UNSUPPORTED", answer)
    check(session.go("/")["status"] == 200, "from which a navigation goes on")
    session.go("/")
    session.flint.ask("evaluate", source=add.replace("() => ", "() => { setTimeout(() => ") + ") }")
    time.sleep(0.2)
    answer = session.flint.ask("query", selector="p")
    check(answer == "UNSUPPORTED" and session.state() == "Failed", "and so does one of a timer's, which the next command is told", answer)
    session.end()
    for method in ["reload", "back", "forward"]:
        session = Session(launcher, origin)
        kept = PAGES["/"]
        if method != "reload":
            session.go("/?")
        if method == "forward":
            session.flint.ask("back")
            PAGES["/?"] = PAGES["/latin"]
        else:
            PAGES["/"] = PAGES["/latin"]
        answer = session.flint.ask(method)
        PAGES["/"] = kept
        PAGES.pop("/?", None)
        check(answer == "UNSUPPORTED" and session.state() == "Failed", f"{method} to a document that is no longer UTF-8 is UNSUPPORTED", answer)
        session.end()


def flat_rows(png):
    """The color of each row of an RGBA8 PNG whose rows are of one color each, by the filter that says a pixel by the one before it."""
    at, data = 8, b""
    while at < len(png):
        length = int.from_bytes(png[at:at + 4], "big")
        if png[at + 4:at + 8] == b"IDAT":
            data += png[at + 8:at + 8 + length]
        at += 12 + length
    raw, stride = zlib.decompress(data), 1 + 4 * int.from_bytes(png[16:20], "big")
    rows = [raw[start:start + stride] for start in range(0, len(raw), stride)]
    return [row[1:5].hex() if row[0] == 1 and not any(row[5:]) else None for row in rows]


def pictures(launcher, origin):
    session = Session(launcher, origin)
    flint = session.flint
    flint.ask("viewport", width=1920, height=1080)
    session.go("/tall")
    for _ in range(2):
        whole = flint.ask("screenshot", fullPage=True)
        check(isinstance(whole, dict) and (whole["width"], whole["height"]) == (1920, 4096), "a page of 1920 x 4096 px has a whole picture", str(whole)[:80])
    check(flat_rows(base64.b64decode(whole["base64"])) == ["aabbccff"] * 4095 + ["112233ff"], "to its last row")
    session.go("/noise")
    check(flint.ask("screenshot", fullPage=True) == "RESOURCE_LIMIT", "a picture whose PNG is over 11 MiB is RESOURCE_LIMIT")
    small = flint.ask("viewport", width=640, height=480) and flint.ask("screenshot")
    check(isinstance(small, dict) and (small["width"], small["height"]) == (640, 480) and session.state() == "Ready", "and the page stays, whose viewport has one")
    session.end()


def crashes(launcher, origin):
    for method, params in [("query", {"selector": "p"}), ("queryAll", {"selector": "p"}), ("text", "#p"), ("attribute", "#p"), ("rect", "#p"), ("click", "#p"),
                           ("type", {"text": "x"}), ("key", {"key": "Tab"}), ("input", {"events": [{"type": "out"}]}), ("scroll", {"x": 0, "y": 0}), ("viewport", {"width": 640, "height": 480}),
                           ("evaluate", {"source": "() => 1"}), ("wait", {"selector": "p", "state": "attached"}), ("screenshot", {}), ("console", {})]:
        session = Session(launcher, origin)
        if isinstance(params, str):
            params = {"node": session.node(params), **({"name": "id"} if method == "attribute" else {})}
        worker = session.worker()
        # Stopped, it answers nothing until it is ended.
        os.kill(worker, signal.SIGSTOP)
        threading.Timer(0.1, os.kill, [worker, signal.SIGKILL]).start()
        began = time.monotonic()
        answer = session.flint.ask(method, **params)
        check(answer == "PROCESS_CRASH" and time.monotonic() - began < 2 and session.state() == "Failed", f"{method} of a page worker that ends is PROCESS_CRASH", answer)
        session.end()


def main():
    launcher = launcher_of(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in [parameters, documents, pictures, crashes]:
        if len(sys.argv) < 3 or part.__name__ in sys.argv[2:]:
            part(launcher, origin)
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
