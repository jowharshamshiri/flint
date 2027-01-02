"""What a page's scripts store, and what of it the session keeps, through `flint run` (docs/specification.md §7, F13, T05).

    storage_test.py FLINT

Storage and cookies that scripts write outlive their document, stay within their origin, and go through exportState and
importState unchanged, lone surrogates too. The pages are served by this driver on two loopback ports: two origins of one host.
"""

import fcntl
import http.server
import json
import os
import signal
import stat
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

SENT = []


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        SENT.append((self.path, self.headers.get("Cookie")))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if self.path == "/set":
            self.send_header("Set-Cookie", "secret=1; HttpOnly; Path=/")
            self.send_header("Set-Cookie", "shown=2; Path=/")
        if self.path == "/sub":
            self.send_header("Set-Cookie", "late=3; Path=/")
        self.end_headers()
        self.wfile.write(b"<!doctype html><title>page</title>")

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.do_GET()

    def log_message(self, *args):
        pass


def sent(path):
    return [cookie for asked, cookie in SENT if asked == path][-1]


def storage(flint, one, two):
    def run(source, *args):
        answer = flint.ask("evaluate", source=source, args=list(args))
        return answer["value"] if isinstance(answer, dict) else answer

    flint.ask("navigate", url=one + "/set")
    check(run("() => document.cookie") == "shown=2", "a script reads the response's cookies but not an HttpOnly one")
    run("() => { document.cookie = 'own=4; path=/'; document.cookie = 'secret=no; path=/'; document.cookie = 'shown=; max-age=0; path=/'; }")
    run("() => { localStorage.a = '1'; localStorage.b = '2'; localStorage.removeItem('b'); sessionStorage.s = 'x'; }")
    run("async () => { await fetch('/sub'); }")
    flint.ask("navigate", url=one + "/next")
    check(sent("/next") == "secret=1; own=4; late=3", "a request carries what scripts and responses set, and HttpOnly as it was",
          sent("/next"))
    check(run("() => document.cookie") == "own=4; late=3", "the next document reads the same cookies")
    check(run("() => [localStorage.a, localStorage.length, sessionStorage.s]") == ["1", 1, "x"],
          "localStorage and sessionStorage outlive their document")

    flint.ask("navigate", url=two + "/other")
    check(run("() => [localStorage.length, sessionStorage.length]") == [0, 0], "another origin's storage is its own")
    run("() => { localStorage.a = 'two'; localStorage.clear(); localStorage.z = 'zz'; }")
    flint.ask("navigate", url=one + "/back")
    check(run("() => localStorage.a") == "1", "and what it writes and clears leaves the first origin's as it was")

    # A lone surrogate, a pair, a NUL, and a key of each.
    units = [[0xD800], [0xDC00, 0x41], [0xD83D, 0xDE00], [0], [0xDBFF, 0xD800, 0xDC00], []]
    run("""all => { localStorage.clear(); const s = u => String.fromCharCode(...u);
        all.forEach((u, i) => { localStorage.setItem(s(u) + i, s(u)); localStorage.setItem('v' + i, s(u)); }); }""", units)
    read = """() => Object.keys(localStorage).map(k => [k, localStorage.getItem(k)].map(s => Array.from({length: s.length},
        (_, i) => s.charCodeAt(i)))).sort((a, b) => JSON.stringify(a) < JSON.stringify(b) ? -1 : 1)"""
    before = run(read)
    check(len(before) == 12, "strings with lone surrogates are stored", before)
    snapshot = flint.ask("exportState")["snapshot"]
    check([o["origin"] for o in snapshot["origins"]] == sorted([one, two]) and "sessionStorage" not in json.dumps(snapshot),
          "the snapshot has each origin's localStorage and no sessionStorage")
    flint.ask("navigate", url=one + "/again")
    check(run(read) == before, "and come back whole in the next document")
    return snapshot, before, read


