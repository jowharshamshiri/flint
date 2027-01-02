"""What the supervisor makes of a launcher that lends a page worker lines that it may not have (docs/interfaces.md, "Launcher control").

    launcher_test.py FLINT

This driver takes the launcher's place: it starts the supervisor and the children from the runtime folder that FLINT is in, without any
isolation, and answers the supervisor's control requests. A launcher of flint's never says what is asked of this one.
"""

import ctypes
import http.server
import json
import os
import re
import signal
import struct
import subprocess
import sys
import tempfile
import threading

FAILURES = []
SETS, LINES, FIRST = 4, 5, 7
PR_SET_PDEATHSIG, PRCTL = 1, ctypes.CDLL(None).prctl
MESSAGE = "the launcher gave the page worker lines that it may not have"

# What is started gets its descriptors by their numbers: none of this driver's own may be one of those.
while os.open(os.devnull, os.O_RDONLY) < 64:
    pass


def check(good, what, seen=None):
    print(("ok   " if good else "FAIL ") + what + ("" if good else f": {seen}"), flush=True)
    if not good:
        FAILURES.append(what)


def start(arguments, descriptors):
    """Starts a program with these descriptors as its 0, 1, 2 and so on. It ends with the thread that starts it, however that ends."""

    def place():
        PRCTL(PR_SET_PDEATHSIG, signal.SIGKILL)
        moved = [os.dup(descriptor) for descriptor in descriptors]
        for number, descriptor in enumerate(moved):
            os.dup2(descriptor, number)

    return subprocess.Popen(arguments, preexec_fn=place, close_fds=False, env={})


