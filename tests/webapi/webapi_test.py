"""Runs the webapi runner against WPT's own test server (docs/conformance.md, "WPT: the event loop, Web APIs, scripts
and security").

    WEBAPI_GROUP=GROUP webapi_test.py RUNNER HELPER CODEC FONT SERVE LOCALPATHS

RUNNER is the runner (tests/webapi/src); HELPER is flint's network helper (crates/flint/native/network), which this starts and
gives the runner as its descriptors 3 (the helper's requests) and 4 (its frames); CODEC is the codec helper
(crates/flint/native/codec), which decodes what images and fonts the pages load; FONT is a font of the runner's folder of them; SERVE is wptserve.py, which
starts WPT's server; LOCALPATHS is the snapshot's tools/localpaths.py, which locates the snapshot's root.

The server is test configuration only: it serves the snapshot on loopback, at ports this picks, under WPT's own
names (web-platform.test and not-web-platform.test, with their subdomains), with WPT's test certificate, whose
authority the helper is given as its only trust roots. The runner resolves those names to loopback and no other
name at all. Every process this starts is sealed: no GitHub login, no desktop keyring, an empty environment
besides.

GROUP says which cases run:
    network     the runner's exchanges through the helper: HTTP and HTTPS on both names and a subdomain, HTTP/2, a Python
                handler that echoes the request's headers, wptserve's pipes, a redirect left to the caller, a
                certificate that does not name the host, and names outside the test server's refused before
                anything is sent.
    fetch       fetches as a page makes them, through webapi's fetch machine: same-origin and CORS responses, a
                failed CORS check, preflights (allowed, denied, and answered from the preflight cache), redirects,
                no-cors and its opaque response, credentials and the cookie jar, the page's memory cache within one
                page and not across pages, integrity, mixed content, and a data: URL.
    pages       whole pages with their scripts (pages.py), from a server of the test's own: T03's application, T02's order
                of events, the T06 cases that a page can try, and D13's cache.
"""

import importlib.util
import json
import os
import random
import uuid
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time

FAILURES = []


def fail(message):
    sys.stderr.write("webapi_test.py: " + message + "\n")
    sys.exit(2)


def check(condition, what, got=None):
    if condition:
        print(f"ok   {what}")
    else:
        FAILURES.append(what)
        print(f"FAIL {what}" + ("" if got is None else f": got {shown(got)}"))


def shown(got):
    """A fetch's outcome, short enough for a failure's line."""
    if isinstance(got, tuple):
        status, headers, body = got
        return f"{status} {headers} {body[:200]!r}"
    return repr(got)[:800]


def sealed_environment(folder):
    """The environment of every process this starts: no GitHub login can be reached from it. gh finds the desktop
    keyring through the user's D-Bus session bus whatever else is set, so the bus is disabled; a gh with no login
    comes first on PATH; the tokens are empty; gh's configuration is a folder of the run's own."""
    stub = os.path.join(folder, "seal", "bin")
    os.makedirs(stub)
    gh = os.path.join(stub, "gh")
    with open(gh, "w") as out:
        out.write("#!/bin/sh\necho 'gh: no GitHub login in a sealed test run' >&2\nexit 1\n")
    os.chmod(gh, stat.S_IRWXU)
    config = os.path.join(folder, "seal", "gh")
    home = os.path.join(folder, "seal", "home")
    temp = os.path.join(folder, "seal", "tmp")
    for path in (config, home, temp):
        os.makedirs(path)
    return {
        "PATH": stub + ":/usr/bin:/bin",
        "HOME": home,
        "TMPDIR": temp,
        "DBUS_SESSION_BUS_ADDRESS": "disabled:",
        "GH_TOKEN": "",
        "GITHUB_TOKEN": "",
        "GH_CONFIG_DIR": config,
    }


def lasting_ports():
    """The ports that a server which binds them later may count on: those that the kernel gives no connection of its own accord. The
    ports that Fetch blocks are all below them."""
    with open("/proc/sys/net/ipv4/ip_local_port_range", encoding="ascii") as source:
        low, high = map(int, source.read().split())
    return [port for port in range(10081, 65536) if not low <= port <= high]


