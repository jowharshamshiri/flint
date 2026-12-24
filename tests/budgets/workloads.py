"""Measures the workloads of docs/specification.md §11 through `flint run`, and keeps every measurement.

    workloads.py [--runs N] FLINT OUT [WORKLOAD...]

scripts/workloads.sh runs it. Without a WORKLOAD it measures all. FLINT is the launcher of a runtime. OUT is a folder that gets host.json (the processor, kernel, runtime and compiler), WORKLOAD.jsonl (a line for
each run) and WORKLOAD.json (the figures that §11 bounds, each with its bound). The exit status is 1 if a figure is over its bound. --runs
gives fewer or more runs than §11 asks for; the summary has the number.

flint runs in a systemd scope of its own, whose memory.peak is the most memory that all its processes had together, as the kernel counts it. A percentile
is the nearest rank.
"""

import argparse
import base64
import hashlib
import http.server
import json
import math
import os
import platform
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app_page  # noqa: E402

MIB = 1024 * 1024
HERE = os.path.dirname(os.path.abspath(__file__))


def percentile(values, p):
    return sorted(values)[math.ceil(len(values) * p / 100) - 1]


class Server:
    """The fixture's server, on loopback, which notes each request that comes. A file is (type, bytes), or a function that is given the
    handler and answers as it likes."""

    def __init__(self, files):
        self.asked = []
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                server.asked.append(self.path)
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                found = files.get(self.path, ("text/plain", b"none"))
                if callable(found):
                    return found(self)
                kind, body = found
                self.send_response(200 if self.path in files else 404)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_POST = do_GET

            def log_message(self, *args):
                pass

        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.origin = f"http://127.0.0.1:{self.http.server_port}"

    def end(self):
        self.http.shutdown()
        self.http.server_close()


