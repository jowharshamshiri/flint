"""What a session does when a helper dies or its page ends, and how it closes, through `flint run` (docs/specification.md §7, N08, N09,
F16, T06).

    ends_test.py FLINT DEFECTIVE BREAKING CA [PART...]

`network_dies` ends the network helper while each kind of command runs: what the page asked for fails, the page stays, and the next
navigation works. `restart_hangs` has the next one hang as it starts, while a command waits. `network_breaks` and `codec_breaks` have a
helper break the internal protocol, by a malformed frame, one that is too large and one out of turn, and `codec_dies` ends the codec
helper: what the caller is told, what is left of the session, and that the next navigation works. `no_dumps` has each process of flint
end by SIGSEGV after a page, with core dumps let through as far as the host does, and none is left. `page_ends` has a page end by a defect and by a limit, which leaves the session Failed. `closes` closes the session at
each point of a navigation of the page's own. The pages are served by this driver on loopback. FLINT is the launcher of a flint_runtime
folder, and DEFECTIVE that of one whose worker ends its page in a defect (tests/children/defective.c), BREAKING that of one whose helpers break as a test asks (tests/children/breaks.c), CA a CA bundle; with PARTs, only those run.
"""

import ctypes
import http.server
import json
import os
import resource
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

PAGE = "<!doctype html><title>Page</title><p id=p>text</p>"
PAGES = {
    "/": PAGE,
    "/other": "<!doctype html><p id=other>other</p>",
    "/loading": PAGE + "<script src=/hang></script><p id=after>after</p>",
    # Its document has all come while its script still runs.
    "/busy": PAGE + "<script>for (const until = Date.now() + 800; Date.now() < until;) {}</script><p id=after>after</p>",
    "/broken": None,
    # Its script takes more memory than it may, by itself, once the page has loaded.
    "/hungry": PAGE + "<script>onload = () => setTimeout(() => { const all = []; for (;;) all.push('x'.repeat(100000) + all.length); }, 100);</script>",
}


def png(width):
    """A PNG file of one row."""
    out = b"\x89PNG\r\n\x1a\n"
    for kind, data in [(b"IHDR", struct.pack(">IIBBBBB", width, 1, 8, 2, 0, 0, 0)), (b"IDAT", zlib.compress(bytes(1 + 3 * width))), (b"IEND", b"")]:
        out += struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return out


# Set once a request came whose answer does not.
HANGS = threading.Event()
SERVED = threading.Event()
RELEASED = threading.Event()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/hang":
            HANGS.set()
            RELEASED.wait()
            return
        if self.path.startswith("/wide-"):
            body = png(int(self.path[6:]))
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        body = PAGES.get(self.path, PAGE)
        if self.path.startswith("/picture-"):
            body += f"<img id=i src=/wide-{self.path[9:]}>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body) if body else 100000))
        self.end_headers()
        self.wfile.write(body.encode() if body else b"<p>part")
        self.wfile.flush()
        SERVED.set()
        if body is None:
            HANGS.set()
            RELEASED.wait()

    def log_message(self, *args):
        pass


def children_of(parent):
    """A process's children, each its name by its pid."""
    found = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as stat:
                command, rest = stat.read().split("(", 1)[1].rsplit(")", 1)
        except OSError:
            continue
        if int(rest.split()[1]) == parent and rest.split()[0] != "Z":
            found[int(pid)] = command
    return found


class Session:
    def __init__(self, launcher, origin, timeout=5000, more=None):
        self.folder = tempfile.TemporaryDirectory()
        self.origin = origin
        self.flint = Flint(launcher, [origin], self.folder.name, timeout, more)

    def go(self, path):
        return self.flint.ask("navigate", url=self.origin + path)

    def run(self, source):
        return self.flint.ask("evaluate", source=source)

    def told(self, method, **params):
        """The code and the message that a method is refused with; its result otherwise."""
        flint = self.flint
        flint.next += 1
        flint.process.stdin.write(json.dumps({"id": str(flint.next), "method": method, "params": params}).encode() + b"\n")
        flint.process.stdin.flush()
        answer = json.loads(flint.process.stdout.readline())
        return answer["result"] if answer["ok"] else (answer["error"]["code"], answer["error"]["message"])

    def state(self):
        return self.flint.ask("info")["state"]

    def children(self):
        return children_of(self.flint.process.pid)

    def child(self, name):
        """The process of flint's that has this name."""
        return next(pid for pid, command in self.children().items() if command == name[:15])

    def kill_once(self, name, event, after=0.0):
        """Kills the child of this name once `event` is set."""
        event.clear()
        pid = self.child(name)

        def kill():
            if event.wait(5):
                time.sleep(after)
                os.kill(pid, signal.SIGKILL)

        thread = threading.Thread(target=kill)
        thread.start()
        return thread

    def end(self):
        check(self.flint.close() == 0, "flint ends with 0")
        self.folder.cleanup()


