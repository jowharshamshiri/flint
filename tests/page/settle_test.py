"""Navigations that a page starts between commands, or during a wait, through `flint run` (docs/specification.md §7, §8.2).

    settle_test.py FLINT [PART...]

They settle by themselves: commands go on with the page that is there until the next has come, and a wait goes on in that one. And none
waits for what has come already (`prompt`).
The pages are served by this driver on loopback, which also tells what was asked of it. FLINT is the launcher of a flint_runtime
folder; with PARTs, only those run.
"""

import ctypes
import errno
import http.server
import json
import os
import signal
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402
from ends_test import PTRACE_DETACH, PTRACE_GETREGS, PTRACE_INTERRUPT, PTRACE_SEIZE, WALL, children_of, ptrace  # noqa: E402
from input_test import Page  # noqa: E402

PTRACE_SYSCALL = 24
# The worker's call by which it reads its lines, and the descriptor of the network's (crates/flint/src/bin/flint_worker/main.rt).
PREADV2 = 327
NETWORK_REPLIES = 4

START = "<!doctype html><title>Start</title><p id=start>start</p><script>%s</script>"
# A page with `leave` goes elsewhere by itself a while after that is called (`goes`): not before the driver is ready, however slow the machine.
PAGES = {
    "/plain": START % "",
    "/soon": START % "const leave = () => { setTimeout(() => { location.href = '/next'; }, 200); };",
    "/slowly": START % "const leave = () => { setTimeout(() => { location.href = '/slow'; }, 50); };",
    "/twice": START % "const leave = () => { setTimeout(() => { location.href = '/slow?first'; }, 50); setTimeout(() => { location.href = '/next'; }, 200); };",
    "/denied": START % """const leave = () => { setTimeout(() => { location.href = 'https://not-allowed.example/'; }, 50); };
setTimeout(() => { document.body.append(Object.assign(document.createElement('p'), {id: 'later'})); }, 300);""",
    "/failing": START % "const leave = () => { setTimeout(() => { location.href = '/drop'; }, 300); };",
    "/posting": "<!doctype html><form method=post action=/slow><input name=a value=1></form><script>const leave = () => { setTimeout(() => { document.forms[0].submit(); }, 50); };</script>",
    "/form": """<!doctype html><title>Form</title><meta http-equiv=Content-Security-Policy content="form-action 'self'"><script>window.said = []; addEventListener('securitypolicyviolation', e => said.push([e.effectiveDirective, e.blockedURI]))</script>
<form method=post><input name=a value=1><button>go</button></form><a href=/next>x</a>""",
    "/around": "<!doctype html><title>Around</title><iframe src=/form></iframe>",
    "/next": "<!doctype html><title>Next</title><p id=next>next</p><script>setTimeout(() => { document.title = 'Later'; }, 50)</script>",
    "/slow": "<!doctype html><title>Slow</title><p id=next>slow</p>",
    "/waiting": START % "const leave = () => { setTimeout(() => { location.href = '/unloaded'; }, 50); };",
    "/unloaded": "<!doctype html><p id=next>unloaded</p><img src=/never>",
    "/tall": "<!doctype html><body style='height: 5000px'><p id=tall>tall</p>",
    "/returning": START % "setTimeout(() => { history.back(); }, 100);",
}
PAGES["/count"] = "got++;"
SENT = []
AWAY = []
RELEASED = threading.Event()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path != "/favicon.ico":
            SENT.append((self.command, self.path))
        if path == "/drop":
            self.close_connection = True
            return
        if path == "/never":
            RELEASED.wait()
            return
        if path in ("/away", "/get-away"):
            self.send_response(307)
            self.send_header("Location", self.path.split("?to=", 1)[1] if path == "/away" else AWAY[0])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/slow":
            time.sleep(0.8)
        body = PAGES.get(path, "").encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            pass  # A navigation that another took the place of.

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.do_GET()

    def log_message(self, *args):
        pass


def timed(flint, method, **params):
    began = time.monotonic()
    return flint.ask(method, **params), time.monotonic() - began


