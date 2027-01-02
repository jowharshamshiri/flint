"""The session's states, and that every command ends in time, through `flint run` (docs/specification.md §7, §8.2).

    states_test.py FLINT [PART...]

Each method is asked in each state, and what it answers and the state it leaves are checked. Then each command is made to hang, by
a server that does not answer, by a script without an end, and by a page worker, codec helper or network helper that is stopped
(SIGSTOP), and has to end by its timeout + 250 ms. The pages are served by this driver on loopback. FLINT is the launcher of a
flint_runtime folder.
"""

import http.server
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

PAGE = """<!doctype html><title>Page</title><style>body{margin:0}</style><input id=field value=v><p id=p>text</p>
<a id=drop href=/drop>drop</a> <a id=never href=/never>never</a> <button id=loop onclick="for (;;) {}">loop</button><input id=loops>
<script>document.getElementById('loops').addEventListener('keydown', () => { for (;;) {} });
document.getElementById('loops').addEventListener('beforeinput', () => { for (;;) {} });</script>"""
PAGES = {
    "/": PAGE,
    "/one": PAGE,
    "/two": PAGE,
    "/fragile": PAGE,
    "/loop": "<!doctype html><script>for (;;) {}</script>",
    "/jobs": "<!doctype html><script>(function again() { Promise.resolve().then(again); })()</script>",
    "/image": "<!doctype html><img src=/never>",
    "/late": "<!doctype html><p id=p>text</p><script>onload = () => { document.querySelector('#p').textContent = 'Words of the load event'; }</script>",
    # What the styles use comes late, and the load event waits for it.
    "/styled": """<!doctype html><style>@font-face{font-family:late;src:url(font.ttf)} p{font:40px late;background:url(late.svg)}</style><p id=p>text</p>
<script>onload = () => { document.querySelector('#p').textContent = 'Words in the font that came'; }</script>""",
    "/part": None,
}
# What the styles of /styled use; `main` adds the font.
FILES = {"/late.svg": ("image/svg+xml", b'<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><rect width="9" height="9"/></svg>')}
RELEASED = threading.Event()
BROKEN = threading.Event()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/drop" or self.path == "/fragile" and BROKEN.is_set():
            self.close_connection = True
            return
        if self.path == "/slow":
            time.sleep(0.4)
        if self.path == "/never":
            RELEASED.wait()
            return
        if self.path == "/none":
            self.send_response(204)
            self.end_headers()
            return
        if self.path in FILES:
            time.sleep(0.2)
            kind, content = FILES[self.path]
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        body = PAGES.get(self.path, PAGE)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body) if body else 100000))
        self.end_headers()
        if body is None:
            self.wfile.write(b"<p>part")
            self.wfile.flush()
            RELEASED.wait()
            return
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


class Session:
    """A session of its own, brought into a state."""

    def __init__(self, launcher, origin, state, timeout=5000):
        self.folder = tempfile.TemporaryDirectory()
        self.origin = origin
        self.flint = Flint(launcher, [origin], self.folder.name, timeout)
        steps = {"Ready": ["/one", "/", "/two", "back"], "Failed": ["/", "/drop"]}.get(state, [])
        for step in steps:
            began = time.monotonic()
            answer = self.flint.ask("back") if step == "back" else self.go(step)
            # What is tested afterwards would fail as if it were at fault itself.
            if (step == "/drop") == isinstance(answer, dict):
                sys.exit(f"FAIL the start of a session that is to be {state}: {step} answered {answer} after {round((time.monotonic() - began) * 1000)} ms, of {timeout}")

    def go(self, path):
        return self.flint.ask("navigate", url=self.origin + path)

    def state(self):
        return self.flint.ask("info")["state"]

    def node(self, selector):
        found = self.flint.ask("query", selector=selector)
        return found["node"] if isinstance(found, dict) else {"generation": "1", "nodeId": "1"}

    def child(self, name):
        rows = subprocess.run(["ps", "-o", "pid=,comm=", "--ppid", str(self.flint.process.pid)], capture_output=True, text=True).stdout.split("\n")
        return next(int(row.split()[0]) for row in rows if row.split()[1:] == [name[:15]])

    def end(self):
        self.flint.process.stdin.close()
        status = self.flint.process.wait(timeout=10)
        self.folder.cleanup()
        return status


