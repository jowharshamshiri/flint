"""What script reads of styles and of rendered text, through `flint run` (CSSOM §9 "resolved values", CSS Conditional 3, HTML §3.2.7).

    style_test.py FLINT

The pages are served by this driver on loopback. FLINT is the launcher of a flint_runtime folder.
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
from input_test import Page  # noqa: E402

# A long value, whose substitution is no longer than CSS lets it be here.
LONG = "a" * (1024 * 1024 - 100)
# Ways in which a style sheet might send an attribute's value (CSS Values 5, "attr() security"): of each, the style of an element whose
# data-x holds an address and data-u a url() of it, and further rules, where & is the element. Those named "ok" load an address of the sheet's own.
ROUTES = {
    "ok-url": ("background-image: url(/hit/ok-url)", ""),
    "ok-set": ("background-image: image-set('/hit/ok-set' 1x)", ""),
    "ok-beside": ("background: linear-gradient(attr(data-c type(<color>)), red), url(/hit/ok-beside)", ""),
    "ok-font": ("font-family: ok-font", "@font-face { font-family: ok-font; src: url(/hit/ok-font) }"),
    "ok-import": ("", "@import '/hit/ok-import';"),
    "ok-later": ("", "&.go { background-image: url(/hit/ok-later) }"),
    "src": ("background-image: src(attr(data-x))", ""),
    "url-type": ("background-image: attr(data-u type(<url>))", ""),
    "image-type": ("background-image: attr(data-u type(<image>))", ""),
    "any-type": ("background-image: attr(data-u type(*))", ""),
    "beside": ("background-image: linear-gradient(red, red), attr(data-u type(*))", ""),
    "set": ("background-image: image-set(attr(data-x) 1x)", ""),
    "set-type": ("background-image: image-set(attr(data-x type(<string>)) 1x)", ""),
    "set-bare": ("background-image: image-set(attr(data-x))", ""),
    "set-alias": ("background-image: -webkit-image-set(attr(data-x) 1x)", ""),
    "set-later": ("background-image: image-set(linear-gradient(red, red) 9x, attr(data-x) 1x)", ""),
    "set-chosen": ("background-image: image-set(url('/hit/set-chosen?1') attr(data-n x), url('/hit/set-chosen?2') 2x)", ""),
    "set-chosen-type": ("background-image: image-set(url('/hit/set-chosen-type?1') type(attr(data-t)), url('/hit/set-chosen-type?2') 2x)", ""),
    "image": ("background-image: image(attr(data-x))", ""),
    "cross-fade": ("background-image: cross-fade(attr(data-u type(<image>)), red)", ""),
    "cross-fade-set": ("background-image: cross-fade(image-set(attr(data-x) 1x), red)", ""),
    "variable": ("--s: attr(data-x); background-image: image-set(var(--s) 1x)", ""),
    "variable-chain": ("--s: attr(data-u type(*)); --t: var(--s); --r: var(--none, var(--t)); background-image: var(--r)", ""),
    "fallback": ("background-image: var(--none, attr(data-u type(*)))", ""),
    "attribute-fallback": ("background-image: image-set(attr(data-none type(<number>), attr(data-x)) 1x)", ""),
    "attribute-chain": ("background-image: attr(data-v type(*))", ""),
    "named": ("--n: data-u type(*); background-image: attr(var(--n))", ""),
    "shorthand": ("background: image-set(attr(data-x) 1x) no-repeat red", ""),
    "shorthand-variable": ("--s: attr(data-u type(*)); background: var(--s) no-repeat", ""),
    "border": ("border: 5px solid; border-image: image-set(attr(data-x) 1x) 5", ""),
    "border-source": ("border: 5px solid; border-image-source: attr(data-u type(*))", ""),
    "list": ("display: list-item; list-style-image: image-set(attr(data-x) 1x)", ""),
    "list-shorthand": ("display: list-item; list-style: attr(data-u type(*)) inside", ""),
    "content": ("", "&::before { content: image-set(attr(data-x) 1x) }"),
    "content-any": ("", "&::before { content: attr(data-u type(*)) }"),
    "before": ("", "&::before { content: 'a'; display: block; background-image: attr(data-u type(*)) }"),
    "cursor": ("cursor: attr(data-u type(*)), auto", ""),
    "svg": ("fill: attr(data-u type(*)); filter: attr(data-u type(*)); clip-path: attr(data-u type(*))", ""),
    "child": ("--s: attr(data-u type(*))", "&>i { display: block; background-image: var(--s) }"),
    "child-inherits": ("--s: attr(data-x)", "&>i { --s: inherit; display: block; background-image: image-set(var(--s) 1x) }"),
    "keyframes": ("animation: keyframes 9s infinite", "@keyframes keyframes { from, to { background-image: attr(data-u type(*)) } }"),
    "keyframes-variable": ("background-image: image-set(var(--s) 1x); animation: keyframes-variable 9s infinite", "@keyframes keyframes-variable { from, to { --s: attr(data-x) } }"),
    "transition-from": ("", "& { --w: attr(data-u type(*)); background-image: var(--w); transition: --w 100s allow-discrete } &.go { --w: none }"),
    "transition-to": ("", "& { --w: none; background-image: var(--w); transition: --w 1ms allow-discrete } &.go { --w: attr(data-u type(*)) }"),
    "import": ("", "@import attr(data-x);"),
    "import-url": ("", "@import url(attr(data-x));"),
    "import-src": ("", "@import src(attr(data-x));"),
    "import-any": ("", "@import attr(data-u type(*));"),
    "font": ("font-family: font", "@font-face { font-family: font; src: attr(data-u type(*)) }"),
    "font-src": ("font-family: font-src", "@font-face { font-family: font-src; src: src(attr(data-x)) }"),
    "font-variable": ("font-family: font-variable; --s: attr(data-u type(*))", "@font-face { font-family: font-variable; src: var(--s) }"),
}
# The root has the attributes too, which a rule without an element might take them from.
SECRETS = "data-x='/hit/%s?x' data-u='url(/hit/%s?u)' data-v='attr(data-u type(*))' data-c=red data-n=1 data-t=image/png"
REQUESTED = set()

PAGES = {
    "/routes": "<!doctype html><html " + SECRETS % ("root", "root") + "><style>div { width: 20px; height: 20px }</style>"
    + "".join(f"<style>{rules.replace('&', '#' + name)}</style>" for name, (_, rules) in ROUTES.items())
    + "".join(f'<div id={name} {SECRETS % (name, name)} style="{style}">t<i>i</i></div>' for name, (style, _) in ROUTES.items()),
    "/used": """<!doctype html><style>
