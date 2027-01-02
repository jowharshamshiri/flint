"""Frames of the page's own origin, through `flint run` (docs/specification.md §2, F14; HTML §4.8.5, §7.3, §7.4).

    frames_test.py FLINT [PART...]

The pages are served by this driver on two ports of loopback, which are two origins that the session may both reach: a document of
the second is blocked in a frame because of its origin, not for want of permission. FLINT is the launcher of a flint_runtime folder.
"""

import base64
import http.server
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402
from images_test import pixels  # noqa: E402

INNER = """<!doctype html><title>Inner</title><body style="margin: 0; background: #0f0"><p id=p>inner</p>
<script>window.v = 7; window.when = [parent === top, self !== top, frameElement && frameElement.id, parent.document.title];</script>"""
CHECKED = """<!doctype html><body><p>p</p><script src=/set.js onerror="window.refused = 1"></script><script src=/set.js crossorigin integrity="sha256-S08IWVHCQvwap1dkD3sv3b8WFFTmzhiHJlg4J0L/vV4="></script>
<script src=/set.js integrity="sha256-S08IWVHCQvwap1dkD3sv3b8WFFTmzhiHJlg4J0L/vV4=" onerror="refused++"></script><link rel=stylesheet href=/set.css onerror="refused++">"""
PAGES = {
    "/": """<!doctype html><title>Outer</title><body style="margin: 0"><script>window.loads = []; window.seen = [];</script>
<iframe id=a name=an src="/inner" width=200 height=100 onload="loads.push('a')" style="border: 0; display: block"></iframe>
<iframe id=b srcdoc="<b>doc</b><script>window.base = document.baseURI</script>" onload="loads.push('b')"></iframe>
<iframe id=c onload="loads.push('c')"></iframe>
<script>loads.push('script'); addEventListener('load', () => loads.push('window')); const $ = id => document.getElementById(id);</script>""",
    "/inner": INNER,
    "/one": "<!doctype html><title>one</title><script>onpopstate = e => top.seen.push(['pop', e.state]);"
            " onhashchange = () => top.seen.push('hash');</script>one",
    "/two": "<!doctype html><title>two</title>two",
    "/history": "<!doctype html><title>History</title><iframe id=f src=/one></iframe><script>window.seen = [];"
                " const f = document.getElementById('f');</script>",
    "/input": """<!doctype html><title>Input</title><body style="margin: 0"><input id=before><iframe id=f src="/field"
 style="position: absolute; left: 100px; top: 50px; width: 300px; height: 100px; border: 10px solid red"></iframe><input id=after>""",
    "/field": """<!doctype html><body style="margin: 0"><button id=button style="position: absolute; left: 100px; top: 0; width: 100px;
 height: 100px">b</button><input id=text style="position: absolute; left: 0; top: 0; width: 50px"><script>window.got = [];
for (const type of ['click', 'keydown', 'input']) addEventListener(type, e => got.push([type, e.target.id, e.clientX, e.view === window]));</script>""",
    "/typed": """<!doctype html><title>Typed</title><body style="margin: 0"><iframe id=f src="/only"
 style="position: absolute; left: 0; top: 0; width: 200px; height: 100px; border: 0"></iframe>""",
    "/only": """<!doctype html><body style="margin: 0"><textarea id=text style="width: 200px; height: 100px; border: 0"></textarea>""",
    "/steps": "<!doctype html><title>Steps</title><script>window.before = history.length;</script><iframe id=f></iframe>",
    "/links": "<!doctype html><title>links</title><a id=l href=/two>x</a><script>onload = () => l.click()</script>",
    "/moves": "<!doctype html><title>moves</title><script>onload = () => { location = '/two' }</script>",
    "/form": """<!doctype html><title>Form</title><meta http-equiv=Content-Security-Policy content="form-action 'self'"><script>window.said = []; addEventListener('securitypolicyviolation', e => said.push([e.effectiveDirective, e.blockedURI]))</script>
<iframe name=t id=f></iframe><form target=t method=post><input name=a value=b></form>""",
    "/self": "<!doctype html><title>Self</title><iframe id=f src=/self></iframe>",
    "/empty": "<!doctype html><title>Empty</title><body>",
    "/framed-out": INNER,
    "/checked": CHECKED,
    "/unchecked": CHECKED,
    "/late.js": "top.tell(new URL(document.currentScript.src).search, 'ran')",
    "/late.mjs": "top.tell(new URL(import.meta.url).search, 'ran')",
    "/late.css": "p { top: 8px }",
    "/set.js": "window.ran = (window.ran || 0) + 1;",
    "/set.css": "p { top: 7px }",
    "/ancestors": INNER,
    "/sandboxed": INNER,
    "/trusted": INNER,
    "/trusted-meta": "<!doctype html><meta http-equiv=Content-Security-Policy content=\"require-trusted-types-for 'script'\"><title>Inner</title><script>top.ran = 1</script>",
}
HEADERS = {
    "/framed-out": [("X-Frame-Options", "DENY")],
    "/keyed": [("Origin-Agent-Cluster", "?1;a=b")],
    "/not-keyed": [("Origin-Agent-Cluster", "?1, ?1")],
    "/sandboxed": [("Content-Security-Policy", "sandbox allow-scripts allow-same-origin")],
    "/trusted": [("Content-Security-Policy", "img-src *, trusted-types a")],
    "/ancestors": [("Content-Security-Policy", "frame-ancestors 'none'")],
    "/checked": [("Integrity-Policy", "blocked-destinations=(script style)")],
    "/unchecked": [("Integrity-Policy", "blocked-destinations=(script), sources=(other)")],
    "/policy": [("Content-Security-Policy", "frame-src 'none'; script-src 'unsafe-inline'")],
}
PAGES["/keyed"] = PAGES["/not-keyed"] = "<!doctype html><title>Keyed</title><iframe id=f src=/inner></iframe>"
PAGES["/policy"] = "<!doctype html><title>Policy</title><script>window.said = []; document.addEventListener('securitypolicyviolation', e =>" \
                   " said.push([e.effectiveDirective, e.blockedURI]))</script><iframe id=f src=/inner></iframe>"
SEEN = []


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.do_GET()

    def do_GET(self):
        SEEN.append((self.server.server_port, self.path, self.headers.get("Referer")))
        path = self.path.split("?")[0]
        if path == "/away":
            self.send_response(302)
            self.send_header("Location", self.path.split("?to=")[1])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path.startswith("/late"):
            time.sleep(0.4)
        body = PAGES.get(path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css"}.get(os.path.splitext(path)[1], "text/html; charset=utf-8"))
        for name, value in HEADERS.get(path, []):
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body or "")))
        self.end_headers()
        try:
            self.wfile.write((body or "").encode())
        except ConnectionError:
            pass  # A document that is gone asks no more.

    def log_message(self, *args):
        pass


