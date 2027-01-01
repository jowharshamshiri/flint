"""The commands that read a page, through `flint run` (docs/specification.md §8.2, F15).

    commands_test.py FLINT

Each command's success is checked, and each of its error codes. The pages are served by this driver on loopback. FLINT is the
launcher of a flint_runtime folder.
"""

import base64
import http.server
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

FAILURES = []


def check(condition, what, seen=None):
    print(("ok   " if condition else "FAIL ") + what + ("" if condition or seen is None else f": {seen}"))
    if not condition:
        FAILURES.append(what)


STYLE = "<style>body{margin:0} #box{position:absolute;left:10px;top:20px;width:100px;height:50.5px;background:#f00}</style>"
PAGES = {
    "/": STYLE + """<title>One</title><div id=box class="a b" data-x="v&amp;w">Hello <b>you</b></div>
<p class=many>1<p class=many>2<div id=gone hidden>none</div><div id=ghost style="visibility:hidden">ghost</div>
<div id=turned style="position:absolute;left:200px;top:200px;width:100px;height:20px;transform:rotate(90deg)"></div>
<script>console.log('first', 1); console.warn('careful'); console.error('bad'); console.info('i'); console.debug('d');
setTimeout(() => { const e = document.createElement('i'); e.id = 'late'; e.textContent = 'late'; document.body.append(e); }, 200);
setTimeout(() => { document.querySelector('#box').style.display = 'none'; }, 400);</script>""",
    "/two": "<title>Two</title><p id=box>two</p><script>console.log('second')</script>",
    "/many": "<p>" + "<i></i>" * 1001,
    "/exact": "<p>" + "<i></i>" * 1000,
    "/shadow": """<style>body{margin:0} button{width:10px}</style><b id=plain></b><div id=open><i class=x>light</i></div><div id=closed></div><div id=later></div><script>
const grow = (host, mode, markup) => { const root = host.attachShadow({ mode }); root.innerHTML = markup; return root; };
const own = grow(document.querySelector('#open'), 'open', '<style>button{position:absolute;left:30px;top:40px;width:50px;height:20px}</style><button class=x>in</button><input id=field style="position:absolute;left:100px;top:40px;width:150px;height:20px;border:0;padding:0;background:#ff0;color:#000;font:16px sans-serif"><select id=choice style="position:absolute;left:300px;top:40px"><option>short<option>much longer than that</select><div id=inner></div><slot></slot>');
own.querySelector('button').onclick = e => { document.title = 'clicked ' + e.composedPath().length + e.isTrusted; };
grow(own.querySelector('#inner'), 'closed', '<p class=x>deep</p>'); grow(document.querySelector('#closed'), 'closed', '<p class=x>shut</p>');
setTimeout(() => grow(document.querySelector('#later'), 'open', '<p class=x>late</p>'), 200);</script>""",
    "/tall": "<body style='margin:0'><div style='height:2000px;background:#0f0'></div>",
    "/taller": "<body style='margin:0'><div style='height:4097px'></div>",
}