def arrived(answer):
    return isinstance(answer, dict) and answer.get("status") == 200


def network_dies(runtimes, origin):
    """Each command during which the network helper dies: what it answers, the session's state then, and the next navigation."""
    fetched = "() => fetch('/hang').then(r => r.status, e => e.name)"
    for what, event, after, act, good, state in [
        ("an evaluate that awaits a fetch", HANGS, 0, lambda s: s.run(fetched), lambda a: a == {"value": "TypeError"}, "Ready"),
        ("a wait", HANGS, 0, lambda s: (s.run("() => { fetch('/hang').catch(() => { document.body.append(Object.assign(document.createElement('b'), {id: 'late'})); }); }"),
                                       s.flint.ask("wait", selector="#late", state="attached"))[1], lambda a: isinstance(a, dict) and a["node"], "Ready"),
        ("a navigation whose document waits for a script", HANGS, 0, lambda s: s.go("/loading"), arrived, "Ready"),
        ("a navigation whose document has come and still runs", SERVED, 0.4, lambda s: s.go("/busy"), arrived, "Ready"),
        ("a navigation whose document still comes", HANGS, 0.1, lambda s: s.go("/broken"), lambda a: a == "PROCESS_CRASH", "Failed"),
        ("an evaluate that then navigates", HANGS, 0, lambda s: s.run("() => fetch('/hang').catch(() => { location.href = '/other'; })"),
         lambda a: isinstance(a, dict), "Ready"),
    ]:
        session = Session(runtimes.shipped, origin)
        session.go("/")
        killer = session.kill_once("flint_network", event, after)
        answer = act(session)
        killer.join()
        after_it = session.state()
        check(good(answer) and after_it == state, f"the network helper dies during {what}: then {state}", (answer, after_it))
        following = session.go("/other")
        check(arrived(following) and session.run("() => document.querySelector('#other').textContent") == {"value": "other"},
              "and the next navigation works", following)
        session.end()


class Driver:
    """Says what each network helper of a runtime that breaks does as it starts, one after another: "goes", "hangs" or "ends"."""

    def __init__(self, folder, ca, starts):
        self.server = socket.create_server(("127.0.0.1", 0))
        self.asked, self.starts = [], starts
        self.bundle = os.path.join(folder, "ca.pem")
        with open(ca, encoding="utf-8") as given, open(self.bundle, "w", encoding="utf-8") as out:
            out.write(f"driver={self.server.getsockname()[1]}\n" + given.read())
        threading.Thread(target=self.drive, daemon=True).start()

    def drive(self):
        for start in self.starts:
            connection = self.server.accept()[0]
            self.asked.append(connection)
            if start == "goes":
                connection.sendall(b"g")
            elif start == "ends":
                connection.close()

    def end(self):
        for connection in self.asked + [self.server]:
            connection.close()