class Page:
    def __init__(self, flint, origin, other):
        self.flint, self.origin, self.other = flint, origin, other

    def go(self, path):
        return self.flint.ask("navigate", url=self.origin + path)

    def run(self, source, *args):
        answer = self.flint.ask("evaluate", source=source, args=list(args))
        return answer["value"] if isinstance(answer, dict) else answer

    def same(self, source, wanted, what):
        seen = self.run(source)
        check(seen == wanted, what, seen)

    def later(self, source, wanted, what):
        """As same, for what comes within a second."""
        seen = None
        for _ in range(50):
            seen = self.run(source)
            if seen == wanted:
                break
            time.sleep(0.02)
        check(seen == wanted, what, seen)

    def click(self, selector):
        return self.flint.ask("click", node=self.flint.ask("query", selector=selector)["node"])

    def frame(self, markup):
        """An empty page with this frame in it, once the frame has loaded."""
        self.go("/empty")
        return self.run("""html => new Promise(done => { const box = document.createElement('div'); box.innerHTML = html;
const f = box.firstChild; f.id = 'f'; f.onload = () => done('loaded'); document.body.append(box); setTimeout(() => done('nothing'), 1500); })""", markup)


def loading(page):
    page.go("/")
    page.same("() => [loads.indexOf('c') < loads.indexOf('script'), loads.at(-1), [...loads].sort()]",
              [True, "window", ["a", "b", "c", "script", "window"]], "an empty frame loads at once, and the page after its frames")
    page.same("() => $('a').contentWindow.when", [True, True, "a", "Outer"], "a frame's script runs in a window of its own, with the page around it")
    page.same("() => { const w = $('a').contentWindow; return [w.v, w.document.title, w.Array !== Array, w === frames[0], w === window.an, length,"
              " w.document.getElementById('p') instanceof w.HTMLElement, w.document.defaultView === w, w.location.pathname, w.innerWidth, w.innerHeight] }",
              [7, "Inner", True, True, True, 3, True, True, "/inner", 200, 100], "the page reaches the frame's window, its realm and its size")
    page.same("() => [$('b').contentDocument.URL, $('b').contentWindow.base === document.baseURI, $('b').contentWindow.origin === origin]",
              ["about:srcdoc", True, True], "a srcdoc document has the page's base URL and origin")
    page.same("""() => { const d = document.getElementById('b').contentDocument, b = d.createElement('base'); b.setAttribute('href', 'below');
        const read = [b.href === new URL('below', location).href]; d.head.append(b); read.push(d.baseURI === b.href); b.remove(); return read; }""",
              [True, True], "and its base element is resolved by that")
    page.same("() => { window.w = $('a').contentWindow; $('a').remove(); return [$ && w.closed, w.parent, w.top, length] }", [True, None, None, 2],
              "a frame that is taken away is closed")
    page.same("() => { let runs = 0; w.setTimeout(() => runs++, 0); return new Promise(r => setTimeout(() => r(runs), 50)) }", 0,
              "and nothing of it runs any more")
    page.go("/self")
    page.same("() => [f.contentDocument.URL, f.contentWindow.length]", ["about:blank", 0], "a page is not shown in itself")


def history(page):
    page.go("/history")
    before = page.run("() => history.length")
    page.run("() => new Promise(r => { f.onload = r; f.contentWindow.location = '/two' })")
    page.same("() => [f.contentDocument.title, history.length]", ["two", before + 1], "a frame's navigation is an entry of the page's history")
    generation = page.flint.ask("info")["generation"]
    page.flint.ask("back")
    page.later("() => f.contentDocument.title", "one", "going back shows what the frame did")
    check(page.flint.ask("info")["generation"] == generation, "and leaves the page's document")
    page.flint.ask("forward")
    page.later("() => f.contentDocument.title", "two", "and going forward what it did after")
    page.go("/history")
    page.run("() => { f.contentWindow.history.pushState('s', '', '?pushed'); f.contentWindow.location.hash = 'h' }")
    page.later("() => seen", [["pop", None], "hash"], "a frame's fragment changes within its document")
    page.run("() => { seen.length = 0; history.go(-2) }")
    page.later("() => [f.contentWindow.location.href.split('/').pop(), seen]", ["one", [["pop", None], "hash"]],
               "a frame's own entries are gone back over within its document")
    for path, more, what in [("/links", 1, "a link that a document follows as it loads leaves an entry behind"),
                             ("/moves", 0, "a location that is set then does not")]:
        page.go("/steps")
        page.run("path => { document.getElementById('f').src = path }", path)
        page.later("() => [document.getElementById('f').contentDocument.title, history.length - before]", ["two", more], what)


def times(page):
    """The time of a document begins once the one before it has let it come."""
    page.go("/history")
    page.same("""() => new Promise(done => { let ended; f.contentWindow.addEventListener('beforeunload', () => {
        const began = performance.now(); while (performance.now() < began + 300) {} ended = performance.timeOrigin + performance.now(); });
        f.onload = () => { const p = f.contentWindow.performance, [entry] = p.getEntriesByType('navigation');
            done([ended > 0, p.timeOrigin >= Math.floor(ended), entry.fetchStart < 300]) }; f.src = '/two' })""",
              [True, True, True], "a document's time begins after the beforeunload of the one that its frame had")


def painting(page):
    page.go("/")
    shot = page.flint.ask("screenshot")
    rows = pixels(base64.b64decode(shot["base64"]))
    at = lambda x, y: tuple(rows[y][x * 4:x * 4 + 3])  # noqa: E731
    check(at(150, 80) == (0, 255, 0), "a frame's document is drawn in its box", at(150, 80))
    check(at(210, 80) == (255, 255, 255), "and not beside it", at(210, 80))
    page.run("() => { $('a').style.width = '400px' }")
    page.same("() => $('a').contentWindow.innerWidth", 400, "its viewport is its box's size as the page is")


