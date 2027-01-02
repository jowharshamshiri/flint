"""The memory of a session: its processes have at most 512 MiB in use together, or what its configuration says (docs/specification.md §11).

    memory_test.py FLINT GREEDY_WORKER GREEDY_SUPERVISOR TRAPPED_WORKER SWAPPING_WORKER [PART...]

`ceiling` has a worker take memory as fast as the host gives it, and adds up what the processes have in use meanwhile. `swapped` has a worker whose memory is over the session's only with what it gave to swap. `natively` has a
page use up memory that is neither the JavaScript heap nor anything that a limit of its own counts. Each page ends with
RESOURCE_LIMIT, and the same session goes on. `evaluated` has a page compile new source without an end, which no limit of its own counts (eval is none
of a page's scripts). `elements` has a page of 20,000 nodes shown within the memory. `values` has long values
of a style sheet apply to few elements and to many. `long_values` has custom properties of 100 KB each, more than the memory holds: from script,
from style sheets, from `style` attributes and from var(). `article` has a page of the shape of a long article shown within half of the memory.
`raised` has both again in a session of 1024 MiB, and a page that needs more than 512 shown there. `spaces` reads the address space
that each process may have. `without_a_page` has a supervisor take the memory, which ends the session. `crash` has a worker end as a program out of stack does, which is no want of the session's memory. The pages are served by this driver on loopback.
FLINT is the launcher of a flint_runtime folder, as are the others, whose worker or supervisor is one of //tests/children.
"""

import http.server
import os
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

