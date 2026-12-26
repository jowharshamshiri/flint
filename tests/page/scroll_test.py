"""Scrolling and where elements are, through `flint run` (docs/specification.md §8.2 scroll; CSSOM View).

    scroll_test.py FLINT [PART...]

The pages are served by this driver on loopback. FLINT is the launcher of a flint_runtime folder.
"""

import base64
import http.server
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402
from images_test import pixels  # noqa: E402

# 300px of blue past the left edge of the viewport, and 100px of green at its end, with a box fixed to the viewport.
LEFTWARD = """<!doctype html><html %s><title>Leftward</title><style>body { margin: 0 } #wide { position: relative; width: 1580px; height: 900px; background: #00f }
#end { position: absolute; left: 0; top: 100px; width: 100px; height: 100px; background: #0f0 } #fixed { position: fixed; left: 0; top: 0; width: 20px; height: 20px; background: #f00 }</style>
<body %s><div id=wide><div id=end></div></div><div id=fixed></div>"""
PAGES = {"/rtl": LEFTWARD % ("dir=rtl", ""), "/rtl-body": LEFTWARD % ("", "dir=rtl"), "/ltr-body": LEFTWARD % ("dir=rtl", "dir=ltr"), "/other": "<!doctype html><p>other"}
SEEN = """<!doctype html><title>Seen</title><style>body { margin: 0 } #port { width: 200px; height: 100px; overflow: auto; border: 5px solid }
#long { height: 1000px; position: relative } #box { position: absolute; top: 150px; left: 10px; width: 50px; height: 40px }
#free { position: absolute; top: 700px; left: 300px; width: 100px; height: 40px } iframe { position: absolute; left: 400px; top: 650px; width: 100px; height: 100px; border: 10px solid }
#gap { height: 2000px }</style><div id=port><div id=long><div id=box></div></div></div><div id=free></div><iframe src=/seen-within></iframe><div id=gap></div>
<script>const $ = id => document.getElementById(id); window.log = [];
const told = (r, o) => { for (const e of r) log.push([e.target.id, e.isIntersecting, +e.intersectionRatio.toFixed(3), e.intersectionRect.top, e.intersectionRect.height, e.rootBounds && e.rootBounds.height]); };
const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r))));
const after = async f => { log.length = 0; f(); await frame(); await frame(); return log; };</script>"""
WITHIN = """<!doctype html><style>body { margin: 0 } #inner { width: 50px; height: 80px }</style><div id=inner></div>"""
PAGES |= {"/seen": SEEN, "/seen-within": WITHIN}
PAGE = """<!doctype html><title>Scroll</title><style>
body { margin: 0 } div { box-sizing: border-box }
#fixed { position: fixed; left: 0; top: 0; width: 50px; height: 50px; background: #f00 }
#tall { height: 3000px; width: 1500px; background: linear-gradient(#0f0, #0f0) }
#sticky { position: sticky; top: 10px; left: 0; width: 60px; height: 20px; margin-left: 100px; background: #00f }
#box { margin: 980px 0 0 300px; width: 200px; height: 100px; border: 5px solid #000; padding: 10px; overflow: auto }
#inner { position: relative; width: 400px; height: 500px; background: #ff0 }
#deep { position: absolute; left: 350px; top: 450px; width: 10px; height: 10px; background: #f0f }
#out { position: absolute; left: 700px; top: 1000px; width: 20px; height: 20px; background: #0ff }
#turned { position: absolute; left: 0; top: 500px; width: 100px; height: 20px; transform: rotate(90deg) }
</style><div id=tall><div id=sticky></div><div id=box><div id=inner><div id=deep></div></div><div id=out></div></div>
<div id=turned></div></div><div id=fixed></div><p id=line style="width:60px;margin:0">aa <span id=span>bb bb bb bb</span></p>
<script>window.seen = [];
for (const t of ['scroll', 'scrollend']) {
  document.addEventListener(t, e => seen.push('document ' + t + ' ' + e.bubbles + ' ' + (e.target === document)));
  window.addEventListener(t, e => seen.push('window ' + t));
  document.querySelector('#box').addEventListener(t, e => seen.push('box ' + t + ' ' + e.bubbles));
}
const $ = id => document.getElementById(id);
const rect = id => { const r = $(id).getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; };
const at = (x, y) => { const e = document.elementFromPoint(x, y); return e && (e.id || e.localName); };
const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
</script>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        page = PAGES.get(self.path, PAGE)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page.encode())

    def log_message(self, *args):
        pass


def scrolling(flint, origin):
    check(flint.ask("scroll", x=0, y=0) == "NO_DOCUMENT", "scroll without a document is NO_DOCUMENT")
    flint.ask("navigate", url=origin + "/")

    def run(source, *args):
        answer = flint.ask("evaluate", source=source, args=list(args))
        return answer["value"] if isinstance(answer, dict) else answer

    def same(source, wanted, what):
        seen = run(source)
        check(seen == wanted, what, seen)

    def color(x, y):
        rows = pixels(base64.b64decode(flint.ask("screenshot")["base64"]))
        return tuple(rows[y][x * 4:x * 4 + 3])

    node = {i: flint.ask("query", selector="#" + i)["node"] for i in ["fixed", "tall", "box", "sticky"]}
    check(flint.ask("scroll", x=20, y=900.5) == {"x": 20, "y": 900.5}, "scroll answers where the page is")
    check(flint.ask("rect", node=node["tall"])["rect"] == {"x": -20, "y": -900.5, "width": 1500, "height": 3000},
          "rect is where an element is in the viewport")
    check(flint.ask("rect", node=node["fixed"])["rect"] == {"x": 0, "y": 0, "width": 50, "height": 50}, "a fixed box stays in it")
    check(flint.ask("rect", node=node["sticky"])["rect"]["y"] == 10, "a sticky box stops at its edge")
    check(color(25, 25) == (255, 0, 0) and color(110, 15) == (0, 0, 255) and color(200, 200) == (0, 255, 0),
          "a screenshot shows the page where it is scrolled to")
    last = flint.ask("scroll", x=1e9, y=1e9)
    same("() => [scrollX, scrollY, document.scrollingElement.scrollWidth - innerWidth, document.documentElement.scrollHeight - innerHeight]",
         [last["x"], last["y"], round(last["x"]), round(last["y"])], "and stops at the page's end")
    check(last["x"] == 220 and 2280 < last["y"] < 2400, "which its content sets", last)
    check(flint.ask("scroll", x=-5, y=-5) == {"x": 0, "y": 0}, "and at its start")
    check(flint.ask("scroll", x="1", y=0) == "INVALID_REQUEST", "scroll refuses what is no number")

    run("() => { seen.length = 0; }")
    same("async () => { scrollTo(0, 100); scrollBy({top: 5}); await frame(); return seen; }",
         ["document scroll true true", "window scroll", "document scrollend true true", "window scrollend"],
         "a scroll is told of once a frame, on the document")
    same("async () => { seen.length = 0; scrollTo(0, 105); await frame(); return seen; }", [], "and not where nothing moved")
    same("async () => { const r = await scrollTo({left: 3}); return [r, scrollX, scrollY]; }", [{"interrupted": False}, 3, 105],
         "scrollTo's promise is fulfilled")

    same("() => { scrollTo(0, 0); return [$('box').clientLeft, $('box').clientTop, $('box').clientWidth, $('box').clientHeight]; }",
         [5, 5, 190, 90], "the client area is the padding box")
    same("() => [$('box').scrollWidth, $('box').scrollHeight, $('box').offsetWidth, $('box').offsetHeight, $('box').offsetTop]",
         [420, 520, 200, 100, 1000], "a box's scrolling area has its content and its padding")
    same("""async () => { await frame(); seen.length = 0; $('box').scrollTo(1000, 30); await frame();
return [$('box').scrollLeft, $('box').scrollTop, rect('inner'), rect('out'), seen]; }""",
         [230, 30, [85, 985, 400, 500], [700, 1000, 20, 20], ["box scroll false", "box scrollend false"]],
         "its content moves within it, but for what another box contains")
    same("() => { $('box').scrollTop = -4; $('box').scrollLeft = 7.5; return [$('box').scrollLeft, $('box').scrollTop]; }", [7.5, 0],
         "scrollTop and scrollLeft scroll it")
    same("() => { $('deep').scrollIntoView({block: 'center', inline: 'nearest'}); const d = rect('deep'), b = rect('box'); "
         "return [d[1] > b[1] && d[1] < b[1] + b[3], d[0] > b[0] && d[0] < b[0] + b[2], scrollY > 0, at(d[0] + 5, d[1] + 5)]; }",
         [True, True, True, "deep"], "scrollIntoView scrolls every box around")

    same("() => { scrollTo(0, 0); return [at(25, 25), at(400, 300), at(-1, 5), at(110, 15)]; }", ["fixed", "tall", None, "sticky"],
         "elementFromPoint gives the topmost element")
    same("() => { const r = rect('turned'); return [r, at(50, 470), at(10, 505)]; }", [[40, 460, 20, 100], "turned", "tall"],
         "through its transform")
    same("() => { const d = document.body.appendChild(document.createElement('div')); d.style.cssText = 'position: absolute; z-index: 9; left: 0; top: 0; width: 100px; font: 20px/20px monospace; overflow: hidden; text-overflow: ellipsis; white-space: nowrap'; "
         "const wide = w => 'style=\"display: inline-block; height: 20px; width: ' + w + 'px\"'; d.innerHTML = '<b ' + wide(60) + '></b><u id=words>wwwwwwwwww</u>'; const seen = [at(95, 10)]; "
         "d.innerHTML = '<b ' + wide(60) + '></b><i id=whole ' + wide(70) + '></i>'; seen.push(at(95, 10), rect('whole'), d.scrollWidth); d.remove(); return seen; }",
         ["words", "whole", [60, 0, 70, 20], 130], "an ellipsis stands for what it hides, which is where it was")
    same("() => { const d = document.body.appendChild(document.createElement('div')); d.style.cssText = 'position: absolute; z-index: 9; left: 0; top: 10px; width: 1px; height: 1px; transform-origin: 0 0'; "
         "const seen = ['scale(100)', 'translate(100px, 100px) scale(-100)', 'rotate(90deg) scale(100) translateY(-1px)', 'scale(0)'].map(t => { d.style.transform = t; "
         "return [[50, 9], [50, 10], [50, 109], [50, 110]].map(([x, y]) => document.elementFromPoint(x, y) === d); }); d.remove(); return seen; }",
         [[False, True, True, False], [False, False, True, True], [False, True, True, False], [False] * 4], "to the pixel where the transform magnifies")
    same("() => { const d = document.body.appendChild(document.createElement('div')); d.style.cssText = 'position: absolute; left: 50px; top: 60px'; d.innerHTML = '<p style=\"position: fixed; margin: 0; left: 7px; top: 9px\"></p>'; "
         "const p = d.firstChild, seen = [p.offsetParent, p.offsetLeft === 7]; d.style.transform = 'translate(3px)'; seen.push(p.offsetParent === d, p.offsetLeft, p.offsetTop); d.remove(); return seen; }",
         [None, True, True, 7, 9], "what is fixed has an offsetParent where a transform contains it")
    same("() => { $('fixed').style.visibility = 'hidden'; const r = at(25, 25); $('fixed').style.visibility = ''; return r; }", "tall",
         "and not one that is hidden")
    same("() => { const l = $('span').getClientRects(); return [l.length > 1, l.length === [...l].length, l[0] === l[0], "
         "l[0] instanceof DOMRect, l.item(99)]; }", [True, True, True, True, None], "getClientRects gives a rectangle a line")
    same("""() => { const d = document.body.appendChild(document.createElement('div')); d.style.cssText = 'position: absolute; left: 0; top: 0; width: 200px; font: 10px/10px monospace';
        d.innerHTML = '<a>x<b style="display: block; width: 50px; height: 20px; margin-left: 30px; position: relative; z-index: -1"></b><b style="display: block; height: 0"></b>x</a>'; const a = d.firstChild;
        const all = [...a.getClientRects()].map(r => [r.width, r.height]), whole = a.getBoundingClientRect(); const names = (x, y) => document.elementsFromPoint(x, y).map(e => e.localName);
        const seen = [all.length, all[1], all[3], whole.width, names(150, 20).slice(0, 2), names(40, 20).includes('a'), names(150, 20)[0]]; d.remove(); return seen; }""",
         [5, [50, 20], [200, 0], 80, ["a", "div"], True, "a"], "an inline box that blocks split has them among its rectangles, and is where they are, as wide as what holds it")
    same("() => { const r = new DOMRect(1, 2, -3, 4); r.width = -5; return [r.left, r.right, r.top, r.bottom, JSON.stringify(DOMRect.fromRect({x: 1}))]; }",
         [-4, 1, 2, 6, '{"x":1,"y":0,"width":0,"height":0,"top":0,"right":1,"bottom":0,"left":1}'], "a DOMRect's sides follow its size")
    same("""async () => { const d = document.body.appendChild(document.createElement('div')); d.style.cssText = 'width: 50px; height: 50px; overflow: auto'; d.innerHTML = '<div style="height: 300px"></div>'; const seen = [];
d.onscroll = () => seen.push('scroll'); d.onscrollend = () => seen.push('scrollend'); d.scrollTop = 100; await frame(); seen.length = 0; d.firstChild.style.height = '0'; await frame(); await frame(); const r = [seen, d.scrollTop]; d.remove(); return r; }""",
         [["scroll", "scrollend"], 0], "what has no more to scroll is back at its start, and told so with a frame")
    same("""() => { document.body.insertAdjacentHTML('beforeend', '<div id=port style="position: relative; width: 100px; height: 100px; overflow: hidden; padding: 5px"><div style="overflow: auto; height: 300px"><div id=low style="margin-top: 40px; width: 10px; height: 10px"></div><div style="height: 900px"></div></div><div id=stuck style="position: sticky; top: 10%; left: 0; height: 20px"></div><div style="width: 500px; height: 500px"></div></div><div id=still style="position: fixed; top: 7px"></div>');
const p = $('port'), from = i => [$(i).offsetTop, $(i).offsetLeft], before = [from('low'), from('stuck'), from('still')]; scrollTo(0, 400); p.scrollTop = 350; p.scrollLeft = 50; $('low').parentNode.scrollTop = 30;
const after = [from('low'), from('stuck'), from('still'), getComputedStyle($('stuck')).top]; p.remove(); $('still').remove(); scrollTo(0, 0); return [before, after]; }""",
         [[[45, 5], [305, 5], [7, 0]], [[45, 5], [360, 50], [7, 0], "10px"]],
         "offsetTop and offsetLeft are of the place with nothing scrolled, and of where a sticky box is seen")
    same("""() => { document.body.insertAdjacentHTML('beforeend', '<div id=back style="direction: rtl; width: 100px; height: 50px; overflow: auto; padding: 0 5px"><div id=wide style="width: 300px; height: 10px"></div></div>');
const b = $('back'), at = x => { b.scrollLeft = x; return b.scrollLeft; }, r = [b.scrollWidth, at(50), at(-60), $('wide').offsetLeft, at(-1000), rect('wide')[0] - rect('back')[0]]; b.remove(); return r; }""",
         [310, 0, -60, -205, -210, 5], "a box that runs right to left scrolls to the left of where it starts, and to its padding there")
    same("""() => { document.body.insertAdjacentHTML('afterbegin', '<input id=held style="position: sticky; top: 10px; display: block; height: 20px">');
scrollTo(0, 500); $('held').focus(); const still = scrollY; $('held').scrollIntoView(); const start = scrollY; $('held').remove(); scrollTo(0, 0); return [still, start]; }""",
         [162, 172], "a sticky box is scrolled to from where it is seen: focus() brings its middle, at 522, to the viewport's, and scrollIntoView() its start to the top")
    same("""() => { document.body.insertAdjacentHTML('afterbegin', '<input id=line style="width: 50px" value="' + 'abcdefghij'.repeat(5) + '"><textarea id=area rows=2 cols=8>' + 'word '.repeat(20) + '</textarea>'); const l = $('line');
l.scrollLeft = 10; const some = l.scrollLeft; l.scrollBy({ left: 5 }); const more = l.scrollLeft; l.scrollLeft = 1e6; const most = l.scrollLeft; l.scrollLeft = 0; l.focus(); l.setSelectionRange(0, 0); return [some, more, most > 200]; }""",
         [10, 15, True], "a text control scrolls its text")
    same("""() => { document.body.insertAdjacentHTML('afterbegin', '<div id=flat style="width: 0; overflow: scroll"><div style="width: 100px"></div></div>'); const r = $('flat').scrollWidth; $('flat').remove(); return r; }""",
         100, "a box without a height counts in what is scrolled across")
    same("""() => { document.body.insertAdjacentHTML('afterbegin', '<p id=both style="font: 40px/1 monospace"><input value=x><textarea>x</textarea></p>'); const r = [...$('both').children].map(c => { c.style.cssText = 'height: 10px; padding: 5px; font: inherit; box-sizing: content-box'; return c.scrollHeight; }); $('both').remove(); return r; }""",
         [20, 50], "an input does not scroll down, and a textarea does, to its padding")
    flint.ask("key", key="End")
    same("() => { const l = $('line'), end = l.scrollLeft; l.scrollLeft = 1e6; return [end > 200, l.scrollLeft - end < 3]; }", [True, True], "a key that moves the insertion point scrolls to it")
    flint.ask("key", key="Home")
    same("() => { const at = $('line').scrollLeft, a = $('area'); a.focus(); a.setSelectionRange(0, 0); return [at, a.scrollTop]; }", [0, 0], "and back")
    flint.ask("key", key="End")
    same("() => { const a = $('area'), top = a.scrollTop; $('line').remove(); a.remove(); return top > 0; }", True, "in a textarea to its line")
    same("async () => { scrollTo(0, 2000); seen.length = 0; $('tall').style.height = '900px'; const y = scrollY; await frame(); return [y < 2000, seen.length]; }",
         [True, 4], "a page with less content is scrolled less far, and told")


def tables(flint, origin):
    """A table's principal box is its wrapper box, which holds its captions (CSS 2 §17.4; CSSOM View §6, §8)."""
    flint.ask("navigate", url=origin + "/")
    source = """(markup) => { const d = document.createElement('div'); d.style.cssText = 'position: absolute; left: 0; top: 0'; d.innerHTML = markup; document.body.append(d);
const t = d.querySelector('table'), c = t.querySelector('caption'), td = t.querySelector('td'), n = r => [r.x, r.y, r.width, r.height];
const r = {offset: [t.offsetLeft, t.offsetTop, t.offsetWidth, t.offsetHeight], client: [t.clientLeft, t.clientTop, t.clientWidth, t.clientHeight],
  scroll: [t.scrollWidth, t.scrollHeight], rects: [...t.getClientRects()].map(n), bounding: n(t.getBoundingClientRect()), inside: [c.offsetTop, td.offsetTop], parents: c.offsetParent === t && td.offsetParent === t};
d.remove(); return r; }"""
    table = "<table style='margin: 0 0 0 5px; border: 2px solid; border-spacing: 0; width: 60px; height: 34px'><caption style='height: 20px; margin: 3px 0 7px'></caption>" \
            "<caption style='caption-side: bottom; height: 10px; margin: 1px 0'></caption><tr><td style='padding: 0'></table>"
    seen = flint.ask("evaluate", source=source, args=[table])["value"]
    # 3 + 20 + 7 px of a caption above, 34px of the table, 1 + 10 + 1 px of one below.
    wanted = {"offset": [5, 0, 60, 76], "client": [0, 0, 60, 76], "scroll": [60, 76], "rects": [[5, 30, 60, 34], [5, 3, 60, 20], [5, 65, 60, 10]],
              "bounding": [5, 3, 60, 72], "inside": [3, 32], "parents": True}
    for name, value in wanted.items():
        check(seen[name] == value, f"a table with captions: {name}", seen[name])