def processes(pid):
    """A process and those that it started, by their ids, each with its name."""
    out = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                with open(f"/proc/{entry}/stat") as file:
                    text = file.read()
            except OSError:
                continue
            out[int(entry)] = (text[text.index("(") + 1:text.rindex(")")], int(text[text.rindex(")") + 2:].split()[1]))
    found = {pid}
    while more := {child for child, (_, parent) in out.items() if parent in found} - found:
        found |= more
    return {child: out[child][0] for child in found}


def beside_a_slow_network(launcher, origins, folder, one):
    """A page writes, and answers, while the network helper reads nothing of what it was given."""
    flint = Flint(launcher, origins, folder)
    flint.ask("navigate", url=one + "/")
    ours = processes(flint.process.pid)
    # One read of the supervisor's takes all that a page's line holds (child.rt, LINE_BYTES): what was written there before an answer is heard before it.
    sizes = set()
    for descriptor in os.listdir(f"/proc/{flint.process.pid}/fd"):
        path = f"/proc/{flint.process.pid}/fd/{descriptor}"
        if int(descriptor) >= 7 and stat.S_ISFIFO(os.stat(path).st_mode):
            held = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            sizes.add(fcntl.fcntl(held, fcntl.F_GETPIPE_SZ))
            os.close(held)
    check(sizes and max(sizes) == 65536, "a page's line holds what one read takes", sizes)
    helpers = [pid for pid, name in ours.items() if name == "flint_network"]
    for pid in helpers:
        os.kill(pid, signal.SIGSTOP)
    began = time.monotonic()
    answer = flint.ask("evaluate", source="() => { for (let i = 0; i < 3; i++) fetch('/slow?' + i, { method: 'POST', body: 'x'.repeat(4000000) }).then(r => { window.came = (window.came ?? 0) + 1; }); return 1; }")
    kept = []
    for i in range(20):
        flint.ask("evaluate", source="i => { localStorage.k = 'v'.repeat(300000) + i; document.cookie = 'slow=' + i; }", args=[i])
        kept.append(flint.ask("evaluate", source="() => [localStorage.k.length, document.cookie]"))
    took = time.monotonic() - began
    snapshot = flint.ask("exportState")["snapshot"]
    check(len(helpers) == 1 and answer == {"value": 1} and kept[-1] == {"value": [300002, "slow=19"]} and took < 5 and snapshot["origins"][0]["localStorage"][0][1].endswith("v19"),
          f"a page writes and answers while the network helper reads nothing ({took:.2f} s)", (helpers, answer, kept[-1]))
    for pid in helpers:
        os.kill(pid, signal.SIGCONT)
    came = flint.ask("evaluate", source="async () => { while ((window.came ?? 0) < 3) await new Promise(r => setTimeout(r, 20)); return came; }")
    check(came == {"value": 3}, "and its requests go once it reads", came)
    check(flint.close() == 0, "close ends flint with 0")


