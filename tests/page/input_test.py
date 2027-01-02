"""click, key, focus and following links, through `flint run` (docs/specification.md §7, §8.2, F12, F15).

    input_test.py FLINT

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
from ends_test import children_of  # noqa: E402

# The paths that were asked for, in order.
ASKED = []
PAGES = {
    "/leaving": """<!doctype html><title>Leaving</title><a id=empty href="/empty">empty</a> <a id=download href="/download">download</a>
<a id=two href="/two">two</a><iframe id=frame src="/two"></iframe><script>window.kept = 1</script>""",
    "/download": "<!doctype html><title>Download</title>",
    "/clicks": """<!doctype html><title>Clicks</title><label id=l for=c>box</label><input type=checkbox id=c><button id=b>b</button><script>
const $ = id => document.getElementById(id), seen = [];
for (const id of ['l', 'c', 'b']) $(id).addEventListener('click', e => seen.push([id, e.pointerType, e.pointerId >= 0, e.isTrusted, e.detail, e instanceof PointerEvent]));
</script>""",
    "/": """<!doctype html><title>Input</title><style>
body { margin: 0 } #a { position: absolute; left: 10px; top: 10px; width: 100px; height: 30px }
#a:hover { color: #f00 } #a:focus { width: 120px } #link:focus-visible { color: rgb(1, 2, 3) }
#cover { position: absolute; left: 300px; top: 0; width: 100px; height: 100px } #under { position: absolute; left: 320px; top: 20px; width: 20px; height: 20px }
#far { position: absolute; left: 0; top: 3000px } #hidden { visibility: hidden } #none { display: none }
#details { position: absolute; left: 500px; top: 0 }
#veiled, #veil { position: absolute; left: 600px; top: 0; width: 100px; height: 100px } #veil { pointer-events: none }
#drawing { position: absolute; left: 700px; top: 0 } #disc:hover { fill: rgb(1, 2, 3) }
#knob { position: absolute; left: 0; top: 0; width: 10px; height: 10px; pointer-events: auto }
</style>
<div id=outer><div id=a tabindex=0>press <b id=inner>me</b></div></div><div id=under>u</div><div id=cover>c</div>
<p id=links style="padding-top: 200px"><a id=link href="/two">two</a> <a id=off href="/two">stopped</a> <a id=hash href="#far">far</a>
<a id=script href="javascript:window.ran = 1">run</a> <a id=denied href="https://not-allowed.example/">denied</a> <a id=plain>plain</a></p>
<span id=hidden>h</span><span id=none>n</span><button id=button disabled>no</button><div id=far tabindex=2>far away</div>
<details id=details><summary id=summary>sum</summary>inside</details><div id=empty></div>
<svg id=drawing width=100 height=100><rect id=square width=100 height=100 fill=silver /><circle id=disc cx=50 cy=50 r=20 /></svg>
<div id=veiled>v</div><div id=veil><i id=knob>k</i></div>
<script>window.seen = [];
const TYPES = ['pointerover', 'pointerenter', 'mouseover', 'mouseenter', 'pointermove', 'mousemove', 'pointerdown', 'mousedown', 'focus',
  'focusin', 'pointerup', 'mouseup', 'click', 'blur', 'focusout', 'pointerout', 'pointerleave', 'mouseout', 'mouseleave', 'keydown', 'keypress', 'keyup'];
const $ = id => document.getElementById(id);
for (const type of TYPES) $('a').addEventListener(type, e => seen.push(type));
$('off').addEventListener('click', e => e.preventDefault());
window.last = null; document.addEventListener('click', e => { last = e; });
</script>""",
    "/focusing": """<!doctype html><title>Focusing</title><style>body { margin: 0 } #box { width: 400px; height: 200px; overflow: auto }</style>