class Flint:
    """A session of flint, in a scope of its own unless `scoped` is false."""

    def __init__(self, launcher, origin, folder, timeout=30000, scoped=True):
        config = os.path.join(folder, "flint.json")
        with open(config, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": [origin], "timeoutMs": timeout}, out)
        self.began = time.monotonic()
        self.process = subprocess.Popen((["systemd-run", "--user", "--scope", "--quiet", "--collect"] if scoped else []) + [launcher, "run", "--config", config],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        line = self.process.stdout.readline()
        if not line or json.loads(line).get("event") != "ready":
            raise RuntimeError("flint did not say that it is ready")
        self.started = time.monotonic() - self.began
        self.last = 0
        if not scoped:
            return
        # systemd-run becomes flint's launcher once it has made the scope.
        with open(f"/proc/{self.process.pid}/cgroup", encoding="ascii") as file:
            self.scope = "/sys/fs/cgroup" + file.read().strip().split("::", 1)[1]
        if not self.scope.endswith(".scope"):
            raise RuntimeError(f"flint is in no scope of its own, but in {self.scope}")

    def ask(self, method, **params):
        """The method's result; an error of it is a RuntimeError."""
        answer = self.answer(method, **params)
        if not answer["ok"]:
            raise RuntimeError(f"{method}: {answer['error']['code']}: {answer['error']['message']}")
        return answer["result"]

    def answer(self, method, **params):
        self.last += 1
        self.process.stdin.write(json.dumps({"id": str(self.last), "method": method, "params": params}).encode() + b"\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError(f"flint ended at {method}, with status {self.process.wait()}")
        return json.loads(line)

    def processes(self):
        """The launcher and its children, by name."""
        with open(f"/proc/{self.process.pid}/task/{self.process.pid}/children", encoding="ascii") as file:
            pids = [self.process.pid] + [int(pid) for pid in file.read().split()]
        named = {}
        for pid in pids:
            with open(f"/proc/{pid}/comm", encoding="ascii") as file:
                named[file.read().strip()] = pid
        return named

    def memory(self):
        """What the scope has and had at most, and each process's own most, in bytes."""
        def counter(name):
            with open(os.path.join(self.scope, name), encoding="ascii") as file:
                return file.read()
        stat = dict(line.split() for line in counter("memory.stat").splitlines())
        parts = {}
        for pid in counter("cgroup.procs").split():
            with open(f"/proc/{pid}/status", encoding="ascii") as file:
                status = dict(line.rstrip("\n").split(":", 1) for line in file)
            name = status["Name"].strip()
            parts[name] = {"now": int(status["VmRSS"].split()[0]) * 1024, "most": int(status["VmHWM"].split()[0]) * 1024}
        return {"peak": int(counter("memory.peak")), "now": int(counter("memory.current")), "anon": int(stat["anon"]), "file": int(stat["file"]),
                "kernel": int(stat["kernel"]), "processes": parts}

    def close(self):
        self.ask("close")
        self.process.stdin.close()
        return self.process.wait(timeout=10)


def png_size(picture):
    data = base64.b64decode(picture["base64"], validate=True)
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR" or data[-8:-4] != b"IEND":
        raise RuntimeError("the picture is no whole PNG")
    return list(struct.unpack(">II", data[16:24]))


def n02(launcher, _):
    """A process from its start to its ready line, what its processes have after a second of rest, and the self-test."""
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, "https://127.0.0.1:1", folder, scoped=False)
        time.sleep(1)
        resident = {}
        for name, pid in flint.processes().items():
            with open(f"/proc/{pid}/status", encoding="ascii") as file:
                resident[name] = next(int(line.split()[1]) for line in file if line.startswith("VmRSS:")) * 1024
        flint.close()
    began = time.monotonic()
    subprocess.run([launcher, "--self-test"], stdout=subprocess.DEVNULL, check=True)
    return {"readyMs": flint.started * 1000, "selfTestMs": (time.monotonic() - began) * 1000, "resident": resident}


def n02_figures(runs):
    return [("start to ready, p95", percentile([run["readyMs"] for run in runs], 95), 500, "ms"),
            ("self-test, p95", percentile([run["selfTestMs"] for run in runs], 95), 500, "ms"),
            ("resident at rest, the most of all runs", max(sum(run["resident"].values()) for run in runs) / MIB, 80, "MiB")]


def static_files():
    files = {}
    for name in sorted(os.listdir(os.path.join(HERE, "n03"))):
        with open(os.path.join(HERE, "n03", name), "rb") as file:
            files["/" + name] = ("image/png" if name.endswith(".png") else "text/html; charset=utf-8", file.read())
    return files


def static_page(launcher, files):
    """N03 and N05: a fresh process, the static page ready, and its first picture."""
    server = Server(files)
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, server.origin, folder)
        flint.ask("viewport", width=1280, height=720)
        began = time.monotonic()
        flint.ask("navigate", url=server.origin + "/index.html")
        ready = time.monotonic()
        picture = flint.ask("screenshot")
        shown = time.monotonic()
        memory = flint.memory()
        flint.close()
    server.end()
    if png_size(picture) != [1280, 720] or len(server.asked) != len(files):
        raise RuntimeError(f"the page is not as it should be: {png_size(picture)}, {server.asked}")
    return {"readyMs": (ready - began) * 1000, "screenshotMs": (shown - ready) * 1000, "memory": memory}


def n03_figures(runs):
    return [("ready and first screenshot, p95", percentile([run["readyMs"] + run["screenshotMs"] for run in runs], 95), 1500, "ms"),
            ("memory, the most of all runs", max(run["memory"]["peak"] for run in runs) / MIB, 160, "MiB")]


def n05_figures(runs):
    return [("screenshot of the ready page, p95", percentile([run["screenshotMs"] for run in runs], 95), 300, "ms")]


def n04(launcher, files, owner=None):
    """Navigation to the application ready, then a click to its result, and the memory of it all. With an owner, the session's cookie and
    storage are its name, which is read again at the end."""
    server = Server(files)
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, server.origin, folder)
        began = time.monotonic()
        flint.ask("navigate", url=server.origin + "/")
        loaded = time.monotonic()
        flint.ask("wait", selector="#app.ready", state="visible", timeoutMs=30000)
        ready = time.monotonic()
        at_ready = flint.memory()
        if owner is not None:
            flint.ask("evaluate", source="(name) => { document.cookie = 'owner=' + name; localStorage.setItem('owner', name); sessionStorage.setItem(name, name); }", args=[owner])
        nodes = flint.ask("evaluate", source="() => nodes(document)")["value"]
        button = flint.ask("query", selector="#sum")["node"]
        clicked = time.monotonic()
        flint.ask("click", node=button)
        result = flint.ask("wait", selector="#result.ready", state="visible", timeoutMs=10000)["node"]
        answered = time.monotonic()
        said = flint.ask("text", node=result)["text"]
        at_end = flint.memory()
        kept = flint.ask("evaluate", source="() => [document.cookie, Object.entries(localStorage), Object.keys(sessionStorage)]")["value"]
        flint.close()
    fetched = [path for path in server.asked if path.startswith("/orders/")]
    server.end()
    if nodes != app_page.NODES or len(set(fetched)) != app_page.FETCHES or not said.startswith("north: "):
        raise RuntimeError(f"the application is not as it should be: {nodes} nodes, {len(fetched)} fetches, {said!r}")
    return {"loadedMs": (loaded - began) * 1000, "readyMs": (ready - began) * 1000, "clickMs": (answered - clicked) * 1000, "result": said,
            "atReady": at_ready, "atEnd": at_end, "kept": kept}