def requests(session):
    """Every method of the protocol, with parameters that it takes."""
    node = session.node("#field")
    return {
        "info": {}, "navigate": {"url": session.origin + "/one"}, "back": {}, "forward": {}, "reload": {}, "viewport": {"width": 640, "height": 480},
        "query": {"selector": "p"}, "queryAll": {"selector": "p"}, "text": {"node": node}, "attribute": {"node": node, "name": "id"},
        "rect": {"node": node}, "click": {"node": node}, "type": {"text": "x"}, "key": {"key": "Tab"}, "input": {"events": [{"type": "out"}]}, "scroll": {"x": 0, "y": 0},
        "evaluate": {"source": "() => 1"}, "wait": {"selector": "p", "state": "attached"}, "collect": {"filters": [{"name": "a"}]},
        "take": {"timeoutMs": 200}, "screenshot": {}, "console": {}, "exportState": {},
        "importState": {"snapshot": {"version": 1, "cookies": [], "origins": []}}, "handOver": {}, "takeBack": {}, "close": {},
    }


def table(launcher, origin):
    methods = list(requests(Session(launcher, origin, "Idle")))
    for state in ["Idle", "Failed", "Ready"]:
        for method in methods:
            session = Session(launcher, origin, state)
            assert session.state() == state, state
            if state == "Ready" and method == "type":
                session.flint.ask("click", node=session.node("#field"))
            answer = session.flint.ask(method, **requests(session)[method])
            if method == "close":
                check(answer == {} and session.flint.process.wait(timeout=10) == 0, f"{state}: close is answered, and ends flint", answer)
                session.folder.cleanup()
                continue
            after = session.state()
            wanted, then = dict, state
            if state != "Ready":
                if method in ("back", "forward"):
                    wanted = "NO_HISTORY"
                elif method == "navigate":
                    then = "Ready"
                elif method not in ("info", "viewport", "collect", "take", "exportState", "importState", "takeBack"):
                    wanted = "NO_DOCUMENT"
            elif method == "importState":
                wanted = "INVALID_REQUEST"
            elif method == "handOver":
                wanted = "NO_HOST"
            good = isinstance(answer, dict) if wanted is dict else answer == wanted
            check(good and after == then, f"{state}: {method} is {'answered' if wanted is dict else wanted}, then {then}", (str(answer)[:100], after))
            session.end()


def transitions(launcher, origin):
    for state in ["Idle", "Failed", "Ready"]:
        session = Session(launcher, origin, state)
        before = session.flint.ask("info")
        denied = session.flint.ask("navigate", url="https://not-allowed.example/")
        check(denied == "POLICY_DENIED" and session.flint.ask("info") == before, f"{state}: a navigation that is refused changes nothing", denied)
        check(session.flint.ask("navigate", url="nothing") == "INVALID_REQUEST" and session.flint.ask("info") == before, f"{state}: nor one to no URL")
        failed = session.go("/drop")
        info = session.flint.ask("info")
        check(failed == "NETWORK_ERROR" and (info["state"], info["url"], info["generation"]) == ("Failed", None, None),
              f"{state}: a navigation that fails leaves Failed, with no document", (failed, info))
        check(session.go("/")["status"] == 200 and session.state() == "Ready", "from which one that succeeds leaves Ready")
        session.end()

    # Loading: what the host sends meanwhile is read once the outstanding command has its answer.
    for state in ["Idle", "Failed", "Ready"]:
        session = Session(launcher, origin, state)
        lines = [{"id": "a", "method": "navigate", "params": {"url": origin + "/slow"}}, {"id": "b", "method": "info", "params": {}},
                 {"id": "c", "method": "navigate", "params": {"url": origin + "/drop"}}, {"id": "d", "method": "info", "params": {}},
                 {"id": "e", "method": "close", "params": {}}, {"id": "f", "method": "info", "params": {}}]
        session.flint.process.stdin.write("".join(json.dumps(line) + "\n" for line in lines).encode())
        session.flint.process.stdin.flush()
        answers = [json.loads(line) for line in session.flint.process.stdout]
        check([(a["id"], a["ok"]) for a in answers] == [("a", True), ("b", True), ("c", False), ("d", True), ("e", True)]
              and [answers[1]["result"]["state"], answers[3]["result"]["state"]] == ["Ready", "Failed"],
              f"{state}: commands are served one at a time, and none after close", answers)
        check(session.end() == 0, "and flint ends with 0")

    for what, act in [("a link", lambda s: s.flint.ask("click", node=s.node("#drop"))),
                      ("a script", lambda s: s.flint.ask("evaluate", source="() => { location.href = '/drop'; }"))]:
        session = Session(launcher, origin, "Ready")
        answer = act(session)
        check(answer == "NETWORK_ERROR" and session.state() == "Failed", f"Ready: {what} to where the network fails leaves Failed", answer)
        session.end()
    for method in ["reload", "back", "forward"]:
        session = Session(launcher, origin, "Ready")
        for path in {"reload": ["/fragile"], "back": ["/fragile", "/"], "forward": ["/", "/fragile"]}[method]:
            session.go(path)
        if method == "forward":
            session.flint.ask("back")
        BROKEN.set()
        answer = session.flint.ask(method)
        BROKEN.clear()
        check(answer == "NETWORK_ERROR" and session.state() == "Failed", f"Ready: {method} that fails leaves Failed", answer)
        session.end()

    session = Session(launcher, origin, "Ready")
    threading.Timer(0.3, os.kill, [session.child("flint_worker"), signal.SIGKILL]).start()
    answer = session.flint.ask("evaluate", source="() => new Promise(() => {})")
    check(answer == "PROCESS_CRASH" and session.state() == "Failed", "Ready: a page worker that crashes leaves Failed", answer)
    check(session.go("/")["status"] == 200 and session.state() == "Ready", "and a navigation has a new one")
    os.kill(session.child("flint_worker"), signal.SIGKILL)
    until = time.monotonic() + 3
    while session.state() != "Failed" and time.monotonic() < until:
        time.sleep(0.02)
    check(session.state() == "Failed", "as one that crashes between commands does")
    session.end()