<div id=box><div style="height: 1000px"></div><div id=in tabindex=0 style="height: 20px">in</div><div style="height: 1000px"></div></div>
<button id=x tabindex=1>x</button><button id=y tabindex=2>y</button><p id=text>text</p><button id=z tabindex=3>z</button><input id=t>
<svg width=100 height=20><a id=drawn tabindex=0><rect width=9 height=9 /></a><a id=linked href="#q"></a><a id=plain></a><defs><a id=never tabindex=0></a></defs></svg>
<script>const $ = id => document.getElementById(id), at = () => document.activeElement.id;</script>""",
    "/crossing": """<!doctype html><title>Crossing</title><style>body { margin: 0 } div { width: 100px; height: 40px } #lid { position: absolute; left: 0; top: 0; display: none } #lid:hover { width: 101px }
#shy:hover { display: none }</style><div id=lid></div><div id=box><div id=in></div></div><iframe id=f srcdoc="<!doctype html><style>body { margin: 0 } #p { height: 40px }</style><div id=p></div>"
 style="display: block; border: 0; height: 40px"></iframe><div id=shy></div><script>const $ = id => document.getElementById(id), seen = [];
const hear = (d, kinds) => { for (const kind of ['pointer', 'mouse']) for (const t of kinds) d.addEventListener(kind + t, e => e.target.id && seen.push(kind[0] + t + ' ' + e.target.id + (e.relatedTarget ? ' ' + (e.relatedTarget.id || 'root') : '')), true); };
hear(document, ['over', 'out', 'enter', 'leave', 'down', 'up', 'move']); onload = () => hear($('f').contentDocument, ['over', 'out', 'enter', 'leave']);
const frames = async n => { for (let i = 0; i < n; i++) await new Promise(requestAnimationFrame); };</script>""",
    "/asking": """<!doctype html><title>Asking</title><input id=one autofocus><input id=two autofocus><link rel=stylesheet href="/slow.css">""",
    "/again": """<!doctype html><title>Again</title><input id=one autofocus><input id=two autofocus>
<script>const one = document.getElementById('one'); one.remove(); document.body.prepend(one);</script>""",
    "/slow.css": "#one { display: none }",
    "/two": "<!doctype html><title>Two</title><p id=p>two</p><a id=back href='/'>back</a>",
    "/chain": "<!doctype html><script>location.href = '/chain2'</script>",
    "/chain2": "<!doctype html><script>onload = () => location.replace('/two?end')</script>",
    "/later": "<!doctype html><p id=start>start</p><script>setTimeout(() => { location.href = '/two?later' }, 300)</script>",
    "/state": """<!doctype html><body style="height: 3000px"><p id=p>state</p><script>window.pops = [];