def goes(page, path):
    """Goes to a page, and has it leave by itself from now on."""
    there = page.flint.ask("navigate", url=page.origin + path)
    SENT.clear()
    page.run("() => { leave(); }")
    return there


def waits(page):
    flint = page.flint
    first = goes(page, "/soon")
    found = flint.ask("wait", selector="#next", state="visible", timeoutMs=3000)
    check(isinstance(found, dict) and int(found["node"]["generation"]) == int(first["generation"]) + 1, "a wait goes on in the document that comes", found)
    check(page.url() == "/next" and isinstance(flint.ask("text", node=found["node"]), dict), "whose node it gives", page.url())

    goes(page, "/denied")
    found = flint.ask("wait", selector="#later", state="attached", timeoutMs=3000)
    check(isinstance(found, dict) and page.url() == "/denied", "a navigation that is refused leaves a wait where it is", found)
    told = flint.ask("console")["entries"]
    check(len(told) == 1 and told[0]["severity"] == "error", "and the console tells", told)

    goes(page, "/failing")
    answer, took = timed(flint, "wait", selector="#next", state="attached", timeoutMs=3000)
    check(answer == "NETWORK_ERROR" and took < 1 and flint.ask("info")["state"] == "Failed", "one that fails ends the wait, as there is no page", (answer, took))

    goes(page, "/waiting")
    answer, took = timed(flint, "wait", selector="#next", state="visible", timeoutMs=3000)
    check(isinstance(answer, dict) and took < 1.5, "a wait does not need the document's load", (answer, took))


def meanwhile(page):
    flint = page.flint
    first = goes(page, "/slowly")
    answer, took = timed(flint, "wait", selector="#next", state="attached", timeoutMs=300)
    # Flint counts whole milliseconds.
    check(answer == "TIMEOUT" and 0.299 <= took <= 0.55, "a short wait ends by its own time, though the page navigates", (answer, took))
    info, took = timed(flint, "info")
    check((info["state"], info["url"], info["generation"]) == ("Ready", page.origin + "/slowly", first["generation"]) and took < 0.1,
          "and leaves the page, of which info tells at once", (info, took))
    page.same("() => document.title", "Start", "script runs in it")
    check(flint.ask("text", node=page.node("#start")) == {"text": "start"}, "and commands read it")
    answer, took = timed(flint, "wait", selector="#next", state="attached", timeoutMs=3000)
    check(isinstance(answer, dict) and took < 1, "the next wait has the document that comes", (answer, took))
    check(SENT == [("GET", "/slow")], "which was asked for once", SENT)

    goes(page, "/posting")
    for _ in range(4):
        flint.ask("wait", selector="#next", state="attached", timeoutMs=100)
    check(isinstance(flint.ask("wait", selector="#next", state="attached"), dict) and SENT == [("POST", "/slow")], "a form is sent once, however many wait", SENT)

    goes(page, "/twice")
    flint.ask("wait", selector="#next", state="attached")
    check(page.url() == "/next", "a page's later navigation takes the place of its earlier", page.url())
    time.sleep(0.9)
    check(page.url() == "/next", "which never comes", page.url())

    goes(page, "/slowly")
    time.sleep(0.2)
    there, took = timed(flint, "navigate", url=page.origin + "/plain")
    check(there["url"] == page.origin + "/plain" and took < 0.6, "and so does the caller's", (there, took))
    time.sleep(0.9)
    check(page.url() == "/plain", "for good", page.url())


def submitted(page):
    """A command that submits a form is answered in its time, though the form's target never answers or the page has no end of tasks."""
    flint = page.flint
    form = "document.body.insertAdjacentHTML('beforeend', '<form action=/never><button id=go>go</button></form>')"
    flint.ask("navigate", url=page.origin + "/plain")
    page.run("() => { " + form + "; }")
    SENT.clear()
    answer, took = timed(flint, "click", node=page.node("#go"))
    check(answer == "TIMEOUT" and 4.9 <= took <= 5.6 and SENT == [("GET", "/never?")], "a click whose page never comes ends with the session's time", (answer, took, SENT))
    check(flint.ask("navigate", url=page.origin + "/plain")["status"] == 200, "and the next page comes")
    # Twenty chains of tasks that each take 40 ms are before the form's own, over and over.
    page.run("() => { " + form + "; const burn = () => { const t = performance.now(); while (performance.now() - t < 40); setTimeout(burn); }; for (let i = 0; i < 20; i++) setTimeout(burn); }")
    answer, took = timed(flint, "evaluate", source="() => { document.forms[0].submit(); return 1; }", args=[])
    check(answer in ({"value": 1}, "TIMEOUT") and took < 5.6, "a page with no end of tasks keeps no answer back past that", (answer, took))