TIMEOUT = 1000


def laid_out(launcher, origin):
    """A page that has loaded is laid out, once, and nothing lays it out again until it changes. Text is laid out with the codec helper's
    fonts: while the helper is stopped, `rect` is answered only from a layout that is there."""
    def answered(session, why, there):
        os.kill(session.child("flint_codec"), signal.SIGSTOP)
        answer = session.flint.ask("rect", node=node)
        check(isinstance(answer, dict) if there else answer == "TIMEOUT", f"{why}: the layout is {'there' if there else 'not there'}", answer)

    for why, there, params, then in [
        ("navigate", True, {}, None),
        ("navigate that waits for DOMContentLoaded", False, {"wait": "domcontentloaded"}, None),
        ("a picture", True, {}, ("screenshot", {})),
        ("a click that no rule asks about", True, {}, ("click", None)),
        ("a script that reads", True, {}, ("evaluate", {"source": "() => [document.body.textContent, getComputedStyle(document.body).color]"})),
        ("text changed as the page loads", True, {"path": "/late"}, None),
        ("a font and a picture of its styles that come late", True, {"path": "/styled"}, None),
        ("a script that changes the text", False, {}, ("evaluate", {"source": "() => { document.querySelector('#p').textContent = 'Other words'; }"})),
    ]:
        session = Session(launcher, origin, "Idle", TIMEOUT)
        page = params.pop("path", "/")
        session.flint.ask("navigate", url=origin + page, **params)
        node = session.node("#p")
        if then:
            method, given = then
            check(isinstance(session.flint.ask(method, **({"node": node} if given is None else given)), dict), f"{method} is answered")
        if page == "/styled":
            time.sleep(0.4)  # What came after the answer would have changed the page by now.
        answered(session, why, there)
        session.end()


def in_time(session, what, expected, method, limit=TIMEOUT, then="Failed", **params):
    began = time.monotonic()
    answer = session.flint.ask(method, **params)
    took = (time.monotonic() - began) * 1000
    after = session.state()
    check(answer in expected and took <= limit + 250 and after == then, f"{what} ends in time: {' or '.join(expected)}, then {then}",
          (str(answer)[:100], round(took), after))


def goes_on(session, what):
    """A navigation gets its page. One that does not is told with its whole answer and how long it took."""
    began = time.monotonic()
    answer = session.go("/")
    check(isinstance(answer, dict) and answer["status"] == 200, what, (session.flint.last, f"{round((time.monotonic() - began) * 1000)} ms, of {TIMEOUT}"))