def resizing(page):
    """A frame whose box has another size is told of it at the next frame, though nothing asks for a layout (HTML §8.1.7.3)."""
    page.flint.ask("navigate", url=page.origin + "/")
    seen = page.run("""async () => { document.body.style.display = 'none'; const f = document.createElement('iframe'); f.style.cssText = 'width: 100px; height: 80px; border: 0';
const loaded = new Promise(r => { f.onload = r; }); f.srcdoc = '<!doctype html><style>body { margin: 0 } div { width: 50vw; height: 50vh }</style><div></div>'; document.body.append(f); await loaded;
const size = () => { const r = f.contentDocument.querySelector('div').getBoundingClientRect(); return [r.width, r.height]; }, out = [];
const told = change => { const resized = new Promise(r => f.contentWindow.addEventListener('resize', () => r(true), { once: true })); change(); return Promise.race([resized, new Promise(r => setTimeout(() => r(false), 1000))]); };
out.push(await told(() => { document.body.style.display = ''; }), size()); out.push(await told(() => { f.style.width = '300px'; f.style.height = '200px'; }), size()); f.remove(); return out; }""")
    check(seen == [True, [50, 40], True, [150, 100]], "a frame that gets a box, or another size, gets a resize event and the size", seen)


def pointing(page):
    page.go("/input")
    check(page.click("#f") == {}, "a frame is clicked")
    page.same("() => f.contentWindow.got", [["click", "button", 150, True]], "the click is of what is there in its document")
    page.same("() => [document.activeElement.id, f.contentDocument.activeElement.id, document.hasFocus(), f.contentDocument.hasFocus()]",
              ["f", "button", True, True], "which has the focus, in the frame that has the page's")
    page.go("/typed")
    page.click("#f")
    check(page.flint.ask("type", text="hé") == {}, "text is typed into a frame's field")
    page.same("() => f.contentDocument.getElementById('text').value", "hé", "which has it")
    page.go("/input")
    page.run("() => before.focus()")
    order = []
    for _ in range(4):
        page.flint.ask("key", key="Tab")
        order.append(page.run("() => { const a = document.activeElement; return a.id === 'f' ? 'f ' + a.contentDocument.activeElement.id : a.id }"))
    check(order == ["f button", "f text", "after", "before"], "the Tab key goes through a frame's document in its place", order)


def focus(page):
    """The focus is in one document of the page, which the elements around it lead to, and its window is told (HTML §6.6.4)."""
    page.go("/empty")
    page.same("""async () => { const seen = window.seen = [], made = async (d, id) => { const f = d.createElement('iframe'); f.id = id; f.srcdoc = '<input id=' + id + 'in>';
            const loaded = new Promise(r => { f.onload = r; }); d.body.append(f); await loaded; return f; };
        document.body.innerHTML = '<input id=top>'; const f = window.f = await made(document, 'f'), g = await made(f.contentDocument, 'g'), h = await made(document, 'h');
        const input = f => f.contentDocument.querySelector('input'); window.ins = [document.getElementById('top'), input(f), input(g), input(h)];
        window.at = () => [document, f.contentDocument, g.contentDocument, h.contentDocument].map(d => d.activeElement === d.body ? '' : d.activeElement.id);
        for (const [n, w] of [['page', window], ['f', f.contentWindow], ['g', g.contentWindow], ['h', h.contentWindow]]) for (const t of ['focus', 'blur', 'focusin', 'focusout'])
            w.addEventListener(t, e => seen.push([t, e.target === w ? n : e.target.id, e.relatedTarget && e.relatedTarget.id, e.view === w, e.composed].join()), true);
        ins[0].focus(); seen.length = 0; ins[2].focus(); return [seen.splice(0), at()]; }""",
              [["blur,top,,true,true", "focusout,top,,true,true", "blur,page,,true,true", "focus,g,,true,true", "focus,gin,,true,true", "focusin,gin,,true,true"], ["f", "g", "gin", ""]],
              "the focus goes into a frame's document, and each frame around it holds it")
    page.same("() => { ins[3].focus(); return [seen.splice(0), at()]; }",
              [["blur,gin,,true,true", "focusout,gin,,true,true", "blur,g,,true,true", "focus,h,,true,true", "focus,hin,,true,true", "focusin,hin,,true,true"], ["h", "", "", "hin"]],
              "and from there into another's, where none that it left holds it")
    page.same("() => { ins[2].focus(); seen.length = 0; f.focus(); return [seen.splice(0), at()]; }", [[], ["f", "g", "gin", ""]], "a frame that holds it already keeps it where it is")
    page.same("() => { ins[2].addEventListener('blur', () => ins[3].focus(), { once: true }); ins[0].focus(); return at(); }", ["h", "", "", "hin"], "a listener that moves it has the last word")
    page.same("() => { ins[0].focus(); f.style.display = 'none'; ins[1].focus(); return at(); }", ["top", "", "", ""], "what is in a frame that is not shown takes none")
    page.same("""async () => { document.activeElement.blur(); const f = document.createElement('iframe'); f.sandbox = 'allow-same-origin'; f.srcdoc = '<input autofocus>';
        const loaded = new Promise(r => { f.onload = r; }); document.body.append(f); await loaded; for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame);
        return document.activeElement === document.body; }""", True, "and autofocus does nothing in a sandbox without scripts")


def referrers(page):
    def sent(markup, path):
        SEEN.clear()
        loaded = page.frame(markup)
        found = [referrer for _, at, referrer in SEEN if at.split("?")[0] == path]
        check(loaded == "loaded" and len(found) == 1, f"{markup} loads once", (loaded, found))
        return found[0] if found else None

    whole = page.origin + "/empty"
    check(sent("<iframe src=/inner>", "/inner") == whole, "a frame's request says which page it is in")
    page.same("() => f.contentDocument.referrer === location.href", True, "and its document says the same")
    check(sent("<iframe src=/inner referrerpolicy=no-referrer>", "/inner") is None, "a frame of no-referrer says nothing")
    page.same("() => f.contentDocument.referrer", "", "nor does its document")
    check(sent("<iframe src=/inner referrerpolicy=origin>", "/inner") == page.origin + "/", "one of origin says the origin alone")
    SEEN.clear()
    page.frame("<iframe srcdoc='<a id=l href=/two rel=noreferrer>x</a>'>")
    page.run("() => new Promise(r => { f.onload = r; f.contentDocument.getElementById('l').click() })")
    check([r for _, at, r in SEEN if at == "/two"] == [None], "a noreferrer link in a frame says nothing", SEEN)
    page.frame("<iframe srcdoc='<a id=l href=/two>x</a>'>")
    SEEN.clear()
    page.run("() => new Promise(r => { f.onload = r; f.contentDocument.getElementById('l').click() })")
    check([r for _, at, r in SEEN if at == "/two"] == [whole], "a link in a srcdoc document says the page around it", SEEN)


