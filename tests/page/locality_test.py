"""The time zone and the locale of a session, through `flint run` (docs/specification.md §8.1).

    locality_test.py FLINT

`defaults`: UTC and en-US, whatever the host has. `named`: what a configuration names is the local time of a page's Date, in each document
and in a frame, and the one language of `navigator` and of every request. `changes`: local time over the days on which clocks change.
`refusals`: names that the package does not have. The pages are served by this driver on loopback. FLINT is the launcher of a
flint_runtime folder.
"""

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

PAGES = {
    "/": b"<!doctype html><title>One</title><iframe src=/frame></iframe>",
    "/frame": b"<!doctype html><script>parent.framed = [new Date(0).getHours(), navigator.language]</script>",
    "/told": b"told",
}
CAME = {}

# 15 July 2026, 12:00 UTC.
SUMMER = 1784116800000


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        CAME[self.path] = self.headers.get_all("Accept-Language")
        body = PAGES.get(self.path, b"")
        self.send_response(200 if self.path in PAGES else 404)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def value(flint, source):
    answer = flint.ask("evaluate", source=source)
    return answer["value"] if isinstance(answer, dict) else answer


def session(launcher, origin, folder, more, run):
    flint = Flint(launcher, [origin], folder, more=more)
    flint.ask("navigate", url=origin + "/")
    run(flint)
    check(flint.close() == 0, "flint ends with 0")


def defaults(flint):
    got = value(flint, f"() => [new Date({SUMMER}).toString(), new Date(2026, 6, 15).getTimezoneOffset(), navigator.language]")
    check(got == ["Wed Jul 15 2026 12:00:00 GMT+0000 (Coordinated Universal Time)", 0, "en-US"], "a session is in UTC and en-US", got)
    check(CAME["/"] == ["en-US"], "its document is asked for in en-US", CAME)


def named(flint):
    got = value(flint, f"() => [new Date({SUMMER}).toString(), new Date(2026, 6, 15, 15, 30).toISOString(), new Date().getTimezoneOffset()]")
    check(got == ["Wed Jul 15 2026 15:30:00 GMT+0330 (+0330)", "2026-07-15T12:00:00.000Z", -210], "Date has the zone's local time", got)
    got = value(flint, "() => [navigator.language, navigator.languages.length, navigator.languages[0], window.framed]")
    check(got == ["fa-IR", 1, "fa-IR", [3, "fa-IR"]], "navigator has the locale, and a frame both", got)
    value(flint, "() => fetch('/told').then(r => r.text())")
    check([CAME.get(path) for path in PAGES] == [["fa-IR"]] * 3, "a document's request, a frame's and a script's have the locale", CAME)


def changes(flint):
    flint.ask("reload")
    got = value(flint, """() => [new Date(2026, 2, 29, 2, 30), new Date(2026, 9, 25, 2, 30), new Date(1792891800000), new Date(1940, 0, 1)]
        .map(d => d.toISOString() + ' ' + d.toString().slice(16))""")
    want = ["2026-03-29T01:30:00.000Z 03:30:00 GMT+0200 (CEST)", "2026-10-25T00:30:00.000Z 02:30:00 GMT+0200 (CEST)",
            "2026-10-25T01:30:00.000Z 02:30:00 GMT+0100 (CET)", "1939-12-31T23:00:00.000Z 00:00:00 GMT+0100 (CET)"]
    check(got == want, "a time that is left out or comes twice is as ECMA-262 has it, in a page that was loaded again", got)


def refusals(launcher, origin, folder):
    path = os.path.join(folder, "refused.json")
    for more, field in [({"timeZone": "Mars/Base"}, "timeZone"), ({"timeZone": "CEST"}, "timeZone"), ({"timeZone": ""}, "timeZone"),
                        ({"locale": "xx-US"}, "locale"), ({"locale": "fa"}, "locale"), ({"locale": "fa-ir"}, "locale")]:
        with open(path, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": [origin], **more}, out)
        ran = subprocess.run([launcher, "run", "--config", path], stdin=subprocess.DEVNULL, capture_output=True, env={}, timeout=20)
        told = json.loads(ran.stderr)
        check((ran.returncode, ran.stdout, told["code"], told["field"]) == (2, b"", "INVALID_CONFIG", field), f"{more} is refused", told)


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    launcher = launcher_of(sys.argv[1])
    with tempfile.TemporaryDirectory() as folder:
        for more, run in [({}, defaults), ({"timeZone": "asia/tehran", "locale": "fa-IR"}, named), ({"timeZone": "Europe/Berlin"}, changes)]:
            CAME.clear()
            try:
                session(launcher, origin, folder, more, run)
            except (AssertionError, KeyError, TypeError, ValueError) as error:
                check(False, f"{run.__name__} went to its end", repr(error))
        refusals(launcher, origin, folder)
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
