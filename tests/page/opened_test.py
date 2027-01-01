"""Pages that a page opens (docs/specification.md §8.4, "Opened pages"): a service signs its user in by a window of another origin.

    opened_test.py FLINT [PART...]

This is the host and the program in one, and serves both origins.
"""

import http.server
import json
import os
import select
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

FAILURES = []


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
    ("app", "/same"): STYLE + "<title>Same</title><script>onmessage = e => e.source.postMessage(['same', e.data, opener === e.source], e.origin)</script>",
    ("service", "/login"): STYLE + "<title>Log in</title><form action=/consent method=post><button id=go>Go on</button><input name=user value=ada></form>",
    ("service", "/consent"): STYLE + "<title>Consent</title><script>setTimeout(() => location = '/done?code=' + 42, 50)</script>",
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
        self.rfile.read(int(self.headers["Content-Length"]))
        self.do_GET()

    def log_message(self, *args):
        pass


def serve(named):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.named, server.asked, server.more = named, [], {}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


class Host:
    def __init__(self, launcher, origins, folder, pages=True):
        config = os.path.join(folder, "flint.json")
        with open(config, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": origins, "timeoutMs": 20000, "events": True}, out)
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

    def at(self, page, title):
        """Waits until a page has this title, and has loaded."""
        return self.until(lambda: self.pages.get(page, {}).get("title") == title and self.pages[page]["loaded"])

    def told(self, name):
        return [value for known, value in self.words if known == name]

    def newest(self):
        return self.told("opens")[-1]["page"]

    def memory(self):
        """What each of the session's processes has resident, in MiB, as the launcher counts it."""
        out, pids = [], [self.process.pid]
        for pid in pids:
            for task in os.listdir(f"/proc/{pid}/task"):
                with open(f"/proc/{pid}/task/{task}/children", encoding="ascii") as children:
                    pids += map(int, children.read().split())
            with open(f"/proc/{pid}/statm", encoding="ascii") as statm, open(f"/proc/{pid}/comm", encoding="ascii") as comm:
                out.append((comm.read().strip(), round(int(statm.read().split()[1]) * 4096 / (1 << 20), 1)))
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


PARTS = [signs_in]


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
