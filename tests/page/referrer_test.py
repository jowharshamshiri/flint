"""What a navigation says of the page that it leaves, through `flint run` (Referrer Policy; docs/specification.md F07, F13, F14).

    referrer_test.py FLINT

The pages are served by this driver on two loopback ports, two origins, and by the last request to each path it tells the Referer
and the Origin that came. FLINT is the launcher of a flint_runtime folder.
"""

import http.server
import os
import sys
import tempfile
import threading
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402
from input_test import Page  # noqa: E402

CAME = []


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        CAME.append((url.path, self.headers.get("Referer"), self.headers.get("Origin")))
        self.send_response(302 if "to" in query else 200)
        if "to" in query:
            self.send_header("Location", query["to"])
        if "policy" in query:
            self.send_header("Referrer-Policy", query["policy"])
        body = query.get("page", "<p id=there>there").encode()
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.do_GET()

    def log_message(self, *args):
        pass


def address(origin, path, **query):
    return origin + path + ("?" + urllib.parse.urlencode(query) if query else "")


def came(path):
    """The Referer and the Origin of the last request to a path."""
    return next(((referer, origin) for at, referer, origin in reversed(CAME) if at == path), None)


def referrers(page, other):
    flint, own = page.flint, page.origin
    flint.ask("navigate", url=own + "/there")
    check(came("/there") == (None, None), "the caller's navigation has no referrer", came("/there"))
    page.same("() => document.referrer", "", "nor has its document")

    def click(what, target, markup, wanted, policy=None, origin=None, shown=None):
        """Clicks the link or button of a page, whose Referer to `target` is to be `wanted`: 'whole', 'origin' or None."""
        query = {"page": "<!doctype html>" + markup.replace("TARGET", target)}
        if policy is not None:
            query["policy"] = policy
        start = address(own, "/start", **query)
        flint.ask("navigate", url=start + "#part")
        page.click("#go")
        wanted = {"whole": start, "origin": own + "/", None: None}[wanted]
        seen = came(urllib.parse.urlsplit(target).path)
        check(seen == (wanted, origin), what, seen)
        page.same("() => document.referrer", (wanted if shown is None else shown) or "", "  and its document tells the same")
        return start

    link = "<a id=go href='TARGET'>go</a>"
    click("a link within the origin sends the whole URL, without its fragment", own + "/a", link, "whole")
    click("a link to another origin sends the origin", other + "/b", link, "origin")
    click("the document's header says otherwise", other + "/c", link, "whole", policy="unsafe-url")
    click("same-origin sends nothing elsewhere", other + "/d", link, None, policy="same-origin")
    click("a meta element says it too", own + "/e", "<meta name=referrer content=origin>" + link, "origin")
    click("the link's own attribute comes first", own + "/f", "<a id=go referrerpolicy=no-referrer href='TARGET'>go</a>", None, policy="unsafe-url")
    click("rel=noreferrer sends nothing", own + "/g", "<a id=go rel='nofollow NoReferrer' referrerpolicy=unsafe-url href='TARGET'>go</a>", None)
    area = "<map name=m><area id=go rel=%s shape=default href='TARGET'></map><script>onload = () => document.getElementById('go').click();</script>"
    for rel, wanted in [("noreferrer", None), ("next", "whole")]:
        start = address(own, "/start", page="<!doctype html>" + area.replace("TARGET", own + "/area") % rel)
        flint.ask("navigate", url=start)
        check(came("/area") == (start if wanted else None, None), f"an area with rel={rel}", came("/area"))

    script = "<button id=go onclick=\"location.href = 'TARGET'\">go</button>"
    click("a script's navigation has the document's policy", other + "/h", script, "origin")
    click("whatever it is", other + "/i", script, None, policy="no-referrer")

    form = "<form method=%s action='TARGET'><button id=go>go</button></form>"
    click("a form sends it as a link does", own + "/j", form % "get", "whole")
    click("a POST names the origin", other + "/k", form % "post", "origin", origin=own)
    click("but not where no referrer goes", own + "/l", form % "post", None, policy="no-referrer", origin="null")
    click("a form with rel=noreferrer", own + "/m", (form % "post").replace("<form", "<form rel=noreferrer"), None, origin="null")

    start = click("a redirect elsewhere is asked with less", address(own, "/r", to=other + "/n"), link, "whole", shown=own + "/")
    check(came("/n") == (own + "/", None), "  than the first request", came("/n"))
    click("a redirect that changes the policy counts", address(own, "/s", to=own + "/o", policy="no-referrer"), link, "whole", shown="")
    check(came("/o") == (None, None), "  for the next request", came("/o"))

    start = click("a document is loaded again", own + "/p", link, "whole")
    for method in ["reload", "back", "forward"]:
        flint.ask(method)
        if method != "back":
            check(came("/p") == (start, None), f"by {method} with the referrer it had", came("/p"))
    check(came("/start") == (None, None), "and one of the caller's by back with none", came("/start"))


def metas(page, other):
    """When the policy of a meta element begins: with what follows it in the same markup, and in what a script inserts at once, after the scripts
    before it."""
    start = address(page.origin, "/start", page="<!doctype html><meta name=referrer content=no-referrer><img src=/parsed-image><script src=/parsed-script></script>")
    page.flint.ask("navigate", url=start)
    seen = [came(path) for path in ["/parsed-image", "/parsed-script"]]
    check(seen == [(None, None)] * 2, "a meta element's policy holds for the rest of its markup", seen)
    start = address(page.origin, "/start", page="<!doctype html><title>x</title>")
    page.flint.ask("navigate", url=start)
    page.run("""async () => { const all = new DocumentFragment(), make = (name, set) => all.append(Object.assign(document.createElement(name), set)); window.asked = [];
        make('script', { textContent: "asked.push(fetch('/before'))" }); make('meta', { name: 'referrer', content: 'no-referrer' }); make('script', { textContent: "asked.push(fetch('/after'))" });
        document.head.append(all); await Promise.all(asked); }""")
    seen = [came(path) for path in ["/before", "/after"]]
    check(seen == [(start, None), (None, None)], "one that a script inserts with scripts around it holds for those after it", seen)


def main():
    servers = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) for _ in range(2)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    own, other = [f"http://127.0.0.1:{server.server_port}" for server in servers]
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher_of(sys.argv[1]), [own, other], folder)
        for part in [referrers, metas]:
            try:
                part(Page(flint, own), other)
            except (AssertionError, KeyError, TypeError, ValueError) as error:
                check(False, f"{part.__name__} went to its end", repr(error))
        check(flint.close() == 0, "flint ends with 0")
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