def watchdog(launcher, origin):
    def ready():
        return Session(launcher, origin, "Ready", TIMEOUT)

    # A child that is stopped does nothing any more: only the supervisor ends the command.
    methods = [m for m in requests(Session(launcher, origin, "Idle")) if m not in ("info", "navigate", "collect", "take", "exportState", "importState", "handOver", "takeBack", "close", "back", "forward", "reload")]
    for method in methods:
        session = ready()
        params = requests(session)[method]
        os.kill(session.child("flint_worker"), signal.SIGSTOP)
        # A wait only looks: its end leaves the page (§8.2).
        in_time(session, f"{method} of a page worker that is stopped", ["TIMEOUT"], method, then="Ready" if method == "wait" else "Failed", **params)
        goes_on(session, f"and a navigation goes on after {method}")
        session.end()
    session = ready()
    os.kill(session.child("flint_worker"), signal.SIGSTOP)
    in_time(session, "wait, by its own time", ["TIMEOUT"], "wait", limit=300, then="Ready", selector="p", state="attached", timeoutMs=300)
    session.end()
    left = []
    for method, then in [("info", "Ready"), ("collect", "Ready"), ("take", "Ready"), ("exportState", "Ready"), ("importState", "Ready"), ("navigate", "Ready"), ("back", "Ready"), ("reload", "Ready")]:
        session = ready()
        params = requests(session)[method]
        os.kill(session.child("flint_worker"), signal.SIGSTOP)
        began = time.monotonic()
        answer = session.flint.ask(method, **params)
        took = (time.monotonic() - began) * 1000
        good = answer == "INVALID_REQUEST" if method == "importState" else isinstance(answer, dict)
        check(good and took <= TIMEOUT + 250 and session.state() == then, f"{method} needs no answer of the page that is there", (str(answer)[:100], took))
        if method in ("navigate", "back", "reload"):
            left.append(round(took))
        session.end()
    # It is given 250 ms to hear that it is left, and as long again for its console, and no more. The least of them has no delay of the machine's.
    check(min(left) < 700, "and is not waited for more than twice as it is left", left)
    # One that is late to hear it, and stays after all since what comes has no document, answers what it is asked next as itself.
    session = Session(launcher, origin, "Ready")
    for turn, late in enumerate([400, 700, 400]):
        session.flint.ask("evaluate", source="""late => { window.late = late; window.hides ??= (addEventListener('beforeunload', () => { const end = performance.now() + window.late; while (performance.now() < end); hides++; }), 0); }""", args=[late])
        began = time.monotonic()
        answers = [session.go("/none"), session.flint.ask("evaluate", source="() => hides"), session.flint.ask("query", selector="#field"), session.state()]
        check(answers[0] == "NO_DOCUMENT" and answers[1] == {"value": turn + 1} and isinstance(answers[2], dict) and answers[2]["node"] and answers[3] == "Ready",
              f"a page that stays after it was {late} ms late to hear that it is left answers as itself", (answers, round((time.monotonic() - began) * 1000)))
    session.end()
    session = ready()
    os.kill(session.child("flint_worker"), signal.SIGSTOP)
    began = time.monotonic()
    check(session.flint.close() == 0 and time.monotonic() - began < 2, "close ends a page worker that is stopped")
    session.folder.cleanup()

    session = ready()
    session.flint.ask("screenshot")
    os.kill(session.child("flint_codec"), signal.SIGSTOP)
    in_time(session, "screenshot of a codec helper that is stopped", ["TIMEOUT"], "screenshot")
    session.end()
    for state in ["Idle", "Ready", "Failed"]:
        session = Session(launcher, origin, state, TIMEOUT)
        os.kill(session.child("flint_network"), signal.SIGSTOP)
        in_time(session, f"{state}: navigate of a network helper that is stopped", ["TIMEOUT"], "navigate", url=origin + "/")
        goes_on(session, "and the next has a new one")
        session.end()

    # After a time-out the network helper is started again, which is no matter of the command: it is TIMEOUT however late the new one is.
    session = ready()
    launched = lambda: set(map(int, open(f"/proc/{session.flint.process.pid}/task/{session.flint.process.pid}/children", encoding="ascii").read().split()))
    held = []
    def hold():
        time.sleep(TIMEOUT / 1000 - 0.1)
        there = launched()
        until = time.monotonic() + 1
        while not held and time.monotonic() < until:
            for child in launched() - there:
                os.kill(child, signal.SIGSTOP)
                held.append(child)
    holder = threading.Thread(target=hold)
    holder.start()
    in_time(session, "navigate of which the next network helper is late", ["TIMEOUT"], "navigate", url=origin + "/part")
    holder.join()
    check(held, "one was held")
    goes_on(session, "and the next navigation starts one that is in time")
    session.end()

    # A server that does not answer, and scripts without an end.
    for path, expected in [("/never", ["TIMEOUT"]), ("/part", ["TIMEOUT"]), ("/image", ["TIMEOUT"]), ("/jobs", ["TIMEOUT", "RESOURCE_LIMIT"])]:
        for state in ["Idle", "Ready", "Failed"]:
            session = Session(launcher, origin, state, TIMEOUT)
            in_time(session, f"{state}: navigate to {path}", expected, "navigate", url=origin + path)
            session.end()
    session = ready()
    in_time(session, "click on a link to a server that does not answer", ["TIMEOUT"], "click", node=session.node("#never"))
    session.end()
    session = ready()
    in_time(session, "click whose handler has no end", ["TIMEOUT", "RESOURCE_LIMIT"], "click", node=session.node("#loop"))
    session.end()
    for method, params in [("key", {"key": "Home"}), ("type", {"text": "x"})]:
        session = ready()
        session.flint.ask("click", node=session.node("#loops"))
        in_time(session, f"{method} whose handler has no end", ["TIMEOUT", "RESOURCE_LIMIT"], method, **params)
        session.end()
    for what, source in [("a promise that never settles", "() => new Promise(() => {})"), ("a function without an end", "() => { for (;;) {} }"),
                         ("promise jobs without an end", "() => new Promise(() => { (function again() { Promise.resolve().then(again); })() })"),
                         ("a navigation without an answer", "() => { location.href = '/never'; }"),
                         ("a regular expression that backtracks", "() => /^(a+)+$/.test('a'.repeat(60) + 'b')"),
                         ("a sort without an end", "() => [1, 2, 3].sort(() => { for (;;) {} })")]:
        session = ready()
        in_time(session, "evaluate of " + what, ["TIMEOUT", "RESOURCE_LIMIT"], "evaluate", source=source)
        session.end()
    session = ready()
    in_time(session, "wait for what never comes", ["TIMEOUT"], "wait", then="Ready", selector="#none", state="attached")
    session.end()

    # A task of the page's own that has no end is stopped and told in the console (F06), and the page goes on.
    session = ready()
    arrived = session.go("/loop")
    session.flint.ask("evaluate", source="() => { setTimeout(() => { for (;;) {} }, 50); }")
    time.sleep(0.1)
    in_time(session, "wait beside a timer that has no end", ["TIMEOUT"], "wait", limit=500, then="Ready", selector="#none", state="attached", timeoutMs=500)
    told = [e["message"] for e in session.flint.ask("console")["entries"] if e["severity"] == "error"]
    check(isinstance(arrived, dict) and told == [f"A {what} ran past the 10000000 steps that it may take and was stopped" for what in ("script", "task")], "a page's script and timer without an end are stopped, and told", (arrived, told))
    session.end()


