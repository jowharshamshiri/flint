"""Measures the workloads of docs/specification.md §11 through `flint run`, and keeps every measurement.

    workloads.py [--runs N] FLINT OUT WORKLOAD...

FLINT is the launcher of a runtime. OUT is a folder that gets host.json (the processor, kernel, runtime and compiler), WORKLOAD.jsonl (a line for
each run) and WORKLOAD.json (the figures that §11 bounds, each with its bound). The exit status is 1 if a figure is over its bound. --runs
gives fewer or more runs than §11 asks for; the summary has the number.

flint runs in a systemd scope of its own, whose memory.peak is the most memory that all its processes had together, as the kernel counts it. A percentile
is the nearest rank.
"""

import argparse
import hashlib
import http.server
import json
import math
import os
import platform
import subprocess
import sys
import tempfile
import threading
import time

import app_page

MIB = 1024 * 1024


def percentile(values, p):
    return sorted(values)[math.ceil(len(values) * p / 100) - 1]


class Server:
    """The fixture's server, on loopback, which counts what it is asked for."""

    def __init__(self, files):
        self.asked = []
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                server.asked.append(self.path)
                kind, body = files.get(self.path, ("text/plain", b"none"))
                self.send_response(200 if self.path in files else 404)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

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
    """A session of flint in a scope of its own."""

    def __init__(self, launcher, origin, folder):
        config = os.path.join(folder, "flint.json")
        with open(config, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": [origin], "timeoutMs": 30000}, out)
        self.began = time.monotonic()
        self.process = subprocess.Popen(["systemd-run", "--user", "--scope", "--quiet", "--collect", launcher, "run", "--config", config],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        line = self.process.stdout.readline()
        if not line or json.loads(line).get("event") != "ready":
            raise RuntimeError("flint did not say that it is ready")
        # systemd-run becomes flint's launcher once it has made the scope.
        with open(f"/proc/{self.process.pid}/cgroup", encoding="ascii") as file:
            self.scope = "/sys/fs/cgroup" + file.read().strip().split("::", 1)[1]
        if not self.scope.endswith(".scope"):
            raise RuntimeError(f"flint is in no scope of its own, but in {self.scope}")
        self.last = 0

    def ask(self, method, **params):
        self.last += 1
        self.process.stdin.write(json.dumps({"id": str(self.last), "method": method, "params": params}).encode() + b"\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError(f"flint ended at {method}, with status {self.process.wait()}")
        answer = json.loads(line)
        if not answer["ok"]:
            raise RuntimeError(f"{method}: {answer['error']['code']}: {answer['error']['message']}")
        return answer["result"]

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


def n04(launcher, files):
    """Navigation to the application ready, then a click to its result, and the memory of it all."""
    server = Server(files)
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, server.origin, folder)
        began = time.monotonic()
        flint.ask("navigate", url=server.origin + "/")
        loaded = time.monotonic()
        flint.ask("wait", selector="#app.ready", state="visible", timeoutMs=30000)
        ready = time.monotonic()
        at_ready = flint.memory()
        nodes = flint.ask("evaluate", source="() => nodes(document)")["value"]
        button = flint.ask("query", selector="#sum")["node"]
        clicked = time.monotonic()
        flint.ask("click", node=button)
        result = flint.ask("wait", selector="#result.ready", state="visible", timeoutMs=10000)["node"]
        answered = time.monotonic()
        said = flint.ask("text", node=result)["text"]
        at_end = flint.memory()
        flint.close()
    fetched = [path for path in server.asked if path.startswith("/orders/")]
    server.end()
    if nodes != app_page.NODES or len(set(fetched)) != app_page.FETCHES or not said.startswith("north: "):
        raise RuntimeError(f"the application is not as it should be: {nodes} nodes, {len(fetched)} fetches, {said!r}")
    return {"loadedMs": (loaded - began) * 1000, "readyMs": (ready - began) * 1000, "clickMs": (answered - clicked) * 1000, "result": said,
            "atReady": at_ready, "atEnd": at_end}


def n04_figures(runs):
    return [("ready, p95", percentile([run["readyMs"] for run in runs], 95), 4000, "ms"),
            ("click to result, p95", percentile([run["clickMs"] for run in runs], 95), 1000, "ms"),
            ("memory, the most of all runs", max(run["atEnd"]["peak"] for run in runs) / MIB, 256, "MiB")]


# Each workload: its fixture, one run of it, the figures of all runs, and how many §11 asks for.
WORKLOADS = {"N04": (app_page.files, n04, n04_figures, 30)}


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
    parser.add_argument("workload", nargs="+", choices=WORKLOADS)
    arguments = parser.parse_args()
    asked, launcher, out = arguments.runs, os.path.abspath(arguments.flint), arguments.out
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "host.json"), "w", encoding="utf-8") as file:
        json.dump(host(launcher), file, indent=2)
    over = False
    for name in arguments.workload:
        fixture, run, figures, count = WORKLOADS[name]
        files, runs = fixture(), []
        with open(os.path.join(out, name + ".jsonl"), "w", encoding="utf-8") as raw:
            for number in range(asked or count):
                runs.append({"run": number, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **run(launcher, files)})
                raw.write(json.dumps(runs[-1]) + "\n")
                raw.flush()
        digest = hashlib.sha256(b"".join(path.encode() + b"\0" + body for path, (_, body) in sorted(files.items()))).hexdigest()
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