onpopstate = e => pops.push(e.state && e.state.n); onhashchange = e => pops.push('hash');</script>""",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        ASKED.append(path)
        body = PAGES.get(path, "")
        if path == "/slow.css":
            time.sleep(0.4)
        self.send_response(204 if path == "/empty" else 200 if body else 404)
        self.send_header("Content-Type", "text/css" if path.endswith(".css") else "text/html; charset=utf-8")
        if path == "/download":
            self.send_header("Content-Disposition", "attachment")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


class Page:
    def __init__(self, flint, origin):
        self.flint, self.origin = flint, origin

    def node(self, selector):
        return self.flint.ask("query", selector=selector)["node"]

    def click(self, selector):
        return self.flint.ask("click", node=self.node(selector))

    def run(self, source):
        answer = self.flint.ask("evaluate", source=source, args=[])
        return answer["value"] if isinstance(answer, dict) else answer

    def same(self, source, wanted, what):
        seen = self.run(source)
        check(seen == wanted, what, seen)

    def url(self):
        return (self.flint.ask("info")["url"] or "").replace(self.origin, "")


def clicks(page):
    """What a click says of what made it."""
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/clicks")
    page.click("#l")
    page.same("() => seen.splice(0)", [["l", "mouse", True, True, 1, True], ["c", "mouse", True, True, 1, True]], "a label's click is its control's, with what it says")
    page.same("() => { $('l').click(); return seen.splice(0); }", [["l", "", False, False, 0, True], ["c", "", False, False, 0, True]], "one that script made is not trusted there")
    page.run("() => { for (const t of ['pointerdown', 'pointerup', 'mousedown', 'mouseup']) addEventListener(t, () => seen.push(t)); $('b').focus(); }")
    flint.ask("key", key="Enter")
    page.same("() => seen.splice(0)", [["b", "", False, True, 0, True]], "Enter on a button is a click that no pointer made, alone")
    page.run("() => { for (const t of ['mousedown', 'dblclick']) $('l').addEventListener(t, e => seen.push([t, e.detail, e.constructor.name])); }")
    # A second click that comes after half a second is none of a double one, and where much else runs it may: such a pair says nothing.
    for _ in range(20):
        time.sleep(0.6)
        page.run("() => { seen.length = 0; }")
        began = time.monotonic()
        page.click("#l"), page.click("#l")
        if time.monotonic() - began < 0.5:
            break
    page.same("() => seen.filter(s => s.length === 3)", [["mousedown", 1, "MouseEvent"], ["mousedown", 2, "MouseEvent"], ["dblclick", 2, "MouseEvent"]], "two clicks in a row are a double one")
    time.sleep(0.6)
    page.run("() => { seen.length = 0; }")
    page.click("#l")
    page.same("() => seen.filter(s => s.length === 3)", [["mousedown", 1, "MouseEvent"]], "and one that comes later begins anew")
    page.same("() => [$('c').checked, new PointerEvent('click').pointerId]", [True, 0], "each click of the label turned its box")


def pointing(page):
    flint = page.flint
    check(flint.ask("click", node={"generation": "1", "nodeId": "1"}) == "NO_DOCUMENT", "click without a document is NO_DOCUMENT")
    check(flint.ask("key", key="Enter") == "NO_DOCUMENT", "key without a document is NO_DOCUMENT")
    flint.ask("navigate", url=page.origin + "/")
    check(page.click("#a") == {}, "click answers an empty object")
    page.same("() => seen", ["pointerover", "pointerenter", "mouseover", "mouseenter", "pointermove", "mousemove", "pointerdown", "mousedown",
                             "focus", "focusin", "pointerup", "mouseup", "click"], "its events come in their order")
    page.same("() => [last.constructor.name, last.isTrusted, last.detail, last.clientX, last.clientY, last.button, last.buttons, last.which, last.pointerType, "
              "last.view === window, last.composed, last.target.id]", ["PointerEvent", True, 1, 60, 25, 0, 0, 1, "mouse", True, True, "inner"],
              "a click is a trusted pointer event at the element's center")
    page.same("() => [document.activeElement.id, $('a').matches(':hover'), $('a').matches(':focus'), $('a').matches(':focus-visible'), "
              "getComputedStyle($('a')).color, $('a').offsetWidth]", ["a", True, True, False, "rgb(255, 0, 0)", 120],
              "the element has the pointer and the focus, and selectors see it")
    for selector, why in [("#under", "covered"), ("#hidden", "hidden"), ("#none", "without a box"), ("#button", "disabled"), ("#empty", "empty")]:
        check(page.click(selector) == "NOT_INTERACTABLE", f"an element that is {why} is NOT_INTERACTABLE")
    check(page.click("#veiled") == {} and page.run("() => last.target.id") == "veiled", "a click goes through what has no pointer events")
    check(page.click("#veil") == "NOT_INTERACTABLE", "which is not clicked itself")
    page.same("() => { $('veiled').style.pointerEvents = 'none'; const on = document.elementFromPoint(650, 50); $('veiled').style.pointerEvents = ''; "
              "return [document.elementFromPoint(605, 5).id, document.elementFromPoint(650, 50).id, on.localName]; }", ["knob", "veiled", "p"],
              "what is in it may have them again, and elementFromPoint sees each change")
    check(page.click("#drawing") == {}, "an svg element is clicked at its center")
    page.same("() => [last.target.id, getComputedStyle($('disc')).fill, document.elementFromPoint(705, 5).id, "
              "document.elementsFromPoint(750, 50).slice(0, 3).map(e => e.id)]", ["disc", "rgb(1, 2, 3)", "square", ["disc", "square", "drawing"]],
              "the shape that is there is the target, and has the pointer")
    page.same("() => { $('disc').setAttribute('pointer-events', 'visibleStroke'); return [document.elementFromPoint(750, 50).id, getComputedStyle($('disc')).pointerEvents]; }",
              ["square", "visibleStroke"], "unless its pointer-events leaves that part out")
    page.run("() => { $('disc').removeAttribute('pointer-events'); last = null; }")
    check(page.click("#disc") == {} and page.run("() => last.target.id") == "disc", "a shape is clicked itself")
    box = flint.ask("rect", node=page.node("#disc"))["rect"]
    check(box == {"x": 730, "y": 30, "width": 40, "height": 40}, "at the center of its box", box)
    page.same("""() => { const s = document.createElement('div'); document.body.append(s); s.id = 'port';
      s.style = 'position: absolute; left: 800px; top: 0; width: 100px; height: 100px; overflow: auto';
      s.innerHTML = '<svg width=200 height=900 viewBox="0 0 100 450" style="display: block"><g id=turned transform="translate(10 400) rotate(90)">'
        + '<rect id=deep width=20 height=10 stroke=red stroke-width=8 /></g><rect id=unseen width=9 height=9 visibility=hidden /><g id=hollow /></svg>';
      const at = id => { const r = $(id).getBoundingClientRect(); return [r.x, r.y, r.width, r.height, $(id).getClientRects().length]; };
      return [at('deep'), at('turned'), at('unseen'), at("hollow")]; }""",
              [[800, 800, 20, 40, 1], [800, 800, 20, 40, 1], [800, 0, 18, 18, 1], [800, 0, 0, 0, 1]],
              "the box of an element in an svg element is of its fills, through its transforms and viewport")
    check(page.click("#deep") == {} and page.run("() => [last.target.id, $('port').scrollTop > 0]") == ["deep", True], "one out of view is scrolled to")
    check(page.click("#unseen") == "NOT_INTERACTABLE", "and one that is hidden is not clicked")
    check(flint.ask("wait", selector="#deep", state="visible", timeoutMs=1000)["node"] is not None
          and flint.ask("wait", selector="#unseen", state="visible", timeoutMs=100) == "TIMEOUT", "wait tells the two apart")
    page.same("() => { const d = document.createElement('div'); document.body.append(d); d.id = 'gone'; d.textContent = 'x'; return 1; }", 1, "(made)")
    gone = page.node("#gone")
    page.run("() => { $('gone').remove(); }")
    check(flint.ask("click", node=gone) in ("NOT_INTERACTABLE", "STALE_NODE"), "an element that left the document is not clicked")
    check(flint.ask("click", node={"generation": "1", "nodeId": "99999"}) == "STALE_NODE", "a node that never was is STALE_NODE")
    check(page.click("#far") == {} and page.run("() => [scrollY > 2000, document.activeElement.id]") == [True, "far"],
          "an element out of view is scrolled to")
    page.click("#summary")
    page.same("() => $('details').hasAttribute('open')", True, "a summary opens its details")
    page.run("() => $('summary').click()")
    page.same("() => [$('details').hasAttribute('open'), last.isTrusted, last.constructor.name]", [False, False, "PointerEvent"],
              "click() activates it too, by an event that is not trusted")
    page.same("() => { $('summary').dispatchEvent(new MouseEvent('click', {bubbles: true})); $('summary').dispatchEvent(new Event('click')); return $('details').hasAttribute('open'); }",
              True, "as a MouseEvent of script's does, and an Event does not")


def crossing(page):
    """What the pointer is over when the page changes under it."""
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/crossing")
    page.run("() => { $('in').addEventListener('pointerdown', () => $('in').remove(), { once: true }); }")
    page.click("#in")
    page.same("() => seen.splice(0)", ["pover in", "penter box", "penter in", "mover in", "menter box", "menter in", "pmove in", "mmove in", "pdown in",
                                       "pover box", "mover box", "mdown box", "pup box", "mup box"],
              "an element that is taken away hears no more, and what is under the pointer then is told so, but not that it was entered again")
    page.run("() => { const h = document.body.appendChild(document.createElement('div')); h.id = 'host'; h.style = 'position: absolute; left: 400px; top: 0'; h.innerHTML = '<div id=child></div>'; "
             "const r = h.attachShadow({ mode: 'open' }); r.innerHTML = '<div id=around style=\"width: 100px; height: 40px\"><slot></slot></div>'; window.moved = []; "
             "r.addEventListener('mousemove', e => moved.push(e.target.id), true); $('child').addEventListener('pointermove', () => r.querySelector('slot').remove(), { once: true }); }")
    page.click("#host")
    page.same("() => { $('host').remove(); seen.length = 0; return moved[0]; }", "around", "what no slot shows any more hears no more, and what was around the slot does")
    page.click("#box")
    page.run("async () => { await frames(3); seen.length = 0; }")
    page.same("async () => { $('lid').style.display = 'block'; await frames(3); return [seen.splice(0), $('lid').offsetWidth]; }",
              [["pout box lid", "pleave box lid", "pover lid box", "penter lid box", "mout box lid", "mleave box lid", "mover lid box", "menter lid box"], 101],
              "a change of the page under a pointer that stays is told with a frame")
    page.same("async () => { $('lid').remove(); await frames(3); return seen.splice(0); }", ["pover box", "penter box", "mover box", "menter box"], "as is what comes to light")
    # The next click comes before a frame or after one: the page hears the same.
    page.run("() => { window.heard = []; $('box').addEventListener('click', e => { if (e.target.id === 'on') { e.target.remove(); seen.length = 0; } }); }")
    for _ in range(12):
        page.run("async () => { const on = document.createElement('div'); on.id = 'on'; $('box').append(on); await frames(2); }")
        page.click("#on"), page.click("#shy")
        page.run("() => { heard.push(seen.splice(0).filter(s => s.startsWith('mover box') || s.startsWith('mout box')).map(s => s.split(' ')[0]).join()); }")
    page.same("() => [...new Set(heard)]", ["mover,mout"], "what is taken away by a click leaves what was under it to be told of before the pointer moves on")
    page.click("#f")
    page.same("() => seen.splice(0).filter(s => s.endsWith(' p') || s.includes(' p '))", ["pover p", "penter p", "mover p", "menter p"], "a frame's document has the pointer")
    page.click("#shy")
    page.same("() => seen.splice(0).filter(s => s.endsWith(' p') || s.includes(' p '))", ["pout p", "pleave p", "mout p", "mleave p"], "until it leaves the frame")
    page.run("() => frames(5)")
    page.same("async () => { seen.length = 0; await new Promise(r => setTimeout(r, 300)); return seen.length <= 4; }", True,
              "a style that takes an element from under the pointer does not go on by itself")


def keys(page):
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/")
    order = []
    for _ in range(4):
        flint.ask("key", key="Tab")
        order.append(page.run("() => document.activeElement.id"))
    check(order == ["far", "a", "link", "off"], "Tab goes by tabindex, then in document order", order)
    page.same("() => seen.slice(0, 8)", ["focus", "focusin", "keyup", "keydown", "blur", "focusout"], "and tells of the key and the focus")
    flint.ask("key", key="Shift+Tab")
    page.same("() => [document.activeElement.id, getComputedStyle($('link')).color]", ["link", "rgb(1, 2, 3)"],
              "Shift+Tab goes back, and a focus from the keyboard is shown")
    page.run("() => { window.keys = []; for (const t of ['keydown', 'keypress', 'keyup']) document.addEventListener(t, "
             "e => { keys.push([t, e.key, e.code, e.keyCode, e.which, e.target.id]); if (window.stop) e.preventDefault(); }); window.stop = 1; }")
    flint.ask("key", key="Enter")
    page.same("() => keys", [["keydown", "Enter", "Enter", 13, 13, "link"], ["keyup", "Enter", "Enter", 13, 13, "link"]], "a canceled key does nothing")
    check(page.url() == "/", "and the page stays")
    page.run("() => { window.stop = 0; $('a').blur(); $('link').blur(); keys.length = 0; scrollTo(0, 0); }")
    flint.ask("key", key="ArrowDown")
    page.same("() => [scrollY, keys[0]]", [40, ["keydown", "ArrowDown", "ArrowDown", 40, 40, ""]], "an arrow scrolls the page")
    page.run("() => { scrollTo(0, 0); document.body.insertAdjacentHTML('afterbegin', '<div id=wide style=\"margin-left: 800px; height: 100px; overflow: auto\"><div id=tight style=\"height: 50px; overflow: auto\"><p id=near>x</p><p style=\"height: 300px\"></p></div><p style=\"height: 300px\"></p></div>'); }")
    tops = "() => ['tight', 'wide'].map(id => $(id) ? $(id).scrollTop : null).concat(scrollY)"
    check(page.click("#near") == {}, "what is in a box that scrolls is clicked")
    page.run("() => $('near').remove()")
    flint.ask("key", key="ArrowDown")
    page.same(tops, [40, 0, 0], "or the box that was clicked in, though what was clicked is gone")
    page.run("() => { window.kept = $('tight'); kept.remove(); }")
    flint.ask("key", key="ArrowDown")
    page.same(tops, [None, 40, 0], "or what is around that one")
    page.run("() => { $('wide').remove(); scrollTo(0, 40); }")
    flint.ask("key", key="End")
    page.same("() => scrollY > 2000", True, "and End goes to its end")
    page.run("() => $('link').focus()")
    flint.ask("key", key="Enter")
    check(page.url() == "/two", "Enter on a link follows it", page.url())
    check(flint.ask("key", key="a") == "INVALID_REQUEST", "key refuses a key that is not the protocol's")


def wakes(flint):
    """How often the processes of a session have slept: one that has nothing to do does not wake."""
    slept, open_ = 0, [flint.process.pid]
    while open_:
        pid = open_.pop()
        open_ += children_of(pid)
        with open(f"/proc/{pid}/status", encoding="utf-8", errors="replace") as status:
            slept += sum(int(line.split()[1]) for line in status if line.startswith("voluntary_ctxt_switches"))
    return slept


def focusing(page):
    """Where the focus goes, what it shows and what is scrolled to it (HTML §6.6)."""
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/focusing")
    # A style that hides what has the focus takes that away with the next frame, whether or not script asked for the style before, and in a shadow tree too.
    # No pointer was over the page yet, for which there would be frames anyway.
    page.same("async () => { const style = document.head.appendChild(document.createElement('style')); style.textContent = '#t:focus, #h:focus { display: none }'; const seen = []; "
              "const h = document.body.appendChild(document.createElement('div')); h.id = 'h'; const r = h.attachShadow({ mode: 'open', delegatesFocus: true }); r.innerHTML = '<input>'; "
              "for (const [e, asks] of [[$('t'), false], [$('t'), true], [r.firstChild, false], [r.firstChild, true]]) { await new Promise(r => setTimeout(r, 100)); let lost = 0; const hear = () => lost++; e.addEventListener('blur', hear); e.focus(); "
              "const had = document.activeElement !== document.body; if (asks) getComputedStyle(e).display; for (let i = 0; i < 50 && !lost; i++) await new Promise(r => setTimeout(r, 20)); "
              "e.removeEventListener('blur', hear); seen.push([had, lost, document.activeElement === document.body]); } style.remove(); h.remove(); return seen; }",
              [[True, 1, True]] * 4, "what its own focus hides has it no longer")
    page.same("() => { $('in').focus(); const seen = [$('box').scrollTop]; $('box').scrollTop = 0; $('in').focus(); seen.push($('box').scrollTop); return seen; }",
              [910, 0], "focus() brings an element to the middle, and one that has the focus nowhere")
    page.same("() => { $('x').focus(); $('in').focus({ preventScroll: true }); $('in').focus(); return $('box').scrollTop; }", 0,
              "nor one that got it without scrolling")
    page.same("() => { $('x').focus(); $('box').scrollTop = 1000; $('in').focus(); return $('box').scrollTop; }", 910, "though one that is seen as it is goes there too")
    ring = "() => { const seen = []; for (const id of ['y', 't']) { $(id).focus(); seen.push($(id).matches(':focus-visible')); } return seen; }"
    page.same(ring, [True, True], "script's focus is shown to a user who has done nothing")
    page.click("#x")
    page.same(ring, [False, True], "but only where text goes to one at the pointer")
    flint.ask("key", key="Escape")
    page.same(ring, [True, True], "and again to one at the keyboard")
    page.run("() => { $('y').focus(); $('y').disabled = true; $('y').blur(); }")
    flint.ask("key", key="Tab")
    page.same(at := "() => at()", "z", "Tab goes on from an element that can have the focus no more")
    page.run("() => { $('y').disabled = false; $('y').focus(); $('y').disabled = true; $('y').blur(); }")
    flint.ask("key", key="Shift+Tab")
    page.same(at, "x", "and back from it")
    page.click("#text")
    page.same(at, "", "a click on what takes no focus takes it away")
    flint.ask("key", key="Tab")
    page.same(at, "z", "and Tab goes on from what was clicked")
    page.same("() => ['drawn', 'linked', 'plain', 'never'].map(id => { $('x').focus(); $(id).focus(); return at() === id; })", [True, True, False, False],
              "an element drawn in an SVG has the focus where its tabindex or its href says so")
    page.same("() => { const of = (name, space) => document.createElementNS('http://www.w3.org/' + space, name).tabIndex, big = $('text'); "
              "big.setAttribute('tabindex', '2147483648'); return [...['a', 'frame', 'object', 'input', 'div'].map(n => of(n, '1999/xhtml')), "
              "of('a', '2000/svg'), of('a', '1998/Math/MathML'), of('g', '2000/svg'), big.tabIndex]; }",
              [0, 0, 0, 0, -1, 0, 0, -1, -1], "tabIndex goes by what the element is, where its attribute says nothing that is a long")
    # What took the focus along as it left the page leaves no work behind: the page rests.
    field = "const around = document.createElement('div'); around.innerHTML = '<p><input></p>'; document.body.append(around); around.querySelector('input').focus(); await rest(); "
    for how, source in [("removed", field + "around.remove();"), ("in another document", field + "document.implementation.createHTMLDocument('').body.append(around);"),
                        ("replaced with the first document of its frame", "const f = document.createElement('iframe'); f.src = '/two'; document.body.append(f); f.contentDocument.body.innerHTML = '<input>'; "
                         "f.contentDocument.querySelector('input').focus(); await new Promise(r => { f.onload = r; });")]:
        flint.ask("navigate", url=page.origin + "/focusing")
        page.run("async () => { const rest = () => new Promise(r => setTimeout(r, 100)); " + source + " }")
        time.sleep(0.3)
        before = wakes(flint)
        time.sleep(1)
        woke = wakes(flint) - before
        # A second has sixty frames, and what the processes do for themselves wakes them some twenty times.
        check(woke < 45, f"a page whose focused field was {how} rests", woke)
    for path, why in [("/asking", "autofocus waits for a style sheet that scripts wait for"), ("/again", "an element that came again asks last")]:
        flint.ask("navigate", url=page.origin + path)
        page.same("async () => { for (let i = 0; i < 50 && document.activeElement === document.body; i++) await new Promise(r => setTimeout(r, 20)); return document.activeElement.id; }", "two", why)


def links(page):
    flint = page.flint
    first = flint.ask("navigate", url=page.origin + "/")
    old = page.node("#link")
    page.click("#off")
    check(page.url() == "/", "a click that is canceled follows nothing")
    page.click("#script")
    check(page.url() == "/", "a script URL leaves the page")
    check(page.click("#denied") == "POLICY_DENIED" and flint.ask("info")["state"] == "Ready", "a link to an origin that is not allowed is refused")
    page.click("#hash")
    info = flint.ask("info")
    check(info["url"].endswith("/#far") and info["generation"] == first["generation"], "a link to a fragment keeps the document", info)
    page.same("() => [scrollY > 2000, $('far').matches(':target')]", [True, True], "and scrolls to what it names")
    check(page.click("#link") == {} and page.url() == "/two", "a link is followed, and its load waited for", page.url())
    flint.ask("back")
    page.run("() => { scrollTo(0, 2100); $('link').focus({preventScroll: true}); }")
    flint.ask("key", key="Enter")
    check(page.node("#p") is not None and flint.ask("click", node=old) == "STALE_NODE", "a node of the last document is STALE_NODE")
    back = flint.ask("back")
    check(back["url"].endswith("/#far") and page.run("() => scrollY") == 2100, "back loads the entry, scrolled as it was", back)
    check(flint.ask("forward")["url"].endswith("/two"), "forward goes on")


def leaving(page):
    """Navigations whose response has no document to show: the page and the frame that are there stay."""
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/leaving")
    info = flint.ask("info")
    check(page.click("#empty") == {} and ASKED[-1] == "/empty", "a link to a response without a document is followed", ASKED[-1])
    check(flint.ask("info") == info and page.run("() => window.kept") == 1, "and leaves the page")
    check(page.click("#download") == "UNSUPPORTED" and ASKED[-1] == "/download", "a link to a download is UNSUPPORTED", ASKED[-1])
    check(flint.ask("info") == info and page.run("() => window.kept") == 1, "and leaves the page too")
    # By the page itself, while a wait goes on.
    page.run("() => { setTimeout(() => { location.href = '/empty'; }, 50); setTimeout(() => { document.body.append(Object.assign(document.createElement('b'), {id: 'late'})); }, 600); }")
    check(isinstance(flint.ask("wait", selector="#late", state="attached", timeoutMs=5000), dict) and ASKED[-1] == "/empty", "a wait goes on over one", ASKED[-1])
    for path in ("/empty", "/download"):
        page.run(f"() => {{ $ = id => document.getElementById(id); $('frame').src = '{path}'; }}")
        until = time.monotonic() + 3
        while ASKED[-1] != path and time.monotonic() < until:
            time.sleep(0.05)
        page.run("() => new Promise(done => setTimeout(done, 200))")
        page.same("() => $('frame').contentDocument.title", "Two", f"a frame stays at {path}")
    check(page.click("#two") == {} and page.url() == "/two", "and a link to a document is followed after", page.url())


def history(page):
    flint = page.flint
    done = flint.ask("navigate", url=page.origin + "/chain")
    check(done["url"].endswith("/two?end") and done["generation"] == flint.ask("info")["generation"],
          "a page that goes elsewhere as it loads is followed", done)
    flint.ask("navigate", url=page.origin + "/later")
    until = time.monotonic() + 3
    while page.url() != "/two?later" and time.monotonic() < until:
        time.sleep(0.05)
    check(page.url() == "/two?later", "and one that goes later by itself", page.url())

    before = flint.ask("navigate", url=page.origin + "/state")
    page.run("() => { history.pushState({n: 1}, '', '/state?1'); history.pushState({n: 2}, '', '/state?2'); history.replaceState({n: 3}, ''); }")
    check(page.url() == "/state?2", "pushState changes the session's URL", page.url())
    back = flint.ask("back")
    check(back["url"].endswith("/state?1") and back["generation"] == before["generation"], "back within a document keeps it", back)
    page.same("() => [history.state.n, location.search, pops]", [1, "?1", [1]], "and the page is told")
    flint.ask("forward")
    page.same("() => [history.state.n, pops]", [3, [1, 3]], "as it is going forward")
    page.run("() => { history.back(); }")
    time.sleep(0.2)
    check(page.url() == "/state?1", "history.back() moves the session too", page.url())
    page.run("() => scrollTo(0, 700)")
    flint.ask("navigate", url=page.origin + "/two")
    check(flint.ask("back")["url"].endswith("/state?1"), "back from another document")
    page.same("() => [history.state.n, scrollY, history.length >= 3]", [1, 700, True], "restores the entry's state and where it was scrolled")
    page.run("() => { history.go(-1); }")
    time.sleep(0.5)
    check(page.url() == "/state", "script goes to an entry of another document", page.url())
    reload = flint.ask("reload")
    check(reload["url"].endswith("/state") and reload["generation"] == flint.ask("info")["generation"], "reload loads the entry again")
    page.run("() => { location.reload(); }")
    check(int(flint.ask("info")["generation"]) == int(reload["generation"]) + 1, "and so does location.reload()")


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in [clicks, pointing, crossing, keys, focusing, links, leaving, history]:
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launcher_of(sys.argv[1]), [origin], folder)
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
