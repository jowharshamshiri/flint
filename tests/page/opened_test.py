"""Pages that a page opens (docs/specification.md §8.4, "Opened pages"): a service signs its user in by a window of another origin.

    opened_test.py FLINT [PART...]

This is the host and the program in one, and serves both origins.
"""

import http.server
import json
import os
import select
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

FAILURES = []
# An origin that is allowed, and where nobody answers.
DEAD = "http://127.0.0.1:9"


def check(good, what, seen=None):
    print(("ok   " if good else "FAIL ") + what + ("" if good else f": {seen}"), flush=True)
    if not good:
        FAILURES.append(what)


STYLE = "<!doctype html><meta charset=utf-8><style>body{margin:0}button,a.b{display:block;width:200px;height:40px;margin:0}</style>"
# `SERVICE` and `APP` stand for the two origins.
PAGES = {
    ("app", "/"): STYLE + """<title>App</title><button id=in>Sign in</button><button id=plain>Open</button><p id=who>nobody</p><script>
        var seen = [], opened = null;
        addEventListener('message', async e => { seen.push([e.data, e.origin, e.source === opened, e.isTrusted, e.ports.length]);
            if (e.origin !== 'SERVICE' || !e.data.code) return;
            const user = await (await fetch('/token?code=' + e.data.code)).text(); who.textContent = user; document.title = 'Signed in'; });
        document.getElementById('in').onclick = () => { opened = open('SERVICE/login?from=app', 'signin', 'width=480,height=320'); };
        plain.onclick = () => { opened = (window.how || (() => open('SERVICE/other')))(); };
    </script>""",
    ("app", "/token"): None,
    ("app", "/two"): STYLE + """<title>Two</title><style>iframe{display:block;border:0;width:200px;height:60px}</style><iframe></iframe><iframe></iframe><script>
        var got = null, one = frames[0], two = frames[1];
        two.eval("var tries = () => { got = open('SERVICE/other'); return got; }");
        onload = () => { one.document.body.innerHTML = '<button style="width:200px;height:40px">x</button>'; one.document.body.style.margin = 0;
            one.document.querySelector('button').onclick = () => { got = [two.tries(), open('', 'nowhere')]; }; };</script>""",
    ("app", "/shop"): STYLE + """<title>Shop</title><button id=in>Sign in</button><iframe></iframe><script>
        var seen = [], events = []; const inner = frames[0]; const read = () => [document.cookie.split('; ').sort(), localStorage.getItem('user'), localStorage.length, inner.localStorage.getItem('user')];
        for (const [name, w] of [['page', window], ['frame', inner]]) w.onstorage = e => events.push([name, e.key, e.oldValue, e.newValue, e.url, e.storageArea === w.localStorage]);
        onmessage = e => { seen.push([e.data, read()]); };
        document.getElementById('in').onclick = () => { window.w = open('/enter'); const late = setInterval(() => { if (w.closed) { clearInterval(late); window.last = read(); } }, 1); };</script>""",
    ("app", "/enter"): STYLE + """<title>Enter</title><button>Go on</button><script>onclick = async () => {
        document.cookie = 'session=ada; Path=/'; localStorage.user = 'ada'; opener.postMessage('in', '*');
        localStorage.user = 'ada'; await (await fetch('/sets')).text(); localStorage.user = 'bob'; localStorage.removeItem('none'); opener.postMessage('again', '*');
        // What a task writes behind a message may be there with it.
        await new Promise(r => setTimeout(r, 100)); localStorage.clear(); localStorage.clear(); document.cookie = 'session=; Path=/; Max-Age=0'; close(); };</script>""",
    ("app", "/sets"): "x",
    ("app", "/speaks"): STYLE + """<title>Speaks</title><button>x</button><script>let n = 0; document.querySelector('button').onclick = () => { setTimeout(() => {
        n++; localStorage.before = n; document.cookie = 'before=' + n; opener.postMessage(n, '*'); }, 500); };</script>""",
    ("app", "/asks"): STYLE + "<title>Asks</title><button>x</button><script>document.querySelector('button').onclick = () => { localStorage.wrote = 1; document.cookie = 'wrote=1'; alert('read'); localStorage.after = 1; };</script>",
    ("app", "/own"): STYLE + """<title>Own</title><button>x</button><script>var events = 0; onstorage = e => { if (e.storageArea === sessionStorage) events++; };
        const all = () => Object.entries(sessionStorage).sort(); document.querySelector('button').onclick = () => { localStorage.seen = JSON.stringify(all()); };
        onmessage = e => { if (e.data === 'read') e.source.postMessage([all(), events], '*'); else if (e.data === 'size') e.source.postMessage(all().join('').replaceAll(',', '').length, '*');
            else if (typeof e.data === 'number') { let got; try { sessionStorage.b = 'y'.repeat(e.data); got = sessionStorage.b.length; } catch (x) { got = x.name; } e.source.postMessage(got, '*'); } else if (Array.isArray(e.data) && opener) sessionStorage[e.data[0]] = e.data[1]; };</script>""",
    ("app", "/says"): STYLE + """<title>Says</title><button>x</button><script>const room = new BroadcastChannel('room'), back = new BroadcastChannel('back'), me = location.search.slice(1);
        var heard = []; back.onmessage = e => heard.push(e.data);
        room.onmessage = e => { back.postMessage([me, e.data, e.origin, e.source, localStorage.said ?? null]); }; </script>""",
    ("service", "/says"): STYLE + """<title>Says</title><button>x</button><script>const room = new BroadcastChannel('room'), back = new BroadcastChannel('back'), me = location.search.slice(1);
        var heard = []; back.onmessage = e => heard.push(e.data);
        room.onmessage = e => { back.postMessage([me, e.data, e.origin, e.source, localStorage.said ?? null]); }; </script>""",
    ("app", "/room"): STYLE + "<title>Room</title><button>x</button><script>window.write = (k, n) => { try { localStorage.setItem(k, 'x'.repeat(n)); return true; } catch (e) { return e.name; } }; onmessage = e => { const [k, n] = e.data; e.source.postMessage([write(k, n), localStorage.length], '*'); }</script>",
    ("app", "/frame"): STYLE + """<title>Frame</title><style>iframe{display:block;border:0;width:200px;height:120px}</style><script>
        const f = document.createElement('iframe'); f.sandbox = 'allow-same-origin allow-scripts ' + decodeURIComponent(location.search.slice(1));
        f.srcdoc = '<style>body{margin:0}button,a{display:block;width:200px;height:40px}</style><button>x</button><a target=_blank rel=opener href="SERVICE/other">y</a>'; document.documentElement.append(f);
        var got; f.onload = () => { f.contentDocument.querySelector('button').onclick = () => { got = f.contentWindow.eval("open('SERVICE/other')"); }; };</script>""",
    ("app", "/same"): STYLE + "<title>Same</title><script>onmessage = e => e.source.postMessage(['same', e.data, opener === e.source], e.origin)</script>",
    ("service", "/login"): STYLE + "<title>Log in</title><form action=/consent method=post><button id=go>Go on</button><input name=user value=ada></form>",
    ("service", "/consent"): STYLE + "<title>Consent</title><script>setTimeout(() => location = '/done?code=' + 42, 50)</script>",
    ("service", "/took"): STYLE + "<title>Took</title>",
    ("app", "/took"): STYLE + "<title>Took</title>",
    ("service", "/done"): STYLE + """<title>Done</title><script>
        opener.postMessage({ code: new URLSearchParams(location.search).get('code'), at: new Date(5), name: window.name, more: [1n, new Map([['k', new Uint8Array([7])]])] }, 'APP'); window.close();</script>""",
    ("service", "/other"): STYLE + """<title>Other</title><script>
        onmessage = e => { let got; try { got = [e.data, e.origin, e.source === opener]; } catch (x) { got = x.name; } e.source && e.source.postMessage(got, '*'); };
        if (opener) opener.postMessage('ready', '*');</script>""",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.urlsplit(self.path)
        body = PAGES.get((self.server.named, path.path))
        if path.path == "/token":
            body = "Ada of code " + urllib.parse.parse_qs(path.query)["code"][0]
        self.server.asked.append((self.command, self.path, dict(self.headers)))
        if path.path == "/hop":
            # Sent on with its body, at once or later.
            given = urllib.parse.parse_qs(path.query)
            time.sleep(float(given.get("after", ["0"])[0]))
            self.send_response(307)
            self.send_header("Location", given["to"][0])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        headers = self.server.more.get(path.path, {})
        body = (body or "").replace("SERVICE", self.server.service).replace("APP", self.server.app).encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.server.posted.append((self.path, self.headers["Content-Type"], self.rfile.read(int(self.headers["Content-Length"]))))
        self.do_GET()

    def log_message(self, *args):
        pass


def serve(named):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.named, server.asked, server.more, server.posted = named, [], {}, []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


class Host:
    def __init__(self, launcher, origins, folder, pages=True):
        config = os.path.join(folder, "flint.json")
        with open(config, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": origins + [DEAD], "timeoutMs": 20000, "events": True}, out)
        theirs, self.to = os.pipe()
        self.of, ours = os.pipe()
        place = lambda: (os.dup2(theirs, 3), os.dup2(ours, 4))
        self.process = subprocess.Popen([launcher, "run", "--config", config, "--view"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, preexec_fn=place, pass_fds=(3, 4, theirs, ours), env={})
        os.close(theirs)
        os.close(ours)
        self.out, self.unread, self.count, self.number = b"", b"", 0, 0
        # What the host has of each page, and what it was told in order; what the program was told of the session.
        self.pages, self.words, self.session, self.shows = {}, [], None, True
        self.ready = self.line()
        self.show(0, pages=pages)

    def line(self):
        while True:
            while b"\n" not in self.out:
                self.take(0)
                if select.select([self.process.stdout], [], [], 0.05)[0]:
                    got = os.read(self.process.stdout.fileno(), 1 << 16)
                    if not got:
                        raise EOFError("flint's standard output ended: " + self.process.stderr.read().decode())
                    self.out += got
            line, self.out = self.out.split(b"\n", 1)
            line = json.loads(line)
            if line.get("event") != "session":
                return line
            self.session = line

    def ask(self, method, **params):
        self.count += 1
        self.process.stdin.write(json.dumps({"id": str(self.count), "method": method, "params": params}).encode() + b"\n")
        self.process.stdin.flush()
        answer = self.line()
        return answer["result"] if answer["ok"] else answer["error"]["code"]

    def run(self, source):
        answer = self.ask("evaluate", source=source)
        return answer["value"] if isinstance(answer, dict) else answer

    def say(self, words):
        body = b"\x01" + json.dumps(words).encode()
        os.write(self.to, struct.pack(">I", len(body)) + body)

    def show(self, page, width=400, height=300, **more):
        self.say({"show": {"page": page, "width": width, "height": height, "scale": 1, **more}})

    def click(self, page, x, y):
        self.number += 1
        place = {"x": x, "y": y, "button": "left"}
        self.say({"input": {"page": page, "number": str(self.number), "generation": self.pages[page]["generation"],
                            "events": [{"type": "move", "x": x, "y": y}, {"type": "down", **place}, {"type": "up", **place}]}})

    def take(self, wait):
        if not select.select([self.of], [], [], wait)[0]:
            return False
        got = os.read(self.of, 1 << 20)
        self.unread += got
        while len(self.unread) >= 4 and len(self.unread) >= 4 + (length := struct.unpack(">I", self.unread[:4])[0]):
            body, self.unread = self.unread[4 : 4 + length], self.unread[4 + length :]
            if body[0] != 1:
                page = struct.unpack(">I", body[1:5])[0]
                self.pages.setdefault(page, {})["pictures"] = self.pages.get(page, {}).get("pictures", 0) + 1
                continue
            for name, value in json.loads(body[1:]).items():
                self.words.append((name, value))
                if name == "opens" and self.shows:
                    self.show(value["page"], value["width"] or 400, value["height"] or 300)
                if name == "page":
                    self.pages[value["page"]] = {**self.pages.get(value["page"], {}), **value}
                if name == "closes":
                    self.pages.pop(value["page"], None)
        return bool(got)

    def flood(self, page, size, seconds=10):
        """Moves the pointer over a page until the host has written so many bytes: false if flint does not take them in that time."""
        self.number += 1
        body = b"\x01" + json.dumps({"input": {"page": page, "number": str(self.number), "generation": self.pages[page]["generation"], "events": [{"type": "move", "x": x % 200, "y": 5} for x in range(256)]}}).encode()
        left, ends = (struct.pack(">I", len(body)) + body) * (size // len(body) + 1), time.monotonic() + seconds
        os.set_blocking(self.to, False)
        while left and time.monotonic() < ends:
            self.take(0)
            if select.select([], [self.to], [], 0.05)[1]:
                left = left[os.write(self.to, left[: 1 << 16]) :]
        os.set_blocking(self.to, True)
        return not left

    def until(self, done, seconds=20):
        ends = time.monotonic() + seconds
        while time.monotonic() < ends:
            if got := done():
                return got
            self.take(0.05)
            if select.select([self.process.stdout], [], [], 0)[0]:
                self.out += os.read(self.process.stdout.fileno(), 1 << 16)
                while b"\n" in self.out:
                    line, self.out = self.out.split(b"\n", 1)
                    self.session = json.loads(line)
        return None

    def at(self, page, title, seconds=20):
        """Waits until a page has this title, and has loaded."""
        return self.until(lambda: self.pages.get(page, {}).get("title") == title and self.pages[page]["loaded"], seconds)

    def told(self, name):
        return [value for known, value in self.words if known == name]

    def newest(self):
        return self.told("opens")[-1]["page"]

    def processes(self):
        """The session's processes, by their ids and names."""
        out, pids = [], [self.process.pid]
        for pid in pids:
            for task in os.listdir(f"/proc/{pid}/task"):
                with open(f"/proc/{pid}/task/{task}/children", encoding="ascii") as children:
                    pids += map(int, children.read().split())
            with open(f"/proc/{pid}/comm", encoding="ascii") as comm:
                out.append((pid, comm.read().strip()))
        return out

    def memory(self):
        """What each of them has resident, in MiB, as the launcher counts it."""
        out = []
        for pid, name in self.processes():
            with open(f"/proc/{pid}/statm", encoding="ascii") as statm:
                out.append((name, round(int(statm.read().split()[1]) * 4096 / (1 << 20), 1)))
        return out

    def close(self):
        answer = self.ask("close")
        self.process.stdin.close()
        status = self.process.wait(10)
        check(answer == {} and status == 0, "close ends the session, and flint with 0", (answer, status))


def signs_in(host, app, service):
    """As a service does it: a click, a window of another origin that goes on twice, a message, and the end."""
    host.ask("navigate", url=app + "/")
    host.at(0, "App")
    alone = host.memory()
    host.click(0, 20, 20)
    check(host.until(lambda: host.told("opens")) and host.told("opens") == [{"page": 1, "by": 0, "popup": True, "width": 480, "height": 320}], "a click opens a window, and the host is told of it", host.words[-5:])
    check(host.at(1, "Log in") and host.pages[1]["origin"] == service and host.pages[1]["url"] == service + "/login?from=app", "which shows the service's page, by its own origin", host.pages)
    check(host.until(lambda: host.pages[1].get("pictures")), "and is painted")
    both = host.memory()
    check(host.run("() => [opened.closed, opened === open('', 'signin'), seen.length]") == [False, True, 0], "its opener knows that it is there, and finds it by its name")
    told = host.until(lambda: host.session and len(host.session["pages"]) == 2 and host.session["pages"][1]["url"] and host.session)
    check(told and told["pages"] == [{"page": "0", "opener": None, "url": app + "/", "refused": None}, {"page": "1", "opener": "0", "url": service + "/login?from=app", "refused": None}], "the program is told of both", host.session)
    host.click(1, 20, 20)
    check(host.at(0, "Signed in"), "the window goes on by a form and by a script, and the opener with what it was told", (host.pages, host.ask("console"), host.run("() => seen")))
    check(host.until(lambda: host.told("closes") == [{"page": 1}]), "and it has closed itself", host.words[-4:])
    check(host.run("() => [who.textContent, opened.closed, seen.length, seen[0].slice(1), seen[0][0].code, seen[0][0].name, seen[0][0].at.getTime(), typeof seen[0][0].more[0], seen[0][0].more[1].get('k')[0]]")
          == ["Ada of code 42", True, 1, [service, True, True, 0], "42", "signin", 5, "bigint", 7], "the message came whole, from the window that was opened and of the service's origin", host.run("() => seen"))
    check(host.until(lambda: len(host.session["pages"]) == 1), "the program is told that it is gone", host.session)
    after = host.memory()
    for when, processes in (("alone", alone), ("with the window", both), ("after it", after)):
        print(f"     {when}: {sum(size for _, size in processes):.0f} MiB: " + ", ".join(f"{name} {size}" for name, size in processes))


def opened(host, how, title="Other"):
    """Has page 0 open a window by a click, as `how` says: its number, once its document is there."""
    count = len(host.told("opens"))
    host.run("() => { window.how = " + how + "; seen.length = 0; opened = null; }")
    host.click(0, 20, 60)
    if not host.until(lambda: len(host.told("opens")) > count):
        return None
    number = host.newest()
    return number if title is None or host.at(number, title) else None


NAMES = "const name = f => { try { return [f()]; } catch (e) { return e.name; } };"


def reaches(host, app, service):
    """What an opener may do with the window, and what it may not."""
    host.ask("navigate", url=app + "/")
    host.at(0, "App")
    page = opened(host, "() => open('SERVICE/other')".replace("SERVICE", service))
    check(host.until(lambda: host.run("() => seen.length") == 1) and host.run("() => seen[0][0]") == "ready", "the window speaks to its opener")
    got = host.run("() => { " + NAMES + """ const w = opened, l = w.location; return [name(() => w.document), name(() => w.foo), name(() => { w.foo = 1; }), name(() => l.href), name(() => l.assign), name(() => 'x' in w), name(() => w[0]),
        name(() => w.closed), name(() => w.length), name(() => w.opener), name(() => w === w.window && w === w.self && w === w.top && w === w.parent && w === w.frames), name(() => w.then), name(() => Object.getPrototypeOf(w)),
        Reflect.ownKeys(w).map(String).slice(0, 14), name(() => w.postMessage({}, '*', [new MessageChannel().port1])), name(() => w.postMessage(() => 1, '*')), name(() => w.postMessage('x'.repeat(600000), '*')), name(() => w.postMessage(1, 'no URL')), typeof w.blur()]; }""")
    check(got == ["SecurityError"] * 7 + [[False], [0], [None], [True], [None], [None], ["window", "self", "location", "close", "closed", "focus", "blur", "frames", "length", "top", "opener", "parent", "postMessage", "then"],
                  "DataCloneError", "DataCloneError", "DataCloneError", "SyntaxError", "undefined"], "what any origin may use, and no more", got)
    host.run("() => { seen.length = 0; opened.postMessage('for another', 'https://other.example'); opened.postMessage('for anyone', '*'); opened.postMessage('for it', '" + service + "'); opened.postMessage('by default'); }")
    got = host.until(lambda: len(seen := host.run("() => seen.map(s => s[0])")) == 2 and seen)
    check(got == [["for anyone", app, True], ["for it", app, True]], "a message is heard by the origin that it is for alone", host.run("() => seen"))
    # It is sent elsewhere, and is there still.
    host.run("() => { opened.location = 'SERVICE/login'; }".replace("SERVICE", service))
    check(host.at(page, "Log in"), "its opener sends it elsewhere", host.pages)
    host.run("() => { opened.location.replace('/same'); }")
    check(host.at(page, "Same") and host.pages[page]["origin"] == app, "and to a page of its own origin, by an address that is relative to it", host.pages)
    got = host.until(lambda: isinstance(where := host.run("() => { " + NAMES + " return name(() => opened.location.href); }"), list) and where)
    check(got == [app + "/same"], "whose address it may read then", got)
    got = host.run("() => new Promise(r => { onmessage = e => r(e.data); opened.postMessage({ a: [1] }, location.origin); })")
    check(got == ["same", {"a": [1]}, True], "while a command waits the two go on speaking", got)
    check(host.run("() => { " + NAMES + " return name(() => opened.document); }") == "SecurityError", "but its document is in another process")
    host.run("() => { opened.close(); }")
    check(host.until(lambda: {"page": page} in host.told("closes")) and host.run("() => opened.closed") is True, "its opener closes it")
    host.run("() => { opened.postMessage('nobody', '*'); opened.location = '/'; opened.close(); }")
    check(host.ask("info")["url"] == app + "/", "and nothing comes of what is asked of it then")


def blocks(host, app, service):
    """Where no window is opened."""
    host.ask("navigate", url=app + "/")
    host.at(0, "App")
    check(host.run("() => open('/same')") is None and host.told("opens") == [], "script alone opens none")
    words = [entry["message"] for entry in host.ask("console")["entries"]]
    check(any("window was not opened" in word for word in words), "and the console says so", words)
    first = opened(host, "() => { window.second = open('SERVICE/other'); const w = open('SERVICE/other'); window.third = w; return second; }".replace("SERVICE", service))
    check(first and len(host.told("opens")) == 1 and host.run("() => third") is None, "a click opens one alone", host.told("opens"))
    check(opened(host, "() => { window.got = ['javascript:1', 'data:,x', 'https://nowhere.example/'].map(u => open(u)); }", None) is None and host.run("() => got") == [None, None, None], "none for script, for data and for an origin that is not allowed")
    check(host.until(lambda: host.session["pages"][0]["refused"] == "https://nowhere.example"), "which the program is told of", host.session)
    before = len(host.ask("console")["entries"])
    apart = opened(host, "() => { window.got = open('SERVICE/other', '', 'noopener'); }".replace("SERVICE", service))
    words = [entry["message"] for entry in host.ask("console")["entries"][before:]]
    check(apart and host.run("() => [got, seen.length]") == [None, 0] and not any("window was not opened" in word for word in words), "one without an opener is opened, and script gets null", (apart, words))
    check(host.session["pages"][-1]["opener"] is None, "nor does the program see one", host.session)
    opened(host, "() => open('SERVICE/other')".replace("SERVICE", service))
    check(len(host.pages) == 4 and opened(host, "() => open('SERVICE/other')".replace("SERVICE", service), None) is None, "there are four pages at the most", host.pages.keys())
    # The user closes one, and there is room again.
    host.say({"end": {"page": first}})
    check(host.until(lambda: {"page": first} in host.told("closes")) and host.run("() => second.closed") is True, "the host ends one")
    check(opened(host, "() => open('SERVICE/other')".replace("SERVICE", service)), "and another finds room")
    host.say({"hide": {"page": 0}})
    host.show(0)
    host.until(lambda: False, 0.3)
    check(opened(host, "() => { window.got = open('SERVICE/other'); }".replace("SERVICE", service), None) is None and host.run("() => got") is None, "a host that shows no other pages opens none")


def links(host, app, service):
    """Links and forms that name another window."""
    host.ask("navigate", url=app + "/")
    host.at(0, "App")
    link = "document.body.innerHTML = `<a class=b %s href=SERVICE/other>x</a><form action=SERVICE/other target=_blank><button>y</button></form>`".replace("SERVICE", service)

    def follows(attributes, y=20):
        count = len(host.told("opens"))
        host.run("() => { seen.length = 0; " + link % attributes + " }")
        host.click(0, 20, y)
        host.until(lambda: len(host.told("opens")) > count, 5)
        number = host.newest() if len(host.told("opens")) > count else None
        if number:
            host.at(number, "Other")
            host.until(lambda: False, 0.3)
        got = (number is not None, host.run("() => seen.length"))
        if number:
            host.say({"end": {"page": number}})
            host.until(lambda: number not in host.pages)
        return got

    check(follows("target=_blank") == (True, 0), "a link to a new window, which does not know its opener")
    check(follows("target=_blank rel=opener") == (True, 1), "but where it says so")
    check(follows("target=named") == (True, 1), "one that has a name does")
    check(follows("target=named rel=noreferrer") == (True, 0), "but where it says not")
    referrers = [headers.get("Referer") for _, path, headers in host.servers["service"].asked if path.startswith("/other")]
    check(referrers[-2:] == [app + "/", None], "and the service is told of the page, or not", referrers)
    check(follows("", 60) == (True, 0), "and a form")
    check(host.ask("info")["url"] == app + "/", "and the page stays where it is")


def posts(host, app, service):
    """Forms that post into another window."""
    (sender, receiver) = (host.servers["app"], host.servers["service"])
    hop = lambda to, after=0, at=service: at + "/hop?" + urllib.parse.urlencode({"to": to, "after": after})

    def starts(policy=None):
        """The page with a window that it opened by the name `w`."""
        sender.more["/"] = {"Content-Security-Policy": policy} if policy else {}
        host.ask("navigate", url=app + "/")
        host.at(0, "App")
        page = opened(host, f"() => open('{service}/other', 'w')")
        host.run("() => { window.against = []; document.addEventListener('securitypolicyviolation', e => against.push(e.effectiveDirective)); }")
        receiver.posted.clear()
        sender.posted.clear()
        return page

    def sends(to, kind="application/x-www-form-urlencoded", target="w"):
        host.run("""() => { const f = document.createElement('form'); f.method = 'post'; f.action = TO; f.enctype = KIND; f.target = TARGET;
            f.innerHTML = '<input name=user value="ada &amp; co">'; document.body.append(f); f.submit(); }""".replace("TO", json.dumps(to)).replace("KIND", json.dumps(kind)).replace("TARGET", json.dumps(target)))

    def ends(page):
        host.say({"end": {"page": page}})
        host.until(lambda: page not in host.pages)

    arrived = lambda path: [(kind, body) for at, kind, body in receiver.posted if at == path]
    page = starts()
    sends(service + "/took")
    check(host.until(lambda: host.at(page, "Took")) and arrived("/took") == [("application/x-www-form-urlencoded", b"user=ada+%26+co")], "a form posts its body and its type into a window that is there", receiver.posted)
    ends(page)
    page = starts()
    sends(service + "/took", "multipart/form-data")
    host.at(page, "Took")
    (kind, body), = arrived("/took") or [("", b"")]
    check(kind.startswith("multipart/form-data; boundary=") and b'name="user"\r\n\r\nada & co\r\n' in body and kind.split("=")[1].encode() in body, "and one with its boundary", (kind, body))
    check(host.ask("info")["url"] == app + "/", "and the page that has the form stays where it is")
    ends(page)
    receiver.posted.clear()
    count = len(host.told("opens"))
    host.run("() => { document.body.innerHTML = `<form action=TO/took target=_blank method=post><input type=hidden name=a value=b><button>y</button></form>`; }".replace("TO", service))
    host.click(0, 20, 20)
    check(host.until(lambda: len(host.told("opens")) > count) and host.at(host.newest(), "Took") and arrived("/took") == [("application/x-www-form-urlencoded", b"a=b")], "one that names a new window posts into that", receiver.posted)
    ends(host.newest())
    page = starts()
    receiver.more["/other"] = {"Content-Security-Policy": "form-action 'none'"}
    host.run(f"() => {{ open('{service}/other', 'w'); }}")
    host.until(lambda: False, 1)
    sends(hop(service + "/took"))
    check(host.at(page, "Took") and len(arrived("/took")) == 1, "the form-action of the document that goes does not decide, and a redirect takes the body on", receiver.posted)
    del receiver.more["/other"]
    ends(page)
    # A policy names no host by its address: the page's own origin is the one that its forms may go to.
    asked = lambda: [urllib.parse.urlsplit(at).path for at, _, _ in sender.posted]
    against = lambda: host.run("() => against")
    page = starts("form-action 'self'")
    sends(hop(hop(app + "/took", at=app), at=app))
    check(host.at(page, "Took") and asked() == ["/hop", "/hop", "/took"] and against() == [], "a redirect goes where the sender's form-action lets it, each time", (sender.posted, against()))
    ends(page)
    page = starts("form-action 'self'")
    sends(hop(hop(service + "/took", at=app), at=app))
    told = host.until(lambda: against() == ["form-action"])
    check(told and not host.at(page, "Took", 1) and asked() == ["/hop", "/hop"] and arrived("/took") == [], "and not where it forbids that, of which the sender hears", (against(), sender.posted, receiver.posted))
    ends(page)
    for policy, goes in (("form-action 'self'", False), (None, True)):
        page = starts(policy)
        sends(hop(service + "/took", 1.5, at=app))
        host.until(lambda: asked() == ["/hop"])
        host.ask("navigate", url=app + "/same")
        took = bool(host.at(page, "Took", 20 if goes else 3))
        check(took == goes and len(arrived("/took")) == goes and asked() == ["/hop"], "once the sender is gone, " + ("and had none, it goes on" if goes else "its form-action lets no redirect through"), (sender.posted, receiver.posted))
        ends(page)
    # One byte more than a navigation may have goes nowhere, not into the page itself either; and one that has all of it arrives whole.
    most = 10 * 1024 * 1024 - len("application/x-www-form-urlencoded") - len(service + "/took")
    page = starts()
    told = lambda: sum("10 MiB" in str(entry) for entry in host.ask("console")["entries"])
    for length, goes in ((most + 1, False), (most, True)):
        for target in ("w", "_blank", "_self"):
            receiver.posted.clear()
            count, before = len(host.told("opens")), told()
            host.run("""() => { const f = document.createElement('form'); f.method = 'post'; f.action = TO; f.target = TARGET; f.innerHTML = '<input type=hidden name=a>'; f.firstChild.value = 'x'.repeat(SIZE);
                document.body.innerHTML = '<button>y</button>'; document.body.append(f); document.querySelector('button').onclick = () => { f.submit(); }; }""".replace("TO", json.dumps(service + "/took")).replace("TARGET", json.dumps(target)).replace("SIZE", str(length - 2)))
            host.click(0, 20, 20)
            host.until(lambda: arrived("/took"), 20 if goes else 1)
            new = len(host.told("opens")) - count
            body = arrived("/took")[0][1] if arrived("/took") else None
            there = host.ask("info")
            where = {"w": "a window that is there", "_blank": "a new one", "_self": "the page itself"}[target]
            if goes:
                check(body == b"a=" + b"x" * (length - 2), f"a form with the most that it may have arrives whole in {where}", body and len(body))
            else:
                said = told() - before
                check(body is None and new == 0 and there["url"] == app + "/" and there["state"] == "Ready" and said == 1, f"one byte more goes nowhere, and the console says so: {where}", (body and len(body), new, there, said))
    del sender.more["/"]


def policies(host, app, service):
    """Cross-Origin-Opener-Policy (HTML §7.1.3)."""
    more = host.servers["service"].more
    for policy, known in (("same-origin", False), ("same-origin-allow-popups", False), ("noopener-allow-popups", False), ("unsafe-none", True)):
        more["/other"] = {"Cross-Origin-Opener-Policy": policy}
        host.ask("navigate", url=app + "/")
        host.at(0, "App")
        page = opened(host, "() => open('SERVICE/other')".replace("SERVICE", service))
        host.until(lambda: False, 0.5)
        got = host.run("() => [opened.closed, seen.length]")
        check(page and got == ([False, 1] if known else [True, 0]), f"a service with {policy} " + ("knows its opener" if known else "is for itself, and closed to who opened it"), got)
        host.say({"end": {"page": page}})
        host.until(lambda: page not in host.pages)
    del more["/other"]
    for policy in ("same-origin-allow-popups", "noopener-allow-popups"):
        host.servers["app"].more["/"] = {"Cross-Origin-Opener-Policy": policy}
        host.ask("navigate", url=app + "/")
        host.at(0, "App")
        page = opened(host, "() => open('SERVICE/other')".replace("SERVICE", service))
        check(page and host.until(lambda: host.run("() => [opened.closed, seen.length]") == [False, 1]), f"a page with {policy} keeps those that it opens")
        host.say({"end": {"page": page}})
        host.until(lambda: page not in host.pages)
    del host.servers["app"].more["/"]


def outlives(host, app, service):
    """What is left where a page goes or breaks."""
    host.ask("navigate", url=app + "/")
    host.at(0, "App")
    page = opened(host, "() => open('SERVICE/other', 'kept')".replace("SERVICE", service))
    host.ask("navigate", url=app + "/same")
    check(host.at(0, "Same") and page in host.pages and {"page": page} not in host.told("closes"), "an opened page outlives its opener's document")
    host.ask("navigate", url=app + "/")
    host.at(0, "App")
    host.click(0, 20, 60)
    host.run("() => { window.how = () => open('', 'kept'); }")
    host.click(0, 20, 60)
    check(host.until(lambda: host.run("() => opened && opened.closed === false && seen.length") == 0) is not None, "and is found by its name again", host.run("() => seen"))
    gone = opened(host, "() => open('" + DEAD + "/')", None)
    host.until(lambda: host.pages.get(gone, {}).get("failed"))
    check(gone and host.pages.get(gone, {}).get("failed"), "a window whose document does not come says why", host.pages.get(gone))
    check(host.run("() => document.title") == "App", "and its opener goes on")


def deeds(host, app, service):
    """What the user does in a document is for that one and those around it."""
    host.ask("navigate", url=app + "/two")
    host.at(0, "Two")
    host.click(0, 20, 20)
    check(host.until(lambda: host.run("() => got !== null && got.length") == 2) and host.run("() => got.map(w => w && w.closed)") == [None, False], "a click in a frame opens a window for it, and none for the frame beside it", host.run("() => got && got.map(String)"))
    check(host.until(lambda: len(host.told("opens")) == 1), "which the host is told of", host.told("opens"))


def sandboxes(host, app, service):
    """A frame in a sandbox opens what that allows."""
    for words, opens in (("", False), ("allow-popups", False), ("allow-popups allow-popups-to-escape-sandbox", True)):
        for what, y in (("script", 20), ("a link", 60)):
            host.ask("navigate", url=app + "/frame?" + urllib.parse.quote(words))
            host.at(0, "Frame")
            count = len(host.told("opens"))
            host.click(0, 20, y)
            host.until(lambda: len(host.told("opens")) > count, 5 if opens else 0.5)
            check((len(host.told("opens")) > count) == opens, f"a frame of '{words}' opens {'a' if opens else 'no'} window by {what}", host.told("opens")[count:])
            check(host.run("() => [location.pathname, f.contentWindow.location.href]") == ["/frame", "about:srcdoc"], "  and nothing else goes there", host.ask("info"))
            if len(host.told("opens")) > count:
                host.say({"end": {"page": host.newest()}})
                host.until(lambda: host.newest() not in host.pages)


def shares(host, app, service):
    """What one page writes to cookies and storage another of its site reads, in the order in which it was written."""
    host.servers["app"].more["/sets"] = {"Set-Cookie": "token=t1; Path=/", "Cache-Control": "no-store"}
    host.ask("navigate", url=app + "/shop")
    host.at(0, "Shop")
    host.click(0, 20, 20)
    host.at(1, "Enter")
    host.click(1, 20, 20)
    got = host.until(lambda: host.run("() => window.last && seen.length === 2 ? [seen, last] : null"))
    check(got and got[0][0] == ["in", [["session=ada"], "ada", 1, "ada"]], "a window signs its user in at the site, and the opener has it in its handler", got)
    check(got and got[0][1] == ["again", [["session=ada", "token=t1"], "bob", 1, "bob"]], "and what a response set there", got)
    check(got and got[1] == [["token=t1"], None, 0, None], "what it wrote before it closed is there as it is closed", got)
    enter = app + "/enter"
    wanted = [["user", None, "ada", enter, True], ["user", "ada", "bob", enter, True], [None, None, None, enter, True]]
    events = host.run("() => events")
    check([e[1:] for e in events if e[0] == "page"] == wanted and [e[1:] for e in events if e[0] == "frame"] == wanted, "each change that is one is told to every document of the origin", events)
    del host.servers["app"].more["/sets"]
    # A page that reads again and again what it writes itself finds that, whatever the other writes meanwhile.
    page = None
    host.ask("navigate", url=app + "/room")
    host.at(0, "Room")
    host.run("() => { localStorage.clear(); document.querySelector('button').onclick = () => { window.w = open('/room'); }; }")
    host.click(0, 20, 20)
    page = host.until(lambda: host.newest() if len(host.told("opens")) == 2 else None)
    host.at(page, "Room")
    got = host.run(r"""async () => { let lost = 0, answers = 0; const more = new Promise(r => { onmessage = () => { if (++answers === 300) r(); }; });
        for (let i = 0; i < 300; i++) { w.postMessage(['theirs' + i % 7, i], '*'); localStorage.mine = i; document.cookie = 'n=' + i;
            do await new Promise(r => setTimeout(r)); while (i - answers > 50); if (localStorage.mine !== String(i) || /n=(\d+)/.exec(document.cookie)[1] !== String(i)) lost++; }
        await more; return [lost, localStorage.length, localStorage.mine, /n=(\d+)/.exec(document.cookie)[1]]; }""")
    check(got == [0, 8, "299", "299"], "no write of a page's own is undone by what comes of another", got)
    # Both have room for it in their own copies, and the session has for one.
    got = host.run("""async () => { localStorage.clear(); const say = m => new Promise(r => { onmessage = e => r(e.data); w.postMessage(m, '*'); });
        const mine = write('a', 3e6), theirs = await say(['b', 3e6]); const length = localStorage.length, both = []; for (let i = 0; i < 50; i++) { both.push(await say(['c', i % 2])); await new Promise(r => setTimeout(r, 5)); }
        return [mine, theirs[0], localStorage.getItem('a')?.length, localStorage.getItem('b')?.length, localStorage.length, both.at(-1)[1]]; }""")
    check(got and got[0] is True and got[4] == got[5] and (got[2], got[3]) in ((3000000, None), (None, 3000000)), "where the session has no room the copies agree again", got)

    # A task stands while its user reads a dialog: what it wrote before that the other page has meanwhile.
    host.ask("navigate", url=app + "/room")
    host.at(0, "Room")
    count = len(host.told("opens"))
    host.run("() => { localStorage.clear(); document.querySelector('button').onclick = () => { open('/asks'); }; }")
    host.click(0, 20, 20)
    page = host.until(lambda: host.newest() if len(host.told("opens")) > count else None)
    host.at(page, "Asks")
    host.show(page, dialogs=True)
    host.click(page, 20, 20)
    asked = host.until(lambda: [value for value in host.told("dialog") if value["open"]])
    got = host.until(lambda: host.run("() => [localStorage.wrote, document.cookie.includes('wrote=1'), localStorage.after]") == ["1", True, None], 5)
    check(asked and got, "what a page wrote before its dialog the other has while that is open", (asked, host.run("() => [localStorage.wrote, document.cookie, localStorage.after]")))

    # What a page wrote before it spoke is heard first, where the session finds both at once: it stands still meanwhile.
    host.ask("navigate", url=app + "/room")
    host.at(0, "Room")
    count = len(host.told("opens"))
    host.run("() => { localStorage.clear(); window.heard = []; onmessage = e => heard.push([e.data, localStorage.before, document.cookie.includes('before=' + e.data)]); document.querySelector('button').onclick = () => { open('/speaks'); }; }")
    host.click(0, 20, 20)
    page = host.until(lambda: host.newest() if len(host.told("opens")) > count else None)
    host.at(page, "Speaks")
    (session,) = [pid for pid, name in host.processes() if name == "flint_superviso"]
    for _ in range(5):
        host.click(page, 20, 20)
        host.until(lambda: False, 0.2)
        os.kill(session, signal.SIGSTOP)
        time.sleep(0.6)
        os.kill(session, signal.SIGCONT)
        host.until(lambda: False, 0.1)
    got = host.until(lambda: host.run("() => heard.length === 5 ? heard : null"))
    check(got == [[i, str(i), True] for i in range(1, 6)], "a page hears what another wrote before its word, where both come at once", got or host.run("() => heard"))


def apart(host, app, service):
    """The sessionStorage of each window."""
    host.ask("navigate", url=app + "/own")
    host.at(0, "Own")
    read = lambda who: host.run("async () => { const got = new Promise(r => { onmessage = e => r(e.data); }); " + who + ".postMessage('read', '*'); return await got; }")

    def opens(how):
        count = len(host.told("opens"))
        host.run("() => { sessionStorage.clear(); sessionStorage.a = 1; sessionStorage.b = 'two'; document.querySelector('button').onclick = () => { " + how + " }; }")
        host.click(0, 20, 20)
        page = host.until(lambda: host.newest() if len(host.told("opens")) > count else None)
        return page if page and host.at(page, "Own") else None

    page = opens("window.w = open('/own'); sessionStorage.late = 1;")
    got = read("w")
    check(page and got == [[["a", "1"], ["b", "two"]], 0], "a window begins with a copy of its opener's as it was then", got)
    host.run("() => { sessionStorage.a = 'mine'; sessionStorage.removeItem('b'); w.postMessage(['a', 'theirs'], '*'); }")
    got = (read("w"), host.run("() => [Object.entries(sessionStorage).sort(), events]"))
    check(got == ([[["a", "theirs"], ["b", "two"]], 0], [[["a", "mine"], ["late", "1"]], 0]), "and each has its own from then on, and hears nothing of the other's", got)
    host.run("() => { w.location = '/own?again'; }")
    host.until(lambda: host.pages[page]["url"].endswith("again") and host.pages[page]["loaded"])
    host.ask("navigate", url=app + "/own?too")
    host.at(0, "Own")
    got = host.run("() => Object.entries(sessionStorage).sort()")
    check(got == [["a", "mine"], ["late", "1"]], "which outlives the page's document", got)
    host.click(page, 20, 20)
    check(host.until(lambda: host.run("() => localStorage.seen")) == '[["a","theirs"],["b","two"]]', "and the other window's", host.run("() => localStorage.seen"))
    host.say({"end": {"page": page}})
    host.until(lambda: page not in host.pages)
    host.run("() => { localStorage.clear(); }")
    page = opens("open('/own', '_blank', 'noopener');")
    host.click(page, 20, 20)
    got = host.until(lambda: host.run("() => localStorage.seen"))
    check(page and got == "[]", "one that has no opener begins with nothing", got)
    host.say({"end": {"page": page}})
    host.until(lambda: page not in host.pages)
    # Each copy counts: of 5 MiB there is room for the page's own and for two, and not for a third.
    sizes = []
    for _ in range(3):
        opens("sessionStorage.clear(); sessionStorage.a = 'x'.repeat(5 * 1048576 - 1); window.w = open('/own');")
        sizes.append(host.run("async () => { const got = new Promise(r => { onmessage = e => r(e.data); }); w.postMessage('size', '*'); return await got; }"))
    said = [entry for entry in host.ask("console")["entries"] if "empty sessionStorage" in str(entry)]
    check(sizes == [5 * 1048576, 5 * 1048576, 0] and len(said) == 1, "a window whose copy has no room opens with nothing, and the console says so", (sizes, said))
    got = host.run("async () => { const got = new Promise(r => { onmessage = e => r(e.data); }); w.postMessage(1048577, '*'); const more = await got; const less = new Promise(r => { onmessage = e => r(e.data); }); w.postMessage(1000000, '*'); return [more, await less, sessionStorage.a.length]; }")
    check(got == ["QuotaExceededError", 1000000, 5 * 1048576 - 1], "where it may still write what there is room for", got)


def broadcasts(host, app, service):
    """BroadcastChannel among the session's pages."""
    host.ask("navigate", url=app + "/says?0")
    host.at(0, "Says")

    def opens(how):
        count = len(host.told("opens"))
        host.run("() => { document.querySelector('button').onclick = () => { " + how + " }; }")
        host.click(0, 20, 20)
        page = host.until(lambda: host.newest() if len(host.told("opens")) > count else None)
        return page if page and host.at(page, "Says") else None

    first = [pid for pid, name in host.processes() if name == "flint_worker"]
    known, apart, other = opens("window.w = open('/says?known');"), opens("open('/says?apart', '_blank', 'noopener');"), opens(f"open('{service}/says?other');")
    host.run("() => { localStorage.said = 'before'; room.postMessage({ n: [1, 2] }); }")
    got = host.until(lambda: host.run("() => heard.length >= 2 ? heard : null"))
    host.until(lambda: False, 0.5)
    got = host.run("() => heard.sort()")
    check(known and apart and other and got == [[me, {"n": [1, 2]}, app, None, "before"] for me in ("apart", "known")], "every page of the origin hears, also one that does not know the other, and none of another", got)
    # As many as may wait: what comes after is refused, until they were handed on.
    got = host.run("""async () => { heard = []; let sent = 0, refused; try { for (; sent < 1000; sent++) room.postMessage(sent); } catch (e) { refused = e.name; }
        while (heard.length < 2 * sent) await new Promise(r => setTimeout(r, 10)); const order = ['known', 'apart'].map(me => heard.filter(h => h[0] === me).map(h => h[1])); heard = [];
        room.postMessage('more'); while (heard.length < 2) await new Promise(r => setTimeout(r, 10)); return [sent, refused, order.every(o => o.length === sent && o.every((n, i) => n === i)), heard.length]; }""")
    check(got == [256, "DataCloneError", True, 2], "each hears all in their order, and a page sends no more than may wait", got)
    workers = [pid for pid, name in host.processes() if name == "flint_worker" and pid not in first]
    # One that does not read keeps what it is to hear, within the sender's bound, and nobody from the others.
    os.kill(workers[0], signal.SIGSTOP)
    got = host.run("""async () => { heard = []; let sent = 0, refused; const big = 'x'.repeat(500000); for (let i = 0; i < 400 && !refused; i++) { try { room.postMessage([i, big]); sent++; } catch (e) { refused = e.name; } await new Promise(r => setTimeout(r)); }
        await new Promise(r => setTimeout(r, 500)); return [sent < 10, refused, heard.length > 0 && heard.every(h => h[0] === 'apart'), heard.length <= sent]; }""")
    check(got == [True, "DataCloneError", True, True], "one that does not read has no more waiting for it than a page may send", got)
    host.say({"end": {"page": known}})
    host.until(lambda: known not in host.pages)
    got = host.run("async () => { await new Promise(r => setTimeout(r, 300)); heard = []; room.postMessage('on'); const ends = performance.now() + 5000; while (heard.length < 1 && performance.now() < ends) await new Promise(r => setTimeout(r, 10)); return heard.map(h => h.slice(0, 2)); }")
    check(got == [["apart", "on"]], "and once it is gone the page speaks on", got)


def busy(host, app, service):
    """A page that does not read keeps nobody from the others, nor from its end."""
    host.ask("navigate", url=app + "/")
    host.at(0, "App")
    first = [pid for pid, name in host.processes() if name == "flint_worker"]
    page = opened(host, "() => open('/same')", "Same")
    (worker,) = [pid for pid, name in host.processes() if name == "flint_worker" and pid not in first]
    os.kill(worker, signal.SIGSTOP)
    check(host.flood(page, 24 << 20), "what the user does in a page that does not read is taken from the host")
    before = host.run("() => { window.clicked = 0; document.getElementById('in').onclick = () => { clicked++; }; return clicked; }")
    host.click(0, 20, 20)
    check(before == 0 and host.until(lambda: host.run("() => clicked") == 1, 5), "and the page beside it has its own")
    host.say({"end": {"page": page}})
    check(host.until(lambda: {"page": page} in host.told("closes"), 5) and sum(name == "flint_worker" for name, _ in host.memory()) == 1, "and its user closes it", host.memory())


def unseen(host, app, service):
    """A host that stops reading shows nothing any more: what it alone could show ends."""
    host.ask("navigate", url=app + "/")
    host.at(0, "App")
    opened(host, "() => open('SERVICE/other')".replace("SERVICE", service))
    workers = lambda: sum(name == "flint_worker" for name, _ in host.memory())
    check(workers() == 2, "there are two pages", host.memory())
    # Its reading end alone is closed: another takes its place here.
    silent, _ = os.pipe()
    os.dup2(silent, host.of)
    host.run("() => { document.title = 'to be told'; }")
    ends = time.monotonic() + 10
    while workers() > 1 and time.monotonic() < ends:
        host.run("() => 1")
        time.sleep(0.05)
    check(workers() == 1 and host.run("() => opened.closed") is True, "the opened page ends, and its memory with it", host.memory())


PARTS = [signs_in, reaches, blocks, links, posts, policies, outlives, deeds, sandboxes, shares, apart, broadcasts, busy, unseen]


def main():
    launcher = os.path.abspath(sys.argv[1])
    (one, app), (two, service) = serve("app"), serve("service")
    for server in (one, two):
        server.app, server.service = app, service
    for part in PARTS:
        if len(sys.argv) < 3 or part.__name__ in sys.argv[2:]:
            with tempfile.TemporaryDirectory() as folder:
                host = Host(launcher, [app, service], folder)
                host.servers = {"app": one, "service": two}
                part(host, app, service)
                host.close()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