body { margin: 0; width: 800px } #a { width: 50%; height: auto; padding: 5% 10px; margin: 0 auto; border: 3px solid }
#b { box-sizing: border-box; width: 25%; padding: 10px; height: 60px } #in { width: 10px; margin: 1px 2px }
#rel { position: relative; top: 10%; left: 25%; height: 200px } #rel2 { position: relative; bottom: 7px }
#abs { position: absolute; width: 100px; height: 20px; right: 10px; top: 25% } #fix { position: fixed; bottom: 5px; right: 0; width: 10px; height: 10px }
#sticky { position: sticky; top: 10% } #none { display: none; width: 50%; margin-left: 10% } #still { top: 10% } #tr { width: 40px; transform: scale(2) }
</style><div id=a><i id=in>text</i></div><div id=b></div><div id=rel><div id=abs></div></div><div id=rel2>r</div><div id=fix></div><div id=sticky></div>
<div id=none></div><div id=still>s</div><div id=tr>t</div>
<script>const $ = id => document.getElementById(id); const of = (id, ...names) => names.map(n => getComputedStyle($(id))[n]);</script>""",
    "/text": """<!doctype html><style>.u { text-transform: uppercase } .v { visibility: hidden } .n { display: none } .i { display: inline-block }</style>
<div id=a>  one <b> two</b><br> three<span class=n>gone</span><span class=v>hid<i style="visibility: visible">seen</i></span><p>four</p>five <img width=1 height=1> six</div>
<table id=t><tr><td>a<td>b<tr><td>c<td>d</table><div id=w class=n>  as   it is </div><pre id=p>x  y
z</pre><div id=m>a<div></div><span class=i> in </span><span class=u>straße</span></div><details id=d><summary>sum</summary>more</details>
<select id=s><option>one<option>two</select>""",
    "/motion": """<!doctype html><style>@keyframes go { from { opacity: 0 } to { opacity: 1 } } @keyframes twice { to { width: 300px } }
#t { width: 100px; color: rgb(0, 0, 0); transition: width 200ms linear, color 1s } #t.on { width: 200px } #a { opacity: 0.5 } #a.on { animation: go 150ms linear }
#b { width: 100px } #b.on { animation: twice 60ms 2 } #n { transition: display 1s, width 1s; width: 10px }</style><div id=t>t</div><div id=a>a</div><div id=b>b</div><div id=n>n</div>
<script>window.seen = []; const $ = id => document.getElementById(id); for (const t of ['transitionrun', 'transitionstart', 'transitionend', 'animationstart', 'animationiteration', 'animationend'])
document.addEventListener(t, e => seen.push([e.target.id, e.type, e.propertyName || e.animationName, Math.round(e.elapsedTime * 1000), e.isTrusted, e.constructor.name]));
const ends = type => new Promise(r => document.addEventListener(type, () => r(), { once: true }));</script>""",
    # Black that fades over white, a red square that moves by 4px a second along y 100 to 120, and a color that goes to another: 40s each.
    "/moving": """<!doctype html><style>body { margin: 0 } div { position: absolute } @keyframes fade { from { opacity: 1 } to { opacity: 0 } }