def restart_hangs(runtimes, origin):
    """The network helper dies during a command, and the next one hangs as it starts: the command ends by its time + 250 ms all the same,
    and the next navigation has a helper that starts. One that ends as it starts ends flint."""
    limit = 1000

    def timed(act, session):
        began = time.monotonic()
        return act(session), round((time.monotonic() - began) * 1000)

    for what, starts, act in [
        ("an evaluate", ["goes", "hangs", "goes"], lambda s: s.run("() => fetch('/hang').then(r => r.status, e => e.name)")),
        ("a wait", ["goes", "hangs", "hangs", "goes"],
         lambda s: (s.run("() => { fetch('/hang').catch(() => {}); }"), s.flint.ask("wait", selector="#never", state="attached"))[1]),
        ("a navigation", ["goes", "hangs", "goes"], lambda s: s.go("/broken")),
        ("an evaluate", ["goes", "ends"], lambda s: s.run("() => fetch('/hang').then(r => r.status, e => e.name)")),
    ]:
        with tempfile.TemporaryDirectory() as folder:
            driver = Driver(folder, runtimes.ca, starts)
            session = Session(runtimes.breaking, origin, limit, {"caBundle": driver.bundle})
            session.go("/")
            session.run("() => { document.cookie = 'kept=yes'; }")
            killer = session.kill_once("flint_network", HANGS)
            answer, took = timed(act, session)
            killer.join()
            check(answer == "PROCESS_CRASH" and took <= limit + 250, f"{what} whose network helper dies, and the next one {starts[1]} as it starts, ends in time",
                  (answer, took))
            if starts[1] == "ends":
                status = session.flint.process.wait(timeout=5)
                check(status == 4, "and flint, which cannot start one, ends with 4", status)
                session.folder.cleanup()
                driver.end()
                continue
            check(session.state() == "Failed" and "flint_network" not in session.children().values(), "the session is Failed, and that helper is ended")
            for _ in starts[2:-1]:
                answer, took = timed(lambda s: s.go("/other"), session)
                check(answer == "PROCESS_CRASH" and took <= limit + 250 and session.state() == "Failed", "so ends a navigation whose own helper hangs", (answer, took))
            check(arrived(session.go("/other")) and session.state() == "Ready" and len(driver.asked) == len(starts), "the next navigation has a helper, and works")
            check(session.run("() => document.cookie") == {"value": "kept=yes"}, "with the session's cookies")
            session.flint.ask("back")
            check(session.flint.ask("info")["url"] == origin + "/", "and its history")
            session.end()
            driver.end()


WAYS = [("a malformed frame", "malformed", 301), ("a frame that is too large", "large", 302), ("a frame out of turn", "again", 303)]


def network_breaks(runtimes, origin):
    broke = ("PROCESS_CRASH", "the network helper broke the internal protocol and was started again")
    for what, name, _ in WAYS:
        session = Session(runtimes.breaking, origin)
        session.go("/")
        first = session.child("flint_network")
        answer = session.run(f"() => fetch('/break-{name}').then(r => r.text()).then(() => 'came', e => e.name)")
        check(answer == {"value": "TypeError"} and session.state() == "Ready", f"{what} of the network helper fails the page's fetch, and the page stays", answer)
        second = session.child("flint_network")
        answer = session.told("navigate", url=origin + "/break-" + name)
        check(answer == broke and session.state() == "Failed", "a navigation is told of it, and the session is Failed", answer)
        check(len({first, second, session.child("flint_network")}) == 3, "each time another helper is started")
        check(arrived(session.go("/other")) and session.state() == "Ready", "and the next navigation works")
        session.end()


def codec_breaks(runtimes, origin):
    broke = ("PROCESS_CRASH", "the page's codec helper broke and the page was ended")
    for what, _, width in WAYS:
        session = Session(runtimes.breaking, origin)
        session.go("/")
        network = session.child("flint_network")
        answer = session.told("navigate", url=f"{origin}/picture-{width}")
        check(answer == broke and session.state() == "Failed", f"{what} of the codec helper ends its page, and the navigation is told of it", answer)
        check("flint_codec" not in session.children().values(), "and the helper ends with it")
        shown = session.go("/picture-300"), session.run("() => document.querySelector('#i').naturalWidth")
        check(arrived(shown[0]) and shown[1] == {"value": 300} and session.child("flint_network") == network, "and the next navigation works, pictures too", shown)
        session.end()


def codec_dies(runtimes, origin):
    broke = ("PROCESS_CRASH", "the page's codec helper broke and the page was ended")
    session = Session(runtimes.shipped, origin)
    session.go("/picture-300")
    network, killer = session.child("flint_network"), session.kill_once("flint_codec", HANGS)
    answer = session.told("evaluate", source="() => fetch('/hang').then(r => r.status, e => e.name)")
    killer.join()
    check(answer == broke and session.state() == "Failed", "a codec helper that dies during a command ends its page, and the command is told of it", answer)
    check(arrived(session.go("/picture-300")) and session.child("flint_network") == network, "and the next navigation works")
    os.kill(session.child("flint_codec"), signal.SIGKILL)
    until = time.monotonic() + 3
    while session.state() != "Failed" and time.monotonic() < until:
        time.sleep(0.02)
    check(session.state() == "Failed", "one that dies between commands ends its page too")
    shown = session.go("/picture-300"), session.run("() => document.querySelector('#i').naturalWidth")
    check(arrived(shown[0]) and shown[1] == {"value": 300}, "and the next navigation works, pictures too", shown)
    session.end()


