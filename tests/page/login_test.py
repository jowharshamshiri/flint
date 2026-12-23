"""Signing in to a site and staying signed in, through `flint run` (docs/specification.md T05).

    login_test.py FLINT

The site is served by this driver on loopback. Its form is checked by script and by its own constraints, a sign-in is a POST
that sets an HttpOnly cookie for one path and redirects there, and the account's page is only for who has the cookie. FLINT is
the launcher of a flint_runtime folder.
"""

import http.cookies
import http.server
import os
import sys
import tempfile
import threading
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402
from input_test import Page  # noqa: E402

LOGIN = """<!doctype html><title>Sign in</title><h1>Sign in</h1>
<form id=form method=post action=/login>
<label for=mail>E-mail</label> <input id=mail name=mail type=email required>
<label>Password <input id=pass name=pass type=password required minlength=6></label>
<input type=hidden name=token value="t&1">
<input id=trap name=trap style="display:none"><input id=old name=old value=x disabled>
<label id=terms>I agree <input type=checkbox id=agree name=agree value=yes></label>
<button id=go disabled>Sign in</button></form><p id=said></p>
<script>
const $ = id => document.getElementById(id);
window.seen = [];
for (const type of ['keydown', 'input', 'change', 'focusin', 'invalid', 'submit'])
  document.addEventListener(type, e => { if (type != 'keydown' || e.key.length > 1) seen.push(type + ' ' + (e.key || e.target.id)); }, true);
$('agree').addEventListener('change', e => { $('go').disabled = !e.target.checked; });
$('pass').addEventListener('beforeinput', e => { if (e.data && e.data.includes(' ')) e.preventDefault(); });
$('form').addEventListener('submit', e => {
  if ($('mail').value.endsWith('@example.org')) return;
  e.preventDefault();
  $('said').textContent = 'Only for example.org';
});
sessionStorage.setItem('visits', +(sessionStorage.getItem('visits') || 0) + 1);
</script>"""
ACCOUNT = """<!doctype html><title>Account</title><h1 id=hello>Welcome, %s</h1><a id=out href=/logout>Sign out</a>
<script>localStorage.setItem('last', %r);</script>"""
SENT = []


class Handler(http.server.BaseHTTPRequestHandler):
    def answer(self, status, body, *headers):
        data = body.encode()
        self.send_response(status)
        for name, value in headers + (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data)))):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def cookies(self):
        jar = http.cookies.SimpleCookie(self.headers.get("Cookie", ""))
        return {name: cookie.value for name, cookie in jar.items()}

    def do_GET(self):
        if self.path == "/favicon.ico":
            return self.answer(404, "")
        cookies = self.cookies()
        SENT.append(("GET", self.path, cookies))
        if self.path == "/login":
            return self.answer(200, LOGIN, ("Set-Cookie", "seen=1; SameSite=Lax"))
        if self.path == "/account/" and cookies.get("session") == "s3":
            return self.answer(200, ACCOUNT % ("Ada", "Ada"))
        if self.path == "/account/":
            return self.answer(302, "", ("Location", "/login"))
        if self.path == "/logout":
            return self.answer(302, "", ("Set-Cookie", "session=; Path=/account; Max-Age=0"), ("Location", "/account/"))
        return self.answer(404, "none")

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        SENT.append(("POST", self.path, self.cookies(), body))
        fields = dict(urllib.parse.parse_qsl(body))
        if fields.get("pass") != "secret":
            return self.answer(403, "<!doctype html><p id=no>Wrong")
        return self.answer(303, "", ("Set-Cookie", "session=s3; HttpOnly; Path=/account; SameSite=Strict"), ("Location", "/account/"))

    def log_message(self, *args):
        pass


