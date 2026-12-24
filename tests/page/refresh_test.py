"""Where a page or a frame goes by its declarative refresh, through `flint run` (HTML §4.2.5.3, "shared declarative refresh steps").

    refresh_test.py FLINT [PART...]

The pages are served by this driver on loopback. FLINT is the launcher of a flint_runtime folder.
"""

import http.server
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

META = "<!doctype html><title>{0}</title><meta http-equiv=refresh content=\"{1}\"><p id=p>{0}</p>"
PAGES = {
    "/": "<!doctype html><title>Home</title><p>home</p>",
    "/next": "<!doctype html><title>Next</title><p id=next>next</p>",
    "/meta": META.format("Meta", "0;url=next"),
    "/header": "<!doctype html><title>Header</title>",
    "/later": META.format("Later", "1; URL='/next'"),
    "/header-later": "<!doctype html><title>Header</title>",
    "/again": "<!doctype html><title>Again</title><p id=p>again</p>",
    "/chain": META.format("Chain", "0;url=/meta"),
    "/denied": META.format("Denied", "0;url=https://not-allowed.example/"),
    "/around": "<!doctype html><title>Around</title><body>",
}
HEADERS = {"/header": "0;url=/next", "/header-later": "1, /next"}
CAME = []


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        CAME.append((self.path, time.monotonic(), self.headers.get("Referer")))
        body = PAGES.get(self.path, "").encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        said = HEADERS.get(self.path)
        # One that loads its page again does so once.
        if self.path == "/again" and sum(path == "/again" for path, _, _ in CAME) == 1:
            said = "0"
        if said is not None:
            self.send_header("Refresh", said)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Page:
    def __init__(self, flint, origin):
        self.flint, self.origin = flint, origin

    def go(self, path):
        CAME.clear()
        return self.flint.ask("navigate", url=self.origin + path)

    def at(self):
        return self.flint.ask("info")["url"].removeprefix(self.origin)

    def run(self, source, *args):
        answer = self.flint.ask("evaluate", source=source, args=list(args))
        return answer["value"] if isinstance(answer, dict) else answer


def asked(path):
    return next((when for at, when, _ in CAME if at == path), None)


def pages(page):
    for path in ["/meta", "/header"]:
        page.go("/")
        length = page.run("() => history.length")
        page.go(path)
        check(page.at() == "/next" and page.run("() => document.title") == "Next", f"{path}: a refresh of no seconds goes on as the page has loaded", page.at())
        check(page.run("() => history.length") == length + 1, "  in the place of the page's own history entry", page.run("() => history.length"))
        check([sent for at, _, sent in CAME if at == "/next"] == [page.origin + path], "  and names the page as its referrer", CAME)
        page.flint.ask("back")
        check(page.at() == "/", "  so that going back passes the page by", page.at())
    for path in ["/later", "/header-later"]:
        page.go(path)
        check(page.at() == path, f"{path}: a refresh of a second leaves the page there first", page.at())
        page.flint.ask("wait", selector="#next", state="attached", timeoutMs=4000)
        waited = (asked("/next") or 0) - asked(path)
        check(page.at() == "/next" and 1 <= waited < 3, "  and goes on after that second", (page.at(), waited))
    page.go("/again")
    check(page.at() == "/again" and len(CAME) == 2, "a refresh without a URL loads the page again", CAME)
    page.go("/chain")
    check(page.at() == "/next" and [at for at, _, _ in CAME] == ["/chain", "/meta", "/next"], "one page's refresh leads to another's", CAME)
    check(page.go("/denied") == "POLICY_DENIED" and page.at() == "/denied", "one to an origin that is not allowed is POLICY_DENIED, and the page stays", page.at())


def scripts(page):
    page.go("/")
    page.run("() => { document.head.insertAdjacentHTML('beforeend', '<meta http-equiv=refresh content=\"0;url=/next\">') }")
    page.flint.ask("wait", selector="#next", state="attached", timeoutMs=4000)
    check(page.at() == "/next", "a meta element that a script inserts has its page go", page.at())
    page.go("/")
    page.run("() => { document.body.append(Object.assign(document.createElement('meta'), {httpEquiv: 'refresh', content: '1;url=/next'})); document.querySelector('meta').remove() }")
    page.flint.ask("wait", selector="#next", state="attached", timeoutMs=4000)
    check(page.at() == "/next", "and so does one that was removed since", page.at())
    page.go("/later")
    page.flint.ask("navigate", url=page.origin + "/")
    time.sleep(1.2)
    check(page.at() == "/" and asked("/next") is None, "the refresh of a page that was left leads nowhere", (page.at(), CAME))


def frames(page):
    show = """(markup, title) => new Promise(done => { document.body.innerHTML = markup; const f = document.querySelector('iframe'), before = history.length, ends = Date.now() + 1800;
        const look = () => { const now = f.contentDocument && f.contentDocument.title; now === title || Date.now() > ends ? done([now, history.length - before]) : setTimeout(look, 10); }; look(); })"""
    for path in ["/meta", "/header", "/later"]:
        page.go("/around")
        seen = page.run(show, f"<iframe src={path}></iframe>", "Next")
        check(seen == ["Next", 0], f"a frame whose document is {path} goes on, and leaves no entry", seen)
        check(page.at() == "/around", "  and the page around it stays", page.at())
    for path in ["/meta", "/header"]:
        page.go("/around")
        seen = page.run("""path => new Promise(done => { const f = document.createElement('iframe'), seen = []; setTimeout(() => done(seen), 1500);
            f.onload = () => { seen.push(f.contentDocument.title); if (seen.length === 2) done(seen); }; f.src = path; document.body.append(f); })""", path)
        check(seen == [path[1:].capitalize(), "Next"], f"the load event of a frame fires for {path} and for where it goes", seen)
    page.go("/around")
    page.run(show, "<iframe sandbox=allow-same-origin src=/meta></iframe>", "Meta")
    seen = page.run("() => new Promise(done => setTimeout(() => done(document.querySelector('iframe').contentDocument.title), 200))")
    check(seen == "Meta", "a meta element does nothing in a sandbox without scripts", seen)
    seen = page.run(show, "<iframe sandbox=allow-same-origin src=/header></iframe>", "Next")
    check(seen == ["Next", 0], "and a header does", seen)


def main():
    launcher = launcher_of(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in [pages, scripts, frames]:
        if len(sys.argv) > 2 and part.__name__ not in sys.argv[2:]:
            continue
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launcher, [origin], folder)
            try:
                part(Page(flint, origin))
            except (AssertionError, KeyError, TypeError, ValueError) as error:
                check(False, f"{part.__name__} went to its end", repr(error))
            check(flint.close() == 0, f"{part.__name__}: flint ends with 0")
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