def reserve_ports(count, among=None):
    """Ports on loopback for a server to bind, and what holds them for it until it is closed: no other caller on the machine gets one
    of them meanwhile. Each is held by a socket of the abstract namespace, whose names are as far known as the ports are."""
    ports, held = [], []
    candidates = lasting_ports() if among is None else list(among)
    random.shuffle(candidates)
    for port in candidates:
        if len(ports) == count:
            break
        name = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            name.bind("\0flint-test-port-%d" % port)
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.bind(("127.0.0.1", port))
        except OSError:
            name.close()
            continue
        ports.append(port)
        held.append(name)
    if len(ports) < count:
        for name in held:
            name.close()
        fail("only %d of %d ports are free outside net.ipv4.ip_local_port_range" % (len(ports), count))
    return ports, held


class ServerEnded(Exception):
    pass


class Server:
    """WPT's server, its own process group, so that its worker processes end with it."""

    def __init__(self, serve, root, folder, env, aliases=()):
        (http, http_alt, https, https_alt, h2, *others), self.held = reserve_ports(12)
        self.ports = {"http": [http, http_alt], "https": [https, https_alt], "h2": [h2]}
        # The snapshot's helper scripts name every one of these ports, so each has one. The snapshot's HTTP/3 servers are not
        # run (wptserve.py): their ports have nothing behind them.
        named = ["http-local", "http-public", "https-local", "https-public", "ws", "wss", "webtransport-h3"]
        config = {
            "browser_host": "web-platform.test",
            "alternate_hosts": {"alt": "not-web-platform.test"},
            "server_host": "127.0.0.1",
            "aliases": list(aliases),
            "bind_address": True,
            "check_subdomains": False,
            "ports": {
                "http": self.ports["http"], "https": self.ports["https"], "h2": self.ports["h2"],
                **{name: [port] for name, port in zip(named, others)}, "websocket-h3": [], "dns": [],
            },
            "logging": {"level": "warning", "suppress_handler_traceback": False},
        }
        path = os.path.join(folder, "wptserve.json")
        with open(path, "w") as out:
            json.dump(config, out)
        self.log_path = os.path.join(folder, "wptserve.log")
        self.log = open(self.log_path, "wb")
        self.process = subprocess.Popen([sys.executable, "-I", "-B", serve, root, path], stdout=self.log,
                                        stderr=subprocess.STDOUT, env=env, start_new_session=True)
        deadline = time.monotonic() + 60
        # Each but WebTransport's, the last, which has nothing behind it: the server ends whole when any of its processes does.
        for port in self.ports["http"] + self.ports["https"] + self.ports["h2"] + others[:-1]:
            while True:
                self.check()
                try:
                    socket.create_connection(("127.0.0.1", port), timeout=1).close()
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        self.stop()
                        fail("WPT's server did not listen on port %d within 60 s" % port)
                    time.sleep(0.1)

    def check(self):
        """Raises what the server said if it has ended: no case can pass or fail without it."""
        if self.process.poll() is not None:
            with open(self.log_path, encoding="utf-8", errors="replace") as said:
                raise ServerEnded("WPT's server ended by itself, with %d:\n%s" % (self.process.returncode, said.read()[-2000:]))

    def stop(self):
        for name in self.held:
            name.close()
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGTERM)
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait()
        self.log.close()