MIB = 1024 * 1024
MOST = 512 * MIB
MESSAGE = "the page was ended: the session has used up its 512 MiB of memory"
RULES = "The page's style sheets hold more than 100000 rules, or too many or too long declarations"
LONG = "a" * 100_000
# A sheet of 16 MiB whose tokens are one letter each and make no rule: it is within every limit that counts.
PAGES = {
    "/": "<!doctype html><p id=p>home</p>",
    "/elements": "<!doctype html>" + "<div>x</div>" * 10000,
    # Two values of 128 KiB of text: one that every element inherits, each with a style of its own, and one with a variable that applies to every
    # element, and stands for the many longhands of `border`.
    **{f"/values/{count}": "<!doctype html><style>:root { --long: " + "a" * 131072 + " } body, div { border: " + "b" * 131072 + " var(--none) }</style>"
       + "".join(f"<div style='margin-left: {i}px'>x</div>" for i in range(count)) for count in (4, 200)},
    # The shape of a long article: the root has 200 custom properties that every element inherits, elements beside one another take their
    # colors from them, and many have a `::before`.
    "/article": "<!doctype html><style>:root { " + "; ".join(f"--color-of-some-part-{i:03}: rgb({i}, {i}, {i})" for i in range(200)) + " }"
       + " p, li, a, b { color: var(--color-of-some-part-001); border-color: var(--color-of-some-part-002) } li::before { content: '-'; color: var(--color-of-some-part-003) }</style>"
       + "".join(f"<p>{i} <a href=x>one</a> <b>two</b></p><ul><li>three<li>four <a href=y>five</a></ul>" for i in range(600)),
    # 600 values in four sheets, each within a resource's 16 MiB, and 1,500 values that var() makes of one.
    "/linked": "<!doctype html>" + "".join(f"<link rel=stylesheet href=/linked/{i}.css>" for i in range(4)) + "<p>x</p>",
    **{f"/linked/{i}.css": "p { " + "".join(f"--p{i}-{j}: {LONG}; " for j in range(150)) + "}" for i in range(4)},
    "/put-together": f"<!doctype html><style>p {{ --v: {LONG}; " + "".join(f"--w{i}: var(--v) {i}; " for i in range(1500)) + "}</style><p>x</p>",
    "/tokens": "<!doctype html><style>" + "a " * (8 * MIB - 100) + "</style><p>p</p>",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES[self.path].encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/css" if self.path.endswith(".css") else "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        pass


def processes(flint):
    """The processes of a session by their names: the launcher and its children."""
    pids = [flint.process.pid]
    with open(f"/proc/{pids[0]}/task/{pids[0]}/children", encoding="ascii") as children:
        pids += [int(pid) for pid in children.read().split()]
    named = {}
    for pid in pids:
        with open(f"/proc/{pid}/comm", encoding="ascii") as comm:
            named[comm.read().strip()] = pid
    return named


def peak(pid):
    """The most memory that a process has had in use."""
    with open(f"/proc/{pid}/status", encoding="ascii") as status:
        return next(int(line.split()[1]) * 1024 for line in status if line.startswith("VmHWM:"))


class Meter:
    """What these processes have in use together, looked at as often as this host does it: the most of it."""

    def __init__(self, pids):
        self.files = [open(f"/proc/{pid}/statm", "rb", buffering=0) for pid in pids]
        self.most = self.looks = 0
        self.on = True
        self.thread = threading.Thread(target=self.run)
        self.thread.start()

    def run(self):
        page = os.sysconf("SC_PAGESIZE")
        while self.on:
            total = 0
            for file in self.files:
                try:
                    total += int(os.pread(file.fileno(), 64, 0).split()[1]) * page
                except (OSError, IndexError):
                    pass
            self.most = max(self.most, total)
            self.looks += 1

    def end(self):
        self.on = False
        self.thread.join()
        for file in self.files:
            file.close()
        return self.most


def ceiling(launchers, origin):
    with tempfile.TemporaryDirectory() as folder:
        for round_ in range(5):
            # A machine that is short of memory gives it slowly.
            flint = Flint(launchers[1], [origin], folder, 30000)
            named = processes(flint)
            meter = Meter(named.values())
            answer = flint.ask("viewport", width=800, height=600)
            most = meter.end()
            check(answer == "RESOURCE_LIMIT" and flint.ask("info")["state"] == "Failed", "a page that takes memory without an end is RESOURCE_LIMIT", answer)
            check(300 * MIB < most <= MOST, f"at most 512 MiB were in use: {most / MIB:.0f}, by {meter.looks} looks", most)
            check(processes(flint).get("flint_superviso") == named["flint_superviso"] and flint.close() == 0, "and the supervisor went on until its close")


def swapped(launchers, origin):
    with open("/proc/meminfo", encoding="ascii") as file:
        free = next(int(line.split()[1]) * 1024 for line in file if line.startswith("SwapFree:"))
    if free < 300 * MIB:
        print(f"note this machine has {free // MIB} MiB of free swap: the worker's memory stays resident, and this says nothing of swap", flush=True)
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launchers[4], [origin], folder, 60000)
        answer = flint.ask("viewport", width=800, height=600)
        check(answer == "RESOURCE_LIMIT" and flint.last["error"]["message"] == MESSAGE, "a page is ended for what it has in swap too", flint.last)
        check(flint.close() == 0, "close ends flint with 0")