def blocked(page):
    def refused(markup, what, asked=None):
        SEEN.clear()
        loaded = page.frame(markup)
        page.same("() => [f.contentDocument, f.contentWindow !== null, document.title]", [None, True, "Empty"], what)
        check(loaded == "loaded", f"{what}: its load event fires", loaded)
        if asked is not None:
            check(not any(port == asked for port, _, _ in SEEN), f"{what}: it is not asked for", SEEN)

    refused(f"<iframe src='{page.other}/inner'>", "a frame of another origin shows nothing", int(page.other.rsplit(":", 1)[1]))
    refused(f"<iframe src='/away?to={page.other}/inner'>", "nor does one that is sent to another origin")
    refused("<iframe sandbox src=/inner>", "nor one whose sandbox gives it an origin of its own")
    refused("<iframe src='data:text/html,x'>", "nor a data: URL's document")
    refused("<iframe src=/framed-out>", "nor a document that X-Frame-Options keeps out")
    refused("<iframe src=/ancestors>", "nor one that frame-ancestors keeps out")
    def console():
        return [entry["message"] for entry in page.flint.ask("console")["entries"]]
    for path, what in [("/sandboxed", "sandbox"), ("/trusted", "trusted types"), ("/trusted-meta", "a meta element's trusted types")]:
        before = len(console())
        refused(f"<iframe src={path}>", f"nor one whose policy has {what}, which flint does not enforce")
        said = console()[before:]
        check(len(said) == 1 and said[0].startswith("UNSUPPORTED"), f"{what}: the console says UNSUPPORTED", said)
    page.same("() => window.ran", None, "and none of its scripts runs")
    check(page.frame("<iframe sandbox='allow-same-origin allow-scripts' src=/inner>") == "loaded", "a sandbox of the page's origin loads")
    page.same("() => f.contentWindow.v", 7, "and its scripts run where it allows them")
    check(page.frame("<iframe sandbox='allow-same-origin' src=/inner>") == "loaded", "one that allows no scripts loads")
    page.same("() => [f.contentDocument.title, f.contentWindow.v]", ["Inner", None], "and runs none")
    page.go("/policy")
    page.same("() => [f.contentDocument, said]", [None, [["frame-src", page.origin + "/inner"]]], "frame-src keeps a frame out, and says so")


def forms(page):
    page.go("/form")
    send = """to => new Promise(r => { const f = document.getElementById('f'), form = document.forms[0]; said.length = 0; f.onload = () => setTimeout(() => r([f.contentDocument && f.contentDocument.title, said]), 20); form.action = to; form.submit(); })"""
    away = f"/away?to={page.other}/inner"
    seen = page.run(send, away)
    check(seen == [None, [["form-action", page.origin + away]]], "a form that is redirected where form-action does not let it is blocked, and that is told", seen)
    seen = page.run(send, "/away?to=/inner")
    check(seen == ["Inner", []], "and one that is redirected where it does goes there", seen)
    page.go("/empty")
    seen = page.run("""async () => { document.body.innerHTML = '<iframe name=one></iframe><iframe name=two></iframe><form target=one action="/inner"><button></button></form>'; const [one, two] = document.querySelectorAll('iframe'), form = document.forms[0], seen = [];
        one.onload = () => seen.push('one'); two.onload = () => seen.push('two'); form.onclick = () => { form.submit(); form.target = 'two'; }; form.firstChild.click(); seen.push('clicked'); await new Promise(r => setTimeout(r, 300)); return [...seen, two.contentDocument.title]; }""")
    check(seen == ["clicked", "two", "Inner"], "a form that is submitted again before it went goes where the last says", seen)
    seen = page.run("""async () => { const f = document.createElement('iframe'); f.srcdoc = '<form action="about:blank"><input name=a><input type=checkbox name=b><button></button></form>'; const loaded = () => new Promise(r => { f.onload = r; });
        let done = loaded(); document.body.append(f); await done; const d = f.contentDocument, form = d.forms[0]; form.a.value = 'x'; form.b.checked = true; const seen = [...new FormData(form)];
        form.onreset = e => seen.push(e.constructor === f.contentWindow.Event); document.body.append(form); form.reset(); d.body.append(form); done = loaded(); form.lastChild.click(); await done; return [...seen, f.contentWindow.location.protocol]; }""")
    check(seen == [["a", "x"], ["b", "on"], True, "about:"], "a form of another document gives what its controls hold, an event of its own realm, and goes to an empty document", seen)


