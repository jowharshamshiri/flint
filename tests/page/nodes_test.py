"""What follows from a change to a page's tree, through `flint run` (DOM §4.2 and §4.3, HTML §4.9, §4.10.17.3, §6.6 and §8.1.7.3).

    nodes_test.py FLINT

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
from input_test import Page  # noqa: E402

START = "<!doctype html><script>const $ = id => document.getElementById(id);</script>"
PAGES = {
    "/names": START + "<div id=all></div>",
    "/observers": START + "<div id=d></div>",
    "/focus": START + "<input id=a><input id=b><fieldset id=set><input id=c></fieldset><p id=p tabindex=0>p</p><div id=box><input id=d></div>",
    "/owners": START + "<form id=f><input id=i><p id=p><input id=j></p></form><form id=g></form><input id=k form=g><div id=out></div>",
    "/tables": START + """<table id=t><tfoot><tr id=foot><td>f</tfoot><tr id=one><td>1<th>2<tbody><tr id=two><td>3</tbody><thead><tr id=head><td>h</thead></table>
<table id=e></table><div id=out></div>""",
    "/blocked": START + """<script>window.seen = []; requestAnimationFrame(() => seen.push('frame ' + getComputedStyle(document.documentElement).color));</script>
<link rel=stylesheet href=/slow.css onload="seen.push('sheet')"><body>text""",
    "/custom": START + """<x-count id=before start=3></x-count><script>
class Count extends HTMLElement {
  static observedAttributes = ["start"];
  connectedCallback() { this.innerHTML = "<button>" + this.getAttribute("start") + "</button>"; this.onclick = () => this.setAttribute("start", +this.getAttribute("start") + 1); }
  attributeChangedCallback(name, old, now) { if (this.firstChild) this.firstChild.textContent = now; }
}
customElements.define("x-count", Count);
</script><x-count id=after start=7></x-count>""",
    "/opens": START + """<script>window.heard = [];
customElements.define("x-more", class extends HTMLDetailsElement { static observedAttributes = ["open"];
  attributeChangedCallback(name, old, now) { heard.push([old, now]); Promise.resolve().then(() => heard.push("then")); } }, { extends: "details" });