def n04_figures(runs):
    return [("ready, p95", percentile([run["readyMs"] for run in runs], 95), 4000, "ms"),
            ("click to result, p95", percentile([run["clickMs"] for run in runs], 95), 1000, "ms"),
            ("memory, the most of all runs", max(run["atEnd"]["peak"] for run in runs) / MIB, 256, "MiB")]


FORM = """<!doctype html><title>%d</title><form><label>Name <input id=name></label><button id=greet>Greet</button></form><p id=result></p>
<script>document.querySelector('form').addEventListener('submit', (event) => {
  event.preventDefault();
  const result = document.querySelector('#result');
  result.textContent = 'Hello, ' + document.querySelector('#name').value + ' on page ' + document.title;
  result.className = 'ready';
});</script>"""
NAVIGATIONS, WARM = 100, 10


def form_files():
    return {f"/{number}": ("text/html; charset=utf-8", (FORM % number).encode()) for number in range(NAVIGATIONS)}


def n06(launcher, files):
    """100 pages one after the other in one session, each with a name typed and its form sent."""
    server = Server(files)
    exact, warm, trail = 0, 0, []
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, server.origin, folder)
        for number in range(NAVIGATIONS):
            flint.ask("navigate", url=f"{server.origin}/{number}")
            flint.ask("click", node=flint.ask("query", selector="#name")["node"])
            flint.ask("type", text=f"Ada {number}")
            flint.ask("key", key="Enter")
            node = flint.ask("wait", selector="#result.ready", state="visible", timeoutMs=5000)["node"]
            exact += flint.ask("text", node=node)["text"] == f"Hello, Ada {number} on page {number}"
            memory = flint.memory()
            trail.append(memory["now"])
            if number + 1 == WARM:
                warm = memory["peak"]
        time.sleep(1)
        last = flint.memory()
        flint.close()
    server.end()
    return {"exact": exact, "warmPeak": warm, "last": last, "trail": trail}


def n06_figures(runs):
    return [("results that are not exact", max(NAVIGATIONS - run["exact"] for run in runs), 0, "results"),
            ("memory at the end over the peak after warming up", max(run["last"]["now"] - run["warmPeak"] for run in runs) / MIB, 32, "MiB")]


def n07(launcher, files):
    """Four sessions of N04 at once. The sum of their peaks is at least what they had at one time."""
    names = [f"owner{number}" for number in range(4)]
    with ThreadPoolExecutor(4) as pool:
        sessions = list(pool.map(lambda name: n04(launcher, files, name), names))
    leaks = [session["kept"] for name, session in zip(names, sessions) if session["kept"] != [f"owner={name}", [["owner", name]], [name]]]
    return {"sessions": sessions, "leaks": leaks}


def n07_figures(runs):
    return [("memory of the four, the most of all runs", max(sum(session["atEnd"]["peak"] for session in run["sessions"]) for run in runs) / MIB, 1.1 * 1024, "MiB"),
            ("sessions that have what is not theirs", max(len(run["leaks"]) for run in runs), 0, "sessions")]


DEADLINE = 1000
ENDLESS = {
    "loop": "() => { for (;;) {} }",
    "jobs": "() => new Promise(() => { (function again() { Promise.resolve().then(again); })() })",
    "backtracking": "() => /^(a+)+$/.test('a'.repeat(60) + 'b')",
    "never": "() => new Promise(() => {})",
    "sort": "() => [1, 2, 3].sort(() => { for (;;) {} })",
}