# How long a page may say nothing once it has not answered a wait (§8.2).
SILENCE = 60


def waits(launcher, origin):
    """A wait whose time is over while the page is within a task is answered in its time, and the page goes on."""
    began = time.monotonic()
    # Two whose worker is stopped, for as long as it may be silent: one is asked to wait again and again, the other nothing.
    silent = {}
    for what in ("that is asked to wait again and again", "that is asked nothing more"):
        silent[what] = Session(launcher, origin, "Ready", TIMEOUT)
        os.kill(silent[what].child("flint_worker"), signal.SIGSTOP)
        in_time(silent[what], "a wait for a page worker that is stopped", ["TIMEOUT"], "wait", limit=200, then="Ready", selector="p", state="attached", timeoutMs=200)
    since = time.monotonic()

    session = Session(launcher, origin, "Ready", 5000)
    busy = "() => { setTimeout(() => { const end = Date.now() + 1500; while (Date.now() < end); document.body.insertAdjacentHTML('beforeend', '<b id=late>late</b>'); window.went = (window.went || 0) + 1; }, 100); }"
    session.flint.ask("evaluate", source=busy)
    in_time(session, "a wait that ends within a task of the page's", ["TIMEOUT"], "wait", limit=300, then="Ready", selector="#late", state="attached", timeoutMs=300)
    in_time(session, "and another in the same task", ["TIMEOUT"], "wait", limit=100, then="Ready", selector="#none", state="attached", timeoutMs=100)
    answer = session.flint.ask("evaluate", source="() => [went, document.querySelector('#p').textContent]")
    check(answer == {"value": [1, "text"]}, "the next command has its own answer once the task is over, and the page is as it was", answer)
    answer = session.flint.ask("wait", selector="#late", state="attached", timeoutMs=1000)
    check(isinstance(answer, dict) and answer["node"], "and a wait after it finds what came", answer)
    session.flint.ask("evaluate", source=busy)
    time.sleep(0.2)
    answer = session.flint.ask("wait", selector="#late + #late", state="attached", timeoutMs=4000)
    check(isinstance(answer, dict) and answer["node"], "a wait that has the time waits for the end of the task", answer)
    session.end()

    session = Session(launcher, origin, "Ready", TIMEOUT)
    worker = session.child("flint_worker")
    os.kill(worker, signal.SIGSTOP)
    answers = {session.flint.ask("wait", selector="#none", state="attached", timeoutMs=100) for _ in range(70)}
    check(answers == {"TIMEOUT"} and session.state() == "Ready", "more waits for a page that does not answer than may be asked at once leave it", (answers, session.state()))
    os.kill(worker, signal.SIGCONT)
    answer = session.flint.ask("text", node=session.flint.ask("query", selector="#p")["node"])
    check(answer == {"text": "text"}, "and it answers when it goes on", answer)
    os.kill(worker, signal.SIGSTOP)
    session.flint.ask("wait", selector="#none", state="attached", timeoutMs=100)
    in_time(session, "a command that is no wait, after one", ["TIMEOUT"], "evaluate", source="() => 1")
    goes_on(session, "and a navigation goes on after it")
    session.end()

    while time.monotonic() - since < SILENCE - 2:
        answer = silent["that is asked to wait again and again"].flint.ask("wait", selector="p", state="attached", timeoutMs=100)
        if answer != "TIMEOUT":
            break
        time.sleep(1)
    check(answer == "TIMEOUT" and {session.state() for session in silent.values()} == {"Ready"}, "both are there for nearly a minute", (answer, round(time.monotonic() - since)))
    while time.monotonic() - since < SILENCE + 1:
        time.sleep(0.2)
    for what, session in silent.items():
        check(session.state() == "Failed", f"and a page {what} is ended after one", session.state())
        goes_on(session, "  and a navigation goes on")
        session.end()


