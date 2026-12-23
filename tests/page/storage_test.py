"""What a page's scripts store, and what of it the session keeps, through `flint run` (docs/specification.md §7, F13, T05).

    storage_test.py FLINT

Storage and cookies that scripts write outlive their document, stay within their origin, and go through exportState and
importState unchanged, lone surrogates too. The pages are served by this driver on two loopback ports: two origins of one host.
"""

import http.server
import json
import os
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
        longest(launcher, [one, two], folder, one)
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