def domains(page):
    """document.domain and what windows of other origins let be seen (HTML §7.1.1, §7.2.1)."""
    name = "const nameOf = f => { try { return [f()]; } catch (e) { return e instanceof DOMException ? e.name : 'other ' + e; } };"
    page.frame("<iframe src=/inner></iframe>")
    page.same("() => { " + name + """ const w = f.contentWindow, d = f.contentDocument, l = w.location; w.eval('document.domain = document.domain');
        return [nameOf(() => w.v), nameOf(() => l.href), nameOf(() => l.reload()), nameOf(() => w.frameElement), nameOf(() => { w.v = 1; }), nameOf(() => delete w.v), nameOf(() => Object.defineProperty(w, 'v', {})), nameOf(() => w.addEventListener('x', null)), nameOf(() => EventTarget.prototype.addEventListener.call(w, 'x', null)),
            f.contentWindow === w, w === frames[0], w.parent === window, w.length, w.closed, w.location === l, f.contentDocument, d.title, w.then, nameOf(() => 'nothing' in w), 'then' in w,
            typeof w.postMessage, 'postMessage' in w, Object.getOwnPropertyDescriptor(w, 'postMessage').writable, nameOf(() => w.postMessage('x', '*')), nameOf(() => { w.postMessage = 1; })]; }""",
              ["SecurityError"] * 9 + [True, True, True, 0, False, True, None, "Inner", None, "SecurityError", True,
                                     "function", True, False, [None], "SecurityError"], "a frame that sets its domain is closed to the page, but for what is any origin's")
    page.same("() => { " + name + """ const w = f.contentWindow, l = w.location, d = Object.getOwnPropertyDescriptor(w, 'parent'); return [Object.getPrototypeOf(w), Object.getPrototypeOf(l), nameOf(() => Object.setPrototypeOf(w, {}).x), Reflect.setPrototypeOf(l, null), Object.isExtensible(w), Reflect.preventExtensions(l),
            Reflect.ownKeys(l).map(String), typeof d.get, d.set === undefined, d.enumerable, d.configurable, Object.getPrototypeOf(d.get) === Function.prototype, nameOf(() => l.assign)]; }""",
              [None, None, "other TypeError: Cannot set the prototype", True, True, False, ["href", "replace", "then", "Symbol(Symbol.toStringTag)", "Symbol(Symbol.hasInstance)", "Symbol(Symbol.isConcatSpreadable)"],
               "function", True, False, True, True, "SecurityError"], "and has no prototype and few properties")
    page.frame("<iframe src=/inner></iframe>")
    page.same("async () => { " + name + """ const w = f.contentWindow; w.eval(`onmessage = e => { const see = f => { try { return [f()]; } catch (x) { return x.name; } };
            e.source.postMessage([see(() => e.source.document), see(() => e.source === parent), e.data.a, e.data instanceof Object, e.origin === location.origin], '*'); }; document.domain = document.domain`);
        const back = new Promise(r => { onmessage = r; }); w.postMessage({ a: 1 }, location.origin); const e = await back; onmessage = null;
        return [e.data, nameOf(() => e.source.document), e.source === w]; }""",
              [["SecurityError", [True], 1, True, True], "SecurityError", True], "the two speak by messages, and neither gets at the other by what it hears")
    page.same("() => { const w = f.contentWindow; document.domain = document.domain; return [w.v, w.frameElement === f, f.contentDocument.title, w.location.pathname, w.eval('parent.document.title')]; }", [7, True, "Inner", "/inner", "Empty"],
              "until the page sets it too")
    page.same("() => new Promise(r => { f.onload = () => r([f.contentDocument, f.contentWindow === frames[0]]); f.contentWindow.location.href = '/two'; })", [None, True], "and a document that comes later has not set it")
    page.same("() => { " + name + " const g = document.body.appendChild(document.createElement('iframe')); const seen = [g.contentDocument.domain === document.domain, nameOf(() => g.contentWindow.document === g.contentDocument)]; g.remove(); return seen; }",
              [True, [True]], "an empty frame has the domain of the page that made it")
    page.same("() => { " + name + " return ['', 'test', '0.1', '1', 'x.' + document.domain].map(d => nameOf(() => { document.domain = d; })); }", ["SecurityError"] * 5, "a domain that does not cover the page's is refused, and an address has none above it")
    page.same("""async () => { const gone = []; for (let i = 0; i < 120; i++) { const g = document.createElement('iframe'); g.srcdoc = '<script>document.domain = document.domain</' + 'script>'; const h = document.createElement('iframe'); h.src = '/inner';
        await new Promise(r => { let n = 0; g.onload = h.onload = () => { if (++n === 2) r(); }; document.body.append(g, h); }); if (i % 40 === 0) gone.push(h.contentWindow); g.remove(); h.remove(); } return gone.map(w => { try { return w.v } catch (e) { return e.name } }); }""",
              ["SecurityError"] * 3, "frames that come and go take what stood before them along, and what is held stays closed")
    page.frame("<iframe sandbox='allow-same-origin allow-scripts' src=/inner>")
    page.same("() => { " + name + " return nameOf(() => f.contentWindow.eval('document.domain = document.domain')) }", "other SecurityError: The document's domain cannot be this", "a document in a sandbox sets none")
    for path, sees in [("/keyed", True), ("/not-keyed", False)]:
        page.go(path)
        page.same("() => { " + name + " document.domain = document.domain; return [nameOf(() => document.getElementById('f').contentWindow.v), nameOf(() => { document.domain = 'other.test'; })]; }", [[7] if sees else "SecurityError", "SecurityError"],
                  f"{path[1:]}: a domain that is set {'changes nothing in' if sees else 'counts without'} an agent cluster of the origin's own")
    page.frame(f"<iframe src='{page.other}/inner'>")
    page.same("() => { " + name + " const w = f.contentWindow; return [nameOf(() => w.document), nameOf(() => w.location.href), w.parent === window, w.closed]; }", ["SecurityError", "SecurityError", True, False], "the window of a document that is not shown is another origin's")
    page.same("() => { const w = f.contentWindow; f.remove(); return [w.closed, w.parent] }", [True, None], "and stays so when its frame is gone")


def cycles(page):
    """A location and a window may be their own prototypes' prototypes (ECMA-262 §10.1.2.1, HTML §7.2.3, §7.2.4)."""
    page.go("/empty")
    page.same("""() => { const seen = [], kept = [Object.getPrototypeOf(Location.prototype), Object.getPrototypeOf(EventTarget.prototype)], name = f => { try { return f(); } catch (e) { return e.name; } };
        Object.setPrototypeOf(Location.prototype, location); seen.push(Object.getPrototypeOf(Location.prototype) === location, location.pathname, name(() => location.nothing), name(() => 'nothing' in location), name(() => { Location.prototype.nothing = 1; }));
        Object.setPrototypeOf(Location.prototype, kept[0]); Object.setPrototypeOf(EventTarget.prototype, window); seen.push(Object.getPrototypeOf(EventTarget.prototype) === window); Object.setPrototypeOf(EventTarget.prototype, kept[1]);
        const a = {}, b = Object.create(a); seen.push(Reflect.setPrototypeOf(a, b), location.nothing === undefined); return seen; }""",
              [True, "/empty", "RangeError", "RangeError", "RangeError", True, False, True], "a cycle through a location or a window is let be, and a lookup along it ends")
    page.same("() => { const at = [1, 2, 3].map(n => { const f = document.createElement('iframe'); f.name = 'f' + n; document.body.append(f); return f; }); document.body.moveBefore(at[2], at[0]); const seen = [at.map((f, i) => frames[i] === f.contentWindow), document.querySelector('iframe').name];"
              " document.body.prepend(at[1]); return [...seen, [0, 1, 2].map(i => frames[i].name)]; }", [[True, True, True], "f3", ["f1", "f3", "f2"]], "a window's frames are in the order that they were inserted in, not moved")


def unrendered(page):
    """A frame that is not rendered gives no computed style (CSSOM §7.2)."""
    page.frame("<iframe srcdoc='<body><p>x</p><iframe srcdoc=y></iframe>'>")
    page.same("""() => { const w = f.contentWindow, p = w.document.querySelector('p'), deep = w.frames[0], seen = [], of = (from, e) => { const s = from.getComputedStyle(e); return [s.length > 0, s.color, s.item(0) !== '']; }, all = () => seen.push(of(window, p), of(w, p), of(window, deep.document.body)), live = getComputedStyle(p);
        all(); f.parentNode.style.display = 'none'; all(); seen.push(live.color); f.parentNode.style.display = ''; w.frameElement.contentDocument.querySelector('iframe').style.display = 'none'; seen.push(of(window, p)[0], of(window, deep.document.body)[0], live.color); return seen; }""",
              [[True, "rgb(0, 0, 0)", True]] * 3 + [[False, "", False]] * 3 + ["", True, False, "rgb(0, 0, 0)"], "a frame gives computed styles while it is rendered, and so are the frames around it")
    page.same("() => [Object.getPrototypeOf(CSS) === Object.prototype, Object.getPrototypeOf(Object.getPrototypeOf(console)) === Object.prototype]", [True, True], "CSS inherits from Object.prototype, and console from an object between")