LIBC = ctypes.CDLL(None, use_errno=True)
PR_SET_CHILD_SUBREAPER = 36
PTRACE_GETREGS, PTRACE_SETREGS, PTRACE_DETACH, PTRACE_SEIZE, PTRACE_INTERRUPT = 12, 13, 17, 0x4206, 0x4207
WALL = 0x40000000


def ptrace(request, pid, data=None):
    if LIBC.ptrace(ctypes.c_long(request), ctypes.c_long(pid), None, data) == -1:
        raise OSError(ctypes.get_errno(), f"ptrace {request:#x} of process {pid}")


def until_state(pid, state):
    until = time.monotonic() + 20
    while True:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as stat:
            found = stat.read().rsplit(")", 1)[1].split()[0]
        if found == state:
            return
        assert time.monotonic() < until, f"process {pid} is {found}, not {state}"
        time.sleep(0.01)


def end_of(pid):
    """How a child of this process ended: by which signal, or None, and whether it left a core dump."""
    ended = os.waitid(os.P_PID, pid, os.WEXITED)
    return signal.Signals(ended.si_status) if ended.si_code != os.CLD_EXITED else None, ended.si_code == os.CLD_DUMPED


def fault(pid):
    """Has a process fault at its next instruction. A SIGSEGV that is sent would do nothing to one that is the first of its PID namespace."""
    ptrace(PTRACE_SEIZE, pid)
    ptrace(PTRACE_INTERRUPT, pid)
    os.waitpid(pid, WALL)
    registers = (ctypes.c_ulonglong * 27)()  # struct user_regs_struct
    ptrace(PTRACE_GETREGS, pid, registers)
    registers[15], registers[16] = 2**64 - 1, 0  # orig_rax: no system call to go on with; rip
    ptrace(PTRACE_SETREGS, pid, registers)
    ptrace(PTRACE_DETACH, pid)


def no_dumps(runtimes, origin):
    with open("/proc/sys/kernel/core_pattern", encoding="utf-8") as pattern:
        aside = pattern.read(1) in ("|", "@")
    # A program or a socket gets a dump whatever the limit is, 0 too. A file gets one only within the limit, so it is as high as it may be;
    # and only from the launcher and the supervisor, since the others may write no file. What shows on every host is the self-test's `undumpable`.
    hard = resource.getrlimit(resource.RLIMIT_CORE)[1]
    dumps = (0, 0) if aside else (hard, hard)

    # A process that nothing keeps from it leaves a dump here, or else the rest shows nothing.
    with tempfile.TemporaryDirectory() as folder:
        plain = subprocess.Popen([sys.executable, "-c", "import time; print(flush=True); time.sleep(60)"], stdout=subprocess.PIPE, cwd=folder, env={})
        plain.stdout.readline()
        resource.prlimit(plain.pid, resource.RLIMIT_CORE, dumps)
        plain.send_signal(signal.SIGSEGV)
        ended = end_of(plain.pid)
        plain.stdout.close()
    if ended != (signal.SIGSEGV, True):
        print(f"not tried: whether flint's processes leave a core dump, since this host takes none of any process: {ended}")
        return

    # The launcher is stopped before its child faults, and killed after, so that the child is this process's to ask how it ended.
    assert LIBC.prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) == 0
    for name in ["flint_worker", "flint_supervisor", "flint_network", "flint_codec", "flint"]:
        session = Session(runtimes.shipped, origin)
        shown = arrived(session.go("/picture-300")) and isinstance(session.flint.ask("screenshot"), dict)
        launcher, children = session.flint.process.pid, session.children()
        pid = launcher if name == "flint" else session.child(name)
        resource.prlimit(pid, resource.RLIMIT_CORE, dumps)
        if pid == launcher:
            os.kill(launcher, signal.SIGSEGV)
        else:
            os.kill(launcher, signal.SIGSTOP)
            until_state(launcher, "T")
            fault(pid)
            until_state(pid, "Z")
            os.kill(launcher, signal.SIGKILL)
        ends = {each: end_of(each) for each in [launcher, *children]}
        check(shown and ends[pid] == (signal.SIGSEGV, False), f"{name} leaves no core dump of a page when it ends by SIGSEGV", ends[pid])
        session.flint.process.wait()
        session.folder.cleanup()
    assert LIBC.prctl(PR_SET_CHILD_SUBREAPER, 0, 0, 0, 0) == 0