def grids(flint, origin):
    """A grid is part of what overflows its container, with the padding after it (CSS Grid 1 §5.3)."""
    flint.ask("navigate", url=origin + "/")
    seen = flint.ask("evaluate", source="""() => ['ltr', 'rtl'].map(way => { document.body.insertAdjacentHTML('beforeend',
`<div style="display: grid; direction: ${way}; grid-template: 400px / 300px; width: 100px; height: 100px; padding: 10px; overflow: hidden"><div style="width: 10px; height: 10px"></div></div>`);
const g = document.body.lastElementChild, r = [g.scrollWidth, g.scrollHeight]; g.remove(); return r; })""")["value"]
    check(seen == [[320, 420], [320, 420]], "an empty part of a grid is scrolled to", seen)


def locals_(flint, origin):
    """A local background is painted in all that a box scrolls, and scrolls with it (CSS Backgrounds 3 §3.5)."""
    flint.ask("navigate", url=origin + "/")
    # 40px of padding around 300px of content in a port of 100px: red but for 10px of green at the content's top and blue at its end.
    flint.ask("evaluate", source="""() => { document.body.innerHTML = `<div id=b style="box-sizing: content-box; width: 20px; height: 20px; padding: 40px; border: 10px solid black; overflow: hidden;
background: linear-gradient(lime 10px, red 10px, red 290px, blue 290px) local content-box"><div style="height: 300px"></div></div>`; }""")

    def colors(top):
        flint.ask("evaluate", source="top => { document.getElementById('b').scrollTop = top; }", args=[top])
        rows = pixels(base64.b64decode(flint.ask("screenshot")["base64"]))
        return ["".join("%x" % (v // 17) for v in rows[y][60 * 4:60 * 4 + 3]) for y in (12, 45, 52, 65, 108)]

    white = "fff"
    seen = [colors(0), colors(30), colors(280)]
    check(seen == [[white, white, "0f0", "f00", "f00"], [white, "f00", "f00", "f00", "f00"], ["f00", "f00", "f00", "00f", white]],
          "a local background scrolls, with the padding around it", seen)


def leftward(flint, origin):
    """The page of a right-to-left document scrolls to the left of where it starts, where scrollX is 0 (CSSOM View; CSS Overflow 3 §2.3). Its
    direction is the body's, if it has one (CSS Writing Modes 4 §8)."""
    def run(source):
        answer = flint.ask("evaluate", source=source)
        return answer["value"] if isinstance(answer, dict) else answer

    def picture(**params):
        rows = pixels(base64.b64decode(flint.ask("screenshot", **params)["base64"]))
        return lambda x, y: tuple(rows[y][x * 4:x * 4 + 3])

    blue, green, red = (0, 0, 255), (0, 255, 0), (255, 0, 0)
    for path in ["/rtl", "/rtl-body"]:
        flint.ask("navigate", url=origin + path)
        seen = run("() => [scrollX, document.getElementById('end').getBoundingClientRect().x, document.documentElement.scrollWidth, document.documentElement.scrollLeft]")
        check(seen == [0, -300, 1580, 0], f"{path} starts at its right edge, and its scrolling area has what is left of it", seen)
        check(picture()(50, 150) == blue, "whose end is not seen there")
        seen = run("() => { scrollTo(50, 0); const r = [scrollX]; scrollTo(-120, 0); r.push(scrollX); scrollBy(-10.5, 0); r.push(scrollX); scrollTo(-1e6, 0); r.push(scrollX, document.getElementById('end').getBoundingClientRect().x); return r; }")
        check(seen == [0, -120, -130.5, -300, 0], "scrollTo and scrollBy go to the left, as far as there is content, and no farther right", seen)
        shown = picture()
        check(shown(50, 150) == green and shown(150, 150) == blue and shown(10, 10) == red, "a screenshot shows what is there, under what is fixed")
        check(run("() => [document.elementFromPoint(50, 150).id, document.elementFromPoint(10, 10).id]") == ["end", "fixed"], "and elementFromPoint finds it")
        run("() => { scrollTo(0, 0); }")
        check(flint.ask("scroll", x=-200, y=30) == {"x": -200, "y": 30} and flint.ask("scroll", x=-9999, y=0) == {"x": -300, "y": 0}, "the scroll command does too")
        run("() => { scrollTo(0, 0); document.getElementById('end').scrollIntoView(); }")
        check(run("() => scrollX") == -300, "and scrollIntoView", run("() => scrollX"))
        run("() => { scrollTo(0, 0); }")
        check(flint.ask("click", node=flint.ask("query", selector="#end")["node"]) == {} and run("() => scrollX") < 0, "and a click")
        # The picture begins at the pixel that the place is in, -8, so that the fixed box is half a pixel into it, as on a page at 7.5.
        flint.ask("scroll", x=-7.5, y=0)
        shown = picture()
        check([shown(x, 10) for x in (0, 1, 20, 21)] == [blue, red, red, blue], "a place between two pixels is shown from the one before it", [shown(x, 10) for x in (0, 1, 20, 21)])
        whole = picture(fullPage=True)
        check(whole(50, 150) == green and whole(1579, 150) == blue, "a picture of the whole page begins at its left end")

    flint.ask("navigate", url=origin + "/ltr-body")
    seen = run("() => { scrollTo(-100, 0); const r = [scrollX]; scrollTo(1e6, 0); r.push(scrollX); return r; }")
    check(seen == [0, 300], "a body that runs left to right has the page scroll to the right", seen)


def bodies(flint, origin):
    """The first body that is displayed gives the page its direction (CSS Writing Modes 4 §8) and the viewport its overflow (CSS Overflow 3
    §3.3), and one that is not displayed neither."""
    flint.ask("navigate", url=origin + "/rtl")
    source = """(root, ways) => { document.documentElement.dir = root; document.body.remove();
      for (const [style, dir] of ways) { const b = document.documentElement.appendChild(document.createElement('body')); b.dir = dir; b.style.cssText = style;
        b.innerHTML = '<div style="width: 1580px; height: 900px"></div>'; }
      scrollTo(-100, 0); const left = scrollX; scrollTo(100, 0); const right = scrollX, last = document.documentElement.lastElementChild; scrollTo(0, 0); last.scrollLeft = 50; last.scrollLeft = -50;
      const own = last.scrollLeft; while (document.documentElement.lastElementChild.localName == 'body' && document.body != last) document.body.remove(); return [left, right, own]; }"""
    shown, hidden = "margin: 0", "margin: 0; display: none"
    for root, ways, wanted, what in [
        ("rtl", [(hidden, "ltr")], [0, 0, 0], "without a body that is shown nothing is there to scroll"),
        ("rtl", [(hidden, "ltr"), (shown, "rtl")], [-100, 0, 0], "a body that is not displayed does not give the page its direction, but the next"),
        ("ltr", [(hidden, "rtl"), (shown, "ltr")], [0, 100, 0], "the other way around too"),
        ("ltr", [(shown, "ltr"), (shown, "rtl")], [0, 100, 0], "of two that are the first does"),
        ("rtl", [(hidden + "; overflow: hidden", "rtl"), (shown + "; overflow: hidden; width: 200px", "rtl")], [-100, 0, 0],
         "and the overflow of the one that is shown is the viewport's, not its own"),
    ]:
        answer = flint.ask("evaluate", source=source, args=[root, ways])
        check(answer == {"value": wanted}, what, answer)


def into_view(flint, origin):
    """The inline start and end that scrollIntoView goes to are those of what scrolls (CSSOM View, "scroll an element into view")."""
    flint.ask("navigate", url=origin + "/other")
    # 100px of 1000 in a port of 300, 400px from the left end of the content; then as much on the page, whose port is 1280px of 4000.
    source = """(dir, inside, how) => { document.documentElement.dir = inside ? (dir == 'rtl' ? 'ltr' : 'rtl') : dir;
      document.body.innerHTML = inside ? `<div id=s dir=${dir} style="width: 300px; height: 50px; overflow: auto"><div style="width: 1000px; height: 20px"><div id=e style="position: relative; width: 100px; height: 20px"></div></div></div>`
        : '<div style="width: 4000px; height: 20px"><div id=e style="position: relative; width: 100px; height: 20px"></div></div>'; document.body.style.margin = 0;
      const e = document.getElementById('e'), s = document.getElementById('s'), port = s ? s.getBoundingClientRect() : {left: 0, right: innerWidth}; e.style.left = (dir == 'rtl' ? -1 : 1) * (inside ? 400 : 1900) + 'px';
      e.scrollIntoView({inline: how, block: 'nearest'}); const at = e.getBoundingClientRect(); const r = [at.left - port.left, port.right - at.right]; if (s) s.scrollLeft = 0; scrollTo(0, 0); return r; }"""
    for inside, room in [(True, 200), (False, 1180)]:
        where = "a box" if inside else "the page"
        for how, ltr, rtl in [("start", [0, room], [room, 0]), ("end", [room, 0], [0, room]), ("center", [room / 2] * 2, [room / 2] * 2), ("nearest", [room, 0], [0, room])]:
            for direction, wanted in [("ltr", ltr), ("rtl", rtl)]:
                answer = flint.ask("evaluate", source=source, args=[direction, inside, how])
                check(answer == {"value": wanted}, f"inline {how} in {where} that runs {direction}", answer)


def goes_back(flint, origin):
    """A place to the left of the page's start is the history entry's, and back restores it."""
    flint.ask("navigate", url=origin + "/rtl")
    flint.ask("scroll", x=-250.25, y=40)
    flint.ask("navigate", url=origin + "/other")
    flint.ask("back")
    answer = flint.ask("evaluate", source="() => [location.pathname, scrollX, scrollY]")
    check(answer == {"value": ["/rtl", -250.25, 40]}, "back scrolls a page to the left as it was", answer)


def seen(flint, origin):
    """Intersection observers are told what the containers around an element, up to their root, leave of it."""
    flint.ask("navigate", url=origin + "/seen")
    height = flint.ask("evaluate", source="() => innerHeight")["value"]

    def told(steps, wanted, what):
        answer = flint.ask("evaluate", source="() => after(() => { %s })" % steps)
        check(answer == {"value": wanted}, what, answer)

    told("window.o = new IntersectionObserver(told); o.observe($('box')); o.observe($('free')); o.observe($('box'))",
         [["box", False, 0, 0, 0, height], ["free", height > 700, 0.5 if height == 720 else 0, 700, height - 700, height]],
         "each element is told of once at first, in the order observed")
    told("", [], "nothing is told while nothing changes")
    told("$('port').scrollTop = 75", [["box", True, 0.5 + 0.125, 80, 25, height]], "a scroll container's content is seen through its padding box")
    told("$('port').scrollTop = 100", [], "no threshold is passed between")
    told("scrollTo(0, 200)", [["box", False, 0, 0, 0, height]], "what is scrolled out of the viewport is not seen")
    told("scrollTo(0, 0); o.disconnect(); $('port').scrollTop = 0", [], "an observer that is disconnected is told nothing")
    told("window.p = new IntersectionObserver(told, { root: $('port'), rootMargin: '0px 0px 50% 0px', threshold: [0.25, 1] }); p.observe($('box')); p.observe($('free'))",
         [["box", False, 0, 155, 0, 150], ["free", False, 0, 0, 0, 0]], "below the lowest threshold an element is not intersecting, nor is one outside of the root")
    told("$('port').scrollTop = 10", [["box", True, 0.25, 145, 10, 150]], "a margin makes the root larger")
    told("$('port').scrollTop = 60; ", [["box", True, 1, 95, 40, 150]], "each threshold that is passed is told")
    told("p.unobserve($('box')); $('port').scrollTop = 500", [], "an element that is unobserved is told of no more")
    told("window.q = new IntersectionObserver(told); q.observe(frames[0].document.getElementById('inner'))",
         [["inner", True, 0.75, 0, 60, height]] if height == 720 else [["inner", False, 0, 0, 0, height]], "an element in a frame is seen through the frame, in the frame's own coordinates")
    told("document.querySelector('iframe').style.display = 'none'", [["inner", False, 0, 0, 0, 0]] if height == 720 else [], "a frame that is not rendered shows nothing")
    answer = flint.ask("evaluate", source="""async () => { q.disconnect(); const order = [], o = new IntersectionObserver((r, me) => order.push('told', r.length, me === o));
        requestAnimationFrame(() => { order.push('frame'); o.observe($('port')); Promise.resolve().then(() => order.push('job')); }); await frame(); await frame(); return order; }""")
    check(answer == {"value": ["frame", "job", "told", 1, True]}, "what a frame's callbacks observe is looked at in that frame, and told in a task after it", answer)
    answer = flint.ask("evaluate", source="""async () => { const o = new IntersectionObserver(() => { throw 1; }); o.observe($('port'));
        await new Promise(r => requestAnimationFrame(() => queueMicrotask(r))); await 0; const early = o.takeRecords().length; await frame(); o.disconnect(); return early; }""")
    check(answer == {"value": 0}, "nothing is queued before the frame has looked", answer)

    # The first look tells of each box; after it a style moves two of them in, by an animation and by a transition, and nothing else changes.
    answer = flint.ask("evaluate", source="""async () => { const style = document.createElement('style'), seen = { played: [], turned: [], still: [] }, names = Object.keys(seen);
        style.textContent = `@keyframes in { from { left: -500px } to { left: 50px } } .moves { position: fixed; top: 0; left: -500px; width: 9px; height: 9px; transition: left 0.1s linear }
            .played.go { animation: in 0.1s linear forwards; transition: none } .turned.go { left: 50px }`;
        document.head.append(style); const boxes = names.map(name => { const box = document.createElement('div'); box.className = 'moves ' + name; document.body.append(box); return box; });
        const o = new IntersectionObserver(list => list.forEach(e => seen[e.target.classList[1]].push(e.isIntersecting))); boxes.forEach(box => o.observe(box)); await frame(); await frame();
        boxes.slice(0, 2).forEach(box => box.classList.add('go')); await new Promise(r => setTimeout(r, 500)); o.disconnect(); boxes.forEach(box => box.remove()); style.remove(); return seen; }""")
    check(answer == {"value": {"played": [False, True], "turned": [False, True], "still": [False]}}, "a box that an animation or a transition alone moves is told of", answer)

    # A frame that sets its domain is of another origin-domain than the page around it.
    for sets, bounds in [("", height), ("document.domain = document.domain", None)]:
        answer = flint.ask("evaluate", source="""async sets => { const f = document.createElement('iframe'); f.src = '/seen-within'; f.style.top = '0px'; document.body.append(f); await new Promise(r => f.onload = r);
            const run = f.contentWindow.eval; run(sets); const entry = run(`new Promise(r => { const o = new IntersectionObserver(l => { o.disconnect(); r(l[0]); }, { rootMargin: '10px' }); o.observe(document.getElementById('inner')); })
                .then(e => JSON.stringify([e.isIntersecting, e.intersectionRatio, e.rootBounds && e.rootBounds.height]))`); const found = JSON.parse(await entry); f.remove(); return found; }""", args=[sets])
        check(answer == {"value": [True, 1, bounds and bounds + 20]}, f"a frame that {'may see the page is told' if bounds else 'may not see the page is not told'} of its size", answer)


    # What is seen goes out of a turned frame and back as the rectangles around it, which are larger than it is.
    for how, wanted in [("rotate(45deg)", [True, 1, 0, 0, 50, 80]), ("skewX(30deg)", [True, 1, 0, 0, 50, 80]), ("scale(0.5)", [True, 1, 0, 0, 50, 80]), ("rotate(45deg) translateX(-2000px)", [False, 0, 0, 0, 0, 0])]:
        answer = flint.ask("evaluate", source="""async how => { const f = document.createElement('iframe'); f.src = '/seen-within'; f.style.cssText = `top: 200px; transform: ${how}`; document.body.append(f); await new Promise(r => f.onload = r);
            const e = await new Promise(r => { const o = new IntersectionObserver(l => { o.disconnect(); r(l[0]); }); o.observe(f.contentDocument.getElementById('inner')); }); f.remove();
            const s = e.intersectionRect; return [e.isIntersecting, e.intersectionRatio, s.x, s.y, s.width, s.height]; }""", args=[how])
        check(answer == {"value": wanted}, f"what is seen of an element in a frame under {how} is within the element", answer)

    # Each kind of box, all looked at in one frame, and each where getBoundingClientRect has it.
    answer = flint.ask("evaluate", source="""async () => { const all = document.createElement('div'); all.style.cssText = 'position: absolute; top: 0; left: 600px; width: 200px';
        all.innerHTML = `<p>block</p><span>a line that goes on over more than one line of the box</span><span>before<b style="display: block; height: 30px; margin-left: -20px">within</b>after<i style="display: block; height: 9px">more</i></span>
            <table><caption>the caption</caption><tr><td>cell</td></tr></table><svg width=40 height=40><g><rect x=5 y=6 width=7 height=8 /></g></svg><p style="display: none">none</p><p style="display: contents">contents</p><img width=5 height=6>`;
        document.body.append(all); const parts = [...all.querySelectorAll('*')], side = r => [r.x, r.y, r.width, r.height].join(), told = await new Promise(r => { const o = new IntersectionObserver(l => { o.disconnect(); r(l); });
            parts.toReversed().forEach(part => o.observe(part)); }); const wrong = told.filter(e => side(e.boundingClientRect) !== side(e.target.getBoundingClientRect())).map(e => e.target.localName);
        const seen = told.filter(e => e.isIntersecting).length, split = side(all.children[2].getBoundingClientRect()), shape = told.find(e => e.target.localName === 'rect').boundingClientRect; all.remove();
        return [told.length === parts.length, wrong, parts.length - seen, split.startsWith('580,'), shape.width, shape.height]; }""")
    check(answer == {"value": [True, [], 2, True, 7, 8]}, "each of many observed elements is where getBoundingClientRect has it", answer)


PARTS = [scrolling, tables, grids, locals_, leftward, bodies, into_view, goes_back, seen]


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher_of(sys.argv[1]), [origin], folder)
        for part in PARTS:
            if not sys.argv[2:] or part.__name__ in sys.argv[2:]:
                part(flint, origin)
        flint.close()
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