def told(launcher, origin):
    """What standard error says of a page that a limit ended is that, and nothing of the launcher."""
    with tempfile.TemporaryDirectory() as folder:
        config = os.path.join(folder, "flint.json")
        with open(config, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": [origin]}, out)
        asked = [("navigate", {"url": origin + "/"}), ("evaluate", {"source": "() => { for (;;) {} }"}), ("close", {})]
        lines = "".join(json.dumps({"id": str(i), "method": method, "params": params}) + "\n" for i, (method, params) in enumerate(asked))
        done = subprocess.run([launcher, "run", "--config", config], input=lines, capture_output=True, text=True, timeout=60, env={})
        check('"code":"RESOURCE_LIMIT"' in done.stdout and "the page worker was ended: its page passed a limit" in done.stderr and "launcher" not in done.stderr,
              "a page that a limit ended is told as that", (done.stdout[-300:], done.stderr))


def main():
    launcher = launcher_of(sys.argv[1])
    with open(os.path.join(os.path.dirname(launcher), "resources", "fonts", "NotoSansMono-Regular.ttf"), "rb") as font:
        FILES["/font.ttf"] = ("font/ttf", font.read())
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in [table, transitions, laid_out, watchdog, waits, told]:
        if len(sys.argv) > 2 and part.__name__ not in sys.argv[2:]:
            continue
        try:
            part(launcher, origin)
        except (AssertionError, KeyError, TypeError, ValueError, StopIteration) as error:
            check(False, f"{part.__name__} went to its end", repr(error))
    RELEASED.set()
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