@keyframes move { from { transform: none } to { transform: translateX(160px) } } @keyframes turn { from { background: rgb(0, 0, 0) } to { background: rgb(200, 100, 0) } }
#f { width: 100px; height: 100px; background: #000; animation: fade } #m { top: 100px; width: 20px; height: 20px; background: #f00; animation: move }
#c { left: 200px; width: 100px; height: 100px; animation: turn } div { animation-duration: 40s !important; animation-timing-function: linear !important; animation-play-state: paused !important }
.go div { animation-play-state: running !important }</style><div id=f></div><div id=m></div><div id=c></div>""",
    "/rules": """<!doctype html><style id=s media="screen, print">@namespace svg url(http://www.w3.org/2000/svg); @layer one, two.three;
@media (min-width: 100px) { a { color: red } } @supports (color: red) { b { color: red } } @layer four { i { color: red } }</style>
<script>const rules = document.getElementById('s').sheet.cssRules;</script>""",
    # Values of a mebibyte with var(), of a shorthand, a longhand and custom properties, on elements that each have a style of their own.
    "/long-values": "<!doctype html><style>:root { --x: 1px; --long: " + LONG + " } i { border: " + LONG + " var(--none); top: " + LONG + " var(--x); --plain: " + LONG + "; --own: " + LONG
       + " var(--x); --twice: var(--own) }</style>" + "".join(f"<i style='margin-left: {i}px'>x</i>" for i in range(200)),
    # Section 11 lets a session hold 100,000 rules. A border is 17 declarations: css's sheet::MAX_WEIGHT bounds what they take.
    "/most-rules": "<!doctype html><style>" + "p { border-top: 1px solid; margin: 0 }" * 100000 + "</style><p>p</p>",
    "/too-many-rules": "<!doctype html><style>" + "p { top: 0 }" * 100001 + "</style><p>p</p>",
    "/most-declarations": "<!doctype html><style>" + "p { border: 1px solid }" * 58000 + "</style><p>p</p>",
    "/too-many-declarations": "<!doctype html><style>" + "p { border: 1px solid }" * 100000 + "</style><p>p</p>",
    "/rules-of-two": "<!doctype html><style>" + "p { top: 0 }" * 60000 + "</style><style>" + "p { top: 0 }" * 40001 + "</style><p>p</p>",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        REQUESTED.add(self.path)
        body = PAGES.get(self.path, "").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def used(page):
    page.flint.ask("navigate", url=page.origin + "/used")
    page.same("() => of('a', 'width', 'height', 'paddingTop', 'paddingLeft', 'marginLeft', 'marginRight', 'margin')",
              ["400px", page.run("() => ($('a').getBoundingClientRect().height - 86) + 'px'"), "40px", "10px", "187px", "187px", "0px 187px"],
              "a box has its used size, padding and margins")
    page.same("() => of('b', 'width', 'height', 'inlineSize')", ["200px", "60px", "200px"], "a border-box one that of its border box")
    page.same("() => of('in', 'width', 'height', 'marginLeft')", ["10px", "auto", "2px"], "an inline box, which has no width, tells what is computed")
    page.same("() => of('rel', 'top', 'left', 'bottom', 'right')", ["0px", "200px", "0px", "-200px"], "a relative box's insets are how far it is moved")
    page.same("() => of('rel2', 'top', 'bottom', 'left')", ["-7px", "7px", "0px"], "  whichever is given")
    page.same("() => of('abs', 'top', 'right', 'bottom', 'left')", ["50px", "10px", "130px", "690px"], "an absolute box's how far it is from its container")
    page.same("() => of('fix', 'top', 'right', 'bottom', 'left')", ["705px", "0px", "5px", "1270px"], "a fixed one's from the viewport")
    page.same("() => of('sticky', 'top', 'bottom')", ["72px", "auto"], "a sticky one's are what they are of its scroller")
    page.same("() => of('none', 'width', 'marginLeft')", ["50%", "10%"], "what is not rendered has computed values")
    page.same("() => of('still', 'top', 'left')", ["10%", "auto"], "as the insets of what is not positioned")
    page.same("() => of('tr', 'width')", ["40px"], "and a transform changes none")
    page.same("""() => { const t = $('tr'); t.style.cssText = 'box-sizing: border-box; height: 20px; padding: 0'; return ['scale(2)', 'none', 'translate(50%, 10px) rotate(90deg)', 'skewX(45deg) matrix(1, 0, 0, 1, 3, 4)', 'scale(0.5) translate(3px)']
        .map(v => { t.style.transform = v; return getComputedStyle(t).transform; }); }""",
              ["matrix(2, 0, 0, 2, 0, 0)", "none", "matrix(0, 1, -1, 0, 20, 10)", "matrix(1, 0, 1, 1, 7, 4)", "matrix(0.5, 0, 0, 0.5, 1.5, 0)"], "a computed transform is one matrix")
    page.same("""() => { const t = $('tr'); t.style.cssText = 'box-sizing: content-box; width: 40px; height: 20px; padding: 0 0 0 60px; transform: translateX(50%); transform-origin: 50% 100%';
        return ['content-box', 'fill-box', 'border-box', 'stroke-box', 'view-box'].map(v => { t.style.transformBox = v; const s = getComputedStyle(t); return [s.transformBox, s.transform, s.transformOrigin]; }); }""",
              [[v, "matrix(1, 0, 0, 1, %d, 0)" % (w / 2), "%dpx 20px" % (w / 2)] for v, w in (("content-box", 40), ("fill-box", 40), ("border-box", 100), ("stroke-box", 100), ("view-box", 100))],
              "a transform's percentages are of the box that transform-box names")
    page.same("""() => { const d = document.body.appendChild(document.createElement('div')); d.innerHTML = `<svg width=100 height=80><g opacity=0><rect x=10 y=10 width=20 height=10 stroke=red stroke-width=6 />
        <rect x=20 y=10 width=20 height=10 visibility=hidden transform="translate(30 5)"/></g><svg width=50 height=50 viewBox="0 0 10 20"><path d="M0 0H4V2"/></svg><g></g><rect width=50 height=50 display=none /></svg>`;
        const seen = [...d.querySelectorAll('g, rect, path')].map(e => ['view-box', 'fill-box', 'stroke-box'].map(v => { e.style.cssText = 'transform-origin: 50% 50%; transform-box: ' + v; return getComputedStyle(e).transformOrigin; }));
        const g = d.querySelector('g'); g.style.cssText = 'transform-box: fill-box; transform: translate(50%, 100%)'; seen.push(getComputedStyle(g).transform); d.remove(); return seen; }""",
              [["50px 40px", "30px 7.5px", "31.5px 9px"], ["50px 40px", "10px 5px", "13px 8px"], ["50px 40px", "10px 5px", "10px 5px"], ["5px 10px", "2px 1px", "2px 1px"],
               ["50px 40px", "0px 0px", "0px 0px"], ["50% 50%"] * 3, "matrix(1, 0, 0, 1, 30, 15)"],
              "  and of an SVG element's own box, seen or not, through the transforms in it, or of its viewport")
    page.same("() => { $('b').style.width = '10%'; return of('b', 'width'); }", ["80px"], "a change shows at once")
    page.same("""() => { const s = document.createElement('p').style; s.webkitFlexGrow = 2; const r = [s.WebkitFlexGrow, s['-webkit-flex-grow'], s.flexGrow]; s.WebkitOrder = 3; return [...r, s.cssText]; }""",
              ["2", "2", "2", "flex-grow: 2; order: 3;"], "a -webkit- name of a flexbox property is an attribute in each of its three forms, of the property itself")
    page.same("() => { $('abs').style.cssText = 'left: 20.7px; margin-top: 1.23px; width: 33.3px; height: 12.5%'; return of('abs', 'left', 'marginTop', 'width', 'height'); }",
              ["20.7px", "1.23px", "33.3px", "25px"], "and a length that is used as it was given is told as it was given")
    page.same("""() => { const d = document.createElement('div'); document.body.append(d); d.innerHTML = '<p style="grid-column: -7; margin: 0">x</p>';
d.style.cssText = 'display: grid; width: 400px; grid-template-columns: [a] 50% [b] repeat(auto-fit, [c] 60px) [d e] minmax(50px, 1fr) [\\\\31 st]; grid-auto-columns: 20px; grid-auto-rows: 30px';
const s = getComputedStyle(d), r = [s.gridTemplateColumns, s.gridTemplateRows]; d.style.gridTemplateColumns = 'none'; d.style.gridAutoColumns = 'auto'; d.textContent = ''; r.push(s.gridTemplateColumns);
d.style.gridTemplateColumns = 'repeat(2, 1fr)'; d.style.display = 'none'; r.push(s.gridTemplateColumns); d.remove(); return r; }""",
              ["20px 20px [a] 200px [b c] 0px [c] 0px [d e] 160px [\\31 st]", "30px", "none", "repeat(2, 1fr)"],
              "a grid's tracks are its used ones, the implicit among them, each in px with the names of the lines, and those of its style without a box")


def text(page):
    page.flint.ask("navigate", url=page.origin + "/text")
    for name, wanted, what in [("a", "one two\nthreeseen\n\nfour\n\nfive  six", "innerText has what is seen, its white space collapsed and its lines as blocks make them"),
                               ("t", "a\tb\nc\td", "a table's cells and rows are apart"), ("w", "  as   it is ", "what is not rendered has its text as it is"),
                               ("p", "x  y\nz", "white space that is kept is"), ("m", "a\ninSTRASSE", "text is transformed"), ("d", "sum", "closed details show their summary"),
                               ("s", "one\ntwo", "a select has its options")]:
        page.same("() => document.getElementById('%s').innerText" % name, wanted, what)
    page.same("""() => { const p = document.body.appendChild(document.createElement('p')), c = 'style="text-transform: capitalize"';
        p.innerHTML = `a<b ${c}>b cd</b> <b ${c}>ef</b><i>g</i><b ${c}>h</b><br>x<i>y<b ${c}>z</b></i>`; return [...p.querySelectorAll('b')].map(b => b.innerText); }""",
              ["b Cd", "Ef", "h", "z"], "a word that began before an element goes on in it, and is not capitalized there")


def long(page):
    page.flint.ask("navigate", url=page.origin + "/text")
    # Each glyph of a run was once looked for from its first: this took longer than a command may.
    page.same("() => { $('p').textContent = 'a{b}'.repeat(15000); return $('p').offsetHeight > 0 && $('p').innerText.length; }".replace("$", "document.getElementById"), 60000,
              "a line of 60000 characters is laid out within a command's time")
    # Each element once read every value again, and each longhand of a shorthand too: this took minutes.
    answer = page.flint.ask("navigate", url=page.origin + "/long-values")
    check(isinstance(answer, dict), "a page with values of 1 MiB that apply to 200 elements is shown within a command's time", answer)
    page.same("() => [...document.querySelectorAll('i')].slice(-2).map(e => { const s = getComputedStyle(e); return [s.marginLeft, s.borderTopStyle, s.top, ...['--plain', '--own', '--twice'].map(p => s.getPropertyValue(p).length)]; })",
              [[f"{i}px", "none", "auto", len(LONG), len(LONG) + 4, len(LONG) + 4] for i in (198, 199)], "  and each has them")


def motion(page):
    page.flint.ask("navigate", url=page.origin + "/motion")
    page.same("""async () => { getComputedStyle($('t')).width; $('t').classList.add('on'); const w = getComputedStyle($('t')).width; const end = ends('transitionend');
        await new Promise(r => setTimeout(r, 100)); const middle = parseFloat(getComputedStyle($('t')).width); await end; return [w, middle > 100 && middle < 200, getComputedStyle($('t')).width, seen.splice(0)]; }""",
              ["100px", True, "200px", [["t", "transitionrun", "width", 0, True, "TransitionEvent"], ["t", "transitionstart", "width", 0, True, "TransitionEvent"],
                                       ["t", "transitionend", "width", 200, True, "TransitionEvent"]]], "a transition goes from the old value to the new, and tells")
    page.same("""async () => { $('a').className = 'on'; const o = getComputedStyle($('a')).opacity; await ends('animationend'); return [o, getComputedStyle($('a')).opacity, seen.splice(0).map(e => e.slice(0, 4))]; }""",
              ["0", "0.5", [["a", "animationstart", "go", 0], ["a", "animationend", "go", 150]]], "an animation starts with its keyframes, and ends")
    page.same("""async () => { const a = $('b'), rest = ms => new Promise(done => setTimeout(done, ms)), width = () => Math.round(parseFloat(getComputedStyle(a).width));
        document.styleSheets[0].insertRule('@keyframes wide { from { width: 100px } to { width: 1100px } }', 0); a.style.animation = 'wide 1s -500ms linear paused'; const held = [width()]; await rest(80); held.push(width());
        a.style.animationPlayState = 'running'; await rest(120); a.style.animationPlayState = 'paused'; const on = width(); await rest(80); const still = width() === on;
        a.style.animationPlayState = 'running'; await ends('animationend'); a.style.animation = ''; document.styleSheets[0].deleteRule(0); return [held, on > 650 && on < 1000, still, seen.splice(0).map(e => e[1])]; }""",
              [[600, 600], True, True, ["animationstart", "animationend"]], "a paused animation holds, and goes on from there")
    page.same("""async () => { $('b').className = 'on'; await ends('animationend'); return seen.splice(0).map(e => e.slice(1, 4)); }""",
              [["animationstart", "twice", 0], ["animationiteration", "twice", 60], ["animationend", "twice", 120]], "each iteration is told of")
    page.same("""async () => { $('n').style.display = 'none'; getComputedStyle($('n')).width; $('n').style.display = ''; $('n').style.width = '90px'; const w = getComputedStyle($('n')).width;
        await new Promise(r => setTimeout(r, 50)); return [w, seen.length]; }""", ["90px", 0], "what was not rendered has nothing to go from")
    page.same("""async () => { const box = document.body.appendChild(document.createElement('div')), seen = []; box.innerHTML = '<b>x</b><i>x</i><u>x</u>'; const [b, i, u] = box.children;
        const heard = n => new Promise(r => { const look = () => seen.length >= n ? r() : setTimeout(look, 5); look(); });
        for (const type of ['transitionstart', 'transitioncancel', 'animationstart', 'animationcancel']) box.addEventListener(type, e => seen.push([e.target.localName, type, e.propertyName || e.animationName, e.elapsedTime < 1]));
        for (const e of [b, u]) { getComputedStyle(e).opacity; e.style.transition = 'opacity 100s'; e.style.opacity = 0; } i.style.animation = 'go 100s'; await heard(3); seen.splice(0);
        b.style.display = 'none'; i.style.animationName = 'none'; await heard(2); const first = seen.splice(0).sort(); box.style.display = 'none'; await heard(1); return [first, seen]; }""",
              [[["b", "transitioncancel", "opacity", True], ["i", "animationcancel", "go", True]], [["u", "transitioncancel", "opacity", True]]], "what stops before its end is told of, with a parent that is hidden too")
    page.same("""async () => { const e = document.body.appendChild(document.createElement('p')), seen = []; for (const [type, delay] of [['animationstart', '-100s'], ['animationiteration', '-200s'], ['animationend', '0s']])
        e.addEventListener(type, x => { seen.push([type, x.elapsedTime]); if (seen.length < 3) e.style.animationDelay = delay; });
        e.style.animation = 'go 100s 2'; for (let i = 0; i < 200 && seen.length < 3; i++) await new Promise(r => setTimeout(r, 5)); return seen; }""",
              [["animationstart", 0], ["animationiteration", 100], ["animationend", 200]], "a delay that changes moves an animation that plays")
    page.same("""async () => { const e = document.body.appendChild(document.createElement('p')), seen = []; document.head.insertAdjacentHTML('beforeend', '<style>.q::before { content: "q"; opacity: 1; transition: opacity 60ms steps(1, jump-both) } .q.r::before { opacity: 0 } .q::after { content: "a"; animation: go 100s } .q.s::after { content: none }</style>');
        e.className = 'q'; for (const type of ['transitionend', 'animationstart', 'animationcancel']) e.addEventListener(type, x => seen.push([type, x.pseudoElement])); getComputedStyle(e, '::before').opacity;
        const until = n => new Promise(r => { const look = () => seen.length >= n ? r() : setTimeout(look, 5); look(); }); await until(1);
        e.classList.add('r'); getComputedStyle(e, '::before').opacity; await new Promise(r => setTimeout(r, 20)); const middle = getComputedStyle(e, '::before').opacity, own = getComputedStyle(e).opacity; await until(2); e.classList.add('s'); await until(3);
        return [middle, own, getComputedStyle(e, '::before').opacity, seen]; }""", ["0.5", "1", "0", [["animationstart", "::after"], ["transitionend", "::before"], ["animationcancel", "::after"]]], "what ::before and ::after have plays too")
    page.same("() => { const e = new AnimationEvent('x', { animationName: 'n', elapsedTime: 1.5 }); return [e.animationName, e.elapsedTime, e.pseudoElement]; }", ["n", 1.5, ""], "script makes the events")


    page.flint.ask("navigate", url=page.origin + "/rules")
    page.same("""async () => { const e = document.createElement('p'); document.body.append(e); getComputedStyle(e).color; const ran = [];
        const end = new Promise(r => { e.ontransitionrun = () => ran.push('run'); e.ontransitionend = r; setTimeout(r, 1000); });
        e.style.color = 'rgb(0, 200, 0)'; e.style.transition = 'color 40ms'; await end; return ran; }""", ["run"],
              "the first transition of a page starts from what was shown before it was declared")


def rules(page):
    page.flint.ask("navigate", url=page.origin + "/rules")
    page.same("() => [...rules].map(r => r.constructor.name)", ["CSSNamespaceRule", "CSSLayerStatementRule", "CSSMediaRule", "CSSSupportsRule", "CSSLayerBlockRule"],
              "rules have their interfaces")
    page.same("() => [rules[1].nameList, rules[0].prefix, rules[0].namespaceURI, rules[4].name]", [["one", "two.three"], "svg", "http://www.w3.org/2000/svg", "four"], "and their members")
    page.same("() => [rules[2].conditionText, rules[2].matches, rules[3].conditionText, rules[3].matches]", ["(min-width: 100px)", True, "(color: red)", True], "conditions tell whether they hold")
    page.same("() => { const m = rules[2].media; m.appendMedium('print'); m.mediaText = m.mediaText + ', tv'; m.deleteMedium('print'); return [m === rules[2].media, m.length, m[1], m.item(9), String(m)]; }",
              [True, 2, "tv", None, "(min-width: 100px), tv"], "media queries are script's to change")
    page.same("() => { try { rules[2].media.deleteMedium('print'); } catch (e) { return e.name; } }", "NotFoundError", "but not to take away twice")
    page.same("() => { rules[2].media.mediaText = 'print'; const a = document.createElement('a'); document.documentElement.append(a); return getComputedStyle(a).color; }", "rgb(0, 0, 0)", "and count")
    page.same("() => [CSS.supports('color', 'red'), CSS.supports('color', 'nope'), CSS.supports('(color: red) and (not (color: nope))'), CSS.supports('color: red'), CSS.escape('1a b')]",
              [True, False, True, True, "\\31 a\\ b"], "CSS.supports and CSS.escape")


def names(page):
    page.flint.ask("navigate", url=page.origin + "/used")
    page.same("""() => { const of = (i, n) => { const d = Object.getOwnPropertyDescriptor(i.prototype, n); return [d.get.name, d.set.name]; };
return [of(CSSFontFaceDescriptors, 'fontWeight'), of(CSSFontFaceDescriptors, 'font-weight'), of(CSSStyleProperties, 'webkitAlignContent'), of(CSSStyleProperties, 'WebkitAlignContent')]; }""",
              [["get fontWeight", "set fontWeight"], ["get font-weight", "set font-weight"], ["get webkitAlignContent", "set webkitAlignContent"], ["get WebkitAlignContent", "set WebkitAlignContent"]],
              "each attribute of a property has functions with its name")


def sheets(page):
    page.flint.ask("navigate", url=page.origin + "/rules")
    page.same("""() => { const s = document.head.appendChild(document.createElement('style')).sheet;
        s.insertRule('@font-face { font-family: "A B"; src: url(a.woff2) }', 0); const r = s.cssRules[0]; r.style.unicodeRange = 'u+a?'; r.style.src = '';
        return [r.constructor.name, r.style.constructor.name, r.style.fontFamily, r.style.length, r.style[1], r.style.cssText, r.style.parentRule === r]; }""",
              ["CSSFontFaceRule", "CSSFontFaceDescriptors", "A B", 2, "unicode-range", "font-family: A B; unicode-range: U+A0-AF;", True], "an @font-face rule has its descriptors")
    page.same("""() => { const s = document.head.appendChild(document.createElement('style')).sheet; s.insertRule('@keyframes k { from { top: 1px } to { top: 2px } }', 0);
        const r = s.cssRules[0]; return [r[0].keyText, r[1] === r.cssRules[1], r[2] === undefined, r.length, r.constructor.name, [...r].length]; }""",
              ["0%", True, True, 2, "CSSKeyframesRule", 2], "a @keyframes rule has its keyframes by their places")
    page.same("""() => { const s = document.head.appendChild(document.createElement('style')).sheet; s.insertRule('@import "data:text/css,"screen', 0);
        const r = s.cssRules[0], child = r.styleSheet, before = [child.parentStyleSheet === s, child.media === r.media, r.media.mediaText, child.cssRules.length];
        s.deleteRule(0); return [...before, child.parentStyleSheet]; }""", [True, True, "screen", 0, None], "an @import rule has its sheet at once, until it goes")
    page.same("""() => { const a = new CSSStyleSheet, b = new CSSStyleSheet, all = document.adoptedStyleSheets, p = document.body.appendChild(document.createElement('p'));
        a.replaceSync('p { top: 1px }'); b.replaceSync('p { top: 2px }'); const top = () => getComputedStyle(p).top, seen = [];
        all.push(a, b); seen.push(top()); all.pop(); seen.push(top()); all[1] = b; seen.push(top()); all.length = 0; seen.push(top());
        for (const f of [() => all.push(1), () => { all[0] = document.styleSheets[0]; }, () => { all[3] = a; if (all.length) throw 0; }, () => { all.length = -1; }]) try { f(); seen.push(all.length); } catch (e) { seen.push(e.name); }
        return [Array.isArray(all), all === document.adoptedStyleSheets, ...seen]; }""",
              [True, True, "2px", "1px", "2px", "auto", "TypeError", "NotAllowedError", 0, "RangeError"], "the adopted sheets are an array that script changes")
    page.same("""() => { const p = document.body.appendChild(document.createElement('p')); p.style.setProperty('--own', '1'); p.style.backgroundImage = 'url(x.png)';
        const s = getComputedStyle(p); return [s[s.length - 1], s.backgroundImage.startsWith('url("http://'), s.minWidth, p.style.backgroundImage]; }""",
              ["--own", True, "0px", 'url("x.png")'], "a computed style lists custom properties, and its URLs are absolute")


def pseudo(page):
    page.flint.ask("navigate", url=page.origin + "/rules")
    page.same("""() => { document.head.insertAdjacentHTML('beforeend', '<style>input::file-selector-button, a { top: 7px }</style>');
        document.body.insertAdjacentHTML('beforeend', '<input type=file><a></a>'); const i = document.querySelector('input');
        return [document.querySelector('input::file-selector-button'), document.querySelectorAll('::file-selector-button, a').length, i.matches('::file-selector-button'),
            i.closest('input::file-selector-button'), getComputedStyle(i).top, getComputedStyle(document.querySelector('a')).top, [...document.styleSheets].pop().cssRules[0].selectorText]; }""",
              [None, 1, False, None, "auto", "7px", "input::file-selector-button, a"], "::file-selector-button parses and matches no element")


def many(page):
    flint = page.flint
    count = "() => [document.styleSheets[0].cssRules.length, getComputedStyle(document.querySelector('p')).borderTopWidth]"
    check(isinstance(flint.ask("navigate", url=page.origin + "/most-rules"), dict), "a page may have 100000 rules")
    page.same(count, [100000, "1px"], "  which style it")
    page.same("() => { document.styleSheets[0].cssRules[99999].style.borderTopWidth = '2px'; return [99998, 99999].map(i => document.styleSheets[0].cssRules[i].style.borderTopWidth); }",
              ["1px", "2px"], "  each with declarations of its own")
    answer = flint.ask("evaluate", source="() => { document.styleSheets[0].insertRule('p { top: 0 }', 0); return 'inserted'; }")
    check(answer == "RESOURCE_LIMIT", "a rule inserted past them ends the page with RESOURCE_LIMIT", answer)
    check(isinstance(flint.ask("navigate", url=page.origin + "/most-declarations"), dict), "a page may have a million declarations")
    page.same(count, [58000, "1px"], "  which style it")
    for path, what in [("/too-many-rules", "a sheet of 100001 rules"), ("/too-many-declarations", "a sheet of too many declarations"), ("/rules-of-two", "two sheets of 100001 rules together")]:
        answer = flint.ask("navigate", url=page.origin + path)
        check(answer == "RESOURCE_LIMIT", f"{what} is RESOURCE_LIMIT", answer)
    check(isinstance(flint.ask("navigate", url=page.origin + "/rules"), dict), "and the session shows the next page")


def alternate(page):
    page.flint.ask("navigate", url=page.origin + "/rules")
    page.same("""() => { document.head.insertAdjacentHTML('beforeend', '<style title=one>p { top: 1px }</style><style title=two>p { top: 2px }</style>'); const p = document.body.appendChild(document.createElement('p'));
        const m = document.createElement('meta'); m.httpEquiv = 'default-style'; m.content = 'two'; const before = getComputedStyle(p).top; document.head.append(m); return [before, getComputedStyle(p).top]; }""",
              ["1px", "2px"], "a meta default-style names the sheets that count from then on")


def between(page):
    """Colors on their way from one to another, by the full number: premultiplied, in sRGB (CSS Color 4 §12.3), and within their ranges."""
    page.flint.ask("navigate", url=page.origin + "/")
    start, end = (10, 20, 30, 0.4), (200, 100, 50, 0.9)

    def bezier(y1, y2, x):
        """The progress at time x of cubic-bezier(0.5, y1, 0.5, y2)."""
        low, high = 0.0, 1.0
        for _ in range(60):
            u = (low + high) / 2
            low, high = (u, high) if 1.5 * u * (1 - u) ** 2 + 1.5 * u * u * (1 - u) + u ** 3 < x else (low, u)
        return 3 * u * (1 - u) ** 2 * y1 + 3 * u * u * (1 - u) * y2 + u ** 3

    def mixed(p):
        alpha = start[3] + (end[3] - start[3]) * p
        shown = min(max(alpha, 0), 1)
        return [min(max((a * start[3] * (1 - p) + b * end[3] * p) / (shown or 1), 0), 255) for a, b in zip(start[:3], end[:3])] + [shown]

    page.run("""() => { document.body.innerHTML = '<style>@keyframes k { from { background-color: rgba(10, 20, 30, 0.4) } to { background-color: rgba(200, 100, 50, 0.9) } }</style><p id=a></p>'; }""")
    # The second goes so far that the alpha passes 0 and 1.
    curves = {"linear": None, "cubic-bezier(0.5, -1, 0.5, 2)": (-1, 2), "cubic-bezier(0.5, -4, 0.5, 5)": (-4, 5)}
    ease, far = list(curves)[1:]
    seen = []
    for easing, at in [("linear", 0.1), ("linear", 0.37), ("linear", 0.8), (ease, 0.15), (ease, 0.85), (ease, 0.5), (far, 0.15), (far, 0.85)]:
        p = at if curves[easing] is None else bezier(*curves[easing], at)
        seen.append(p)
        for property, way in [("color", "transition"), ("background-color", "transition"), ("background-color", "animation")]:
            # So long that what passes meanwhile is nothing.
            text = page.flint.ask("evaluate", args=[property, way, easing, at], source="""(property, way, easing, at) => { const a = document.getElementById('a'), long = 1e7; a.style.cssText = '';
if (way === 'animation') a.style.animation = `k ${long}s ${-at * long}s ${easing} paused`;
else { a.style.setProperty(property, 'rgba(10, 20, 30, 0.4)'); getComputedStyle(a)[property]; a.style.transition = `${property} ${long}s ${-at * long}s ${easing}`; a.style.setProperty(property, 'rgba(200, 100, 50, 0.9)'); }
return getComputedStyle(a).getPropertyValue(property); }""")["value"]
            got = [float(n) for n in text[text.index("(") + 1:-1].split(",")]
            wanted = mixed(p)
            got += [1.0] * (4 - len(got))
            check(all(abs(g - w) < 2e-4 for g, w in zip(got, wanted)), f"{way} of {property}, {easing} at {at}: {p:.4f} of the way", [text, wanted])
    check(min(seen) < 0 and max(seen) > 1, "  before the start and past the end as well", seen)
    page.same("""() => { const a = document.getElementById('a'); a.style.cssText = 'color: rgb(0, 100, 0); background-color: currentcolor'; getComputedStyle(a).color;
a.style.transition = 'background-color 1e7s -5e6s linear'; a.style.backgroundColor = 'rgb(0, 200, 0)'; return getComputedStyle(a).backgroundColor; }""", "rgb(0, 150, 0)", "currentcolor is the color there")


def routes(page):
    page.flint.ask("navigate", url=page.origin + "/routes")
    page.run("() => { for (const e of document.querySelectorAll('div')) { e.offsetTop; e.classList.add('go') } }")
    # What a change of styles uses is asked for as the page is next rendered.
    deadline = time.monotonic() + 10
    while "/hit/ok-later" not in REQUESTED and time.monotonic() < deadline:
        page.flint.ask("screenshot")
    for _ in range(3):
        page.run("() => new Promise(done => setTimeout(done, 50))")
        page.flint.ask("screenshot")
    hits = {path for path in REQUESTED if path.startswith("/hit/")}
    own = {f"/hit/{name}" for name in ROUTES if name.startswith("ok-")}
    check(own <= hits, "a style sheet's own addresses load, beside an attribute's color too", sorted(own - hits))
    check(hits <= own, "no request holds an attribute's value, nor tells it by which address it is for", sorted(hits - own))


def moving(page):
    """A picture shows the animations at the time that it is taken at: what is expected is worked out from the keyframes alone."""
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/moving")

    def picture():
        rows = pixels(base64.b64decode(flint.ask("screenshot")["base64"]))
        red = [x for x in range(200) if tuple(rows[110][x * 4:x * 4 + 3]) == (255, 0, 0)]
        return rows[50][50 * 4], (red[0], red[-1] + 1) if red else None, tuple(rows[50][250 * 4:250 * 4 + 3])

    for seconds, gray, square, color in [(0, 0, (0, 20), (0, 0, 0)), (10, 63.75, (40, 60), (50, 25, 0)), (30, 191.25, (120, 140), (150, 75, 0)), (20, 127.5, (80, 100), (100, 50, 0))]:
        page.run("() => { for (const e of document.querySelectorAll('div')) e.style.animationDelay = '%ds'; }" % -seconds)
        seen = picture()
        check(abs(seen[0] - gray) <= 1 and seen[1] == square and all(abs(a - b) <= 1 for a, b in zip(seen[2], color)),
              f"a picture {seconds}s into an animation has its opacity, place and color", seen)
    # As they run: by this driver's clock, between the time since the answer to their start and that since it was asked for, a few frames wide.
    page.run("() => { for (const e of document.querySelectorAll('div')) e.style.animationDelay = ''; }")
    asked = time.monotonic()
    page.run("() => { document.body.className = 'go'; }")
    began, last = time.monotonic(), -1
    for _ in range(3):
        time.sleep(0.4)
        before = time.monotonic()
        seen = picture()
        least, most = max(before - began - 0.1, 0), time.monotonic() - asked + 0.1
        check(least / 40 * 255 - 1 <= seen[0] <= most / 40 * 255 + 1 and least * 4 - 1 <= seen[1][0] <= most * 4 + 1 and seen[0] > last,
              "and pictures follow it as it runs", (seen, least, most))
        last = seen[0]


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher_of(sys.argv[1]), [origin], folder)
        for part in [used, text, long, motion, moving, rules, names, sheets, alternate, pseudo, many, between, routes]:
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