class Runner:
    def __init__(self, binary, helper, codec, fonts, ca, env):
        requests_read, requests_write = os.pipe()
        frames_read, frames_write = os.pipe()
        self.helper = subprocess.Popen([helper], stdin=requests_read, stdout=frames_write, env=env)
        os.close(requests_read)
        os.close(frames_write)
        jobs_read, jobs_write = os.pipe()
        replies_read, replies_write = os.pipe()
        self.codec = subprocess.Popen([codec, fonts], stdin=jobs_read, stdout=replies_write, env=env)
        os.close(jobs_read)
        os.close(replies_write)

        def descriptors():
            # Through numbers above them all, so that no end is overwritten if it already is one of 3 to 6.
            ends = (requests_write, frames_read, jobs_write, replies_read)
            for n, end in enumerate(ends):
                os.dup2(end, 100 + n)
            for n in range(len(ends)):
                os.dup2(100 + n, 3 + n)
                os.close(100 + n)

        # Every descriptor of Python's own closes as the runner starts, but those that dup2 made. (pass_fds would need 3 to 6 to be
        # open here already, before descriptors() runs.)
        self.process = subprocess.Popen([binary, ca], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env,
                                        close_fds=False, preexec_fn=descriptors)
        for end in (requests_write, frames_read, jobs_write, replies_read):
            os.close(end)

    def ask(self, body):
        self.process.stdin.write(struct.pack(">I", len(body)) + body)
        self.process.stdin.flush()
        header = self.process.stdout.read(4)
        if len(header) < 4:
            fail("the runner exited with %s" % self.process.wait())
        (length,) = struct.unpack(">I", header)
        return self.process.stdout.read(length)

    def fetch(self, url):
        """One GET exchange: (status, headers as (name, value) pairs in order, body), or the failure's text."""
        target = url.encode()
        reply = self.ask(b"\x00" + struct.pack(">I", len(target)) + target)
        if reply[:1] != b"\x01":
            return reply[1:].decode()
        at = 1
        (status,) = struct.unpack(">I", reply[at:at + 4])
        at += 4

        def string():
            nonlocal at
            (n,) = struct.unpack(">I", reply[at:at + 4])
            value = reply[at + 4:at + 4 + n]
            at += 4 + n
            return value

        string()
        (count,) = struct.unpack(">I", reply[at:at + 4])
        at += 4
        headers = [(string().decode("latin-1").lower(), string().decode("latin-1")) for _ in range(count)]
        return status, headers, string()

    MODES = {"same-origin": 0, "no-cors": 1, "cors": 2, "navigate": 3}
    CREDENTIALS = {"omit": 0, "same-origin": 1, "include": 2}
    REDIRECTS = {"follow": 0, "error": 1, "manual": 2}
    CACHES = {"default": 0, "no-store": 1, "reload": 2, "no-cache": 3, "force-cache": 4, "only-if-cached": 5}
    KINDS = ["basic", "cors", "default", "error", "opaque", "opaqueredirect"]

    def fetch_page(self, page, target, method="GET", mode="cors", credentials="same-origin", redirect="follow",
                   cache="default", preflight=False, integrity="", headers=(), body=None):
        """A fetch as `page` makes one (kind 1): what a script sees of the response, and the exchanges sent."""
        def string(value):
            value = value.encode() if isinstance(value, str) else value
            return struct.pack(">I", len(value)) + value

        request = b"\x01" + string(page) + string(target) + string(method)
        request += bytes([self.MODES[mode], self.CREDENTIALS[credentials], self.REDIRECTS[redirect], self.CACHES[cache],
                          1 if preflight else 0])
        request += string(integrity) + struct.pack(">I", len(headers))
        for name, value in headers:
            request += string(name) + string(value)
        request += (b"\x01" + string(body)) if body is not None else (b"\x00" + string(b""))
        reply = self.ask(request)
        if reply[:1] != b"\x01":
            fail("the runner refused a fetch: " + reply[1:].decode(errors="replace"))
        at = 1

        def take(n):
            nonlocal at
            value = reply[at:at + n]
            at += n
            return value

        def number():
            return struct.unpack(">I", take(4))[0]

        def text():
            return take(number())

        def pairs():
            return [(text().decode("latin-1").lower(), text().decode("latin-1")) for _ in range(number())]

        out = {"kind": self.KINDS[take(1)[0]], "failure": text().decode(), "status": number(),
               "statusText": text().decode("latin-1"), "url": text().decode(), "headers": pairs()}
        present = take(1)[0] == 1
        body = text()
        out["body"] = body if present else None
        out["redirected"] = take(1)[0] == 1
        out["exchanges"] = []
        for _ in range(number()):
            out["exchanges"].append({"method": text().decode(), "url": text().decode(), "credentials": take(1)[0] == 1,
                                     "headers": pairs()})
        return out

    def load(self, url, limit=20, prop="result"):
        """Loads a page (kind 3) until its global `prop` is a string, or without one until its load event fired: that string, or None if `limit` seconds pass first,
        its console's messages as (is an error, text), and whether its load event fired; or why it did not load."""
        def string(value):
            return struct.pack(">I", len(value)) + value

        reply = self.ask(b"\x03" + string(url.encode()) + string((prop or "").encode()) + struct.pack(">I", limit * 1000))
        if reply[:1] != b"\x01":
            return reply[1:].decode(errors="replace")
        done, at = reply[1] == 1, 2

        def text():
            nonlocal at
            (length,) = struct.unpack(">I", reply[at:at + 4])
            value = reply[at + 4:at + 4 + length].decode(errors="surrogatepass")
            at += 4 + length
            return value

        result = text()
        (count,) = struct.unpack(">I", reply[at:at + 4])
        at += 4
        messages = []
        for _ in range(count):
            is_error = reply[at] == 1
            at += 1
            messages.append((is_error, text()))
        return (result if done and prop else None), messages, reply[at] == 1

    def new_page(self):
        if self.ask(b"\x02") != b"\x01":
            fail("the runner did not start a new page")

    def close(self):
        self.process.stdin.close()
        runner = self.process.wait(timeout=30)
        helper = self.helper.wait(timeout=30)
        codec = self.codec.wait(timeout=30)
        if runner != 0:
            fail("the runner exited with %d" % runner)
        if helper != 0:
            fail("the network helper exited with %d" % helper)
        if codec != 0:
            fail("the codec helper exited with %d" % codec)