class Launcher:
    """`says` gives the result for the spawn of a worker, by how many there were before and the set that is lent in truth."""

    def __init__(self, folder, config, says):
        self.folder, self.says, self.workers, self.children = folder, says, 0, {}
        pipes = [[os.pipe() for _ in range(LINES)] for _ in range(SETS)]
        # The supervisor writes what answers the worker, and reads the others.
        self.theirs = [[pipe[i not in (1, 3)] for i, pipe in enumerate(lines)] for lines in pipes]
        ours = [pipe[i in (1, 3)] for lines in pipes for i, pipe in enumerate(lines)]
        for pipe in (end for lines in pipes for pipe in lines for end in pipe):
            os.set_blocking(pipe, False)
        self.private = tempfile.mkdtemp(dir=os.path.dirname(config))
        (stdin, self.to), (self.of, stdout), (self.told, stderr), (replies, self.replies), (self.requests, requests) = (os.pipe() for _ in range(5))
        bundle, self.languages, languages = (os.open(os.path.join(folder, "resources", name), os.O_RDONLY) for name in ("ca-bundle.pem", "intl.dat", "intl.dat"))
        self.supervisor = start([os.path.join(folder, "flint_supervisor"), "run", "--config", config],
                                [stdin, stdout, stderr, replies, requests, os.open(self.private, os.O_RDONLY | os.O_DIRECTORY), bundle, *ours, languages])
        for descriptor in (stdin, stdout, stderr, replies, requests):
            os.close(descriptor)
        self.out = os.fdopen(self.of, "r")
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        with os.fdopen(self.requests, "rb") as requests:
            while len(header := requests.read(4)) == 4:
                request = json.loads(requests.read(struct.unpack(">I", header)[0]))
                result = self.do(request["generation"], request["payload"])
                body = json.dumps({"v": 1, "kind": "reply", "id": request["id"], "generation": request["generation"], "payload": {"ok": True, "streamed": False, "result": result}}).encode()
                os.write(self.replies, struct.pack(">I", len(body)) + body)

    def do(self, generation, payload):
        if payload["op"] == "memory":
            return {}
        if payload["op"] == "spawn":
            ends = [os.path.join(self.private, f"w{generation}.{end}") for end in ("in", "out")]
            for end in ends:
                os.mkfifo(end)
            # Opened both ways, so that neither waits for the supervisor.
            descriptors = [os.open(end, os.O_RDWR) for end in ends] + [os.open(os.devnull, os.O_WRONLY)]
            role = payload["role"]
            # The launcher goes back to the start of the file for each worker, which reads on from where the opening stands.
            os.lseek(self.languages, 0, os.SEEK_SET)
            own = [*self.theirs[self.workers % SETS][: LINES - 1], self.languages] if role == "worker" else []
            arguments = [os.path.join(self.folder, "flint_" + role)] + ([os.path.join(self.folder, "resources/fonts")] if role == "codec" else [])
            self.children[generation] = start(arguments, descriptors + own)
            for descriptor in descriptors:
                os.close(descriptor)
            if role != "worker":
                return {}
            self.workers += 1
            return self.says(self.workers - 1, (self.workers - 1) % SETS)
        if payload["op"] == "terminate":
            child = self.children.pop(generation)
            child.kill()
            child.wait()
            return {"ended": "other"}
        for end in ("in", "out"):
            os.unlink(os.path.join(self.private, f"w{generation}.{end}"))
        return {}

    def ask(self, **request):
        os.write(self.to, json.dumps({"params": {}, **request}).encode() + b"\n")
        line = self.out.readline()
        return json.loads(line) if line else None

    def finish(self):
        """The supervisor's status, and what it wrote to standard error; a session that is there still ends with its input."""
        os.close(self.to)
        try:
            status = self.supervisor.wait(15)
        except subprocess.TimeoutExpired:
            self.supervisor.kill()
            status = "none within 15 s"
        for child in self.children.values():
            child.kill()
            child.wait()
        os.set_blocking(self.told, False)
        try:
            return status, os.read(self.told, 1 << 16).decode()
        except BlockingIOError:
            return status, ""


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<!doctype html><title>Page</title><p>text"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    folder = os.path.dirname(os.path.abspath(sys.argv[1]))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_address[1]}"
    with tempfile.TemporaryDirectory() as work:
        config = os.path.join(work, "flint.json")
        with open(config, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": [origin], "timeoutMs": 10000}, out)

        truth = lambda _, lent: {"lines": lent}
        launcher = Launcher(folder, config, truth)
        check(json.loads(launcher.out.readline()).get("event") == "ready", "a launcher that says the truth has its session")
        for number in range(1, 7):
            answer = launcher.ask(id=str(number), method="navigate", params={"url": origin + "/"})
            title = launcher.ask(id=f"t{number}", method="evaluate", params={"source": "() => document.title", "args": []})
            check(answer["ok"] and title["result"]["value"] == "Page", f"worker {number} works by the lines that it was lent", (answer, title))
        launcher.ask(id="c", method="close")
        check(launcher.finish()[0] == 0, "and the session ends as it should")

        for result in ({"lines": SETS}, {"lines": 1 << 32}, {"lines": (1 << 64) + 1}, {"lines": -1}, {"lines": "0"}, {"lines": None}, {}):
            launcher = Launcher(folder, config, lambda *_, result=result: result)
            (status, told), line = launcher.finish(), launcher.out.readline()
            check(line == "" and status == 3 and MESSAGE in told, f"the first worker with {json.dumps(result)}: there is no session, and why is said", (line, status, told))

        launcher = Launcher(folder, config, lambda before, lent: {"lines": lent if before == 0 else SETS})
        check(json.loads(launcher.out.readline()).get("event") == "ready", "a launcher that says a wrong number later")
        answer = launcher.ask(id="1", method="navigate", params={"url": origin + "/"})
        check(answer is not None and not answer["ok"] and re.search("lines|worker", answer["error"]["message"]), "has the command fail", answer)
        (status, told), line = launcher.finish(), launcher.out.readline()
        check(line == "" and status == 4, "and the session end", (line, status, told))
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