addEventListener("toggle", () => heard.push("toggle"), true);</script><details is=x-more id=d><summary id=s>more</summary>text</details>""",
    "/slow.css": ":root { color: rgb(1, 2, 3) }",
}
SLOW = 0.4


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path, "").encode()
        if self.path == "/slow.css":
            time.sleep(SLOW)
        self.send_response(200)
        self.send_header("Content-Type", "text/css" if self.path.endswith(".css") else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def names(page):
    page.flint.ask("navigate", url=page.origin + "/names")
    # Looking through the tree for each would take minutes; the command's own limit is 5 s.
    page.same("""() => { const all = $('all'); for (let i = 0; i < 20000; i++) { const e = document.createElement('i'); e.id = 'n' + i; all.append(e); if ($('n' + i) !== e) return i; }
        return [all.childNodes.length, $('n0') === all.firstChild, $('n19999') === all.lastChild]; }""", [20000, True, True], "20000 elements get an id and a place, and each is found")
    page.same("""() => { const all = $('all'); all.lastChild.id = 'n5'; const first = $('n5') === all.childNodes[5]; all.prepend(all.lastChild); const moved = $('n5') === all.firstChild;
        all.firstChild.remove(); const back = $('n5') === all.childNodes[5]; $('n5').id = 'other'; return [first, moved, back, $('n5'), $('n19999')]; }""",
              [True, True, True, None, None], "of two with an id the first in the tree is found, wherever they move")


def observers(page):
    page.flint.ask("navigate", url=page.origin + "/observers")
    page.same("""async () => { const d = $('d'), seen = []; let again = true;
        new MutationObserver(r => { seen.push('A' + r.length); if (again) { again = false; d.append('x'); } }).observe(d, { childList: true });
        new MutationObserver(r => seen.push('B' + r.length)).observe(d, { childList: true });
        d.append('a'); d.append('b'); Promise.resolve().then(() => seen.push('promise'));
        await new Promise(r => setTimeout(r)); return seen; }""", ["A2", "B3", "promise", "A1"], "observers are told in one microtask, and of what one of them does in the next")


def listeners(page):
    page.flint.ask("navigate", url=page.origin + "/observers")
    page.same("""() => [window, document, document.body, new EventTarget, performance, $('d')].map(target => { target.addEventListener('wheel', e => e.preventDefault());
        const e = new Event('wheel', { cancelable: true }); target.dispatchEvent(e); return e.defaultPrevented; })""", [False, False, False, True, True, True],
              "a wheel listener is passive by default on a window and its document alone")
    page.same("""() => ['text/HTML', 'application/xhtml+xml', 'text/xml'].map(encoding => { const e = document.createElementNS('http://www.w3.org/1998/Math/MathML', 'annotation-xml');
        e.setAttribute('encoding', encoding); e.innerHTML = '<style><img></style>'; return e.childNodes.length; })""", [1, 1, 2], "and markup set in an annotation-xml is HTML by its encoding")


def focus(page):
    page.flint.ask("navigate", url=page.origin + "/focus")
    after = "async () => { const frame = () => new Promise(r => requestAnimationFrame(() => setTimeout(r))); const at = () => document.activeElement.id || document.activeElement.localName; %s }"
    page.same(after % "$('a').focus(); const had = at(); $('a').disabled = true; await frame(); return [had, at()];", ["a", "body"], "a control that is disabled loses the focus with the next frame")
    page.same(after % "$('b').focus(); $('b').style.display = 'none'; await frame(); return at();", "body", "as one that is not rendered any more")
    page.same("() => { const p = $('p'), seen = []; p.style.display = 'contents'; for (const [around, sight] of [['', ''], ['none', ''], ['', 'hidden']]) { "
              "document.body.style.display = around; p.style.visibility = sight; p.focus(); seen.push(document.activeElement === p); p.blur(); } "
              "document.body.style.display = p.style.cssText = ''; return seen; }", [True, False, False], "display: contents leaves an element focusable where its children are rendered")
    page.same(after % "$('c').focus(); $('set').disabled = true; await frame(); return at();", "body", "and one in a field set that is disabled")
    page.same(after % "$('p').focus(); const had = at(); $('p').removeAttribute('tabindex'); await frame(); return [had, at()];", ["p", "body"], "and what no tabindex makes focusable")
    page.same(after % "$('d').focus(); $('box').remove(); return at();", "body", "what is removed loses it at once")


def owners(page):
    page.flint.ask("navigate", url=page.origin + "/owners")
    page.same("() => ['i', 'j', 'k'].map(id => $(id).form.id)", ["f", "f", "g"], "a control's form is that around it, or the one it names")
    page.same("() => { $('g').append($('i')); return [$('i').form.id, $('f').length, $('g').length]; }", ["g", 1, 2], "moved to another form it is that one's")
    page.same("() => { $('out').append($('p')); return [$('j').form, $('f').length]; }", [None, 0], "and moved out of its form with what is around it, none's")
    page.same("() => { $('f').moveBefore($('k'), null); const named = $('k').form.id; $('k').removeAttribute('form'); return [named, $('k').form.id]; }", ["g", "f"],
              "one that names its form keeps it through a move, until it names none")


def tables(page):
    page.flint.ask("navigate", url=page.origin + "/tables")
    page.same("() => [[...$('t').rows].map(r => r.id), $('t').tBodies.length, $('t').tHead.rows[0].id, $('t').tFoot.rows.length, $('t').rows === $('t').rows]",
              [["head", "one", "two", "foot"], 2, "head", 1, True], "a table has its head's rows, its bodies' and its foot's")
    page.same("() => [$('two').rowIndex, $('two').sectionRowIndex, $('one').cells.length, $('one').cells[1].cellIndex, document.createElement('tr').rowIndex, document.createElement('td').cellIndex]",
              [2, 0, 2, 1, -1, -1], "a row and a cell know their places")
    page.same("""() => { const e = $('e'), a = e.insertRow(), b = e.insertRow(0), c = e.insertRow(-1); a.insertCell().textContent = 'x'; a.insertCell(0);
        return [[...e.rows].indexOf(b), [...e.rows].indexOf(a), [...e.rows].indexOf(c), e.tBodies.length, a.cells[1].textContent, a.innerHTML]; }""",
              [0, 1, 2, 1, "x", "<td></td><td>x</td>"], "rows and cells are inserted where they are asked for")
    page.same("""() => { const e = $('e'); e.createTFoot(); e.createTHead(); e.createCaption(); e.createCaption(); e.createTBody(); const all = [...e.children].map(c => c.localName);
        e.deleteTHead(); e.deleteRow(-1); e.tFoot = null; e.caption = null; return [all, [...e.children].map(c => c.localName), e.rows.length]; }""",
              [["caption", "thead", "tbody", "tbody", "tfoot"], ["tbody", "tbody"], 2], "the parts of a table are made where they go, and deleted")
    page.same("""() => [() => $('e').insertRow(3), () => $('e').deleteRow(2), () => $('one').insertCell(-2), () => { $('e').tHead = $('t').tFoot; }, () => { $('e').tHead = $('out'); }, () => $('e').rows[0].deleteCell(9)]
        .map(f => { try { f(); return 'none'; } catch (error) { return error.name; } })""",
              ["IndexSizeError", "IndexSizeError", "IndexSizeError", "HierarchyRequestError", "TypeError", "IndexSizeError"], "and what cannot be is refused")


def blocked(page):
    began = time.monotonic()
    page.flint.ask("navigate", url=page.origin + "/blocked")
    page.same("async () => { while (seen.length < 2) await new Promise(r => setTimeout(r, 10)); return seen; }", ["sheet", "frame rgb(1, 2, 3)"],
              "no frame comes before a style sheet of the head has")
    check(time.monotonic() - began >= SLOW, "  though it takes its time")


def customs(page):
    """Elements that a script of the page defines, before and after it, as they are clicked."""
    page.flint.ask("navigate", url=page.origin + "/custom")
    page.same("() => [$('before').textContent, $('after').textContent, $('before') instanceof customElements.get('x-count')]", ["3", "7", True], "a custom element fills itself, in the markup before its definition and after it")
    page.click("#before button")
    page.click("#after button")
    page.click("#after button")
    page.same("() => [$('before').textContent, $('after').textContent]", ["4", "9"], "and hears of the attribute that a click of it set")
    # What a user does without a script of the page is heard of too, before the page's next task.
    page.flint.ask("navigate", url=page.origin + "/opens")
    page.click("#s")
    page.same("() => heard.splice(0).slice(0, 2)", [[None, ""], "then"], "one that is opened by a click hears of it")
    page.run("() => { $('s').focus(); }")
    page.flint.ask("input", events=[{"type": "keyDown", "key": "Enter", "code": "Enter"}, {"type": "keyUp", "key": "Enter", "code": "Enter"}])
    page.same("() => [heard.filter(Array.isArray)[0], $('d').open]", [["", None], False], "and closed by a key")


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher_of(sys.argv[1]), [origin], folder)
        for part in [names, observers, listeners, focus, owners, tables, blocked, customs]:
            try:
                part(Page(flint, origin))
            except (AssertionError, KeyError, TypeError, ValueError) as error:
                check(False, f"{part.__name__} went to its end", repr(error))
        check(flint.close() == 0, "flint ends with 0")
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