def returning(page):
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/tall")
    flint.ask("scroll", x=0, y=1234)
    flint.ask("navigate", url=page.origin + "/returning")
    found = flint.ask("wait", selector="#tall", state="attached")
    check(isinstance(found, dict), "a wait follows the page back", found)
    until = time.monotonic() + 2
    while page.run("() => scrollY") != 1234 and time.monotonic() < until:
        time.sleep(0.02)
    page.same("() => [scrollY, history.length]", [1234, 2], "to an entry that is scrolled as it was")
    check(flint.ask("forward")["url"].endswith("/returning"), "and that the history is at")


def redirected(page):
    """form-action holds where a form's submission is redirected to (Content Security Policy §6.4.1), whoever fetches its document."""
    flint = page.flint
    aim = "(to, method, inner) => { const d = inner ? frames[0].document : document, form = d.forms[0]; form.action = to; form.method = method; if (inner) form.target = '_top'; }"
    away, home = f"/away?to={page.other}/next", "/away?to=/away?to=/next"
    for method in ["post", "get"]:
        # A GET's query is the form's, so its redirect is the server's to know.
        flint.ask("navigate", url=page.origin + "/form")
        flint.ask("evaluate", source=aim, args=[away if method == "post" else "/get-away", method, False])
        SENT.clear()
        answer = flint.ask("click", node=page.node("button"))
        check(answer == "POLICY_DENIED" and flint.ask("info")["state"] == "Ready" and page.url() == "/form", f"a {method} that is redirected where form-action does not let it is refused, and its page stays", answer)
        page.same("() => said", [["form-action", page.origin + (away if method == "post" else "/get-away?a=1")]], "which is told of the URL that the form was sent to")
        check(len(SENT) == 1, "and nothing is asked for there", SENT)
    flint.ask("navigate", url=page.origin + "/form")
    flint.ask("evaluate", source=aim, args=[home, "post", False])
    check(flint.ask("click", node=page.node("button")) == {} and page.url() == "/next", "one that is redirected within the origin comes to its document", page.url())
    flint.ask("navigate", url=page.origin + "/around")
    flint.ask("evaluate", source=aim, args=[away, "post", True])
    page.run("() => { setTimeout(() => frames[0].document.forms[0].submit(), 100); setTimeout(() => { document.body.append(Object.assign(document.createElement('p'), { id: 'later' })); }, 400); }")
    found = flint.ask("wait", selector="#later", state="attached", timeoutMs=3000)
    check(isinstance(found, dict) and page.url() == "/around", "a wait goes on in a page whose frame's form is refused", found)
    page.same("() => [frames[0].said, window.said]", [[["form-action", page.origin + away]], None], "and the frame is told, whose policy it is")
    flint.ask("navigate", url=page.origin + "/form")
    flint.ask("evaluate", source="to => { document.querySelector('a').href = to; }", args=[away])
    check(flint.ask("click", node=page.node("a")) == {} and flint.ask("info")["url"] == page.other + "/next", "a link is no form", flint.ask("info"))