def moved_scripts(page):
    """A script that is moved to another document runs in neither (HTML §4.12.1.1, "prepare the script element" and "execute the script element"): moved
    before it is prepared, its parser's document is not its own; moved after that and before it runs, the document that it was prepared in is not."""
    page.go("/empty")
    seen = page.run("""async () => { const told = {}, wait = ms => new Promise(r => setTimeout(r, ms)), done = [];
        window.tell = (which, what) => told[which].push(what);
        const once = async (type, external, when, to) => { const which = '?' + [type, external ? 'external' : 'inline', when, to].join('-'); told[which] = [];
            let into = document.implementation.createHTMLDocument('');
            if (to === 'frame') { const f = document.body.appendChild(document.createElement('iframe')); f.srcdoc = '<p>there'; await new Promise(r => { f.onload = r; }); into = f.contentDocument; }
            const move = from => into.body.append(from.getElementById('s')), says = `top.tell('${which}', `, kind = type === 'module' ? ' type=module' : '';
            const source = document.createElement('iframe'); source.move = move;
            source.srcdoc = `<!doctype html><body><link rel=stylesheet href="/late.css${which}"><div id=s>` + (when === 'before' ? '<script type=text/plain></script>' : '')
                + `<script${kind}${external ? ` src="/late.${type === 'module' ? 'mjs' : 'js'}${which}"` : ''} onload="${says}'load')" onerror="${says}'error')">${external ? '' : says + "'ran')"}</script></div>`;
            if (when === 'before') source.srcdoc = source.srcdoc.replace('<link', '<x').replace('<script type=text/plain></script>', '<script>frameElement.move(document)</script>');
            document.body.append(source); let there = null;
            // The parser stops at the script, which waits for the sheet: once the script is in the frame it has been prepared and has not run.
            if (when === 'before') await wait(150); else for (let i = 0; i < 1000 && !(there = source.contentDocument?.querySelector('#s > script')); i++) await wait(5);
            if (when === 'after') move(source.contentDocument);
            // What is left where it is runs, however late; what was moved gets as long as the others take, and runs never.
            if (when === 'never') for (let i = 0; i < 2000 && !told[which].includes(external ? 'load' : 'ran'); i++) await wait(5);
            await wait(900); told[which].push(when === 'never' ? !!there : into.getElementById('s') !== null); };
        for (const type of ['classic', 'module']) for (const external of [false, true]) { done.push(once(type, external, 'never', 'made')); for (const when of ['before', 'after']) for (const to of ['frame', 'made']) done.push(once(type, external, when, to)); }
        await Promise.all(done); return told; }""")
    check(isinstance(seen, dict) and len(seen) == 20, "each script was moved, or left", seen)
    for which, told in (seen if isinstance(seen, dict) else {}).items():
        _, place, when, _ = which[1:].split("-")
        wanted = ["ran", "load", True] if when == "never" and place == "external" else ["ran", True] if when == "never" else [True]
        check(told == wanted, f"a script {which[1:]} {'runs where it is' if when == 'never' else 'runs in neither document, and no event tells of it'}", told)


def policies(page):
    for path, wanted in [("/checked", [1, "auto", 3]), ("/unchecked", [3, "7px", 0])]:
        page.go(path)
        page.same("() => [window.ran, getComputedStyle(document.querySelector('p')).top, window.refused || 0]", wanted, f"{path[1:]}: a script and a sheet without integrity metadata are refused as Integrity-Policy says")
    page.go("/empty")
    page.same("""async () => { const f = document.body.appendChild(document.createElement('iframe')), of = f.contentWindow.history, next = () => new Promise(r => { f.onload = r; }); f.src = '/inner'; await next(); return [of === f.contentWindow.history, f.contentWindow.history === f.contentWindow.history]; }""",
              [False, True], "a document that takes the place of the empty one has a history of its own")
    page.same("""async () => { await new Promise(r => setTimeout(r, 20)); const f = document.body.appendChild(document.createElement('iframe')), next = () => new Promise(r => { f.onload = () => setTimeout(r); }); f.srcdoc = '<p>one'; await next(); f.contentWindow.location.href = '/inner'; await next();
        document.head.insertAdjacentHTML('beforeend', '<meta http-equiv=Content-Security-Policy content="img-src &#39;none&#39;">'); f.contentWindow.history.back(); await next(); let said = 0; const d = f.contentDocument; d.addEventListener('securitypolicyviolation', () => said++);
        const i = d.createElement('img'); await new Promise(r => { i.onload = i.onerror = r; i.src = '/inner'; }); await new Promise(r => setTimeout(r, 20)); return [d.body.textContent, said]; }""", ["one", 0],
              "a srcdoc document that the history comes back to has the policies that it had")


def targets(page):
    page.go("/empty")
    page.same("""async () => { document.body.insertAdjacentHTML('beforeend', '<base target=two><iframe name=one></iframe><iframe name=two></iframe><form action=/inner target=one><input name=n value=v><button formtarget=two>go</button></form><a href=/inner?a>a</a><a href=/inner?s target=_self></a>');
        const [one, two] = document.querySelectorAll('iframe'), form = document.querySelector('form'), at = () => [one, two].map(f => f.contentWindow.location.pathname + f.contentWindow.location.search), seen = [];
        const next = f => new Promise(r => f.addEventListener('load', r, { once: true }));
        let came = next(one); form.submit(); await came; seen.push(at()); came = next(two); form.querySelector('button').click(); await came; seen.push(at());
        came = next(two); document.querySelector('a').click(); await came; seen.push(at()); return [location.pathname, ...seen]; }""",
              ["/empty", ["/inner?n=v", "blank"], ["/inner?n=v", "/inner?n=v"], ["/inner?n=v", "/inner?a"]], "a form and a link go to the frame that their target names, or that of the first base")
    page.same("""async () => { const one = document.querySelector('iframe'), w = one.contentWindow; const inner = w.document.body.appendChild(w.document.createElement('iframe'));
        const next = f => new Promise(r => f.addEventListener('load', r, { once: true })); const a = inner.contentDocument.body.appendChild(inner.contentDocument.createElement('a')); a.href = '/inner?p';
        a.target = '_parent'; const came = next(one); a.click(); await came; return [one.contentWindow.location.search, frames.length]; }""", ["?p", 2], "and to the frame around it")
    page.run("() => { const d = document.querySelector('iframe').contentDocument, a = d.body.appendChild(d.createElement('a')); a.href = '/empty?top'; a.target = '_top'; a.click(); }")
    check(page.flint.ask("wait", selector="title", state="attached", timeoutMs=3000) is not None and page.flint.ask("info")["url"].endswith("/empty?top"), "  or to the page's place", page.flint.ask("info"))