def header(headers, name):
    return [value for (key, value) in headers if key == name]


def network(runner, server, root):
    http, http_alt = server.ports["http"]
    https, https_alt = server.ports["https"]
    with open(os.path.join(root, "common", "blank.html"), "rb") as source:
        blank = source.read()

    for url in [f"https://web-platform.test:{https}/common/blank.html",
                f"http://web-platform.test:{http}/common/blank.html",
                f"https://www1.web-platform.test:{https_alt}/common/blank.html",
                f"http://not-web-platform.test:{http_alt}/common/blank.html"]:
        got = runner.fetch(url)
        check(isinstance(got, tuple) and got[0] == 200 and got[2] == blank, f"{url} is the snapshot's file", got)

    got = runner.fetch(f"https://web-platform.test:{https}/fetch/api/resources/inspect-headers.py?headers=user-agent")
    check(isinstance(got, tuple) and got[0] == 200 and header(got[1], "x-request-user-agent") == ["flint/0"],
          "a Python handler runs, and sees the request's headers", got)

    got = runner.fetch(f"https://web-platform.test:{https}/common/blank.html?pipe=status(404)|header(X-Test,1)")
    check(isinstance(got, tuple) and got[0] == 404 and header(got[1], "x-test") == ["1"], "wptserve's pipes apply", got)

    got = runner.fetch(f"https://web-platform.test:{https}/common/redirect.py?location=/common/blank.html")
    check(isinstance(got, tuple) and got[0] == 302 and header(got[1], "location") == ["/common/blank.html"],
          "a redirect is a response; the runner's exchange follows none", got)

    got = runner.fetch(f"https://web-platform.test:{server.ports['h2'][0]}/fetch/api/resources/status.py?code=203&text=x")
    check(isinstance(got, tuple) and got[0] == 203, "the HTTP/2 server answers over TLS", got)

    got = runner.fetch(f"https://127.0.0.1:{https}/common/blank.html")
    check(got == "TLS_ERROR", "a certificate that does not name the host is TLS_ERROR", got)

    got = runner.fetch("https://example.com/")
    check(got == "the host is not one of the test server's names", "a name outside the test server's is refused", got)

    got = runner.fetch(f"https://web-platform.test.example:{https}/")
    check(got == "the host is not one of the test server's names", "a name that only starts like one is refused", got)

    got = runner.fetch(f"https://xweb-platform.test:{https}/")
    check(got == "the host is not one of the test server's names", "a name that only ends like one is refused", got)


