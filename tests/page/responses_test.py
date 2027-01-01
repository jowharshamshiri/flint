"""The responses that a program asks for, through `flint run` (docs/specification.md §8.2, "Responses"; S03, F15).

    responses_test.py FLINT [PART...]

The site is served by this driver on loopback, which notes each request that it gets. Every line that flint writes, on both outputs, is
kept, and the secrets, each a marker of its own, are looked for in all of it, in what its base64 stands for too. FLINT is the launcher of a
flint_runtime folder; the parts are the functions of PARTS, all of them without one named.
"""

import base64
import binascii
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

MIB = 1 << 20
LIST = json.dumps({"items": ["é", "x" * 50]}).encode()
SECRETS = {name: f"sEcReT{number:02}{name}"
           for number, name in enumerate(["cookie", "session", "bearer", "token", "user", "password", "cookie2", "echo", "echo2", "grant", "info", "proxy", "proxies", "hop"])}
# What the response of /secrets has, in letters of any case, and what of it the program may have.
WITHHELD = [("SET-Cookie", f"session={SECRETS['session']}; HttpOnly"), ("sEt-cOOkie", f"other={SECRETS['cookie']}"), ("Set-Cookie2", SECRETS["cookie2"]),
            ("cookie", SECRETS["echo"]), ("Cookie2", SECRETS["echo2"]), ("AUTHORIZATION", SECRETS["grant"]), ("Authentication-Info", SECRETS["info"]),
            ("proxy-authenticate", SECRETS["proxy"]), ("Proxy-Authorization", SECRETS["proxies"]), ("PROXY-Anything", SECRETS["hop"])]