def order(launcher, origins, folder, one):
    """A request has what script wrote before it, in the same task."""
    flint = Flint(launcher, origins, folder)

    def run(source, *args):
        answer = flint.ask("evaluate", source=source, args=list(args))
        return answer["value"] if isinstance(answer, dict) else answer

    def came(path, seconds=10):
        ends = time.monotonic() + seconds
        while time.monotonic() < ends and not any(asked == path for asked, _ in SENT):
            run("() => new Promise(r => setTimeout(r, 5))")
        return [cookie for asked, cookie in SENT if asked == path]

    flint.ask("navigate", url=one + "/")
    ways = {"fetch": "fetch(path)", "a synchronous XMLHttpRequest": "{ const x = new XMLHttpRequest(); x.open('GET', path, false); x.send(); }", "an asynchronous xhr": "{ const x = new XMLHttpRequest(); x.open('GET', path); x.send(); }", "a picture": "{ new Image().src = path; }",
            "a script": "{ const s = document.createElement('script'); s.src = path; document.head.append(s); }", "a frame": "{ const f = document.createElement('iframe'); f.src = path; document.documentElement.append(f); }",
            "a form in a frame's document": "{ const f = document.createElement('iframe'); document.documentElement.append(f); const form = f.contentDocument.createElement('form'); form.method = 'post'; form.action = path; f.contentDocument.body.append(form); form.submit(); }",
            "a navigation": "{ location = path; }"}
    for what, how in ways.items():
        missed = []
        for i in range(20):
            path = f"/way?{what.split()[-1]}{i}"
            run("path => { document.cookie = 'token=' + path.slice(5); " + how + " }", path)
            if came(path) != ["token=" + path[5:]]:
                missed.append((path, came(path, 0)))
        check(not missed, f"{what} has the cookie that script set just before it", missed[:2])

    flint.ask("navigate", url=one + "/much")
    # The worker waits for an answer in the middle of its task, with more before it than the pipe to the session has room for.
    for size, count in ((40_000, 1), (48_000, 1), (49_152, 1), (65_536, 1), (200_000, 1), (2_500_000, 1), (10, 20_000)):
        path = f"/much?{size}x{count}"
        began = time.monotonic()
        got = run("""(size, count, path) => { localStorage.clear(); const v = 'v'.repeat(size); for (let i = 0; i < count; i++) localStorage['k' + i] = v; document.cookie = 'token=' + path.slice(6);
            const x = new XMLHttpRequest(); x.open('GET', path, false); x.send(); return [x.status, localStorage.length]; }""", size, count, path)
        took = time.monotonic() - began
        check(got == [200, count] and came(path) == ["token=" + path[6:]] and took < 10, f"{count} writes of {size} bytes before a request that is waited for ({took:.2f} s)", (got, came(path, 0)))
    kept = flint.ask("exportState")["snapshot"]["origins"][0]["localStorage"]
    check(len(kept) == 20_000, "and the session has them all", len(kept))

    flint.ask("navigate", url=one + "/late")
    # Whichever of script and a response set a cookie last has set it.
    read = "const read = async path => { await fetch(path); return document.cookie.split('; ').filter(c => c.startsWith('late')).join(); };"
    got = run("async () => { " + read + " document.cookie = 'late=script'; const then = await read('/sub'); await fetch('/last?1'); document.cookie = 'late=again'; return [then, await read('/last?2')]; }")
    check(got == ["late=3", "late=again"] and "late=3" in came("/last?1")[0] and "late=again" in came("/last?2")[0], "of script and a response the later one sets the cookie", (got, came("/last?1"), came("/last?2")))

    # A thousand, one after the other, with a write before each and without; a document may make 512 requests.
    loop = """async (writes, path, from) => { const began = performance.now(); for (let i = from; i < from + 250; i++) { if (writes) document.cookie = 'n=' + i; await fetch(path + i); }
        return performance.now() - began; }"""
    took = {False: 0, True: 0}
    for start in range(0, 1000, 250):
        flint.ask("navigate", url=one + "/thousand")
        for writes in took:
            took[writes] += run(loop, writes, "/wrote?" if writes else "/plain?", start)
    cookies = dict(SENT)
    wrong = [i for i in range(1000) if f"n={i}" not in (cookies.get(f"/wrote?{i}") or "").split("; ")]
    check(not wrong, f"each of a thousand has its own ({took[True]:.0f} ms, and {took[False]:.0f} ms without a cookie to set)", wrong[:5])
    check(flint.close() == 0, "close ends flint with 0")