def n08(launcher, files):
    """Each function without an end, which the watchdog ends; the next navigation; and what is left after close."""
    server = Server(files)
    ended, gone = {}, {}
    for name, source in ENDLESS.items():
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launcher, server.origin, folder, DEADLINE)
            flint.ask("navigate", url=server.origin + "/")
            began = time.monotonic()
            answer = flint.answer("evaluate", source=source)
            ended[name] = {"ms": (time.monotonic() - began) * 1000, "code": "no error" if answer["ok"] else answer["error"]["code"]}
            flint.ask("navigate", url=server.origin + "/")
            pids = list(flint.processes().values())
            began = time.monotonic()
            flint.close()
            while any(os.path.exists(f"/proc/{pid}") for pid in pids) and time.monotonic() - began < 10:
                time.sleep(0.005)
            gone[name] = (time.monotonic() - began) * 1000
    server.end()
    return {"ended": ended, "goneMs": gone}


def n08_figures(runs):
    ended = [one for run in runs for one in run["ended"].values()]
    return [("functions without an end that are not ended", sum(one["code"] not in ("TIMEOUT", "RESOURCE_LIMIT") for one in ended), 0, "functions"),
            ("longest to end one", max(one["ms"] for one in ended), DEADLINE + 250, "ms"),
            ("close to no process left, the longest", max(ms for run in runs for ms in run["goneMs"].values()), 2000, "ms")]


def dropped(handler):
    handler.close_connection = True


def cut(handler):
    handler.send_response(200)
    handler.send_header("Content-Type", "text/html")
    handler.send_header("Content-Length", "100000")
    handler.end_headers()
    handler.wfile.write(b"<!doctype html><p>part")
    handler.close_connection = True


def garbled(handler):
    handler.wfile.write(b"this is no HTTP\r\n\r\n")
    handler.close_connection = True


def silent(handler):
    time.sleep(DEADLINE / 1000 + 1)
    handler.close_connection = True


def failing_files():
    page = b"<!doctype html><p id=p>here</p><script>const send = (path) => fetch(path, { method: 'POST', body: 'order' }).then((r) => r.status, () => 'failed')</script>"
    return {"/": ("text/html; charset=utf-8", page), "/taken": ("text/plain", b"taken"), "/dropped": dropped, "/cut": cut, "/garbled": garbled, "/silent": silent}


def n09(launcher, files):
    """Each failure of the network and each helper that is killed, and then the next navigation, all in one session. The connection that the
    server drops was used before, which is where a client may send a request again without a word."""
    server = Server(files)
    failures = {}
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, server.origin, folder, DEADLINE)
        session = flint.ask("info")["session"]
        supervisor = flint.processes()["flint-superviso"]

        def fail(name, act, path):
            flint.ask("navigate", url=server.origin + "/")
            flint.ask("evaluate", source="() => send('/taken')")
            before = len(server.asked)
            answer = act()
            asked = [one for one in server.asked[before:] if one == path]
            again = flint.answer("navigate", url=server.origin + "/")
            text = flint.ask("text", node=flint.ask("query", selector="#p")["node"])["text"] if again["ok"] else None
            failures[name] = {"answer": answer["result"].get("value") if answer["ok"] else answer["error"]["code"], "asked": len(asked), "goesOn": text == "here"}

        for path in ("/dropped", "/cut", "/garbled", "/silent"):
            fail("navigate " + path, lambda path=path: flint.answer("navigate", url=server.origin + path), path)
        for path in ("/dropped", "/garbled"):
            fail("POST " + path, lambda path=path: flint.answer("evaluate", source="(path) => send(path)", args=[path]), path)
        for helper in ("flint-worker", "flint-network", "flint-codec"):
            def kill(helper=helper):
                flint.ask("screenshot")
                os.kill(flint.processes()[helper], signal.SIGKILL)
                time.sleep(0.1)
                return flint.answer("screenshot")
            fail("killed " + helper, kill, "/")
        same = flint.ask("info")["session"] == session and flint.processes()["flint-superviso"] == supervisor
        flint.close()
    server.end()
    return {"failures": failures, "sameSupervisor": same}


def n09_figures(runs):
    failures = [(name, one) for run in runs for name, one in run["failures"].items()]
    return [("failures after which the next navigation does not work", sum(not one["goesOn"] for _, one in failures), 0, "failures"),
            ("POSTs that the server got more than once", sum(one["asked"] > 1 for name, one in failures if name.startswith("POST")), 0, "requests"),
            ("GETs that the server got more than twice", sum(one["asked"] > 2 for _, one in failures), 0, "requests"),
            ("failures that the server was not asked for", sum(one["asked"] == 0 for name, one in failures if not name.startswith("killed")), 0, "failures"),
            ("sessions whose supervisor was started again", sum(not run["sameSupervisor"] for run in runs), 0, "sessions")]