def held(pid, asked):
    """Has a thread run while this one holds the process for a moment each time that it has read all that the network's line had, so that
    more comes just then: how often that was."""
    ptrace(PTRACE_SEIZE, pid, ctypes.c_void_p(1))  # PTRACE_O_TRACESYSGOOD
    ptrace(PTRACE_INTERRUPT, pid)
    asked.start()
    registers, entered, holds = (ctypes.c_ulonglong * 27)(), False, 0  # struct user_regs_struct
    while asked.is_alive():
        stopped, status = os.waitpid(pid, WALL | os.WNOHANG)
        if stopped == 0:
            time.sleep(0.0001)
            continue
        if not os.WIFSTOPPED(status):
            return holds
        if os.WSTOPSIG(status) == signal.SIGTRAP | 0x80:
            entered = not entered
            if not entered:
                ptrace(PTRACE_GETREGS, pid, registers)
                call, file, answer = registers[15], registers[14], ctypes.c_longlong(registers[10]).value
                if (call, file, answer) == (PREADV2, NETWORK_REPLIES, -errno.EAGAIN) and holds < 20:
                    time.sleep(0.01)
                    holds += 1
        ptrace(PTRACE_SYSCALL, pid)
    ptrace(PTRACE_INTERRUPT, pid)
    os.waitpid(pid, WALL)
    ptrace(PTRACE_DETACH, pid)
    return holds


def prompt(page):
    """What the page has read of the network's is handled before it waits for more: it would find nothing, and wait a second. A script is
    run once all of it is there, so that its head alone gives the page nothing to do."""
    page.flint.ask("navigate", url=page.origin + "/plain")
    worker = next(pid for pid, command in children_of(page.flint.process.pid).items() if command == "flint_worker")
    told = []

    def ask():
        began = time.monotonic()
        told.append(page.flint.ask("evaluate", source="""async () => { window.got = 0;
for (let i = 0; i < 5; i++) await new Promise(r => document.head.append(Object.assign(document.createElement('script'), {src: '/count?' + i, onload: r})));
return got; }"""))
        told.append(time.monotonic() - began)

    asked = threading.Thread(target=ask)
    holds = held(worker, asked)
    asked.join()
    check(told[0] == {"value": 5} and told[1] < 0.9 and holds >= 5, "what comes while the page reads is handled at once", (told, holds))


def both(page):
    """A wait that the supervisor reads together with what the next document's worker answered goes on from there, and not once more comes."""
    flint = page.flint
    children = lambda: set(map(int, open(f"/proc/{flint.process.pid}/task/{flint.process.pid}/children", encoding="ascii").read().split()))
    supervisor = next(pid for pid, command in children_of(flint.process.pid).items() if command.startswith("flint_superv"))
    answers = []
    for late in range(12):
        flint.ask("navigate", url=page.origin + "/plain")
        there = children()
        page.run("() => { setTimeout(() => { location.href = '/next'; }, 30); }")
        until = time.monotonic() + 2
        while children() <= there and time.monotonic() < until:
            pass
        # The worker of the next document has started. It is asked for several things, one after the other: each time the supervisor stands still at another.
        time.sleep(late / 2000)
        os.kill(supervisor, signal.SIGSTOP)
        time.sleep(0.05)
        flint.next += 1
        flint.process.stdin.write(json.dumps({"id": str(flint.next), "method": "wait", "params": {"selector": "#next", "state": "attached", "timeoutMs": 1500}}).encode() + b"\n")
        flint.process.stdin.flush()
        os.kill(supervisor, signal.SIGCONT)
        answer = json.loads(flint.process.stdout.readline())
        answers.append(answer["ok"] or answer["error"]["code"])
    check(answers == [True] * 12, "each has the document that comes", answers)


def main():
    servers = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) for _ in range(2)]
    for server in servers:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
    origin, other = (f"http://127.0.0.1:{server.server_port}" for server in servers)
    AWAY.append(other + "/next")
    for part in [waits, meanwhile, submitted, returning, redirected, prompt, both]:
        if sys.argv[2:] and part.__name__ not in sys.argv[2:]:
            continue
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launcher_of(sys.argv[1]), [origin, other], folder)
            page = Page(flint, origin)
            page.other = other
            try:
                part(page)
            except (AssertionError, KeyError, TypeError, ValueError) as error:
                check(False, f"{part.__name__} went to its end", repr(error))
            check(flint.close() == 0, f"{part.__name__}: flint ends with 0")
    RELEASED.set()
    for server in servers:
        server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