def restored(launcher, origins, folder, snapshot, before, read, one):
    flint = Flint(launcher, origins, folder)
    check(flint.ask("importState", snapshot=snapshot) == {}, "the snapshot is one that importState takes")
    check(flint.ask("exportState")["snapshot"] == snapshot, "and exports the same again")
    flint.ask("navigate", url=one + "/restored")
    check(flint.ask("evaluate", source=read)["value"] == before, "every string comes back unchanged through a snapshot")
    check(sent("/restored") == "secret=1; own=4; late=3", "and so do the cookies", sent("/restored"))
    flint.close()

    flint = Flint(launcher, origins, folder)
    for entry, what in [([{"units": [65]}, ""], "a string that JSON holds"), ([{"units": [0x10000]}, ""], "a unit over 16 bits"),
                        ([{"units": [0xD800], "x": 1}, ""], "another member")]:
        given = {"version": 1, "cookies": [], "origins": [{"origin": one, "localStorage": [entry]}]}
        check(flint.ask("importState", snapshot=given) == "INVALID_REQUEST", f"units that hold {what} are refused")
    given = {"version": 1, "cookies": [], "origins": [{"origin": one, "localStorage": [["b", ""], ["a", ""], ["b", "2"]]}]}
    check(flint.ask("importState", snapshot=given) == "INVALID_REQUEST", "a key that repeats is refused")

    # The origin's whole quota in the smallest entries that a line of 16 MiB can bring: keys of 4 characters, in no order.
    digits = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_"
    count = 5 * 1024 * 1024 // 4
    keys = ["".join(digits[(n >> s) & 63] for s in (0, 6, 12, 18)) for n in range(count)]
    given = {"version": 1, "cookies": [], "origins": [{"origin": one, "localStorage": [[k, ""] for k in keys]}]}
    line = json.dumps({"id": "full", "method": "importState", "params": {"snapshot": given}}, separators=(",", ":")).encode()
    assert len(line) < 16 * 1024 * 1024, len(line)
    began = time.monotonic()
    flint.process.stdin.write(line + b"\n")
    flint.process.stdin.flush()
    answer = json.loads(flint.process.stdout.readline())
    took = time.monotonic() - began
    check(answer["ok"] and took < 5, f"a full quota of {count} entries is imported within the timeout ({took:.2f} s)", answer)
    flint.ask("navigate", url=one + "/full")
    check(flint.ask("evaluate", source="k => [localStorage.length, localStorage.getItem(k)]", args=[keys[7]]) == {"value": [count, ""]},
          "and a page has every one")
    check(flint.ask("evaluate", source="() => { localStorage.setItem('more', '1'); }") == "JS_EXCEPTION", "and room for no more")
    flint.close()



def longest(launcher, origins, folder, one):
    """A snapshot as long as a line may be, and one a byte longer. JSON writes a NUL in six bytes, so one origin's quota holds enough."""
    flint = Flint(launcher, origins, folder)
    flint.ask("navigate", url=one + "/set")

    def exported():
        flint.next += 1
        flint.process.stdin.write(json.dumps({"id": str(flint.next), "method": "exportState", "params": {}}).encode() + b"\n")
        flint.process.stdin.flush()
        line = flint.process.stdout.readline().rstrip(b"\n")
        answer = json.loads(line)
        return len(line) if answer["ok"] else answer["error"]["code"]

    fill = "(nuls, more) => { localStorage.setItem('k', '\\0'.repeat(nuls) + 'x'.repeat(more)); return localStorage.k.length; }"
    most, nuls = 16 * 1024 * 1024, 2796000
    check(flint.ask("evaluate", source=fill, args=[nuls, 0]) == {"value": nuls}, "a value of NULs is within the origin's quota")
    size = exported()
    check(isinstance(size, int) and nuls * 6 < size < most, "its snapshot is one line", size)
    room = most - size
    flint.ask("evaluate", source=fill, args=[nuls, room])
    check(exported() == most, "a snapshot may be as long as a line of 16 MiB")
    flint.ask("evaluate", source=fill, args=[nuls, room + 1])
    answer = exported()
    check(answer == "RESOURCE_LIMIT", "one a byte longer is RESOURCE_LIMIT", answer)
    check(flint.ask("info")["state"] == "Ready" and flint.ask("evaluate", source="() => localStorage.k.length") == {"value": nuls + room + 1},
          "which leaves the page and what it stored as they were")
    flint.ask("evaluate", source="() => localStorage.clear()")
    check(isinstance(exported(), int), "and with less stored the session exports again")
    check(flint.close() == 0, "close ends flint with 0")


def main():
    launcher = launcher_of(sys.argv[1])
    servers = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) for _ in range(2)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    one, two = (f"http://127.0.0.1:{server.server_port}" for server in servers)
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, [one, two], folder)
        kept = storage(flint, one, two)
        check(flint.close() == 0, "close ends flint with 0")
        restored(launcher, [one, two], folder, *kept, one)
        order(launcher, [one, two], folder, one)
        beside_a_slow_network(launcher, [one, two], folder, one)
        longest(launcher, [one, two], folder, one)
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