def raised(launchers, origin):
    more = {"limits": {"memoryMiB": 1024}}
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launchers[1], [origin], folder, 30000, more=more)
        meter = Meter(processes(flint).values())
        answer = flint.ask("viewport", width=800, height=600)
        most = meter.end()
        said = flint.last["error"]["message"] if answer == "RESOURCE_LIMIT" else None
        check(said == MESSAGE.replace("512", "1024"), "a session of 1024 MiB says so when a page has taken them", flint.last)
        check(800 * MIB < most <= 1024 * MIB, f"and had at most those: {most / MIB:.0f}, by {meter.looks} looks", most)
        check(flint.close() == 0, "close ends flint with 0")
        # Memory that no limit of a page counts, past what a session has by default.
        source = "() => { const long = 'a'.repeat(100000); for (let i = 0; i < 2000; i++) document.body.appendChild(document.createElement('div')).style.setProperty('--p' + i, long + i); return document.body.childElementCount; }"
        for given, wanted in [(None, "RESOURCE_LIMIT"), (more, {"value": 2001})]:
            flint = Flint(launchers[0], [origin], folder, 60000, more=given)
            flint.ask("navigate", url=origin + "/")
            answer = flint.ask("evaluate", source=source)
            used = sum(peak(pid) for pid in processes(flint).values())
            check(answer == wanted, f"a page that needs more than 512 MiB, with limits {given}", (answer, used // MIB))
            check(given is None or used > 512 * MIB, f"which had {used / MIB:.0f} MiB", used)
            check(flint.close() == 0, "close ends flint with 0")


def natively(launchers, origin):
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launchers[0], [origin], folder, 60000)
        supervisor = processes(flint)["flint_superviso"]
        answer = flint.ask("navigate", url=origin + "/tokens")
        check(answer == "RESOURCE_LIMIT" and flint.ask("info")["state"] == "Failed", "a page that uses up the memory is RESOURCE_LIMIT", answer)
        answer = flint.ask("navigate", url=origin + "/")
        check(isinstance(answer, dict) and flint.ask("text", node=flint.ask("query", selector="#p")["node"]) == {"text": "home"}, "and the next is shown", answer)
        check([entry["message"] for entry in flint.ask("console")["entries"]] == [MESSAGE], "and the console says what became of the first")
        check(processes(flint)["flint_superviso"] == supervisor and flint.close() == 0, "by the same supervisor")


def evaluated(launchers, origin):
    source = """() => new Promise(() => { let n = 0; const go = () => { for (let i = 0; i < 2000; i++, n++) eval('(function f' + n + '(a) { return a + ' + n + '; })'); setTimeout(go, 0); }; go(); })"""
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launchers[0], [origin], folder, 40000)
        flint.ask("navigate", url=origin + "/")
        answer = flint.ask("evaluate", source=source)
        check(answer == "RESOURCE_LIMIT", "a page that evaluates new source without an end is RESOURCE_LIMIT", answer)
        check(isinstance(flint.ask("navigate", url=origin + "/"), dict) and flint.close() == 0, "and the next is shown")


def elements(launchers, origin):
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launchers[0], [origin], folder, 20000)
        answer = flint.ask("navigate", url=origin + "/elements")
        check(isinstance(answer, dict) and isinstance(flint.ask("screenshot"), dict), "a page of 10,000 elements is shown", answer)
        # What script changes has every style worked out again, beside those from before.
        source = "() => { document.body.className = 'x'; return [...document.querySelectorAll('div')].filter(e => getComputedStyle(e).display === 'block').length; }"
        answer = flint.ask("evaluate", source=source)
        check(answer == {"value": 10000} and isinstance(flint.ask("screenshot"), dict), "and again after a change", answer)
        check(flint.close() == 0, "close ends flint with 0")


def values(launchers, origin):
    most = {}
    for count in (4, 200):
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launchers[0], [origin], folder, 60000)
            answer = flint.ask("navigate", url=origin + f"/values/{count}")
            source = "() => { const all = [...document.querySelectorAll('div')], style = e => getComputedStyle(e); return style(all.at(-1)).getPropertyValue('--long').length === 131072 && style(all.at(-1)).marginLeft === all.length - 1 + 'px' ? all.length : 0; }"
            found = flint.ask("evaluate", source=source)
            most[count] = sum(peak(pid) for pid in processes(flint).values())
            check(isinstance(answer, dict) and found == {"value": count}, f"long values apply to {count} elements", (answer, found))
            check(flint.close() == 0, "close ends flint with 0")
    check(most[200] - most[4] < 48 * MIB, f"and take as much memory for many as for few: {most[4] / MIB:.0f} and {most[200] / MIB:.0f} MiB", most)