PAGE = """<!doctype html><title>Site</title><script src=/app.js></script><link rel=stylesheet href=/app.css><p id=p>text</p>
<button id=more onclick="load()">more</button><form id=form method=post action=/form><input name=word value="a b"></form>
<script>
const ask = (operation, more) => fetch('/graphql', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({operation}), ...more}).then(r => r.text());
const load = async () => { await ask('Viewer'); await ask('ItemList'); await ask('Ads'); document.title = 'loaded'; };
</script>"""
ASKED = []
RELEASED = threading.Event()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def answer(self, status, body=b"", kind="application/json", *headers):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        if kind:
            self.send_header("Content-Type", kind)
        if status != 204 and status != 304:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def serve(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        ASKED.append((self.command, self.path, dict(self.headers.items()), body))
        path = self.path.split("?")[0]
        if path in ("/", "/second", "/frame", "/form"):
            return self.answer(200, PAGE.encode(), "text/html; charset=utf-8")
        if path == "/frames":
            return self.answer(200, b"<!doctype html><iframe src=/frame></iframe>", "text/html")
        if path == "/app.js":
            return self.answer(200, b"window.app = 1;", "text/javascript")
        if path == "/app.css":
            return self.answer(200, b"p { color: red }", "text/css")
        if path == "/guarded":
            if "Authorization" not in self.headers:
                return self.answer(401, b"who", "text/plain", ("WWW-Authenticate", 'Basic realm="site"'))
            return self.answer(200, LIST)
        if path == "/graphql":
            return self.answer(200, b'{"data":"%s"}' % json.loads(body)["operation"].encode())
        if path == "/list":
            return self.answer(200, LIST, "application/json", ("X-Name", "caf\xe9"), ("X-Name", "two"))
        if path == "/moved":
            return self.answer(302, b"gone", "text/plain", ("Location", "/list"))
        if path == "/secrets":
            return self.answer(200, b"{}", "application/json", *WITHHELD, ("X-Kept", "yes"))
        if path == "/moved-secrets":
            return self.answer(307, b"", None, *WITHHELD, ("Location", "/secrets"))
        if path == "/page-secrets":
            return self.answer(200, PAGE.encode(), "text/html", *WITHHELD)
        if path == "/fails-secrets":
            self.send_response(200)
            for name, value in WITHHELD + [("Content-Length", "100")]:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(b"part")
            self.close_connection = True
            return None
        if path == "/big":
            size = int(self.path.split("?")[1])
            return self.answer(200, (bytes(range(256)) * (size // 256 + 1))[:size], "application/octet-stream")
        if path == "/cached":
            if self.headers.get("If-None-Match") == '"1"':
                return self.answer(304, b"", None, ("ETag", '"1"'))
            return self.answer(200, b"cached", "text/plain", ("ETag", '"1"'), ("Cache-Control", "no-cache"))
        if path == "/held":
            self.send_response(200)
            self.send_header("Content-Length", "10")
            self.end_headers()
            self.wfile.write(b"first")
            self.wfile.flush()
            RELEASED.wait(20)
            self.close_connection = True
            return None
        if path == "/slow":
            time.sleep(0.4)
            return self.answer(200, b"slow", "text/plain")
        if path == "/drop":
            self.close_connection = True
            return None
        if path == "/none":
            return self.answer(204, b"", None)
        return self.answer(404, b"no", "text/plain")

    do_GET = do_POST = do_HEAD = do_PUT = serve

    def log_message(self, *args):
        pass


class Other(http.server.BaseHTTPRequestHandler):
    """Another origin, whose answers scripts may read, or not."""

    def do_OPTIONS(self):
        ASKED.append(("OPTIONS", self.path, dict(self.headers.items()), b""))
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "PUT")
        self.end_headers()

    def do_PUT(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        ASKED.append((self.command, self.path, dict(self.headers.items()), body))
        self.send_response(200)
        if self.path != "/closed":
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", "5")
        self.end_headers()
        self.wfile.write(b"other")

    do_GET = do_PUT

    def log_message(self, *args):
        pass


class Session(Flint):
    """A session of which every line of both outputs is kept."""

    def __init__(self, launcher, origins, timeout=5000, more=None):
        self.folder = tempfile.TemporaryDirectory()
        config = os.path.join(self.folder.name, "flint.json")
        with open(config, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": origins, "timeoutMs": timeout, **(more or {})}, out)
        self.errors = open(os.path.join(self.folder.name, "errors"), "w+b")
        self.process = subprocess.Popen([launcher, "run", "--config", config], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors, env={})
        self.origin = origins[0]
        self.lines = []
        self.next = 0
        self.ready = json.loads(self.read())

    def read(self):
        self.lines.append(self.process.stdout.readline())
        return self.lines[-1]

    def raw(self, method, **params):
        self.next += 1
        self.process.stdin.write(json.dumps({"id": str(self.next), "method": method, "params": params}).encode() + b"\n")
        self.process.stdin.flush()
        return json.loads(self.read())

    def ask(self, method, **params):
        answer = self.raw(method, **params)
        return answer.get("result") if answer["ok"] else answer["error"]["code"]

    def go(self, path):
        return self.ask("navigate", url=self.origin + path)

    def collect(self, *filters):
        return self.ask("collect", filters=list(filters))

    def run(self, source, *args):
        return self.ask("evaluate", source=source, args=list(args))

    def take(self, timeout=0):
        """The next item, whole: with its body, whose parts are put together, in place of its base64."""
        answer = self.ask("take", timeoutMs=timeout)
        item = answer["item"]
        if item is None:
            return None
        item["lost"] = answer["lost"]
        item["parts"] = 1
        body = item.pop("base64")
        item["body"] = None if body is None else base64.b64decode(body, validate=True)
        more = item.pop("more")
        while more:
            rest = self.ask("take", timeoutMs=0)["item"]
            assert set(rest) == {"type", "base64", "more"} and rest["type"] == "rest", rest.keys()
            item["body"] += base64.b64decode(rest["base64"], validate=True)
            item["parts"] += 1
            more = rest["more"]
        sent = item["request"].pop("base64")
        item["request"]["body"] = None if sent is None else base64.b64decode(sent, validate=True)
        return item

    def all(self, timeout=0):
        items = []
        while (item := self.take(timeout)) is not None:
            items.append(item)
        return items

    def end(self):
        self.ask("close")
        self.process.wait(timeout=10)
        self.errors.seek(0)
        said = b"".join(self.lines) + self.errors.read()
        self.errors.close()
        self.folder.cleanup()
        return said


def unfolded(text):
    """A text with what each base64 in it stands for, and what stands in that."""
    out = [text]
    for found in re.findall(rb"[A-Za-z0-9+/_-]{12,}={0,2}", text):
        try:
            plain = base64.b64decode(found + b"=" * (-len(found) % 4), altchars=b"-_" if b"-" in found or b"_" in found else None)
        except binascii.Error:
            continue
        out.append(plain)
        out.append(b"".join(unfolded(plain)[1:]))
    return out


def paths(items):
    return [item["request"]["url"].split("/", 3)[3] for item in items]


def asked_for(launcher, origin, other):
    session = Session(launcher, [origin])
    check(session.collect({"name": "items", "url": origin + "/graphql", "methods": ["POST"], "requestBody": '"ItemList"'}) == {}, "collect is taken before there is a page")
    session.go("/")
    check(session.take() is None, "of a page's load nothing comes that was not asked for")
    session.ask("click", node=session.ask("query", selector="#more")["node"])
    item = session.take(3000)
    check(item is not None and (item["request"]["body"], item["body"]) == (b'{"operation":"ItemList"}', b'{"data":"ItemList"}'), "the one that was asked for comes after a click", item)
    check(item["type"] == "response" and item["filter"] == "items" and item["generation"] == "1" and item["kind"] == "fetch" and item["error"] is None and item["status"] == 200, "  with what it is", item)
    check(item["request"]["method"] == "POST" and item["request"]["url"] == origin + "/graphql" and item["request"]["type"] == "application/json" and item["request"]["size"] == 24, "  and its request", item["request"])
    check(item["size"] == 19 and {"name": "Content-Type", "value": "application/json"} in item["headers"], "  its size and its headers", item)
    session.ask("wait", selector="#p", state="attached")
    while session.ask("info")["state"] == "Ready" and session.run("() => document.title")["value"] != "loaded":
        time.sleep(0.02)
    check(session.take() is None, "and the page's other two do not")
    session.collect({"name": "a", "url": "*/graphql"}, {"name": "b"})
    session.run("async () => { await (await fetch('/list')).text(); await load(); await fetch('/list', {method: 'HEAD'}); await (await fetch('/none')).text(); }")
    items = session.all()
    check([(item["filter"], item["request"]["method"], item["status"]) for item in items] == [("b", "GET", 200)] + [("a", "POST", 200)] * 3 + [("b", "HEAD", 200), ("b", "GET", 204)],
          "each comes once, in order, by the first filter that it matches", [(item["filter"], item["request"]["url"]) for item in items])
    check(items[0]["body"] == LIST and [header["value"] for header in items[0]["headers"] if header["name"] == "X-Name"] == ["caf\xe9", "two"], "the body is whole, and each byte of a header a code point", items[0])
    check(items[0]["request"]["type"] is None and items[0]["request"]["body"] == b"" and items[4]["body"] == b"" and items[5]["error"] is None, "without a body there is none", items[0]["request"])
    session.collect({"name": "late"})
    session.run("async () => { const slow = fetch('/slow'); await (await fetch('/list')).text(); await (await slow).text(); }")
    check(paths(session.all()) == ["list", "slow"], "they come in the order of their last bytes")
    session.end()


def kinds(launcher, origin, other):
    session = Session(launcher, [origin, other])
    session.collect(*[{"name": kind, "kinds": [kind]} for kind in ["document", "script", "style", "image"]])
    session.go("/")
    items = session.all()
    check(sorted(item["kind"] + " " + path for item, path in zip(items, paths(items))) == ["document ", "script app.js", "style app.css"], "a filter's kinds are the request's", [(i["kind"], i["request"]["url"]) for i in items])
    document = next(item for item in items if item["kind"] == "document")
    check(document["generation"] is None and document["body"] == PAGE.encode() and document["filter"] == "document", "a document is one of them", document["generation"])
    session.ask("click", node=session.ask("query", selector="#more")["node"])
    check(session.take(200) is None, "fetches are not asked for then")
    session.run("() => { document.getElementById('form').submit(); }")
    posted = session.take(2000)
    check(posted and posted["request"]["method"] == "POST" and posted["request"]["body"] == b"word=a+b" and posted["request"]["type"] == "application/x-www-form-urlencoded", "a form's post is a document's request", posted and posted["request"])
    session.ask("wait", selector="#p", state="attached")
    session.all(200)
    session.collect({"name": "d", "kinds": ["document"]})
    session.go("/frames")
    items = session.all()
    check([(item["generation"] is None, path) for item, path in zip(items, paths(items))] == [(True, "frames"), (False, "frame")], "and so is a frame's document", [(i["generation"], i["request"]["url"]) for i in items])
    session.collect({"name": "f"})
    session.go("/")
    before = len(ASKED)
    session.run("async o => { await (await fetch(o + '/open', {method: 'PUT', body: 'x'})).text(); await fetch(o + '/closed').catch(() => 0); }", other)
    items = session.all(300)
    check([(item["request"]["method"], path, item["body"]) for item, path in zip(items, paths(items))] == [("PUT", "open", b"other"), ("GET", "closed", b"other")]
          and ASKED[before][0] == "OPTIONS", "a preflight does not come, and what scripts may not read does", [(i["request"]["method"], i["request"]["url"]) for i in items])
    session.end()


def ends(launcher, origin, other):
    session = Session(launcher, [origin])
    session.collect({"name": "f"})
    session.go("/")
    session.run("async () => { await (await fetch('/moved')).text(); }")
    items = session.all()
    check([(path, item["status"], item["body"], item["error"]) for item, path in zip(items, paths(items))] == [("moved", 302, None, None), ("list", 200, LIST, None)]
          and {"name": "Location", "value": "/list"} in items[0]["headers"], "a redirect comes by itself, without a body", [(i["request"]["url"], i["status"], i["error"]) for i in items])
    session.run("async () => { await fetch('/drop').catch(() => 0); await fetch('https://elsewhere.example/x').catch(() => 0); await fetch('/fails-secrets').then(r => r.text()).catch(() => 0); }")
    items = session.all()
    check([(item["status"], item["error"], item["body"]) for item in items] == [(None, "NETWORK_ERROR", b""), (None, "POLICY_DENIED", b""), (200, "NETWORK_ERROR", b"part")], "what fails comes too, as far as it came",
          [(item["status"], item["error"], item["body"]) for item in items])
    session.run("() => new Promise(done => { const x = new XMLHttpRequest(); x.onprogress = () => { x.abort(); done(); }; x.open('GET', '/held'); x.send(); })")
    item = session.take(2000)
    check(item and (item["error"], item["body"], item["size"]) == ("CANCELED", b"first", 5), "what the page gives up is CANCELED", item)
    session.run("() => { fetch('/held'); }")
    while ASKED[-1][1] != "/held":
        time.sleep(0.01)
    session.go("/second")
    item = session.take()
    check(item and item["error"] == "CANCELED" and item["generation"] == "1", "and what it leaves", item)
    session.run("async () => { for (let i = 0; i < 2; i++) await (await fetch('/cached')).text(); }")
    items = session.all()
    check([(item["status"], item["body"]) for item in items] == [(200, b"cached"), (304, b"")], "a 304 comes as it is", [(item["status"], item["body"]) for item in items])
    session.collect({"name": "d", "kinds": ["document"]})
    check(session.go("/drop") == "NETWORK_ERROR" and session.take()["error"] == "NETWORK_ERROR" and session.ask("info")["state"] == "Failed", "a document that failed comes, in Failed too")
    check(session.ask("navigate", url="https://elsewhere.example/") == "POLICY_DENIED" and session.take()["error"] == "POLICY_DENIED", "  and one that is not allowed")
    session.go("/moved")
    items = session.all()
    check([(path, item["status"], item["error"]) for item, path in zip(items, paths(items))] == [("moved", 302, None), ("list", 200, None)], "  and its redirects", [(i["request"]["url"], i["status"], i["error"]) for i in items])
    check(session.go("/none") == "NO_DOCUMENT" and (lambda i: (i["status"], i["error"]))(session.take()) == (204, None), "  and a 204")
    session.end()
    short = Session(launcher, [origin], timeout=600)
    short.collect({"name": "d", "kinds": ["document", "fetch"]})
    check(short.go("/held") == "TIMEOUT" and short.take()["error"] in ("TIMEOUT", "CANCELED"), "  and one that took too long")
    short.end()


def waits(launcher, origin, other):
    session = Session(launcher, [origin])
    began = time.monotonic()
    check(session.ask("take") == {"lost": 0, "item": None}, "take without a filter has nothing")
    session.collect({"name": "f"})
    check(session.ask("take", timeoutMs=3000) == {"lost": 0, "item": None} and time.monotonic() - began < 1, "  nor without a page, and does not wait")
    session.go("/")
    began = time.monotonic()
    check(session.ask("take", timeoutMs=300) == {"lost": 0, "item": None} and 0.3 <= time.monotonic() - began < 0.6, "take waits for its time and no longer", time.monotonic() - began)
    session.run("() => { setTimeout(() => fetch('/list'), 150); }")
    began = time.monotonic()
    check(session.take(4000)["body"] == LIST and time.monotonic() - began < 2, "  and ends once a response is there")
    session.run("() => { setTimeout(() => { location = '/second?on'; }, 50); setTimeout(() => 0, 1); }")
    session.collect({"name": "d", "kinds": ["document"]})
    item = session.take(4000)
    check(item and paths([item]) == ["second?on"], "  and follows where the page goes by itself", item and item["request"]["url"])
    # The page that is left has such an element too, and is there until the next one's worker has its document.
    until = time.monotonic() + 4
    while not session.ask("info")["url"].endswith("/second?on") and time.monotonic() < until:
        time.sleep(0.01)
    check(session.ask("wait", selector="#p", state="attached") != "TIMEOUT" and session.ask("info")["url"].endswith("/second?on"), "  whose document is there then")
    session.collect({"name": "f"})
    session.run("async () => { await (await fetch('/list')).text(); }")
    check(session.collect() == {} and session.ask("take") == {"lost": 0, "item": None}, "collect without filters drops what is kept")
    session.run("async () => { await (await fetch('/list')).text(); }")
    session.collect({"name": "g", "url": "nothing"})
    check(session.take() is None, "and nothing is kept while there are none")
    session.collect({"name": "f"})
    session.run("async () => { await (await fetch('/list')).text(); }")
    session.go("/second")
    session.go("/drop")
    check(session.ask("info")["state"] == "Failed" and session.take()["body"] == LIST, "what is kept outlives its page")
    pid = session.process.pid
    session.go("/")
    worker = next(int(row.split()[0]) for row in subprocess.run(["ps", "-o", "pid=,comm=", "--ppid", str(pid)], capture_output=True, text=True).stdout.splitlines() if "flint_worker" in row)
    threading.Timer(0.3, os.kill, (worker, 9)).start()
    check(session.ask("take", timeoutMs=4000) == "PROCESS_CRASH" and session.ask("info")["state"] == "Failed", "a page that breaks while take waits is told as of any command")
    session.end()


def refused(launcher, origin, other):
    session = Session(launcher, [origin])
    whole = {"name": "a", "url": "x" * 4096, "kinds": ["document", "script", "style", "image", "font", "fetch"], "methods": ["GET"] * 16, "requestBody": "y" * 256}
    check(session.ask("collect", filters=[whole] * 16) == {}, "collect takes as many filters, and as long, as there may be")
    for what, filters in [("a 17th filter", [whole] * 17), ("no name", [{}]), ("an empty name", [{"name": ""}]), ("another name", [{"name": "a b"}]), ("an empty url", [{"name": "a", "url": ""}]),
                          ("a longer url", [{"name": "a", "url": "x" * 4097}]), ("no kind", [{"name": "a", "kinds": []}]), ("an unknown kind", [{"name": "a", "kinds": ["websocket"]}]),
                          ("no method", [{"name": "a", "methods": []}]), ("17 methods", [{"name": "a", "methods": ["GET"] * 17}]), ("a method that is no string", [{"name": "a", "methods": [1]}]),
                          ("an empty requestBody", [{"name": "a", "requestBody": ""}]), ("a longer requestBody", [{"name": "a", "requestBody": "y" * 257}]), ("an unknown member", [{"name": "a", "status": 200}]),
                          ("a filter that is no object", ["a"]), ("filters that are no array", {"name": "a"})]:
        check(session.ask("collect", filters=filters) == "INVALID_REQUEST", f"collect refuses {what}")
    check(session.ask("collect") == "INVALID_REQUEST", "collect refuses to go without filters")
    for params in [{"timeoutMs": 60001}, {"timeoutMs": -1}, {"timeoutMs": "1"}, {"filter": "a"}]:
        check(session.ask("take", **params) == "INVALID_REQUEST", f"take refuses {params}")
    session.end()


def sizes(launcher, origin, other):
    session = Session(launcher, [origin], timeout=20000)
    session.collect({"name": "f"})
    session.go("/")
    wanted = {size: (bytes(range(256)) * (size // 256 + 1))[:size] for size in [0, 1, 2, 786431, 786432, 786433, 9 * MIB, 9 * MIB + 1, 15 * MIB]}
    for size, body in wanted.items():
        session.run("async n => { await (await fetch('/big?' + n)).arrayBuffer(); }", size)
        item = session.take()
        check(item["body"] == body and item["size"] == size and item["parts"] == (2 if size > 9 * MIB else 1) and max(map(len, session.lines)) <= 16 * MIB, f"a body of {size} bytes comes whole", (item["size"], item["parts"]))
        session.lines = session.lines[-1:] if size > MIB else session.lines
        if size == 9 * MIB + 1:
            session.go("/")
    for size in [MIB, MIB + 1]:
        session.run("async n => { await fetch('/none', {method: 'POST', body: 'x'.repeat(n)}); }", size)
        request = session.take()["request"]
        check(request["size"] == size and request["body"] == (b"x" * size if size == MIB else None), f"of a request's body of {size} bytes {'all' if size == MIB else 'none'} comes", request["size"])
    session.collect({"name": "f", "requestBody": "needle"})
    session.run("async () => { await fetch('/none', {method: 'POST', body: 'x'.repeat(2000000) + 'needle'}); await fetch('/none?' + 'x'.repeat(65536), {method: 'POST', body: 'needle'}); }")
    item = session.take()
    check(item["request"]["size"] == 2000006 and session.ask("take", timeoutMs=0) == {"lost": 1, "item": None}, "a long one is searched whole, and a request with a longer address is counted as lost")
    session.end()


def slow(launcher, origin, other):
    session = Session(launcher, [origin], timeout=20000)
    session.collect({"name": "f"})
    for _ in range(3):
        session.go("/second")
        session.run("async n => { for (let i = 0; i < 3; i++) await (await fetch('/big?' + n)).arrayBuffer(); await (await fetch('/list')).text(); }", 9 * MIB)
    session.ask("click", node=session.ask("query", selector="#more")["node"])
    check(session.ask("info")["state"] == "Ready", "a program that takes nothing holds up neither the page nor a command")
    session.ask("wait", selector="#p", state="visible")
    time.sleep(0.5)
    items = session.all()
    big = [item for item in items if item["size"] == 9 * MIB]
    small = [item for item in items if item["size"] != 9 * MIB]
    check(len(big) == 9 and [item["body"] is not None for item in big] == [True] * 7 + [False] * 2, "past 64 MiB a response comes without its body", [item["body"] is not None for item in big])
    check(len(small) == 6 and all(item["body"] for item in small) and all(item["lost"] == 0 for item in items), "  and smaller ones still with it", len(small))
    session.run("async n => { await (await fetch('/big?' + n)).arrayBuffer(); }", 9 * MIB)
    check(len(session.take()["body"]) == 9 * MIB, "  and there is room again for what was taken")
    session.end()


def secrets(launcher, origin, other):
    session = Session(launcher, [origin, other])
    session.collect({"name": "all", "kinds": ["document", "fetch", "script", "style"]})
    session.go("/page-secrets")
    before = len(ASKED)
    session.run("""async s => {
        const headers = {Authorization: 'Bearer ' + s.bearer, 'X-Token': s.token};
        await fetch('/secrets', {headers});
        await fetch('/moved-secrets', {headers, method: 'POST', body: 'b'});
        await fetch('/fails-secrets', {headers}).then(r => r.text()).catch(() => 0);
        for (const path of ['/guarded', '/drop']) await new Promise(done => {
            const x = new XMLHttpRequest(); x.onloadend = done; x.open('GET', path, true, s.user, s.password); x.send(); });
    }""", {name: SECRETS[name] for name in ["bearer", "token", "user", "password"]})
    got = [(path, {name.lower(): value for name, value in headers.items()}) for _, path, headers, _ in ASKED[before:]]
    basic = base64.b64encode(f"{SECRETS['user']}:{SECRETS['password']}".encode()).decode()
    check(any(SECRETS["session"] in headers.get("cookie", "") and SECRETS["cookie"] in headers.get("cookie", "") for _, headers in got), "the server got both cookies")
    check(any(headers.get("authorization") == "Bearer " + SECRETS["bearer"] and headers.get("x-token") == SECRETS["token"] for _, headers in got), "  and the page's Authorization and its own header")
    check(any(headers.get("authorization") == "Basic " + basic for path, headers in got if path == "/guarded"), "  and the name and password of an address", got[-3:])
    session.run("() => { document.getElementById('form').submit(); }")
    session.ask("navigate", url=origin.replace("//", f"//{SECRETS['user']}:{SECRETS['password']}@") + "/")
    session.go("/page-secrets")
    items = session.all(300)
    seen = paths(items)
    check({"page-secrets", "secrets", "moved-secrets", "fails-secrets", "guarded", "drop", "form"} <= set(seen), "the program got each of their responses", seen)
    kept = next(item for item in items if item["request"]["url"].endswith("/secrets"))["headers"]
    check({"name": "X-Kept", "value": "yes"} in kept and not {header["name"].lower() for header in kept} & {name.lower() for name, _ in WITHHELD}, "  with the headers that are no secret", kept)
    session.ask("console")
    session.ask("info")
    said = b"\n".join(unfolded(session.end()))
    check(b"application/json" in said and b'{"items"' in said, "what flint said was searched, and what its base64 stands for")
    for name, secret in SECRETS.items():
        check(secret.encode() not in said, f"no {name} is in anything that flint said")


PARTS = {part.__name__: part for part in [secrets, asked_for, kinds, ends, waits, refused, sizes, slow]}


def main():
    servers = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) for handler in (Handler, Other)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    origin, other = [f"http://127.0.0.1:{server.server_port}" for server in servers]
    for name in sys.argv[2:] or PARTS:
        print(f"# {name}")
        PARTS[name](launcher_of(sys.argv[1]), origin, other)
    RELEASED.set()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