def first_rows(shot, count):
    """The first rows of a picture, each as the bytes of its pixels: four a pixel (PNG §9, the filters)."""
    png, at, data = base64.b64decode(shot["base64"]), 8, b""
    while at < len(png):
        length = int.from_bytes(png[at:at + 4], "big")
        if png[at + 4:at + 8] == b"IDAT":
            data += png[at + 8:at + 8 + length]
        at += 12 + length
    stride = 4 * shot["width"]
    raw = zlib.decompressobj().decompress(data, count * (stride + 1))
    rows, above = [], bytes(stride)
    for start in range(0, len(raw), stride + 1):
        kind, row = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        for i in range(stride if kind else 0):
            left, up, corner = (row[i - 4], above[i], above[i - 4]) if i >= 4 else (0, above[i], 0)
            guess = left + up - corner
            nearest = min((abs(guess - left), 0, left), (abs(guess - up), 1, up), (abs(guess - corner), 2, corner))[2]
            row[i] = (row[i] + [0, left, up, (left + up) // 2, nearest][kind]) & 255
        rows.append(bytes(row))
        above = row
    return rows


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path)
        data = ("<!doctype html>" + (body or "none")).encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class Flint:
    def __init__(self, launcher, origins, folder, timeout=5000, more=None):
        config = os.path.join(folder, "flint.json")
        with open(config, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": origins, "timeoutMs": timeout, **(more or {})}, out)
        self.process = subprocess.Popen([launcher, "run", "--config", config], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={})
        self.ready = json.loads(self.process.stdout.readline())
        self.next = 0
        # The last answer, whole.
        self.last = None

    def ask(self, method, **params):
        self.next += 1
        self.process.stdin.write(json.dumps({"id": str(self.next), "method": method, "params": params}).encode() + b"\n")
        self.process.stdin.flush()
        answer = json.loads(self.process.stdout.readline())
        assert answer["id"] == str(self.next), answer
        self.last = answer
        return answer.get("result") if answer["ok"] else answer["error"]["code"]

    def close(self):
        self.ask("close")
        return self.process.wait(timeout=10)


def commands(flint, origin):
    for method, params in [("query", {"selector": "p"}), ("queryAll", {"selector": "p"}), ("evaluate", {"source": "() => 1"}),
                           ("wait", {"selector": "p", "state": "attached"}), ("screenshot", {}), ("console", {}),
                           ("text", {"node": {"generation": "1", "nodeId": "1"}})]:
        check(flint.ask(method, **params) == "NO_DOCUMENT", f"{method} without a document is NO_DOCUMENT")

    flint.ask("navigate", url=origin + "/")
    box = flint.ask("query", selector="#box")["node"]
    check(box["generation"] == "1", "query gives a handle of the document's generation", box)
    check(flint.ask("query", selector="#none") == {"node": None}, "query gives null where nothing matches")
    check(flint.ask("query", selector="p[") == "INVALID_SELECTOR", "query refuses a selector that does not parse")
    many = flint.ask("queryAll", selector=".many")["nodes"]
    check(len(many) == 2 and [flint.ask("text", node=n)["text"].strip() for n in many] == ["1", "2"],
          "queryAll gives every match in document order")
    check(flint.ask("queryAll", selector="#none") == {"nodes": []}, "queryAll gives an empty list where nothing matches")
    check(flint.ask("queryAll", selector="::x(") == "INVALID_SELECTOR", "queryAll refuses a selector that does not parse")

    check(flint.ask("text", node=box) == {"text": "Hello you"}, "text is the textContent")
    check(flint.ask("attribute", node=box, name="data-x") == {"value": "v&w"}, "attribute gives the value")
    check(flint.ask("attribute", node=box, name="CLASS") == {"value": "a b"}, "an HTML attribute's name is of any case")
    check(flint.ask("attribute", node=box, name="none") == {"value": None}, "attribute gives null for one that is absent")
    rect = flint.ask("rect", node=box)
    check(rect == {"rect": {"x": 10, "y": 20, "width": 100, "height": 50.5}}, "rect is the bounding rectangle", rect)
    turned = flint.ask("rect", node=flint.ask("query", selector="#turned")["node"])
    check(turned == {"rect": {"x": 240, "y": 160, "width": 20, "height": 100}}, "rect goes through transforms", turned)
    gone = flint.ask("query", selector="#gone")["node"]
    check(flint.ask("rect", node=gone) == {"rect": None}, "rect is null for an element without a box")
    unknown = {"generation": "1", "nodeId": "99999"}
    for method, more in [("text", {}), ("rect", {}), ("attribute", {"name": "id"})]:
        check(flint.ask(method, node=unknown, **more) == "STALE_NODE", f"{method} of a node that never was is STALE_NODE")

    late = flint.ask("wait", selector="#late", state="attached")
    check(isinstance(late, dict) and late["node"], "wait ends once the element is attached", late)
    check(flint.ask("wait", selector="#late", state="visible") == late, "wait for an element that is visible gives it")
    hidden = flint.ask("wait", selector="#box", state="hidden")
    check(hidden == {"node": box}, "wait for hidden ends once the element has no box", hidden)
    check(flint.ask("wait", selector="#none", state="hidden") == {"node": None}, "an element that is not there is hidden")
    check(flint.ask("wait", selector="p[", state="hidden") == "INVALID_SELECTOR", "wait refuses a selector that does not parse")
    for selector in ["#gone", "#ghost"]:
        began = time.monotonic()
        answer = flint.ask("wait", selector=selector, state="visible", timeoutMs=300)
        took = time.monotonic() - began
        check(answer == "TIMEOUT" and 0.3 <= took <= 0.55, f"wait for {selector} to be visible ends in time", (answer, took))
    check(flint.ask("info")["state"] == "Ready", "a wait that fails leaves the page as it is")

    values = [
        ("() => ({a: [1, 2.5, -0, 'x', null, true], b: {c: 'é😀\\n'}})", [], {"a": [1, 2.5, 0, "x", None, True], "b": {"c": "é😀\n"}}),
        ("(a, b) => a.n + b", [{"n": 2}, 3], 5),
        ("() => undefined", [], None),
        ("() => ({u: undefined, v: [undefined]})", [], {"v": [None]}),
        ("async () => { await new Promise(r => setTimeout(r, 50)); return document.title; }", [], "One"),
        ("function () { return new Date(0); }", [], "1970-01-01T00:00:00.000Z"),
        ("() => { const o = {}; return [o, o]; } // the same object twice is no cycle", [], [{}, {}]),
    ]
    for source, args, value in values:
        answer = flint.ask("evaluate", source=source, args=args)
        check(answer == {"value": value}, f"evaluate {source[:40]!r}", answer)
    refused = [
        ("() => { throw new Error('no'); }", "JS_EXCEPTION"),
        ("async () => { throw 1; }", "JS_EXCEPTION"),
        ("1", "JS_EXCEPTION"),
        ("() => {", "JS_EXCEPTION"),
        ("() => { const o = {}; o.o = o; return o; }", "SERIALIZATION"),
        ("() => [() => 1]", "SERIALIZATION"),
        ("() => ({s: Symbol('s')})", "SERIALIZATION"),
        ("() => NaN", "SERIALIZATION"),
        ("() => [1 / 0]", "SERIALIZATION"),
        ("() => 1n", "SERIALIZATION"),
        ("() => 'x'.repeat(1100000)", "RESOURCE_LIMIT"),
    ]
    for source, expected in refused:
        answer = flint.ask("evaluate", source=source)
        check(answer == expected, f"evaluate {source[:40]!r} is {expected}", str(answer)[:80])
    check(flint.ask("info")["state"] == "Ready", "a function that throws leaves the page as it is")

    entries = flint.ask("console")["entries"]
    check([(e["severity"], e["message"]) for e in entries] == [("log", "first 1"), ("warn", "careful"), ("error", "bad"),
                                                              ("info", "i"), ("debug", "d")], "console gives what the page wrote", entries)

    flint.ask("navigate", url=origin + "/two")
    for method, more in [("text", {}), ("rect", {}), ("attribute", {"name": "id"})]:
        check(flint.ask(method, node=box, **more) == "STALE_NODE", f"{method} of the last document's node is STALE_NODE")
    entries = flint.ask("console")["entries"]
    check([e["message"] for e in entries][-2:] == ["d", "second"] and [e["generation"] for e in entries][-2:] == ["1", "2"]
          and [int(e["sequence"]) for e in entries] == list(range(1, 7)), "the console's ring outlives a document", entries)

    flint.ask("navigate", url=origin + "/shadow")
    texts = lambda **params: [flint.ask("text", node=n)["text"] for n in flint.ask("queryAll", selector=".x", **params)["nodes"]]
    hosts = {name: flint.ask("query", selector="#" + name)["node"] for name in ["open", "closed", "later", "plain"]}
    check(texts() == ["light"], "a selector sees nothing of a shadow tree")
    check(texts(within=hosts["open"]) == ["in"] and texts(within=hosts["closed"]) == ["shut"], "within a host a selector sees its shadow tree, open or closed")
    inner = flint.ask("query", selector="#inner", within=hosts["open"])["node"]
    check(texts(within=inner) == ["deep"], "a host in a shadow tree can be looked within")
    for method in ["query", "queryAll"]:
        check(flint.ask(method, selector=".x", within=hosts["plain"]) == "INVALID_REQUEST", f"{method} within a node that is no host is INVALID_REQUEST")
        check(flint.ask(method, selector=".x", within=box) == "STALE_NODE", f"{method} within a node of the last document is STALE_NODE")
        check(flint.ask(method, selector="p[", within=hosts["open"]) == "INVALID_SELECTOR", f"{method} within a host refuses a selector that does not parse")
    late = flint.ask("wait", selector=".x", within=hosts["later"], state="visible")
    check(isinstance(late, dict) and flint.ask("text", node=late["node"]) == {"text": "late"}, "wait within a host lets it make its shadow tree first", late)
    field = flint.ask("query", selector="#field", within=hosts["open"])["node"]
    check(flint.ask("rect", node=field) == {"rect": {"x": 100, "y": 40, "width": 150, "height": 20}}, "a field in a shadow tree has its place")
    width = flint.ask("rect", node=flint.ask("query", selector="#choice", within=hosts["open"])["node"])["rect"]["width"]
    check(width > 100, "a select in a shadow tree is as wide as its options", width)
    empty = flint.ask("screenshot")
    flint.ask("click", node=field)
    check(flint.ask("type", text="typed") == {}, "a click gives a field in a shadow tree the focus, and text goes there")
    value = flint.ask("evaluate", source="() => document.querySelector('#open').shadowRoot.querySelector('#field').value")
    check(value == {"value": "typed"}, "the field has the text", value)
    flint.ask("evaluate", source="() => document.querySelector('#open').shadowRoot.activeElement.blur()")
    dark = lambda shot: sum(1 for row in first_rows(shot, 60)[40:] for x in range(100, 250) if max(row[4 * x:4 * x + 3]) < 100)
    drawn = flint.ask("screenshot")
    check(dark(empty) == 0 and dark(drawn) > 30, "the picture shows the text that was typed", (dark(empty), dark(drawn)))
    heights = flint.ask("evaluate", source="() => { const h = document.body.appendChild(document.createElement('div')); h.textContent = 'x'; const before = h.offsetHeight > 0; "
                        "const root = h.attachShadow({ mode: 'open', slotAssignment: 'manual' }); const bare = h.offsetHeight; const slot = root.appendChild(document.createElement('slot')); "
                        "const empty = h.offsetHeight; slot.assign(h.firstChild); return [before, bare, empty, h.offsetHeight > 0]; }")
    check(heights == {"value": [True, 0, 0, True]}, "what a host has is shown where its slots take it", heights)
    button = flint.ask("query", selector="button", within=hosts["open"])["node"]
    check(flint.ask("rect", node=button) == {"rect": {"x": 30, "y": 40, "width": 50, "height": 20}}, "what a shadow tree's sheet styles is laid out so", flint.ask("rect", node=button))
    flint.ask("click", node=button)
    title = flint.ask("evaluate", source="() => document.title")
    check(title == {"value": "clicked 7true"}, "a click reaches a button in a shadow tree", title)
    # What is under the pointer is in the host's shadow tree, or is what a slot of the element shows, and so in both.
    flint.ask("evaluate", source="() => { const h = document.body.appendChild(document.createElement('div')); h.id = 'whole'; h.style = 'position:absolute;left:600px;top:0;width:100px;height:100px'; h.textContent = ''; "
                        "const light = h.appendChild(document.createElement('b')); light.id = 'light'; light.style = 'display:block;height:50px'; "
                        "const root = h.attachShadow({ mode: 'open' }); root.innerHTML = '<div id=around><slot></slot></div><div id=rest style=\"height:50px\"></div>'; window.heard = []; "
                        "for (const e of [h, root.firstChild]) e.addEventListener('click', e => heard.push(e.currentTarget.id)); }")
    whole = flint.ask("query", selector="#whole")["node"]
    around = flint.ask("query", selector="#around", within=whole)["node"]
    for node, what in [(whole, "a host is clicked where its shadow tree has something"), (around, "an element is clicked where a slot in it shows something")]:
        done = flint.ask("click", node=node)
        check(done == {}, what, done)
    heard = flint.ask("evaluate", source="() => heard.join()")
    check(heard == {"value": "whole,around,whole"}, "each click is heard where it was", heard)
    points = flint.ask("evaluate", source="() => { const h = document.querySelector('#whole'), light = h.firstChild, r = h.shadowRoot, n = e => e && (e.id || e.localName), all = (of, y) => of.elementsFromPoint(650, y).map(n).join(); "
                       "return [n(document.elementFromPoint(650, 20)), n(r.elementFromPoint(650, 20)), n(document.elementFromPoint(650, 80)), n(r.elementFromPoint(650, 80)), all(document, 20), all(r, 20), "
                       "r.elementFromPoint(-1, 1), (() => { r.innerHTML = '<slot id=own>its own</slot>'; h.textContent = ''; const seen = [n(document.elementFromPoint(605, 5)), n(r.elementFromPoint(605, 5))]; r.innerHTML = '<slot></slot>'; h.textContent = 'text'; seen.push(n(r.elementFromPoint(605, 5))); h.replaceChildren(light); return seen.join(); })(), n(document.createElement('div').attachShadow({ mode: 'open' }).elementFromPoint(650, 20))]; }")
    check(points == {"value": ["light", "light", "whole", "rest", "light,whole,open,body,html", "light,around,whole,open,body,html", None, "whole,own,whole", "light"]}, "a shadow root says what is at a point as its tree sees it", points)

    flint.ask("navigate", url=origin + "/many")
    check(flint.ask("queryAll", selector="i") == "RESOURCE_LIMIT", "queryAll of 1001 nodes is RESOURCE_LIMIT")
    flint.ask("navigate", url=origin + "/exact")
    check(len(flint.ask("queryAll", selector="i")["nodes"]) == 1000, "queryAll gives 1000 nodes")

    flint.ask("navigate", url=origin + "/tall")
    for full, height in [(False, 720), (True, 2000)]:
        shot = flint.ask("screenshot", fullPage=full)
        png = base64.b64decode(shot["base64"])
        size = struct.unpack(">II", png[16:24])
        check(png[:8] == b"\x89PNG\r\n\x1a\n" and size == (1280, height) == (shot["width"], shot["height"]),
              f"a screenshot is a PNG of 1280 x {height}", size)
    flint.ask("navigate", url=origin + "/taller")
    check(flint.ask("screenshot", fullPage=True) == "RESOURCE_LIMIT", "a page taller than 4096 px has no whole picture")
    check(isinstance(flint.ask("screenshot"), dict), "but its viewport has")

    began = time.monotonic()
    answer = flint.ask("evaluate", source="() => new Promise(() => {})")
    took = time.monotonic() - began
    check(answer == "TIMEOUT" and 5 <= took <= 5.25, "a promise that never settles ends the command by its timeout", (answer, took))
    check(flint.ask("info")["state"] == "Failed", "and leaves the session Failed")
    check(flint.ask("navigate", url=origin + "/two")["status"] == 200, "from which a navigation goes on")
    answer = flint.ask("evaluate", source="() => { for (;;) {} }")
    check(answer == "RESOURCE_LIMIT" and flint.ask("info")["state"] == "Failed", "a script without an end is stopped", answer)


def launcher_of(given):
    """The launcher that an argument names, or the folder that holds it."""
    path = os.path.abspath(given)
    return os.path.join(path, "flint") if os.path.isdir(path) else path


def main():
    launcher = launcher_of(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, [origin], folder)
        commands(flint, origin)
        check(flint.close() == 0, "close ends flint with 0")
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