def long_values(launchers, origin):
    # The first three are the sheets', whose weight counts the length of a value; what elements hold is bounded by the session's memory.
    each = "const long = 'a'.repeat(100000); for (let i = 0; i < 1500; i++)"
    cases = [
        ("that script gives a rule", "/", f"() => {{ const style = document.head.appendChild(document.createElement('style')); style.textContent = 'p {{}}'; const rule = style.sheet.cssRules[0]; {each} rule.style.setProperty('--p' + i, long); }}", RULES),
        ("in rules that script inserts", "/", f"() => {{ const {{ sheet }} = document.head.appendChild(document.createElement('style')); {each} sheet.insertRule(`p {{ --p${{i}}: ${{long}} }}`); }}", RULES),
        ("of style sheets", "/linked", None, RULES),
        ("of style attributes", "/", f"() => {{ {each} document.body.appendChild(document.createElement('div')).style.setProperty('--p' + i, long); }}", MESSAGE),
        ("that var() puts together", "/put-together", None, MESSAGE),
    ]
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launchers[0], [origin], folder, 60000)
        supervisor, told = processes(flint)["flint_superviso"], []
        for what, path, source, line in cases:
            answer = flint.ask("navigate", url=origin + path)
            if source is not None and isinstance(answer, dict):
                answer = flint.ask("evaluate", source=source)
                # An element's style is worked out once it is asked for.
                if isinstance(answer, dict):
                    answer = flint.ask("screenshot")
            told.append(line)
            after = flint.ask("navigate", url=origin + "/")
            seen = [entry["message"] for entry in flint.ask("console")["entries"]]
            check(answer == "RESOURCE_LIMIT" and seen == told, f"long custom properties {what} are RESOURCE_LIMIT, and the console names the limit",
                  (answer if isinstance(answer, str) else "shown", seen))
            check(isinstance(after, dict), "and the next page is shown", after)
        check(processes(flint)["flint_superviso"] == supervisor and flint.close() == 0, "by the same supervisor")


def article(launchers, origin):
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launchers[0], [origin], folder, 60000)
        answer = flint.ask("navigate", url=origin + "/article")
        # A class that no rule names has every style looked up again.
        source = "() => { document.body.className = 'x'; const all = [...document.querySelectorAll('p, li, a, b')]; return all.filter(e => getComputedStyle(e).color === 'rgb(1, 1, 1)').length; }"
        found = flint.ask("evaluate", source=source)
        shown = flint.ask("screenshot")
        check(isinstance(answer, dict) and found == {"value": 3600} and isinstance(shown, dict), "a page of an article's shape is shown, and again after a change",
              (answer, found, shown if isinstance(shown, str) else "a picture"))
        most = sum(peak(pid) for pid in processes(flint).values())
        check(most <= 256 * MIB, f"within 256 MiB: {most / MIB:.0f}", most)
        check(flint.close() == 0, "close ends flint with 0")


def spaces(launchers, origin):
    for memory, space in [(512, 3), (1024, 5), (2048, 9)]:
        spaces_of(launchers, origin, memory, space)


def spaces_of(launchers, origin, memory, space):
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launchers[0], [origin], folder, 20000, more={"limits": {"memoryMiB": memory}})
        # The network helper starts for the page, and the codec helper for its text.
        shown = isinstance(flint.ask("navigate", url=origin + "/"), dict) and isinstance(flint.ask("screenshot"), dict)
        found = {}
        for name, pid in processes(flint).items():
            with open(f"/proc/{pid}/limits", encoding="ascii") as limits:
                soft, hard = next(line.split()[3:5] for line in limits if line.startswith("Max address space"))
            found[name] = (soft, hard)
        del found["flint"]
        less, more = (str(1024 * MIB),) * 2, (str(space * 1024 * MIB),) * 2
        check(shown and found == {"flint_superviso": less, "flint_network": less, "flint_codec": less, "flint_worker": more},
              f"a worker of a session of {memory} MiB has {space} GiB of address space, and every other process 1 GiB", found)
        check(flint.close() == 0, "close ends flint with 0")


def without_a_page(launchers, origin):
    done = subprocess.run([launchers[2], "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30, env={})
    check(done.returncode == 4 and done.stdout == "" and '"code":"FATAL"' in done.stderr and "more memory" in done.stderr,
          "a session that is over its memory without a page ends with 4, and says so", (done.returncode, done.stderr))


def crash(launchers, origin):
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launchers[3], [origin], folder)
        answer = flint.ask("viewport", width=800, height=600)
        check(answer == "PROCESS_CRASH" and flint.ask("info")["state"] == "Failed", "a worker that ends by SIGTRAP with memory to spare has crashed", answer)
        check(flint.close() == 0, "close ends flint with 0")


def main():
    launchers = [launcher_of(given) for given in sys.argv[1:6]]
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in [ceiling, swapped, raised, natively, evaluated, elements, values, long_values, article, spaces, without_a_page, crash]:
        if len(sys.argv) < 7 or part.__name__ in sys.argv[6:]:
            part(launchers, origin)
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