def fetching(runner, server, root):
    https = server.ports["https"][0]
    http = server.ports["http"][0]
    page = f"https://web-platform.test:{https}/fetch/page.html"
    same = f"https://web-platform.test:{https}"
    cross = f"https://www1.web-platform.test:{https}"
    with open(os.path.join(root, "common", "blank.html"), "rb") as source:
        blank = source.read()

    got = runner.fetch_page(page, "/common/blank.html")
    check(got["kind"] == "basic" and got["status"] == 200 and got["body"] == blank and len(got["exchanges"]) == 1
          and header(got["exchanges"][0]["headers"], "origin") == [], "a same-origin fetch is basic, without Origin", got)

    got = runner.fetch_page(page, "/fetch/api/resources/status.py?code=201&text=Made%20It")
    check(got["status"] == 201 and got["statusText"] == "Made It", "a response's reason phrase is its statusText", got)

    got = runner.fetch_page(page, f"{cross}/common/blank.html")
    check(got["kind"] == "error" and "CORS" in got["failure"], "a cross-origin response without CORS headers fails", got)

    got = runner.fetch_page(page, f"{cross}/cors/resources/cors-makeheader.py")
    echoed = json.loads(got["body"]) if got["body"] else {}
    check(got["kind"] == "cors" and echoed.get("origin") == same and len(got["exchanges"]) == 1,
          "a CORS response passes the check and the request said its origin", got)

    token = str(uuid.uuid4())
    target = f"{cross}/cors/resources/cors-makeheader.py?headers=x-test&methods=PUT&token={token}"
    got = runner.fetch_page(page, target, method="PUT", headers=[("X-Test", "1")], body=b"put")
    methods = [e["method"] for e in got["exchanges"]]
    echoed = json.loads(got["body"]) if got["body"] else {}
    check(got["kind"] == "cors" and methods == ["OPTIONS", "PUT"] and echoed.get("x-test") == "1",
          "a PUT with a custom header is preflighted, then sent", got)
    check(runner.fetch(f"{cross}/cors/resources/cors-makeheader.py?check=1&token={token}")[2] == b"1",
          "the server saw the preflight")
    got = runner.fetch_page(page, target, method="PUT", headers=[("X-Test", "2")], body=b"put")
    check([e["method"] for e in got["exchanges"]] == ["PUT"], "the preflight cache answers the next one", got)
    got = runner.fetch_page(page, f"{cross}/cors/resources/cors-makeheader.py?headers=x-test", method="DELETE",
                            headers=[("X-Test", "1")])
    check(got["kind"] == "error" and [e["method"] for e in got["exchanges"]] == ["OPTIONS"],
          "a preflight that does not allow the method stops the request", got)

    got = runner.fetch_page(page, "/common/redirect.py?location=/common/blank.html")
    check(got["status"] == 200 and got["redirected"] and got["body"] == blank and len(got["exchanges"]) == 2
          and got["url"].endswith("/common/blank.html"), "a redirect is followed", got)
    got = runner.fetch_page(page, "/common/redirect.py?location=/common/blank.html", redirect="manual")
    check(got["kind"] == "opaqueredirect" and got["status"] == 0, "a manual redirect is an opaque redirect", got)

    got = runner.fetch_page(page, f"{cross}/common/blank.html", mode="no-cors")
    check(got["kind"] == "opaque" and got["status"] == 0 and got["body"] is None, "a no-cors response is opaque", got)

    name = "c" + uuid.uuid4().hex[:8]
    runner.fetch_page(page, f"/cookies/resources/set-cookie.py?name={name}&path=/")
    got = runner.fetch_page(page, "/fetch/api/resources/inspect-headers.py?headers=cookie")
    check(name + "=1" in "".join(header(got["headers"], "x-request-cookie")), "a same-origin fetch sends the cookie", got)
    got = runner.fetch_page(page, "/fetch/api/resources/inspect-headers.py?headers=cookie", credentials="omit")
    check(header(got["headers"], "x-request-cookie") == [], "credentials omit sends no cookie", got)

    cached = "/common/blank.html?pipe=header(Cache-Control,max-age=60)&" + uuid.uuid4().hex
    first = runner.fetch_page(page, cached)
    again = runner.fetch_page(page, cached)
    check(len(first["exchanges"]) == 1 and len(again["exchanges"]) == 0 and again["body"] == blank,
          "the page's memory cache serves a response again", again)
    runner.new_page()
    other = runner.fetch_page(page, cached)
    check(len(other["exchanges"]) == 1, "another page's cache does not have it", other)

    got = runner.fetch_page(page, "/common/blank.html", integrity="sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    check(got["kind"] == "error" and "integrity" in got["failure"], "a body that does not match integrity fails", got)
    got = runner.fetch_page(page, f"http://web-platform.test:{http}/common/blank.html")
    check(got["kind"] == "error" and "mixed content" in got["failure"] and got["exchanges"] == [],
          "an https page's http fetch is blocked before it is sent", got)
    got = runner.fetch_page(page, "data:text/plain,hello")
    check(got["kind"] == "basic" and got["body"] == b"hello" and got["exchanges"] == [], "a data: URL needs no network", got)


def result_of(runner, url):
    """What the page at `url` says, as JSON, and its console; a page that says nothing fails."""
    got = runner.load(url)
    if not isinstance(got, tuple) or got[0] is None:
        check(False, f"{url} says its result", got)
        return None, []
    return json.loads(got[0]), got[1]


def application(runner, server):
    """T03."""
    said, console = result_of(runner, server.app + "/app.html")
    if said is None:
        return
    expect = {
        "view": "detail of a+b", "path": "/detail", "posted": "200 POST 1 sent", "synchronous": '["a","b"]', "hash": True,
        "evaluation": "EvalError", "set": "set", "with": "seen=yes", "without": "none", "preflighted": "PUT 2 x",
        "wildcard": "TypeError", "denied": "TypeError", "mixed": "TypeError", "mixed_module": "TypeError",
    }
    for key, value in expect.items():
        check(said.get(key) == value, f"the application's {key} is {value!r}", said.get(key))
    for key in ("unlisted", "evaluated", "tampered", "picture"):
        check(key not in said, f"nothing {key} ran")
    for refused in ("integrity", "mime", "script-src-elem inline", "script-src eval"):
        check(refused in said["refused"], f"the page hears that {refused} was refused", said["refused"])
    check(any(is_error for is_error, _ in console), "the console says that a script was refused", console)
    preflights = [r for r in server.requests("/echo", "other") if r["method"] == "OPTIONS"]
    check(len(preflights) == 1 and preflights[0]["headers"].get("access-control-request-method") == "PUT"
          and preflights[0]["headers"].get("access-control-request-headers") == "x-app" and "cookie" not in preflights[0]["headers"],
          "a request that needs one has one preflight, without credentials", preflights)
    check([r["method"] for r in server.requests("/denied")] == ["OPTIONS"], "a request whose preflight is denied is never sent",
          server.requests("/denied"))
    check(server.requests("/mixed") == [] and server.requests("/mixed.js") == [], "mixed content is never asked for",
          [r for r in server.log if r["server"] == "plain"])
    check(server.requests("/never") == [], "no report is sent")
    check(len(server.requests("/lib/state.js")) == 1, "a module is fetched once", server.requests("/lib/state.js"))


def ordering(runner, server):
    """T02's event ordering."""
    said, _ = result_of(runner, server.app + "/order.html")
    if said is None:
        return
    timers = [say for say in said if say.startswith("timer")]
    check(timers == ["timer 1", "timer 1 microtask", "timer 1 queued", "timer 2"], "timers run in order, each with its microtasks", timers)
    at = said.index("timer 1")
    check(said[at:at + 3] == timers[:3], "nothing comes between a task and its microtasks", said)
    rest = [say for say in said if not say.startswith("timer")]
    expected = [
        "outer capture", "inner capture", "inner bubble", "outer bubble", "script end",
        "observer 4", "outer microtask", "inner microtask", "inner microtask", "outer microtask",
        "next script", "interactive", "deferred", "module", "module after await",
        "content document", "content document microtask", "content window", "content microtask", "complete", "load",
        "outer capture", "inner capture", "inner bubble", "outer bubble",
        "observer 4", "outer microtask", "inner microtask", "inner microtask", "outer microtask",
    ]
    check(rest == expected, "events, microtasks, observers and scripts run in the standards' order", rest)


def escaping(runner, server):
    """T06: what a page's script does wrong stays the page's, and nothing of the browser is in its reach."""
    said, console = result_of(runner, server.app + "/escapes.html")
    if said is None:
        return
    errors = [text for is_error, text in console if is_error]
    check(any("nobody handles this" in text for text in errors), "the console has a rejection that nothing handles", errors)
    for message in ("one script throws", "a timer throws"):
        check(any(message in text for text in errors), f"the console has {message!r}", errors)
        check(any(message in text for text in said["errors"]), f"the page hears {message!r}", said["errors"])
    check(any("SyntaxError" in text for text in errors), "the console has the script that does not parse", errors)
    check(any("ran past the 10000000 steps" in text for text in errors), "the console has the script that never ends", errors)
    check(said.get("after") and said.get("after_the_loop"), "the scripts after each of them run", said)
    check(said.get("deep") == "RangeError", "a recursion that never ends is a RangeError", said.get("deep"))
    for key in ("file", "elsewhere", "private"):
        check(said[key] == "TypeError", f"a page cannot reach {key}", said[key])
    check(said["constructed"] == "undefined" * 4, "script has no host object of another program", said["constructed"])
    got = runner.fetch(server.app + "/items")
    check(isinstance(got, tuple) and got[0] == 200, "the runner goes on after the page", got)


def caching(runner, server):
    """D13: the page's memory cache."""
    first, _ = result_of(runner, server.app + "/cache.html")
    if first is None:
        return
    fresh, again, stale, stale_again, unkept, unkept_again, reloaded = (int(n) for n in first)
    check(fresh == again, "a fresh response is served again within the page", first)
    check(len({fresh, stale, stale_again, unkept, unkept_again, reloaded}) == 6, "a stale, unkept or reloaded one is asked for", first)
    second, _ = result_of(runner, server.app + "/cache.html")
    check(second is not None and int(second[0]) > reloaded, "another page asks again", (first, second))


def pages(runner, server, root):
    # Python runs isolated, without this file's folder on its path.
    spec = importlib.util.spec_from_file_location("pages", os.path.join(os.path.dirname(os.path.abspath(__file__)), "pages.py"))
    served = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(served)

    certs = os.path.join(root, "tools", "certs")
    own = served.Server(os.path.join(certs, "web-platform.test.pem"), os.path.join(certs, "web-platform.test.key"))
    try:
        for group in (application, ordering, escaping, caching):
            group(runner, own)
    finally:
        own.stop()


GROUPS = {"network": network, "fetch": fetching, "pages": pages}


def main(argv):
    group = os.environ.get("WEBAPI_GROUP")
    if group not in GROUPS:
        fail("WEBAPI_GROUP must be one of " + ", ".join(sorted(GROUPS)))
    if len(argv) != 6:
        fail("usage: webapi_test.py RUNNER HELPER CODEC FONT SERVE LOCALPATHS")
    binary, helper, codec, font, serve, localpaths = (os.path.abspath(p) for p in argv)
    root = os.path.dirname(os.path.dirname(os.path.realpath(localpaths)))
    ca = os.path.join(root, "tools", "certs", "cacert.pem")
    folder = tempfile.mkdtemp(dir=os.environ.get("TEST_TMPDIR"))
    env = sealed_environment(folder)
    server = Server(serve, root, folder, env)
    try:
        runner = Runner(binary, helper, codec, os.path.dirname(font), ca, env)
        GROUPS[group](runner, server, root)
        runner.close()
    finally:
        server.stop()
    if FAILURES:
        with open(os.path.join(folder, "wptserve.log"), "rb") as log:
            sys.stderr.write(log.read().decode(errors="replace")[-4000:])
        fail("%d failed" % len(FAILURES))
    shutil.rmtree(folder)


if __name__ == "__main__":
    main(sys.argv[1:])