def realms(page):
    page.go("/empty")
    page.same("""async () => { const f = document.body.appendChild(document.createElement('iframe')), w = f.contentWindow, heard = [];
        for (const [name, of] of [['page', window], ['frame', w]]) for (const type of ['unhandledrejection', 'rejectionhandled']) of.addEventListener(type, e => { heard.push(name + ' ' + type + ' ' + e.reason); e.preventDefault(); });
        const rest = () => new Promise(r => setTimeout(r, 20));
        const p = w.Promise.reject(1); Promise.reject(2); w.eval('Promise.reject(3)'); let no; new w.Promise((_, reject) => { no = reject; }); await rest(); no(4); await rest(); p.catch(() => {}); await rest();
        return heard; }""", ["frame unhandledrejection 1", "frame unhandledrejection 3", "page unhandledrejection 2", "frame unhandledrejection 4", "frame rejectionhandled 1"],
              "a rejection is the window's to hear of whose code rejected, or handled, the promise")
    page.same("""() => { const f = document.body.appendChild(document.createElement('iframe')), w = f.contentWindow, seen = [];
        for (const [name, of] of [['page', window], ['frame', w]]) of.addEventListener('error', e => { seen.push(name, e.error.constructor === of.TypeError); e.preventDefault(); });
        const { proxy, revoke } = w.Proxy.revocable(() => {}, {}); revoke(); const target = new EventTarget; target.addEventListener('x', proxy); target.dispatchEvent(new Event('x'));
        const walker = document.createTreeWalker(document.body, 1, proxy); try { walker.firstChild(); } catch (e) { seen.push(e.constructor === w.TypeError); } return seen; }""",
              ["frame", True, True], "what a callback of a frame's throws is of its realm, a revoked proxy's among it")