def sign_in(page):
    flint = page.flint
    arrived = flint.ask("navigate", url=page.origin + "/account/")
    check(arrived["url"] == page.origin + "/login", "a page for who is signed in sends others to the form", arrived)
    for selector, why in [("#go", "disabled"), ("#old", "disabled"), ("#trap", "hidden")]:
        check(page.click(selector) == "NOT_INTERACTABLE", f"{selector} is {why}: NOT_INTERACTABLE")

    # By keyboard alone: Tab reaches what takes the focus, and no other.
    order = []
    for _ in range(3):
        flint.ask("key", key="Tab")
        order.append(page.run("() => document.activeElement.id"))
    check(order == ["mail", "pass", "agree"], "Tab goes past what is hidden or disabled", order)
    flint.ask("key", key="Shift+Tab")
    flint.ask("type", text="sec")
    flint.ask("type", text="r e t")
    page.same("() => $('pass').value", "sec", "text whose beforeinput is canceled is left out")
    flint.ask("key", key="Enter")
    check(SENT[-1][:2] == ("GET", "/login"), "Enter does not submit by a button that is disabled", SENT[-1])

    page.click("#terms")
    page.same("() => [$('agree').checked, $('go').disabled]", [True, False], "the label checks its box, and script enables the button")
    page.run("() => { seen.length = 0; }")
    page.click("#go")
    page.same("() => [seen.filter(s => !s.startsWith('focusin')), document.activeElement.id]", [["invalid mail", "invalid pass"], "mail"],
              "a form that is not valid tells its fields, and shows the first")
    flint.ask("type", text="ada@example.com")
    page.click("#pass")
    flint.ask("key", key="End")
    flint.ask("type", text="ret")
    page.run("() => { seen.length = 0; }")
    flint.ask("key", key="Enter")
    page.same("() => [seen, $('said').textContent]", [["keydown Enter", "change pass", "submit form"], "Only for example.org"],
              "Enter submits a valid form, whose script stops it")
    check(SENT[-1][0] == "GET" and page.url() == "/login", "and nothing is sent", SENT[-1])

    page.click("#mail")
    flint.ask("key", key="End")
    for _ in range(3):
        flint.ask("key", key="Backspace")
    flint.ask("type", text="org")
    SENT.clear()
    check(flint.ask("key", key="Enter") == {}, "Enter submits it")
    check(SENT == [("POST", "/login", {"seen": "1"}, "mail=ada%40example.org&pass=secret&token=t%261&trap=&agree=yes"),
                   ("GET", "/account/", {"seen": "1", "session": "s3"})],
          "the form is sent once, and its answer's cookie goes to where that sends the browser", SENT)
    check(page.url() == "/account/" and flint.ask("text", node=page.node("#hello")) == {"text": "Welcome, Ada"}, "who signs in is welcome", page.url())
    page.same("() => [document.cookie, sessionStorage.getItem('visits'), localStorage.getItem('last')]", ["seen=1", "1", "Ada"],
              "script sees no HttpOnly cookie, and what it stored is there")


def stay(page, launcher, origin):
    """What a snapshot keeps goes on in another instance, and only there."""
    snapshot = page.flint.ask("exportState")["snapshot"]
    with tempfile.TemporaryDirectory() as folder:
        other = Page(Flint(launcher, [origin], folder), origin)
        other.flint.ask("navigate", url=origin + "/account/")
        check(other.url() == "/login", "another instance is not signed in", other.url())
        other.same("() => [localStorage.length, sessionStorage.getItem('visits')]", [0, "1"], "and has its own storage")
        check(other.flint.close() == 0, "it ends with 0")
        other = Page(Flint(launcher, [origin], folder), origin)
        check(other.flint.ask("importState", snapshot=snapshot) == {}, "the snapshot is imported")
        check(other.flint.ask("exportState") == {"snapshot": snapshot}, "and exported as it was")
        other.flint.ask("navigate", url=origin + "/account/")
        check(other.url() == "/account/", "an instance with the snapshot is signed in", other.url())
        other.same("() => [localStorage.getItem('last'), sessionStorage.length]", ["Ada", 0], "with localStorage and no sessionStorage")
        other.click("#out")
        check(other.url() == "/login" and SENT[-2][:2] == ("GET", "/account/") and "session" not in SENT[-2][2], "signing out takes the cookie away", SENT[-3:])
        other.same("() => sessionStorage.getItem('visits')", "1", "a session's storage begins anew")
        check(other.flint.close() == 0, "it ends with 0")
    check(page.flint.ask("reload")["url"] == origin + "/account/", "the first instance stays signed in")


def main():
    launcher = launcher_of(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    with tempfile.TemporaryDirectory() as folder:
        page = Page(Flint(launcher, [origin], folder), origin)
        sign_in(page)
        stay(page, launcher, origin)
        check(page.flint.close() == 0, "flint ends with 0")
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