def page_ends(runtimes, origin):
    """A page that ends leaves the session Failed, and says why once."""
    ways = {"evaluate": {"source": "() => 1"}, "text": {"node": {"generation": "1", "nodeId": "1"}}, "query": {"selector": "p"}, "screenshot": {}}
    session = Session(runtimes.defective, origin)
    check(arrived(session.go("/")) and session.state() == "Ready", "a page is Ready before its defect")
    answer, state = session.run("() => 1"), session.state()
    check(answer == "INTERNAL" and state == "Failed", "a page that a defect ends is INTERNAL, and the session Failed", (answer, state))
    for method, params in ways.items():
        answer = session.flint.ask(method, **params)
        check(answer == "NO_DOCUMENT", f"and {method} finds no document", answer)
    check(arrived(session.go("/")) and session.state() == "Ready", "and the next navigation works")
    session.end()

    # The page takes its memory in one task, which begins between two commands. A command that comes meanwhile is answered once the page
    # has ended, and one that came before that as ever: the first answer that is another tells of the end.
    hungry = {method: (params, Session(runtimes.shipped, origin, 60000)) for method, params in {**ways, "console": {}}.items()}
    for _, session in hungry.values():
        session.go("/hungry")
    for method, (params, session) in hungry.items():
        answer, state = session.flint.ask(method, **params), session.state()
        until = time.monotonic() + 60
        while isinstance(answer, dict) and state == "Ready" and time.monotonic() < until:
            answer, state = session.flint.ask(method, **params), session.state()
        check((isinstance(answer, dict) if method == "console" else answer == "RESOURCE_LIMIT") and state == "Failed",
              f"{method} of a page that a limit ended between commands leaves the session Failed", (answer, state))
        check(arrived(session.go("/")) and session.state() == "Ready", "and the next navigation works")
        session.end()


def closes(runtimes, origin):
    """`close` at each point of a navigation that the page starts by itself: it is answered, and every process ends within 2 s."""
    for what, path, event, after in [("waits for its response", "/hang", HANGS, 0.1), ("has a part of its document", "/broken", HANGS, 0.3),
                                     ("has its document, whose script runs", "/busy", SERVED, 0.3), ("is over", "/other", SERVED, 0.5)]:
        session = Session(runtimes.shipped, origin)
        session.go("/")
        event.clear()
        session.run(f"() => {{ setTimeout(() => {{ location.href = '{path}'; }}, 20); }}")
        check(event.wait(5), f"a page goes to {path} by itself")
        time.sleep(after)
        children = session.children()
        began = time.monotonic()
        answer = session.flint.ask("close")
        try:
            status = session.flint.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            status = "still there"
            session.flint.process.kill()
        took = round(time.monotonic() - began, 2)
        left = [pid for pid in children if os.path.exists(f"/proc/{pid}")]
        check(answer == {} and status == 0 and left == [], f"close while the page's navigation {what} ends flint and its processes", (answer, status, took, left))
        session.folder.cleanup()


PARTS = [network_dies, restart_hangs, network_breaks, codec_breaks, codec_dies, no_dumps, page_ends, closes]


class Runtimes:
    """The launcher of each runtime, and the CA bundle."""

    def __init__(self, shipped, defective, breaking, ca):
        self.shipped, self.defective, self.breaking = (launcher_of(path) for path in (shipped, defective, breaking))
        self.ca = ca


def main():
    runtimes = Runtimes(*sys.argv[1:5])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in PARTS:
        if sys.argv[5:] and part.__name__ not in sys.argv[5:]:
            continue
        try:
            part(runtimes, origin)
        except (AssertionError, KeyError, TypeError, ValueError, StopIteration) as error:
            check(False, f"{part.__name__} went to its end", repr(error))
    RELEASED.set()
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