def sandbox(page):
    """What a frame's sandbox keeps from its document (HTML §7.1.5)."""
    made = """window.made = async (words, text, then, around = document) => { const f = around.createElement('iframe'); if (words !== null) f.setAttribute('sandbox', words); f.srcdoc = text;
        const loaded = new Promise(r => { f.onload = r; }); around.body.append(f); if (then) then(f); await loaded; return window.f = f; }; window.script = s => '<body><script>' + s + '<' + '/script>'"""

    def console():
        return [entry["message"] for entry in page.flint.ask("console")["entries"]]

    def said(run, *parts):
        before = len(console())
        value = run()
        new = console()[before:]
        return value, [any(part in message for message in new) for part in parts]

    def fresh():
        page.go("/empty")
        page.run("() => { " + made + "; window.secret = 1; window.reached = []; }")

    reach = "script(\"parent.reached.push(origin, parent.secret)\")"
    shown = "[f.contentDocument && f.contentDocument.URL, reached]"
    fresh()
    value, told = said(lambda: page.run("async () => { const f = await made('allow-scripts', " + reach + "); return " + shown + "; }"), "no allow-same-origin")
    check(value == [None, []] and told == [True], "a srcdoc whose sandbox allows scripts and not the page's origin is not shown, and the console says it", (value, told))
    page.same("""async () => { const f = document.createElement('iframe'); f.sandbox = 'allow-scripts'; document.body.append(f); const first = f.contentDocument, loaded = new Promise(r => { f.onload = r; });
        f.src = 'about:blank?x'; await loaded; return [first, f.contentDocument]; }""", [None, None], "nor is its first empty document, nor another empty one")
    page.same("""async () => { const f = document.createElement('iframe'); f.sandbox = 'allow-scripts'; document.body.append(f); f.src = 'javascript:parent.reached.push("url")'; await new Promise(r => setTimeout(r, 50));
        return [f.contentDocument, reached]; }""", [None, []], "no javascript: URL runs there")
    page.same("async () => { const f = await made('allow-scripts', '<iframe srcdoc=\"' + " + reach + ".replaceAll('\"', '&quot;').replace('parent.reached', 'top.reached') + '\"></iframe>'); return " + shown + "; }", [None, []],
              "nor is a frame in it")
    page.same("async () => { const f = await made('allow-scripts allow-same-origin', " + reach + "); return " + shown + "; }", ["about:srcdoc", [page.origin, 1]], "one that is allowed both goes on as the page's")
    for words, then, now in [("", "f.removeAttribute('sandbox')", "taken away"), ("", "f.sandbox = 'allow-scripts'", "set to more"), ("allow-scripts", "f.sandbox = 'allow-scripts allow-same-origin'", "set to all")]:
        page.same("async () => { reached.length = 0; const f = await made('" + words + "', " + reach + ", f => { " + then + "; }); return reached; }", [], f"a sandbox of '{words}' that is {now} after its frame set out holds for what comes")
    page.same("""async () => { const f = await made('allow-same-origin', '<body>'); f.sandbox = 'allow-same-origin allow-scripts'; const s = f.contentDocument.createElement('script'); s.text = 'top.reached.push(1)'; f.contentDocument.body.append(s);
        return reached; }""", [], "and what it is changed to gives the document that is there nothing")
    page.same("""async () => { const f = await made('allow-same-origin allow-scripts', '<body>'); const inner = await made(null, script("top.reached.push('in')"), null, f.contentDocument), out = [...reached]; reached.length = 0;
        const g = await made('allow-same-origin', '<body>'); await made(null, script("top.reached.push('in')"), null, g.contentDocument); return [out, reached]; }""", [["in"], []], "a frame in it has what is kept from it")

    # Who is sent elsewhere.
    both = "allow-scripts allow-same-origin"
    for what, words, code in [
        ("by its location", both, "try { top.location = '/inner?gone' } catch (e) { top.reached.push(e.name) }"),
        ("by location.replace", both, "try { parent.location.replace('/inner?gone') } catch (e) { top.reached.push(e.name) }"),
        ("by a timer that is the function itself", both, "setTimeout(top.location.assign.bind(top.location, '/inner?gone'))"),
        ("by its location's hash", both, "try { top.location.hash = 'gone' } catch (e) { top.reached.push(e.name) }"),
    ]:
        fresh()
        value, told = said(lambda: page.run("async code => { await made('" + words + "', script(code)); await new Promise(r => setTimeout(r, 60)); return [location.pathname + location.hash, reached]; }", code), "no allow-top-navigation")
        check(value is not None and value[0] == "/empty" and value[1] in ([], ["SecurityError"]) and told == [True], f"a frame in a sandbox does not send the page elsewhere {what}", (value, told))
    for target in ["_top", "_parent", "_blank"]:
        for markup in [f"<a href='/inner?gone' target={target}>x</a>", f"<form action=/inner target={target}><button>x</button></form>"]:
            fresh()
            page.run("async text => { await made('allow-same-origin allow-forms', text); f.contentDocument.querySelector('a, button').click(); await new Promise(r => setTimeout(r, 60)); }", markup)
            check(page.flint.ask("info")["url"] == page.origin + "/empty", f"nor does {markup}", page.flint.ask("info"))
    fresh()
    page.same("""async () => { const other = document.createElement('iframe'); other.name = 'beside'; document.body.append(other); await made('allow-same-origin', '<a href=/inner target=beside>x</a><a href=/inner target=within>y</a><iframe name=within></iframe>');
        const [a, b] = f.contentDocument.querySelectorAll('a'); a.click(); b.click(); const within = f.contentDocument.querySelector('iframe'); await new Promise(r => { within.onload = r; }); await new Promise(r => setTimeout(r, 60));
        return [other.contentWindow.location.href, within.contentWindow.location.pathname]; }""", ["about:blank", "/inner"], "it sends no frame beside it elsewhere, and does one in it")
    page.same("""async () => { const outer = await made(null, '<body>'), d = outer.contentDocument, g = d.createElement('iframe'); g.sandbox = '""" + both + """'; g.srcdoc = script("parent.location = '/inner'"); const went = new Promise(r => { outer.onload = r; }); d.body.append(g);
        await went; return outer.contentWindow.location.pathname; }""", "/inner", "a document around it that is not the page's own may be sent elsewhere, as the standard has it")
    fresh()
    page.run("async code => { made('" + both + " allow-top-navigation', script(code)); }", "top.location = '/inner?went'")
    check(page.flint.ask("wait", selector="title", state="attached", timeoutMs=3000) is not None and wait_url(page, "/inner?went"), "allow-top-navigation lets it", page.flint.ask("info"))

    for words, goes in [("", False), (" allow-top-navigation", True)]:
        fresh()
        value, told = said(lambda: page.run("async code => { history.pushState(1, '', '#second'); await made('" + both + words + "', script(code)); await new Promise(r => setTimeout(r, 80)); return location.hash; }", "history.back()"), "no allow-top-navigation")
        check(value == ("" if goes else "#second") and told == [not goes], f"a frame of '{both + words}' takes the page {'' if goes else 'no '}step back", (value, told))
    fresh()
    value = page.run("async code => { await made('" + both + "', script(code)); await new Promise(r => setTimeout(r, 80)); return [f.contentWindow.location.hash, f.contentWindow.seen]; }",
                     "onpopstate = () => { window.seen = location.hash + '.' }; onload = () => setTimeout(() => { location.hash = 'a'; location.hash = 'b'; setTimeout(() => history.back(), 10) })")
    check(value == ["#a", "#a."], "and one goes back itself", value)

    # What the user's deed allows.
    fresh()
    page.run("async () => { await made('allow-same-origin allow-top-navigation-by-user-activation', '<a id=l href=/inner?deed target=_top>x</a>'); f.contentDocument.getElementById('l').click(); await new Promise(r => setTimeout(r, 60)); }")
    check(page.flint.ask("info")["url"] == page.origin + "/empty", "allow-top-navigation-by-user-activation does not let script alone", page.flint.ask("info"))
    page.run("() => { f.contentDocument.getElementById('l').focus() }")
    page.flint.ask("key", key="Enter")
    check(wait_url(page, "/inner?deed"), "and does its user", page.flint.ask("info"))

    # Forms and dialogs.
    form = "<form action=/inner><button>x</button></form>"
    fresh()
    submits = "async words => { await made(words, '" + form + "'); const form = f.contentDocument.forms[0]; let heard = 0; form.onsubmit = () => { heard++; }; form.querySelector('button').click(); form.submit(); form.requestSubmit(); await new Promise(r => setTimeout(r, 100)); return [heard, f.contentWindow.location.href]; }"
    value, told = said(lambda: page.run(submits, "allow-same-origin"), "no allow-forms")
    check(value == [0, "about:srcdoc"] and told == [True], "without allow-forms a form is submitted by no button and no script", (value, told))
    value = page.run(submits, "allow-same-origin allow-forms")
    check(value is not None and value[0] >= 1 and value[1].startswith(page.origin + "/inner"), "and with it it is", value)
    value, told = said(lambda: page.run("async code => { await made('" + both + "', script(code)); return reached; }", "top.reached.push(alert('a'), confirm('b'), prompt('c'))"), "no allow-modals")
    check(value == [None, False, None] and told == [True], "without allow-modals a frame asks its user nothing", (value, told))
    _, told = said(lambda: page.run("async code => { await made('" + both + " allow-modals', script(code)); }", "alert('a')"), "no allow-modals")
    check(told == [False], "and with it it may", told)


def wait_url(page, ending):
    for _ in range(60):
        if page.flint.ask("info")["url"].endswith(ending):
            return True
        time.sleep(0.05)
    return False


def main():
    servers = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) for _ in range(2)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    origin, other = (f"http://127.0.0.1:{server.server_port}" for server in servers)
    for part in [loading, history, times, painting, resizing, pointing, focus, referrers, blocked, sandbox, forms, domains, cycles, unrendered, moved_scripts, policies, targets, realms]:
        if len(sys.argv) > 2 and part.__name__ not in sys.argv[2:]:
            continue
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launcher_of(sys.argv[1]), [origin, other], folder, 30000)
            try:
                part(Page(flint, origin, other))
            except (AssertionError, KeyError, TypeError, ValueError) as error:
                check(False, f"{part.__name__} went to its end", repr(error))
            check(flint.close() == 0, f"{part.__name__}: flint ends with 0")
    for server in servers:
        server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
