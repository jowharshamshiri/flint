"""A host that shows a page, through `flint run --view` (docs/specification.md §8.4, T10): what it gets of the page, and what the page gets of its
user. The host here is this driver, which has the two streams and nothing else of Flint's.

    view_test.py FLINT [PART...]
"""

import base64
import http.server
import json
import os
import select
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, check, launcher_of  # noqa: E402

# Descriptors 3 and 4 are for what is started: were they free, Python would put the pipe there that it learns of a failed start by.
while os.open(os.devnull, os.O_RDONLY) < 5:
    pass

PAGES = {
    "/form": """<!doctype html><title>Sign in</title><style>body { margin: 0; font: 20px/30px monospace } input, select { position: absolute; left: 10px; width: 200px; height: 30px; border: 0; padding: 0; margin: 0; font: inherit; background: #eee; outline: 0 }</style>
<input id=i style="top: 10px"><select style="top: 60px"><option>one<option>two</select><div style="position: absolute; top: 200px; width: 50px; height: 50px; background: #00f; cursor: crosshair" onclick="document.title = 'Clicked'; style.background = '#0f0'"></div>""",
    "/keys": """<!doctype html><title>Keys</title><style>body { margin: 0 } div { height: 2000px }</style><input id=a><button id=b onclick="said.push('click')">b</button><div id=d></div><script>window.said = [];
addEventListener('keydown', e => { if (e.key === 'F2') e.preventDefault(); }); for (const at of [window, a, b]) for (const type of ['focus', 'blur']) at.addEventListener(type, e => { if (e.target === at) said.push([type, at.id ?? 'window']) });</script>""",
    "/copies": """<!doctype html><title>Copies</title><style>body { margin: 0 } input { position: absolute; left: 0; top: 0; width: 200px; height: 30px }</style><input id=i name=pin class=field><div id=log style="position: absolute; top: 50px"></div>
<script>window.seen = []; i.addEventListener('input', () => { i.setAttribute('value', i.value); i.dataset.held = i.value; i.title = i.value; if (i.value === 'heron77') log.dataset.signed = 'in'; });
i.addEventListener('input', () => console.log('typed ' + i.value.length)); document.addEventListener('mousemove', e => seen.push(e.buttons)); document.addEventListener('keyup', e => seen.push(e.key));</script>""",
    "/hops": "<!doctype html><title>Hops</title><script>const size = new URL(location).searchParams.get('size') ?? 3000; function hop(n) { for (let i = 0; i < 25; i++) history.replaceState(0, '', '/hops?' + 'x'.repeat(Number(size)) + n++); if (n < 2000) setTimeout(hop, 0, n); else document.title = 'Landed'; }</script><body onclick='hop(0)' style='height: 300px'>",
    "/away": "<!doctype html><title>Away</title><body style='margin: 0; height: 300px' onclick=\"location = 'https://accounts.example/sign-in?user=1'\">",
    "/by-login": "<!doctype html><title>By login</title><body style='margin: 0; height: 300px' onclick=\"location = '/login'\">",
    "/forbids": "<!doctype html><title>Forbids</title><body style='margin: 0'><form action=/login><button style='position: absolute; left: 0; top: 0; width: 100px; height: 100px'>go</button></form>",
    "/heavy": "<!doctype html><title>Heavy</title><body onclick='let all = []; for (;;) all.push(new Array(1e6).fill(1))' style='height: 300px'>",
    "/carets": """<!doctype html><title>Carets</title><style>body { margin: 0; height: 2000px } input { font: 20px/30px monospace; width: 200px; height: 30px; border: 0; padding: 0; margin: 0 }</style>
<input id=a style="position: absolute; left: 10px; top: 20px"><input id=b readonly value=fixed style="position: absolute; left: 10px; top: 60px">
<iframe style="position: absolute; left: 50px; top: 100px; width: 250px; height: 60px; border: 2px solid" srcdoc="<style>body { margin: 0 } input { font: 20px/30px monospace; width: 200px; height: 30px; border: 0; padding: 0; margin: 0 }</style><input value=abc style='position: absolute; left: 5px; top: 7px'>"></iframe>""",
    # Asks before it is left, in the way that `how` says, and counts how often it was told of it.
    "/unsaved": """<!doctype html><title>Unsaved</title><style>body { margin: 0 } a { position: absolute; left: 0; top: 0; width: 100px; height: 50px } p { position: absolute; top: 100px }</style><a href=/next>on</a><p>text</p><script>
const how = new URL(location).searchParams.get('how'); const told = () => localStorage.told = Number(localStorage.told ?? 0) + 1;
if (how === 'frame') document.body.append(Object.assign(document.createElement('iframe'), { srcdoc: '<script>onbeforeunload = e => e.preventDefault()</' + 'script>', style: 'position: absolute; top: 200px' }));
addEventListener('beforeunload', e => { told(); window.kind = [e.constructor.name, e.cancelable, e.returnValue]; if (how === 'prevent' || how === 'frame') e.preventDefault(); if (how === 'text') e.returnValue = 'Really?'; if (how === 'empty') e.returnValue = ''; location = '/form'; });
if (how === 'handler') onbeforeunload = () => 'words of the page';</script>""",
    "/asks": """<!doctype html><title>Asks</title><body style="margin: 0"><div id=d style="height: 100px">d</div><script>window.said = []; d.onclick = () => said.push(['start'], alert('one\\r\\ntwo'), confirm('sure?'), prompt('who?', 'me'));</script>""",
    # Signs in as sites do: by script and by a form, to an address that sends what it got on to another.
    "/signs": """<!doctype html><title>Signs</title><style>body { margin: 0 } input, button { position: absolute; left: 0; width: 200px; height: 30px } button { top: 40px }</style>
<form id=f method=post action=/passes-on><input id=i name=pin><button id=b type=button>go</button></form><script>const send = to => fetch(to, { method: 'POST', body: i.value || 'nothing' }).then(r => r.text());
const think = () => { const end = performance.now() + 200; while (performance.now() < end); };
b.onclick = () => { think(); send('/echo'); send('/passes-on').then(() => { window.passed = true; }); new Image().src = '/seen?' + i.value; }; f.onsubmit = think;
i.onkeydown = e => { if (e.key == 'Escape') { think(); history.pushState(0, '', '/signs?' + i.value); location.reload(); } };</script>""",
    # Asks its user as the parser puts an element in, which stands still meanwhile.
    "/parses": """<!doctype html><title>Parses</title><script>window.said = []; customElements.define('x-ask', class extends HTMLElement { connectedCallback() { said.push('in', confirm('go on?')); } });
</script><x-ask>a</x-ask><p id=after>after</p><script>said.push(document.querySelectorAll('x-ask').length)</script><x-ask>b</x-ask><p id=last>last</p>""",
    # Writes down each event that a hand makes, with what script can tell of it.
    "/hears": """<!doctype html><title>Hears</title><style>* { font: 20px/30px monospace; padding: 0; margin: 0; border: 0 } input, select, #d { position: absolute; left: 0; width: 200px; height: 30px } #d { top: 100px; height: 60px; overflow: auto }</style>
<body style="height: 3000px"><input id=i style="top: 0"><select id=s style="top: 40px"><option>one<option>two</select><div id=d><div style="height: 300px">text to select</div></div><script>window.heard = [];
for (const type of 'pointerover pointerenter pointerout pointerleave pointermove pointerdown pointerup mouseover mouseout mousemove mousedown mouseup click dblclick auxclick contextmenu wheel scroll keydown keypress keyup beforeinput input change focus blur select copy cut paste selectionchange'.split(' '))
  addEventListener(type, e => heard.push([type, e.constructor.name, e.target.id ?? e.target.nodeName, e.isTrusted, e.bubbles, e.cancelable, ...'clientX clientY button buttons detail deltaX deltaY key code repeat shiftKey ctrlKey altKey metaKey inputType data pointerId pointerType'.split(' ').map(name => e[name] ?? null),
    e.clipboardData?.getData('text') ?? null, navigator.userActivation?.isActive ?? null]), true);</script>""",
    "/next": "<!doctype html><title>Next</title><script>window.first = [innerWidth, innerHeight, devicePixelRatio]</script><body style='background: #0a0'>",
    "/long": "<!doctype html><title>" + "x" * 1023 + "\U0001f600 and more</title><p>long",
    "/busy": "<!doctype html><title>Busy</title><body style='margin: 0'><div id=d style='height: 2000px'></div><script>let n = 0; (function step() { d.style.background = `rgb(${++n % 256}, 0, 0)`; requestAnimationFrame(step); })()</script>",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/never"):
            time.sleep(8)
        # Where a site sends its visitors to sign in: by way of its own address to another origin.
        if self.path.split("?")[0] == "/login":
            self.send_response(302)
            self.send_header("Location", "https://accounts.example/sign-in?user=1")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/cut":
            self.close_connection = True
            return
        body = PAGES.get(self.path.split("?")[0], "").encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if self.path == "/forbids":
            self.send_header("Content-Security-Policy", "form-action 'self'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except ConnectionError:
            # Who asked was ended meanwhile.
            self.close_connection = True

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/passes-on":
            time.sleep(0.8)
        self.send_response(307 if self.path == "/passes-on" else 200)
        if self.path == "/passes-on":
            self.send_header("Location", "/echo?again")
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def pixels_of(png):
    """The rows of a PNG of 8 bits a channel, as RGBA."""
    at, data = 8, b""
    while at < len(png):
        length, kind = struct.unpack(">I4s", png[at:at + 8])
        part = png[at + 8:at + 8 + length]
        if kind == b"IHDR":
            width, height, _, color = struct.unpack(">IIBB", part[:10])
        elif kind == b"IDAT":
            data += part
        at += 12 + length
    size = {2: 3, 6: 4}[color]
    data, row, out = zlib.decompress(data), bytearray(width * size), bytearray()
    for y in range(height):
        start = y * (width * size + 1)
        how, line = data[start], bytearray(data[start + 1:start + 1 + width * size])
        for x in range(len(line)):
            left, up, corner = line[x - size] if x >= size else 0, row[x], row[x - size] if x >= size else 0
            if how == 1:
                line[x] = (line[x] + left) & 255
            elif how == 2:
                line[x] = (line[x] + up) & 255
            elif how == 3:
                line[x] = (line[x] + (left + up) // 2) & 255
            elif how == 4:
                near = min((abs(up - corner), 0, left), (abs(left - corner), 1, up), (abs(left + up - 2 * corner), 2, corner))[2]
                line[x] = (line[x] + near) & 255
        row = line
        out += line if size == 4 else b"".join(bytes(line[x:x + 3]) + b"\xff" for x in range(0, len(line), 3))
    return width, height, bytes(out)


class Host:
    """A session's program and its host in one. The view's ends are `to` and `of`."""

    def __init__(self, launcher, origin, folder, more=None):
        config = os.path.join(folder, "flint.json")
        with open(config, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": [origin], "timeoutMs": 10000, **(more or {})}, out)
        theirs, self.to = os.pipe()
        self.of, ours = os.pipe()
        place = lambda: (os.dup2(theirs, 3), os.dup2(ours, 4))
        self.process = subprocess.Popen([launcher, "run", "--config", config, "--view"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        preexec_fn=place, pass_fds=(3, 4, theirs, ours), env={})
        os.close(theirs)
        os.close(ours)
        self.origin, self.count, self.number = origin, 0, 0
        # Standard output is read by its descriptor: what has come can then be told from what has not.
        # `lines` are all that flint wrote to its program, and `events` those of them that are no answers.
        self.out, self.lines, self.events = b"", [], []
        self.ready = self.line()
        self.events.clear()
        self.unread, self.ended = b"", False
        self.folder, self.launcher = folder, launcher
        # What a host keeps: the page's document, its picture, what floats, the pointer's shape, what was copied.
        self.page, self.picture, self.size, self.at, self.floats, self.shape, self.copied, self.over = None, None, None, None, None, None, None, None
        self.dialog = None
        self.unused, self.left, self.holder, self.caret = [], [], None, None
        self.seen, self.rects, self.whole, self.before = 0, [], True, None

    def ask(self, method, **params):
        self.count += 1
        request = {"id": str(self.count), "method": method, "params": params}
        self.process.stdin.write(json.dumps(request).encode() + b"\n")
        self.process.stdin.flush()
        while True:
            answer = self.line()
            if "event" not in answer:
                return answer

    def line(self):
        """The next line that flint wrote to its program."""
        while b"\n" not in self.out:
            got = os.read(self.process.stdout.fileno(), 1 << 16)
            if not got:
                raise EOFError("flint's standard output ended")
            self.out += got
        line, self.out = self.out.split(b"\n", 1)
        self.lines.append(json.loads(line))
        if "event" in self.lines[-1]:
            self.events.append(self.lines[-1])
        return self.lines[-1]

    def say(self, words, kind=1):
        body = bytes([kind]) + (words if isinstance(words, bytes) else json.dumps(words).encode())
        os.write(self.to, struct.pack(">I", len(body)) + body)

    def show(self, width=400, height=300, scale=1, page=0, **more):
        self.say({"show": {"page": page, "width": width, "height": height, "scale": scale, **more}})

    def do(self, *events, generation=None):
        self.number += 1
        self.say({"input": {"page": 0, "number": str(self.number), "generation": generation or self.page["generation"], "events": list(events)}})
        return self.number

    def take(self, wait):
        """Takes what came within `wait` seconds: whether anything did."""
        if not select.select([self.of], [], [], wait)[0]:
            return False
        got = os.read(self.of, 1 << 20)
        self.ended = self.ended or not got
        self.unread += got
        while len(self.unread) >= 4 and len(self.unread) >= 4 + struct.unpack(">I", self.unread[:4])[0]:
            length = struct.unpack(">I", self.unread[:4])[0]
            self.frame(self.unread[4:4 + length])
            self.unread = self.unread[4 + length:]
        return bool(got)

    def frame(self, body):
        if body[0] == 1:
            words = json.loads(body[1:])
            for name, value in words.items():
                if name == "page":
                    self.page = value
                elif name == "float":
                    self.at = value["at"]
                    self.floats = self.floats if self.at else None
                elif name == "cursor":
                    self.shape = value["shape"]
                elif name == "copied":
                    self.copied = value["text"]
                elif name == "caret":
                    self.caret = value["at"]
                elif name == "holder":
                    self.holder = value["host"]
                elif name == "unused":
                    self.unused.append((int(value["number"]), value["event"]))
                elif name == "leave":
                    self.left.append(value["back"])
                elif name == "dialog":
                    self.dialog = value["open"]
                elif name == "ended":
                    self.over = value["reason"]
                else:
                    raise ValueError(name)
            return
        page, generation, layer, last, number, width, height, x, y, w, h, later = struct.unpack(">IQBBQIIIIIIQ", body[1:55])
        # The document that it is of was told before.
        check(body[0] == 2 and page == 0 and later == 0 and self.page and str(generation) == self.page["generation"], "a picture is of the document that was told last", (page, generation, self.page))
        pixels = body[55:]
        check(len(pixels) == w * h * 4, "with a pixel for each of its rectangle's", len(pixels))
        old = self.picture if layer == 0 else self.floats
        if old is None or old[:2] != (width, height):
            check((x, width) == (0, w) and y == 0, "the first of a size is the whole", (x, y, w, h))
            old = (width, height, bytearray(width * height * 4))
        for row in range(h):
            start = ((y + row) * width + x) * 4
            old[2][start:start + w * 4] = pixels[row * w * 4:(row + 1) * w * 4]
        if layer == 0:
            self.picture = old
            self.rects.append((x, y, w, h))
            if last:
                self.seen = number
        else:
            self.floats = old

    def until(self, done, seconds=10):
        """Takes what comes until something is so: whether it became so."""
        end = time.monotonic() + seconds
        while not done():
            if self.ended or time.monotonic() > end:
                return False
            self.take(min(0.25, max(0, end - time.monotonic())))
        return True

    def quiet(self):
        """Takes all that comes, until nothing has for a while."""
        while self.take(0.3):
            pass

    def open(self, path):
        answer = self.ask("navigate", url=self.origin + path)
        check(answer["ok"], f"{path} opens", answer)
        check(self.until(lambda: self.page and self.page["url"].endswith(path) and self.page["loaded"]), f"the host is told of {path}", self.page)
        self.quiet()

    def same(self, what):
        """The host has the same as a program that looks."""
        self.quiet()
        shot = self.ask("screenshot")["result"]
        width, height, pixels = pixels_of(base64.b64decode(shot["base64"]))
        good = self.picture and self.picture[:2] == (width, height) and bytes(self.picture[2]) == pixels
        check(good, what, (self.picture and self.picture[:2], (width, height)))

    def at_pixel(self, x, y):
        start = (y * self.picture[0] + x) * 4
        return tuple(self.picture[2][start:start + 3])

    def close(self):
        if self.process.poll() is not None:
            return
        answer = self.ask("close")
        check(answer["ok"] and self.process.wait(10) == 0, "flint ends with 0", (answer, self.process.poll(), self.process.stderr.read()[-300:]))
        check(self.until(lambda: self.ended), "and its stream to the host ends", None)
        os.close(self.to)
        os.close(self.of)


def click(x, y):
    return [{"type": "move", "x": x, "y": y}, {"type": "down", "x": x, "y": y, "button": "left"}, {"type": "up", "x": x, "y": y, "button": "left"}]


def letter(text):
    return [{"type": "keyDown", "key": text, "text": text}, {"type": "keyUp", "key": text}]


def shows(host):
    host.show()
    check(not host.take(0.5), "without a document there is nothing to show", host.page)
    host.open("/form")
    check(host.page == {"page": 0, "generation": host.page["generation"], "url": host.origin + "/form", "origin": host.origin, "secure": True, "loaded": True, "title": "Sign in", "failed": None}, "a host is told whose page it is", host.page)
    host.same("the host has the page's pixels")
    host.rects.clear()
    seen = host.do(*click(20, 220))
    check(host.until(lambda: host.seen >= seen and host.page["title"] == "Clicked"), "what the user does changes the page, and its title", (host.seen, host.page))
    check(host.at_pixel(20, 220) == (0, 255, 0) and host.rects == [(0, 200, 50, 50)], "only what changed is sent", host.rects)
    check(host.shape == "crosshair", "and the pointer has the page's shape", host.shape)
    host.same("still the same")
    host.show(500, 200)
    check(host.until(lambda: host.picture[:2] == (500, 200)), "another size has another picture", host.picture[:2])
    check(host.ask("evaluate", source="() => [innerWidth, innerHeight, devicePixelRatio]", args=[])["result"]["value"] == [500, 200, 1], "which the page has too", None)
    host.show(400, 300, 1.5)
    check(host.until(lambda: host.picture[:2] == (600, 450)), "and another scale", host.picture[:2])
    check(host.ask("evaluate", source="() => devicePixelRatio", args=[])["result"]["value"] == 1.5, "of which it knows", None)
    old = host.page["generation"]
    host.open("/next")
    check(host.page["generation"] != old and host.at_pixel(5, 5) == (0, 0xAA, 0) and host.picture[:2] == (600, 450), "the next document is shown in the same place", host.page)
    check(host.until(lambda: host.shape == "default", 2), "and has not the last one's pointer", host.shape)
    check(host.ask("evaluate", source="() => first", args=[])["result"]["value"] == [400, 300, 1.5], "which its first script knows", None)
    check(host.ask("info")["result"]["viewport"] == {"width": 400, "height": 300}, "and so does the program", None)
    refused = host.ask("viewport", width=800, height=600)
    check(not refused["ok"] and refused["error"]["code"] == "INVALID_REQUEST", "the program does not change the size of what a host shows", refused)
    host.do(*click(20, 220), generation=old)
    host.say({"hide": {"page": 0}})
    host.quiet()
    host.rects.clear()
    host.ask("evaluate", source="() => { document.body.style.background = '#00f' }", args=[])
    host.quiet()
    check(host.rects == [], "what is hidden is painted no more", host.rects)
    check(host.ask("viewport", width=800, height=600)["ok"], "and has the size that the program says", None)
    host.show()
    check(host.until(lambda: host.picture[:2] == (400, 300)) and host.at_pixel(5, 5) == (0, 0, 255), "and comes back as it is then", host.picture[:2])


def types(host):
    host.show()
    host.open("/form")
    host.do(*click(20, 20))
    for text in "secret":
        seen = host.do(*letter(text))
    check(host.until(lambda: host.seen >= seen), "each letter is seen", host.seen)
    check(host.ask("evaluate", source="() => i.value", args=[])["result"]["value"] == "secret", "and is in the field", None)
    host.do({"type": "edit", "command": "selectAll"}, {"type": "edit", "command": "copy"})
    check(host.until(lambda: host.copied == "secret"), "what is copied goes to the host", host.copied)
    host.do(*click(20, 70))
    check(host.until(lambda: host.at and host.floats), "a list opens over the page", host.at)
    check(host.at == {"x": 10, "y": 90} and host.floats[0] == 200, "with its place, and a picture of its own", (host.at, host.floats and host.floats[:2]))
    host.do(*click(20, 20))
    check(host.until(lambda: host.at is None), "and closes", host.at)
    host.do(*click(20, 70))
    check(host.until(lambda: host.at and host.floats), "one that is open", host.at)
    host.open("/next")
    check(host.at is None, "goes with its page", host.at)


def slow(host):
    """A host that does not read holds up neither the page nor the program, and then gets the newest picture."""
    host.show(1280, 720, 2)
    host.ask("navigate", url=host.origin + "/busy")
    time.sleep(1.5)
    began = time.monotonic()
    first = host.ask("evaluate", source="() => n", args=[])["result"]["value"]
    time.sleep(0.5)
    second = host.ask("evaluate", source="() => n", args=[])["result"]["value"]
    check(second > first and time.monotonic() - began < 4, "the page goes on, and the program is answered", (first, second, time.monotonic() - began))
    check(host.until(lambda: host.picture is not None and host.seen == 0 and len(host.rects) > 8), "the host gets pictures once it reads", len(host.rects))


def alike(host):
    """The same acts make the same events, done by the host's user or by the program's `input`."""
    acts = [[{"type": "move", "x": 5, "y": 5}], click(20, 10), *[letter(text) for text in "a\u00e9"], [{"type": "keyDown", "key": "b", "code": "KeyB", "text": "b", "repeat": True, "modifiers": ["CapsLock"]}, {"type": "keyUp", "key": "b", "code": "KeyB"}],
            [{"type": "keyDown", "key": "ArrowLeft", "code": "ArrowLeft", "command": "selectWordBackward", "modifiers": ["Control", "Shift"]}, {"type": "keyUp", "key": "ArrowLeft"}],
            [{"type": "edit", "command": "cut"}], [{"type": "keyDown", "key": "v", "command": "paste", "text": "pasted words", "modifiers": ["Control"]}, {"type": "keyUp", "key": "v"}], [{"type": "text", "text": "\u6f22"}],
            click(20, 10) + click(20, 10), [{"type": "down", "x": 20, "y": 10, "button": "right"}, {"type": "up", "x": 20, "y": 10, "button": "right"}], [{"type": "keyDown", "key": "Tab"}, {"type": "keyUp", "key": "Tab"}],
            [{"type": "keyDown", "key": "ArrowDown"}, {"type": "keyUp", "key": "ArrowDown"}], [{"type": "move", "x": 10, "y": 115}, {"type": "down", "x": 10, "y": 115, "button": "left"}, {"type": "move", "x": 90, "y": 115}, {"type": "up", "x": 90, "y": 115, "button": "left"}],
            [{"type": "wheel", "x": 20, "y": 120, "dx": 0, "dy": 40}], [{"type": "wheel", "x": 300, "y": 250, "dx": 0, "dy": 60}], [{"type": "out"}]]
    heard = []
    host.show()
    for by_host in (True, False):
        host.open("/hears")
        for act in acts:
            if by_host:
                seen = host.do(*act)
                host.until(lambda: host.seen >= seen, 2)
            else:
                check(host.ask("input", events=act)["ok"], "the program does it", act)
            # What an act has come only later, such as a scroll's event with the next frame, is before the next act's.
            host.ask("evaluate", source="() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(0))))", args=[])
        heard.append(host.ask("evaluate", source="() => [heard, i.value, s.value, scrollY, d.scrollTop]", args=[])["result"]["value"])
    (by_user, *after), (by_program, *after_program) = heard
    kinds = {event[0] for event in by_user}
    check({"pointermove", "mousedown", "click", "dblclick", "contextmenu", "wheel", "scroll", "keydown", "keypress", "keyup", "beforeinput", "input", "change", "focus", "blur", "cut", "paste"} <= kinds, "a page hears events of each kind", sorted(kinds))
    differ = next(((n, one, other) for n, (one, other) in enumerate(zip(by_user + [None], by_program + [None])) if one != other), None)
    check(differ is None and len(by_user) == len(by_program), f"{len(by_user)} events are the same, in the same order", (len(by_user), len(by_program), differ))
    check(after == after_program, "and so is what is left of them", (after, after_program))


def breaks(host):
    host.show()
    host.open("/form")
    host.say({"show": {"page": 0, "width": 0, "height": 10, "scale": 1}})
    check(host.until(lambda: host.over), "a host that says what is none of the view's ends it, and is told", host.over)
    check(host.until(lambda: True) and host.ask("evaluate", source="() => document.title", args=[])["result"]["value"] == "Sign in", "the session and its page go on", None)
    host.rects.clear()
    host.ask("evaluate", source="() => { document.body.style.background = '#00f' }", args=[])
    host.quiet()
    check(host.rects == [], "and nothing more comes", host.rects)
    own_size(host, "the page has the program's size again")


def asks(host):
    """Script waits in its dialogs for what the user says, and no longer than there is one who can."""
    value = lambda source: host.ask("evaluate", source=source, args=[])["result"]["value"]
    answer = lambda **said: host.say({"answer": {"page": 0, "dialog": host.dialog["number"], **said}})
    host.show(dialogs=True)
    host.open("/asks")
    host.do(*click(20, 20))
    check(host.until(lambda: host.dialog), "a dialog goes to the host", None)
    check(host.dialog == {"number": "1", "kind": "alert", "origin": host.origin, "text": "one\ntwo", "offered": ""}, "with its text, and whose it is", host.dialog)
    answer(accept=True)
    check(host.until(lambda: host.dialog and host.dialog["kind"] == "confirm"), "one comes after the other", host.dialog)
    answer(accept=True)
    check(host.until(lambda: host.dialog and host.dialog["kind"] == "prompt"), "and a third", host.dialog)
    check(host.dialog["offered"] == "me", "that offers an answer", host.dialog)
    answer(accept=True, text="you")
    check(value("() => said") == [["start"], None, True, "you"], "script has what the user said", None)
    for name, ends in (("is dismissed", lambda: answer(accept=False, text="no")), ("is open as the host hides the page", lambda: host.say({"hide": {"page": 0}}))):
        host.dialog = None
        host.show(dialogs=True)
        host.ask("evaluate", source="() => { said.length = 0; setTimeout(() => said.push(confirm('a') , prompt('b', 'c'))) }", args=[])
        check(host.until(lambda: host.dialog), "a dialog of a timer's", None)
        ends()
        if name == "is dismissed":
            check(host.until(lambda: host.dialog and host.dialog["kind"] == "prompt"), "the next", host.dialog)
            answer(accept=False)
        check(value("() => said") == [False, None], f"one that {name} says no", None)
    # A command that the page cannot do meanwhile dismisses it in time.
    host.show(dialogs=True)
    host.dialog = None
    host.ask("evaluate", source="() => { setTimeout(() => { said = confirm('a') }) }", args=[])
    check(host.until(lambda: host.dialog), "one is open", None)
    began = time.monotonic()
    said, took = value("() => said"), time.monotonic() - began
    check(said is False and 8.5 < took < 9.7, "a command ends it a tenth of its own time before that ends", (said, took))
    check(host.until(lambda: host.dialog is None), "which the host is told", host.dialog)
    # What the user does meanwhile is dropped, however much it is: the answer comes through.
    ask_later = lambda: (setattr(host, "dialog", None), host.ask("evaluate", source="() => { setTimeout(() => { said = confirm('a') }) }", args=[]), check(host.until(lambda: host.dialog), "one is open again", None))
    host.ask("evaluate", source="() => { d.onclick = null; window.moves = []; for (const type of ['pointermove', 'click', 'keydown']) document.addEventListener(type, e => moves.push([e.type, e.buttons])) }", args=[])
    host.do({"type": "move", "x": 20, "y": 20}, {"type": "down", "x": 20, "y": 20, "button": "left"})
    ask_later()
    many = [{"type": "move", "x": n % 90, "y": 5} for n in range(256)]
    sent = 0
    while sent < 12 << 20:
        host.do(*many)
        sent += len(json.dumps(many))
    host.do(*click(30, 30), *letter("a"))
    answer(accept=True)
    began = time.monotonic()
    while (said := value("() => said")) is not True and time.monotonic() - began < 5:
        time.sleep(0.02)
    check(said is True and time.monotonic() - began < 5, "input while a dialog is open holds nothing up", (said, time.monotonic() - began))
    seen = host.do({"type": "move", "x": 40, "y": 40})
    host.until(lambda: host.seen >= seen, 1)
    check(value("() => moves.filter(([type, buttons]) => type !== 'pointermove').length") == 0, "nor is it done after", None)
    check(value("() => moves.at(-1)") == ["pointermove", 0], "and no button is held any more", None)
    # A page that is left has its dialog dismissed before that, and its script goes on: what it says is in the console.
    host.dialog = None
    host.ask("evaluate", source="() => { setTimeout(() => console.log('asked', confirm('a'))) }", args=[])
    check(host.until(lambda: host.dialog), "one is open as the page is left", None)
    host.open("/next")
    check(host.dialog is None and "asked false" in json.dumps(host.ask("console")["result"]), "a page that is left does not wait for its user", host.dialog)
    # With all its requests under way a page can ask still.
    host.ask("evaluate", source="() => { for (let i = 0; i < 20; i++) fetch('/never?' + i); setTimeout(() => { window.said = confirm('a') }, 50) }", args=[])
    host.dialog = None
    check(host.until(lambda: host.dialog, 5), "a page with all its requests open has its dialog", None)
    answer(accept=True)
    check(value("() => new Promise(done => setTimeout(() => done(said), 50))") is True, "and the answer", None)
    host.show()
    check(value("() => [alert('x'), confirm('x'), prompt('x', 'y')]") == [None, False, None], "a host without dialogs has none", host.dialog)
    check("nobody sees" in json.dumps(host.ask("console")["result"]), "which the console says", None)


def typed(host):
    """What a person types comes by the view, and is in nothing that flint writes of itself: no answer, error, console, diagnostic or file."""
    words = {"typed in a field": "kestrel7", "pasted": "gannet8", "said to a dialog": "plover9", "in a frame that is refused": "dunlin6"}
    host.show(dialogs=True)
    host.open("/form")
    host.do(*click(20, 20))
    for letter_ in words["typed in a field"]:
        host.do(*letter(letter_))
    host.do({"type": "edit", "command": "paste", "text": words["pasted"]})
    host.ask("evaluate", source="() => { window.addEventListener('error', () => {}); setTimeout(() => { window.said = prompt('who?'); throw new Error('after') }) }", args=[])
    check(host.until(lambda: host.dialog), "a dialog asks", None)
    host.say({"answer": {"page": 0, "dialog": host.dialog["number"], "accept": True, "text": words["said to a dialog"]}})
    lengths = host.ask("evaluate", source="() => [i.value.length, said.length]", args=[])["result"]["value"]
    check(lengths == [15, 7], "the page has it all", lengths)
    failed = [host.ask("evaluate", source="() => { throw new Error('no') }", args=[]), host.ask("query", selector="["), host.ask("wait", selector="#none", state="visible", timeoutMs=200),
              host.ask("nothing"), host.ask("text", node={"generation": "9", "nodeId": "9"}), host.ask("navigate", url="http://127.0.0.1:1/")]
    check(all(not answer["ok"] for answer in failed), "commands fail after it", [answer for answer in failed if answer["ok"]])
    host.ask("console")
    host.ask("info")
    host.say({"input": {"page": 0, "number": "1", "generation": "1", "events": [{"type": "text", "text": words["in a frame that is refused"], "more": 1}]}})
    check(host.until(lambda: host.over), "and a frame of the host's is refused", None)
    host.close()
    written = json.dumps(host.lines).encode() + host.over.encode() + host.process.stderr.read()
    for folder, _, names in os.walk(host.folder):
        for name in names:
            with open(os.path.join(folder, name), "rb") as file:
                written += name.encode() + file.read()
    forms_of = lambda word: [word.encode(), *(base64.b64encode(b"x" * shift + word.encode())[2 * shift:-4] for shift in range(3))]
    control = json.dumps({"text": "a kestrel7"}) + base64.b64encode(b"..a gannet8 flew").decode()
    check(all(any(form in control.encode() for form in forms_of(word)) for word in ("kestrel7", "gannet8")), "a word that is there would be found", control)
    for how, word in words.items():
        forms = forms_of(word)
        check(not any(form in written for form in forms), f"what was {how} is in none of it", None)
    # Nor does it come letter by letter: a key has no line of its own, and nothing that flint writes names one.
    told = [word for word in (b'"key"', b'"text"', b'"number"', b"keyDown", b"KeyK") if word in written]
    check(not told, "nor key by key", told)


def keys(host):
    """A key that nobody in the page did anything with is the host's, and so is the focus past the page's ends."""
    value = lambda source: host.ask("evaluate", source=source, args=[])["result"]["value"]
    key = lambda name, text="", **more: {"type": "keyDown", "key": name, **({"text": text} if text else {}), **more}
    host.show()
    host.open("/keys")

    def told(*events):
        host.unused.clear()
        host.left.clear()
        number = host.do(*events)
        value("() => 0")
        host.quiet()
        return [event for seen, event in host.unused if seen == number]

    for what, events, wanted in [
        ("a key that does nothing", [key("F5")], [0]), ("one with Control", [key("t", modifiers=["Control"])], [0]), ("the next tab's", [key("PageDown", modifiers=["Control"])], [0]), ("one that scrolls a page", [key("PageDown")], []), ("a letter without a field", [key("x", "x")], [0]),
        ("one that script took", [key("F2")], []), ("one that scrolls", [key("ArrowDown")], []), ("and one that cannot scroll", [key("Home"), key("Home")], [1]), ("Escape", [key("Escape")], [0]),
    ]:
        found = told(*events)
        check(found == wanted, f"{what}: {'is the host`s' if wanted else 'is the page`s'}", found)
    host.do(*click(20, 10))
    for what, events, wanted in [
        ("a letter in a field", [key("x", "x")], []), ("a step in it", [key("ArrowLeft")], []), ("a command in it", [key("a", modifiers=["Control"], command="selectAll")], []), ("another with Control", [key("k", modifiers=["Control"])], [0]),
        ("Tab within the page", [key("Tab")], []), ("Enter on a button", [key("Enter")], []), ("a letter on a button", [key("x", "x")], [0]),
    ]:
        found = told(*events)
        check(found == wanted, f"{what}: {'is the host`s' if wanted else 'is the page`s'}", found)
    check(told(key("Tab")) == [] and host.left == [False] and value("() => document.activeElement.id") == "b", "Tab on the last leaves the page", host.left)
    # A program's own Tab is none of the user's: it goes round, and the host hears nothing of it.
    host.left.clear()
    host.ask("key", key="Tab")
    check(value("() => document.activeElement.id") == "a", "a program's Tab goes round", None)
    host.ask("input", events=[{"type": "keyDown", "key": "Tab", "modifiers": ["Shift"]}])
    check(value("() => document.activeElement.id") == "b", "and back", None)
    check(told(key("x", "x")) == [0] and host.left == [], "and the user's next key is not taken for one that leaves", host.left)
    value("() => { said.length = 0 }")
    host.say({"focus": {"page": 0, "has": False}})
    check(value("() => [document.hasFocus(), document.activeElement.id, ...said]") == [False, "b", ["blur", "b"], ["blur", "window"]], "the page is told that the focus is elsewhere", value("() => said"))
    value("() => { said.length = 0 }")
    host.say({"focus": {"page": 0, "has": True, "from": "start"}})
    check(value("() => [document.hasFocus(), document.activeElement.id, said[0]]") == [True, "a", ["focus", "window"]], "and comes back at its start", value("() => said"))
    check(told(key("Tab", modifiers=["Shift"])) == [] and host.left == [True], "Shift and Tab on the first leave it the other way", host.left)
    host.do({"type": "edit", "command": "moveEnd"})
    host.quiet()
    host.rects.clear()
    host.say({"focus": {"page": 0, "has": False}})
    check(host.until(lambda: host.rects, 5), "the insertion point goes with the focus", None)
    host.quiet()
    host.rects.clear()
    host.say({"focus": {"page": 0, "has": True}})
    check(host.until(lambda: host.rects, 5), "and comes with it", None)
    host.say({"focus": {"page": 0, "has": False}})
    host.say({"focus": {"page": 0, "has": True, "from": "end"}})
    check(value("() => document.activeElement.id") == "b", "or at its end", None)
    host.say({"focus": {"page": 0, "has": False}})
    host.open("/form")
    check(value("() => document.hasFocus()") is False, "a page that comes meanwhile does not have it", None)


def hands(host):
    """While the page is the user's alone the program neither acts in it nor learns what is typed, by no selector either."""
    code = lambda method, **params: (lambda answer: "ok" if answer["ok"] else answer["error"]["code"])(host.ask(method, **params))
    check(code("handOver") == "NO_DOCUMENT" and code("takeBack") == "ok", "without a page there is nothing to hand over", None)
    host.ask("navigate", url=host.origin + "/copies")
    check(code("handOver") == "NO_HOST", "nor without a host that shows it", None)
    host.show()
    host.open("/copies")
    node = host.ask("query", selector="#i")["result"]["node"]
    host.do({"type": "move", "x": 20, "y": 10}, {"type": "down", "x": 20, "y": 10, "button": "left"})
    check(code("handOver") == "ok" and host.until(lambda: host.holder is True), "the host is told that the page is its user's", host.holder)
    host.do({"type": "move", "x": 30, "y": 10})
    host.do(*click(20, 10))
    for text in "heron77":
        host.do(*letter(text))
    refused = {"navigate": {"url": host.origin + "/next"}, "back": {}, "forward": {}, "reload": {}, "click": {"node": node}, "type": {"text": "x"}, "key": {"key": "Tab"}, "input": {"events": [{"type": "out"}]}, "scroll": {"x": 0, "y": 1},
               "importState": {"snapshot": {"version": 1, "cookies": [], "origins": []}}, "evaluate": {"source": "() => 1"}, "screenshot": {}, "text": {"node": node}, "attribute": {"node": node, "name": "data-held"}, "console": {}}
    found = {method: code(method, **params) for method, params in refused.items()}
    check(set(found.values()) == {"HANDED_OVER"}, "what acts, and what could bring what he types, is refused", found)
    check(code("viewport", width=640, height=480) == "INVALID_REQUEST" and code("handOver") == "ok", "the size is the host's, and handing over again changes nothing", None)
    # The page copies what he types into attributes: no selector tells it letter by letter.
    for selector in ["[value]", "[value='heron77']", "[VALUE]", "[\\76 alue]", "[*|value]", "[data-held^=h]", "[data-held*=ron]", "[data-held$='7']", "[title~=heron77]", "[title|=heron77]", "[data-held=heron77 i]", "[title=HERON77 s]",
                     "div, [data-held^=h]", ":not([data-held^=h])", ":is(a, [title*='e'])", "body:has([data-held^=h])", "input:nth-child(1 of [data-held^=h])", "#i[name=pin][data-held^='h']"]:
        found = [code("query", selector=selector), code("queryAll", selector=selector), code("wait", selector=selector, state="attached", timeoutMs=100)]
        check(found == ["HANDED_OVER"] * 3, f"{selector} is refused", found)
    for selector, there in [("#i", True), (".field", True), ("input[name=pin]", True), ("[name='pin'][data-held]", True), ("[title='[value^=x]']", False), ("#log[data-signed=in]", True), ("body > :not([data-none])", True), ("#\\[value\\]", False)]:
        found = host.ask("query", selector=selector)
        check(found["ok"] and (found["result"]["node"] is not None) == there, f"{selector} is not", found)
    check(code("query", selector="[") == "INVALID_SELECTOR", "one that is none is that still", None)
    check([code("exportState"), code("wait", selector="#log[data-signed]", state="attached", timeoutMs=5000)] == ["ok"] * 2, "what waits for him goes on", None)
    info = host.ask("info")
    check(info["ok"] and info["result"]["url"] == host.origin + "/copies", "and info has the page's address", info)
    box = host.ask("rect", node=node)
    check(box["ok"] and tuple(box["result"].get("rect", box["result"])[side] for side in ("width", "height")) == (206, 34), "and rect the size of what is there", box)
    written = json.dumps(host.lines)
    check("heron77" not in written and base64.b64encode(b"heron77").decode()[:-2] not in written, "and nothing that the program got has it", None)
    check(code("takeBack") == "ok" and host.until(lambda: host.holder is False), "the program takes it back", host.holder)
    seen = host.ask("evaluate", source="() => [i.value, seen[1]]", args=[])
    check(seen["result"]["value"] == ["heron77", 0], "what it then asks for it gets, and nothing was held as the page went over", seen)
    check("typed 7" in json.dumps(host.ask("console")["result"]), "and what the page logged meanwhile", None)
    for how, ends in (("is done", lambda: host.say({"done": {"page": 0}})), ("hides the page", lambda: host.say({"hide": {"page": 0}})), ("breaks the view", lambda: host.say({"nothing": {}}))):
        host.show()
        check(code("handOver") == "ok" and code("evaluate", source="() => 1", args=[]) == "HANDED_OVER", "it is his again", None)
        ends()
        check(host.until(lambda: host.holder is False or host.over), f"a host that {how} ends it", host.holder)
        found = [code("evaluate", source="() => 1", args=[]), code("query", selector="[data-held^=h]")]
        check(found == ["ok", "ok"], "for the program too", found)


def keeps(host):
    """What the page sends while it is its user's alone is in no response that the program gets, then or later; what it sends before and after is."""
    ask = lambda method, **params: host.ask(method, **params).get("result")
    plain = lambda part: base64.b64decode(part["base64"] or "")
    filters = [{"name": "all", "kinds": ["document", "fetch", "image"]}]
    def all(wait=0):
        items = []
        while (item := ask("take", timeoutMs=wait)["item"]) is not None:
            items.append((item["request"]["method"], item["request"]["url"].removeprefix(host.origin), plain(item["request"]), item["base64"] and plain(item)))
        return items
    send = lambda to: ask("evaluate", source="to => send(to)", args=[to])
    secret = "heron77"
    typed = [event for text in secret for event in letter(text)]
    enter = [{"type": "keyDown", "key": "Enter", "code": "Enter"}, {"type": "keyUp", "key": "Enter", "code": "Enter"}]
    def at_once(*said):
        """The host says all this in one write."""
        bodies = [b"\x01" + json.dumps(words).encode() for words in said]
        os.write(host.to, b"".join(struct.pack(">I", len(body)) + body for body in bodies))
    def sends(events):
        host.number += 1
        return {"input": {"page": 0, "number": str(host.number), "generation": host.page["generation"], "events": list(events)}}
    ends = {"the program takes the page back": lambda events: (at_once(sends(events)), host.ask("takeBack")), "the user is done": lambda events: at_once(sends(events), {"done": {"page": 0}}),
            "the host hides the page": lambda events: at_once(sends(events), {"hide": {"page": 0}})}
    def fresh():
        host.show()
        host.open("/signs")
        ask("collect", filters=[])
        ask("collect", filters=filters)

    fresh()
    send("/echo?before")
    check(host.ask("handOver")["ok"] and all() == [("POST", "/echo?before", b"nothing", b"nothing")], "what was kept before can still be taken", None)
    host.do(*click(20, 10), *typed, *click(20, 50))
    check(ask("collect", filters=filters) == {} and all(1500) == [], "nothing is kept then, nor by filters that are given then", None)
    # All of it came to its end by now, its redirect too, whose address is as any other afterwards.
    host.ask("takeBack")
    check(ask("evaluate", source="() => [passed, i.value]", args=[])["value"] == [True, secret], "though all of it was sent", None)
    ask("evaluate", source="() => { i.value = ''; }", args=[])
    send("/echo?again")
    check(all(500) == [("POST", "/echo?again", b"nothing", b"nothing")], "what is sent after is, to the same address too", None)
    for how, end in ends.items():
        # The page still thinks as it is taken back, and what it sends then is its user's.
        fresh()
        host.ask("handOver")
        host.do(*click(20, 10), *typed)
        end(click(20, 50))
        check(all(1800) == [], f"{how} right behind a click: nothing of it comes, where a redirect sends it again neither", None)
        check(ask("evaluate", source="() => [passed, i.value]", args=[])["value"] == [True, secret], "though all of it was sent", None)
        ask("evaluate", source="() => { i.value = ''; }", args=[])
        send("/echo?again")
        check([item[1] for item in all(500)] == ["/echo?again"], "what is sent after is", None)
        # The same by the form's own submission, whose document comes once the page is the program's again.
        fresh()
        host.ask("handOver")
        host.do(*click(20, 10), *typed)
        end(enter)
        check(all(2000) == [], f"{how} right behind Enter: the form's document does not come, by way of its redirect", None)
        check(ask("info")["url"].endswith("/echo?again") and ask("evaluate", source="() => document.body.textContent", args=[])["value"] == "pin=" + secret, "though it is there", None)
        host.show()
        host.open("/signs")
        check([item[:2] for item in all(300)] == [("GET", "/signs")], "the next document is", None)
        # And by a reload, of an address that has what was typed.
        fresh()
        host.ask("handOver")
        host.do(*click(20, 10), *typed)
        end([{"type": "keyDown", "key": "Escape", "code": "Escape"}])
        check(all(1500) == [], f"{how} right behind a key that loads the page again: its document does not come", None)
        check(ask("info")["url"].endswith("/signs?" + secret) and ask("evaluate", source="() => i.value", args=[])["value"] == "", "though it was loaded again", None)
    # What the program has the page send as soon as it has it back is the program's.
    fresh()
    host.ask("handOver")
    host.do(*click(20, 10))
    at_once(sends(click(20, 50)))
    host.ask("takeBack")
    send("/echo?mine")
    check([item[1] for item in all(1500)] == ["/echo?mine"], "what the program sends right behind is there, and nothing of the user's", None)
    found = [line["result"]["item"] for line in host.lines if line.get("result", {}).get("item")]
    told = json.dumps(found) + "".join(str(plain(item)) + str(plain(item["request"])) for item in found)
    check(len(found) == 9 and secret not in told and base64.b64encode(secret.encode()).decode()[:-2] not in told, "no response has what was typed", len(found))


def takes(host):
    """A program that waits for a response leaves the page's dialogs to its user, and tells how the session is meanwhile."""
    host.show(dialogs=True)
    host.open("/asks")
    host.ask("collect", filters=[{"name": "all"}])
    host.ask("evaluate", source="() => { setTimeout(() => { said = confirm('a') }) }", args=[])
    check(host.until(lambda: host.dialog), "a dialog is open", None)
    number = host.dialog["number"]
    for time_out in (0, 300, 1000):
        check(host.ask("take", timeoutMs=time_out)["result"] == {"lost": 0, "item": None}, f"take with {time_out} ms has nothing", None)
    host.quiet()
    check(host.dialog and host.dialog["number"] == number, "and the dialog is open still", host.dialog)
    host.say({"answer": {"page": 0, "dialog": number, "accept": True}})
    check(host.ask("evaluate", source="() => said", args=[])["result"]["value"] is True, "which its user answers", None)
    before = len(host.events)
    host.ask("evaluate", source="() => { setTimeout(() => history.pushState(0, '', '/asks?on'), 200) }", args=[])
    host.ask("take", timeoutMs=1500)
    seen = [event["pages"][0]["url"] for event in host.events[before:]]
    check(host.origin + "/asks?on" in seen, "a program that waits in take is told where the page is", seen)


takes.more = {"events": True}


def parses(host):
    """A page's dialog in a reaction of an element, as the parser puts it in, holds the parser up and no longer."""
    value = lambda source: host.ask("evaluate", source=source, args=[])["result"]["value"]
    host.show(dialogs=True)
    host.count += 1
    host.process.stdin.write(json.dumps({"id": str(host.count), "method": "navigate", "params": {"url": host.origin + "/parses"}}).encode() + b"\n")
    host.process.stdin.flush()
    for accept in (True, False):
        check(host.until(lambda: host.dialog), "the element asks as it is put in", None)
        number, host.dialog = host.dialog["number"], None
        host.say({"answer": {"page": 0, "dialog": number, "accept": accept}})
    answer = host.line()
    check(answer["ok"] and answer["result"]["status"] == 200, "the page loads once its user has answered", answer)
    check(value("() => said") == ["in", True, 1, "in", False], "the parser went on from where it stood", value("() => said"))
    check(value("() => [after.textContent, last.textContent, document.querySelectorAll('x-ask').length]") == ["after", "last", 2], "to the end of the page", None)
    host.show()
    check(host.ask("navigate", url=host.origin + "/parses")["ok"] and value("() => said") == ["in", False, 1, "in", False], "without a host that shows dialogs too", None)


def tells(host):
    """What a program that asked for events hears without asking: how things are, as it changes."""
    page = lambda url, refused=None: [{"page": "0", "opener": None, "url": url and host.origin + url, "refused": refused}]

    def comes(wanted, what):
        """It is told by itself: nothing is asked of flint meanwhile."""
        end = time.monotonic() + 5
        while host.events[-1:] != [wanted] and (b"\n" in host.out or select.select([host.process.stdout], [], [], max(0, end - time.monotonic()))[0]):
            host.line()
        check(host.events[-1:] == [wanted], what, host.events[-1:])

    state = lambda shown, holder, pages: {"event": "session", "shown": shown, "holder": holder, "pages": pages}
    comes(state(False, "both", page(None)), "first how it is at the start")
    host.show()
    comes(state(True, "both", page(None)), "then that a host shows the page")
    host.ask("navigate", url=host.origin + "/away")
    comes(state(True, "both", page("/away")), "where it is")
    host.until(lambda: host.page and host.page["loaded"] and host.picture)
    host.ask("handOver")
    comes(state(True, "host", page("/away")), "who has it")
    host.do(*click(20, 20))
    comes(state(True, "host", page("/away", "https://accounts.example")), "and which origin the page asked for in vain, without what it asked there")
    host.say({"done": {"page": 0}})
    comes(state(True, "both", page("/away", "https://accounts.example")), "until its next document")
    # By way of an address that is allowed, as sites send their visitors to sign in.
    host.ask("navigate", url=host.origin + "/by-login")
    comes(state(True, "both", page("/by-login")), "where there is none yet")
    host.until(lambda: host.page["url"].endswith("/by-login") and host.page["loaded"])
    host.do(*click(20, 20))
    comes(state(True, "both", page("/by-login", "https://accounts.example")), "an origin that the page was sent on to is named too, and not the one that sent it")
    host.ask("navigate", url=host.origin + "/forbids")
    comes(state(True, "both", page("/forbids")), "the next page")
    check(host.ask("navigate", url=host.origin + "/login")["error"]["code"] == "POLICY_DENIED", "the program is sent on there as well", None)
    comes(state(True, "both", page("/forbids", "https://accounts.example")), "and hears where")
    host.open("/forbids")
    comes(state(True, "both", page("/forbids")), "a document that was asked for anew")
    count = len(host.events)
    check(host.ask("navigate", url="https://elsewhere.example/")["error"]["code"] == "POLICY_DENIED", "an address of the program's own", None)
    host.do(*click(20, 20))
    host.until(lambda: "form-action" in json.dumps(host.ask("console")), 5)
    time.sleep(0.3)
    host.ask("info")
    check(len(host.events) == count, "tells it nothing that it did not know, nor does a form that the page's own policy keeps back", host.events[count:])
    host.ask("navigate", url=host.origin + "/hops")
    comes(state(True, "both", page("/hops")), "which has none")
    before = len(host.events)
    host.ask("evaluate", source="() => 1", args=[])
    host.ask("info")
    host.quiet()
    check(len(host.events) == before and b"\n" not in host.out and not select.select([host.process.stdout], [], [], 0.3)[0], "and nothing while nothing changed", host.events[before:])
    # A program that does not read holds nothing up: the page goes through 2,000 addresses of 3 KB, and the host sees it land.
    host.until(lambda: host.page["url"].endswith("/hops") and host.page["loaded"])
    host.do(*click(20, 20))
    check(host.until(lambda: host.page["title"] == "Landed", 30), "the page goes on while the program does not read", host.page["title"])
    while not host.line()["pages"][0]["url"].endswith("1999"):
        pass
    count = len(host.events) - before
    check(count < 200, "which then has the newest, and few that are not", count)
    check(host.ask("info")["result"]["url"].endswith("1999"), "and its answers after it", None)
    host.say({"hide": {"page": 0}})
    comes(state(False, "both", host.events[-1]["pages"]), "and that no host shows it any more")


tells.more = {"events": True}


def carets(host):
    """The host hears where the next letter goes, for what its system shows beside it."""
    # A letter is 12 px wide.
    at = lambda x, y: host.until(lambda: host.caret and host.caret["x"] == x and y <= host.caret["y"] and host.caret["y"] + host.caret["height"] <= y + 30 and host.caret["width"] in (1, 2) and host.caret["height"] >= 20, 5)
    host.show()
    host.open("/carets")
    check(host.caret is None, "none without a field", host.caret)
    host.do(*click(20, 30))
    check(at(10, 20), "at the start of an empty one", host.caret)
    for text in "abc":
        host.do(*letter(text))
    check(at(46, 20), "after what was typed", host.caret)
    host.do({"type": "edit", "command": "selectAll"})
    host.do({"type": "edit", "command": "selectBackward"})
    check(at(34, 20), "at the end of what is selected", host.caret)
    host.do({"type": "edit", "command": "moveEnd"})
    check(at(46, 20), "and back", host.caret)
    host.do({"type": "wheel", "x": 200, "y": 250, "dx": 0, "dy": 15})
    check(at(46, 5), "where the page is scrolled to", host.caret)
    host.do({"type": "wheel", "x": 200, "y": 250, "dx": 0, "dy": -15})
    host.say({"focus": {"page": 0, "has": False}})
    check(host.until(lambda: host.caret is None, 5), "none while the keys go elsewhere", host.caret)
    host.say({"focus": {"page": 0, "has": True}})
    check(at(46, 20), "but then again", host.caret)
    host.do(*click(20, 70))
    check(host.until(lambda: host.caret is None, 5), "none in a field that takes nothing", host.caret)
    host.do(*click(60, 120), {"type": "edit", "command": "moveEnd"})
    check(at(50 + 2 + 5 + 36, 100 + 2 + 7), "in a frame it is where that is on the page", host.caret)
    host.open("/next")
    check(host.until(lambda: host.caret is None, 5), "and none in the next document", host.caret)
    host.open("/carets")
    host.do(*click(20, 30))
    check(at(10, 20), "there is one", host.caret)
    host.ask("navigate", url=host.origin + "/cut")
    check(host.until(lambda: host.caret is None, 5), "and none where no page came", host.caret)


def leaving(host):
    """A page that asks before it is left has its user asked, where he touched it and it goes of itself or by him."""
    value = lambda source: host.ask("evaluate", source=source, args=[])["result"]["value"]
    answer = lambda accept: host.say({"answer": {"page": 0, "dialog": host.dialog["number"], "accept": accept}})
    said = lambda: json.dumps(host.ask("console")["result"])

    def unsaved(how, touched=True):
        host.dialog = None
        host.open("/unsaved?how=" + how)
        value("() => { localStorage.told = 0 }")
        if touched:
            host.do(*click(300, 250))

    at = lambda path: host.until(lambda: host.page["url"].endswith(path) and host.page["loaded"], 5)
    host.show(dialogs=True)
    for how in ("prevent", "text", "handler", "frame"):
        unsaved(how)
        host.do(*click(20, 20))
        check(host.until(lambda: host.dialog, 5), f"a page that asks by {how} has its user asked", host.dialog)
        check({**host.dialog, "number": ""} == {"number": "", "kind": "leave", "origin": host.origin, "text": "", "offered": ""}, "in no words of its own", host.dialog)
        host.dialog, number = None, host.dialog["number"]
        host.say({"answer": {"page": 0, "dialog": number, "accept": False}})
        found = value("() => [location.pathname, localStorage.told, kind]")
        check(found == ["/unsaved", "1", ["BeforeUnloadEvent", True, ""]] and host.dialog is None, "it stays where he says so, and was asked once", (found, host.dialog))
        host.do(*click(20, 20))
        check(host.until(lambda: host.dialog, 5), "and is asked again the next time", None)
        answer(True)
        check(at("/next"), "it goes where he says so", host.page)
    for how, touched in (("empty", True), ("none", True), ("prevent", False)):
        unsaved(how, touched)
        host.ask("evaluate", source="() => { setTimeout(() => { location = '/next' }) }", args=[])
        check(at("/next") and host.dialog is None and value("() => localStorage.told") == "1", f"no question of one that {'asks for none' if touched else 'he did not touch'}, though it is told", (how, host.page))
    # A frame that goes elsewhere by itself is left as well, and the page around it is not.
    unsaved("frame")
    value("() => { window.inner = document.querySelector('iframe').contentWindow; inner.onbeforeunload = e => { window.heard = (window.heard ?? 0) + 1; e.preventDefault() }; inner.location = '/next' }")
    check(host.until(lambda: host.dialog, 5) and host.dialog["kind"] == "leave", "a frame that is left asks too", host.dialog)
    answer(False)
    check(value("() => [document.querySelector('iframe').contentDocument.title, heard, localStorage.told]") == ["", 1, "0"], "and stays", None)
    host.dialog = None
    value("() => { inner.location = '/next' }")
    check(host.until(lambda: host.dialog, 5), "or goes", None)
    answer(True)
    end = time.monotonic() + 5
    while (title := value("() => document.querySelector('iframe').contentDocument.title")) != "Next" and time.monotonic() < end:
        time.sleep(0.05)
    check(title == "Next" and value("() => [location.pathname, heard]") == ["/unsaved", 2], "where he says so", title)
    # The program's own hand is not the user's.
    unsaved("prevent", False)
    host.ask("click", node=host.ask("query", selector="p")["result"]["node"])
    host.ask("input", events=click(20, 20))
    check(at("/next") and host.dialog is None, "nor after a program's own clicks", host.page)
    for method, params in (("navigate", {"url": host.origin + "/form"}), ("reload", {})):
        unsaved("prevent")
        check(host.ask(method, **params)["ok"] and host.dialog is None, f"none for the program's own {method}", host.dialog)
        check(value("() => localStorage.told") == "1", "of which the page is told all the same", None)
    unsaved("prevent")
    host.do(*click(20, 20))
    check(host.until(lambda: host.dialog, 5), "while he is asked", None)
    began = time.monotonic()
    check(host.ask("navigate", url=host.origin + "/form")["ok"] and at("/form") and host.dialog is None and time.monotonic() - began < 2.5, "the program goes its own way", (host.page, time.monotonic() - began))
    unsaved("prevent")
    host.do(*click(20, 20))
    check(host.until(lambda: host.dialog, 5), "where nobody answers", None)
    check(value("() => location.pathname") == "/unsaved" and "nobody said" in said(), "it stays as a command's time runs out, and the console says so", host.page)
    for how, ends in (("hides the page", lambda: host.say({"hide": {"page": 0}})), ("has no dialogs any more", lambda: host.show())):
        host.show(dialogs=True)
        unsaved("prevent")
        host.do(*click(20, 20))
        check(host.until(lambda: host.dialog, 5), "asked once more", None)
        ends()
        end = time.monotonic() + 5
        while not (url := host.ask("info")["result"]["url"] or "").endswith("/next") and time.monotonic() < end:
            time.sleep(0.05)
        check(url.endswith("/next"), f"it is left where the host {how}", url)
    unsaved("prevent")
    host.do(*click(20, 20))
    check(at("/next") and host.dialog is None, "and without asking by a host without dialogs", host.page)


leaving.more = {"timeoutMs": 4000}


def halves(host):
    """An event that was begun is a whole line, whatever flint writes next."""
    # A full pipe has 16 pieces of 4 KiB at the most. Of lines that take three, four or five of them one at least is broken off then.
    for size in (9000, 13000, 17000):
        with tempfile.TemporaryDirectory() as folder:
            other = Host(host.launcher, host.origin, folder, {"events": True})
            broken_off(other, size)
            os.close(other.to)
            os.close(other.of)


def broken_off(host, size):
    host.show()
    host.ask("navigate", url=f"{host.origin}/hops?size={size}")
    host.until(lambda: host.page and host.page["loaded"] and host.picture)
    host.do(*click(20, 20))
    check(host.until(lambda: host.page["title"] == "Landed", 30), "the page goes on while the program does not read", host.page["title"])
    host.process.stdin.write(b'{"id": "broken off')
    host.process.stdin.close()
    time.sleep(0.5)
    rest = host.out
    while got := os.read(host.process.stdout.fileno(), 1 << 16):
        rest += got
    lines = rest.split(b"\n")
    good = []
    for line in lines[:-1]:
        try:
            good.append(json.loads(line))
        except ValueError:
            pass
    check(lines[-1] == b"" and len(good) == len(lines) - 1 and all("event" in line for line in good[:-1]), f"each line is whole, of lines of {size} characters", (len(good), len(lines) - 1))
    check(good[-1].get("ok") is False and good[-1]["error"]["code"] == "INVALID_REQUEST", "and the last says what was wrong", str(good[-1])[:100])
    host.process.wait(10)


def fails(host):
    """The host hears that a page could not be loaded, or is no more, and why."""
    host.show()
    host.open("/form")
    answer = host.ask("navigate", url="http://127.0.0.1:1/gone")
    check(not answer["ok"] and answer["error"]["code"] == "POLICY_DENIED" and not host.take(0.5), "a page that is not left tells nothing", host.page)
    answer = host.ask("navigate", url=host.origin + "/cut")
    code = answer["error"]["code"]
    check(host.until(lambda: host.page["failed"]), "a load that failed is told", host.page)
    check(host.page == {"page": 0, "generation": "0", "url": host.origin + "/cut", "origin": host.origin, "secure": True, "loaded": False, "title": "", "failed": code}, "by its address and the code that the program has", (code, host.page))
    children = lambda name: [int(row.split()[0]) for row in subprocess.run(["ps", "-o", "pid=,comm=", "--ppid", str(host.process.pid)], capture_output=True, text=True).stdout.split("\n") if name in row]
    host.open("/form")
    threading.Timer(0.5, lambda: os.kill(children("flint_network")[0], 9)).start()
    answer = host.ask("navigate", url=host.origin + "/never")
    check(host.until(lambda: host.page["failed"]) and not answer["ok"], "a helper that breaks as a page is on its way ends that", host.page)
    check((host.page["url"], host.page["failed"]) == (host.origin + "/never", answer["error"]["code"]), "and the host hears of the page and the code that the program has", (host.page, answer))
    host.open("/heavy")
    check(host.page["failed"] is None, "the next document has not failed", host.page)
    host.do(*click(20, 20))
    check(host.until(lambda: host.page["failed"], 20) and host.page["failed"] == "RESOURCE_LIMIT" and host.page["url"].endswith("/heavy"), "a page that a limit ended is told of", host.page)
    host.open("/form")
    worker = children("flint_worker")[0]
    os.kill(worker, 9)
    check(host.until(lambda: host.page["failed"]) and host.page["failed"] == "PROCESS_CRASH" and host.page["url"].endswith("/form"), "and one whose process crashed", host.page)


def own_size(host, what):
    """The page is as large as the program has it, and no scale is left of the host's."""
    sizes = lambda: host.ask("evaluate", source="() => [innerWidth, innerHeight, devicePixelRatio]", args=[])["result"]["value"]
    end = time.monotonic() + 5
    while (found := sizes()) != [1280, 720, 1] and time.monotonic() < end:
        time.sleep(0.05)
    check(found == [1280, 720, 1] and host.ask("info")["result"]["viewport"] == {"width": 1280, "height": 720}, what, found)
    check(host.ask("viewport", width=800, height=600)["ok"], "which the program may change", None)


def leaves(host):
    """A host that ends the stream that it speaks on."""
    host.show(400, 300, 2)
    host.open("/form")
    os.close(host.to)
    host.to = os.open(os.devnull, os.O_WRONLY)
    check(host.until(lambda: host.over), "a host that ends its stream is told that the view is over", host.over)
    own_size(host, "and the page has the program's size again")


def deaf(host):
    """A host that takes nothing any more, though it speaks still."""
    host.show(400, 300, 2)
    host.open("/form")
    os.close(host.of)
    host.of, end = os.pipe()
    os.close(end)
    host.do(*click(20, 220))
    own_size(host, "once nobody takes the pictures the page has the program's size again")


def loads(host):
    """A host hears that a page has loaded each time, however the pictures of it went through the pipe."""
    host.show(1280, 720, 1.5)
    missed = []
    for count in range(60):
        path = ("/form", "/next")[count % 2]
        host.ask("navigate", url=host.origin + path)
        if not host.until(lambda: host.page and host.page["url"].endswith(path) and host.page["loaded"], 5):
            missed.append(count)
    check(missed == [], "the host is told of each page that has loaded", missed)


def titles(host):
    host.show()
    host.open("/long")
    check(host.page["title"] == "x" * 1023, "a long title is cut, and not within a character", host.page["title"][-3:])


def timed(host):
    """How long it takes from a key to the picture that has it: told, and held to no time."""
    host.show(1280, 720)
    host.open("/form")
    host.do(*click(20, 20))
    host.quiet()
    times = []
    for text in "abcdefghijklmno":
        began = time.monotonic()
        seen = host.do(*letter(text))
        check(host.until(lambda: host.seen >= seen), "a letter is seen", None)
        times.append((time.monotonic() - began) * 1000)
        host.quiet()
    print(f"from a key to the host's picture at 1280 x 720: median {statistics.median(times):.1f} ms, from {min(times):.1f} to {max(times):.1f}")


PARTS = [shows, types, typed, alike, keys, carets, hands, keeps, takes, parses, leaving, tells, halves, fails, asks, slow, loads, breaks, leaves, deaf, titles, timed]


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_address[1]}"
    for part in PARTS:
        if len(sys.argv) > 2 and part.__name__ not in sys.argv[2:]:
            continue
        with tempfile.TemporaryDirectory() as folder:
            host = Host(launcher_of(sys.argv[1]), origin, folder, getattr(part, "more", None))
            try:
                check(host.ready.get("event") == "ready", "flint is ready", host.ready)
                part(host)
                host.close()
            except Exception as error:
                check(False, f"{part.__name__} went to its end", repr(error))
                host.process.kill()
                print(host.process.stderr.read()[-600:].decode(errors="replace"))
        print(f"{part.__name__} ran")
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