# Each workload: its fixture, one run of it, the figures of all runs, and how many §11 asks for.
WORKLOADS = {
    "N02": (dict, n02, n02_figures, 20),
    "N03": (static_files, static_page, n03_figures, 30),
    "N04": (app_page.files, n04, n04_figures, 30),
    "N05": (static_files, static_page, n05_figures, 30),
    "N06": (form_files, n06, n06_figures, 1),
    "N07": (app_page.files, n07, n07_figures, 1),
    "N08": (failing_files, n08, n08_figures, 1),
    "N09": (failing_files, n09, n09_figures, 1),
}


def host(launcher):
    def field(path, name):
        with open(path, encoding="utf-8") as file:
            return next(line.split(":", 1)[1].strip() for line in file if line.startswith(name))

    folder = os.path.dirname(os.path.realpath(launcher))
    programs = {}
    for name in ["flint"] + sorted("libexec/" + file for file in os.listdir(os.path.join(folder, "libexec"))):
        with open(os.path.join(folder, name), "rb") as file:
            programs[name] = hashlib.sha256(file.read()).hexdigest()
    made = {"processor": field("/proc/cpuinfo", "model name"), "processors": os.cpu_count(), "memory": field("/proc/meminfo", "MemTotal"),
            "kernel": platform.release(), "load": os.getloadavg(), "flint": subprocess.run([launcher, "--version"], capture_output=True, text=True, check=True).stdout.strip(),
            "programs": programs}
    manifest = os.path.join(folder, "manifest.json")
    if os.path.exists(manifest):
        with open(manifest, encoding="utf-8") as file:
            read = json.load(file)
        made["release"] = {name: read[name] for name in ("release", "build", "commit", "toolchain")}
    return made


def main():
    parser = argparse.ArgumentParser(prog="workloads.py")
    parser.add_argument("--runs", type=int, choices=range(1, 1001), metavar="N")
    parser.add_argument("flint")
    parser.add_argument("out")
    parser.add_argument("workload", nargs="*")
    arguments = parser.parse_args()
    for name in arguments.workload:
        if name not in WORKLOADS:
            parser.error(f"there is no workload {name}: they are {', '.join(WORKLOADS)}")
    asked, launcher, out = arguments.runs, os.path.abspath(arguments.flint), arguments.out
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "host.json"), "w", encoding="utf-8") as file:
        measured = host(launcher)
        json.dump(measured, file, indent=2)
    release = measured.get("release", {})
    print(f"host: {measured['processor']}, {measured['processors']} processors, {measured['memory']}, Linux {measured['kernel']}, load {measured['load'][0]:.1f}")
    print(f"{measured['flint']}, commit {release.get('commit', 'not known: it is no unpacked release')}, toolchain {json.dumps(release.get('toolchain'))}")
    over = False
    for name in arguments.workload or WORKLOADS:
        fixture, run, figures, count = WORKLOADS[name]
        files, runs = fixture(), []
        with open(os.path.join(out, name + ".jsonl"), "w", encoding="utf-8") as raw:
            for number in range(asked or count):
                runs.append({"run": number, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **run(launcher, files)})
                raw.write(json.dumps(runs[-1]) + "\n")
                raw.flush()
        digest = hashlib.sha256(b"".join(path.encode() + b"\0" + (body.__name__.encode() if callable(body) else body[1]) for path, body in sorted(files.items()))).hexdigest()
        summary = {"workload": name, "runs": len(runs), "asked": count, "fixture": digest,
                   "figures": [{"what": what, "value": round(value, 1), "bound": bound, "unit": unit, "met": value <= bound} for what, value, bound, unit in figures(runs)]}
        with open(os.path.join(out, name + ".json"), "w", encoding="utf-8") as file:
            json.dump(summary, file, indent=2)
        for figure in summary["figures"]:
            over = over or not figure["met"]
            print(f"{name}: {figure['what']}: {figure['value']} {figure['unit']} of {figure['bound']}, {'met' if figure['met'] else 'NOT MET'} ({len(runs)} runs)")
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
