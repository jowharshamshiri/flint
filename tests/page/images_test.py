"""What `img` elements show, SVG files among it, and when a page's fonts and pictures are there, through `flint run`
(docs/specification.md F11, HTML §4.8.4.3).

    images_test.py FLINT [PART...]

Colors are read from the screenshot's pixels. The pages are served by this driver on loopback. FLINT is the launcher of a
flint_runtime folder.
"""

import base64
import http.server
import os
import struct
import sys
import tempfile
import threading
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

NS = "xmlns='http://www.w3.org/2000/svg'"
RED, GREEN, BLUE, WHITE = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)
SVG = "image/svg+xml"
FILES = {
    "/sized.svg": (SVG, f"<svg {NS} width='40' height='20'><rect width='40' height='20' fill='lime'/></svg>"),
    "/ground.svg": (SVG, f"<svg {NS} width='40' height='20' style='color: lime; background: currentcolor'><rect width='20' height='20' fill='blue'/></svg>"),
    "/wide.svg": (SVG, f"<svg {NS} viewBox='0 0 96 12'><rect width='96' height='12' fill='blue'/></svg>"),
    "/ratio.svg": (SVG, f"<svg {NS} viewBox='0 0 2 1'><rect width='2' height='1' fill='blue'/></svg>"),
    "/chosen.svg": (SVG, f"""<svg {NS} xmlns:l="http://www.w3.org/1999/xlink" width="20" height="20">
<style>use:not(:target) {{ display: none }}</style><defs><rect id="r" width="20" height="20"/></defs>
<use id="green" l:href="#r" fill="lime"/><use id="red" href="#r" fill="red"/></svg>"""),
    "/moved.svg": (SVG, f"""<svg {NS} width="40" height="20"><g id="g"><rect width="10" height="20" fill="blue"/></g>
<use href="#g" x="20"/><g id="loop"><use href="#loop"/></g></svg>"""),
    "/inert.svg": (SVG, f"""<svg {NS} width="20" height="20"><script>document.documentElement.remove()</script>
<image href="/asked.png" width="20" height="20"/><rect width="20" height="20" fill="lime"/></svg>"""),
    "/instead": ("text/html", """<!doctype html><style>body { font: 16px/20px serif } img { width: 100px; aspect-ratio: 1 / 2 }</style><p><img id=a alt="a text of its own" src=none.png></p>
<img id=b src=none.png><img id=c alt="a text of its own" src=/late.png>"""),
    "/broken.svg": (SVG, f"<svg {NS} width='20' height='20'><rect></svg>"),
    "/other.svg": (SVG, "<html xmlns='http://www.w3.org/1999/xhtml'/>"),
    "/typeless.svg": ("text/plain", f"<svg {NS} width='20' height='20'/>"),
    "/": ("text/html", """<!doctype html><style>body{margin:0} img{position:absolute;left:0}</style>
<img src=sized.svg style="top:0"><img src=sized.svg width=80 style="top:20px">
<img src=ratio.svg style="top:100px;width:100px;height:100px;object-fit:contain">
<img src=chosen.svg#green style="top:200px"><img src=chosen.svg#red style="top:220px"><img src=moved.svg style="top:240px">
<img src=inert.svg style="top:260px"><img src=ground.svg style="left:200px;top:0">
<img src=wide.svg style="left:300px;top:0.29px;height:12.5px"><img src=wide.svg style="left:300px;top:12.79px;height:12.5px">
<img src=ratio.svg style="top:300px;height:50px"><img srcset="sized.svg 2x" style="top:400px">
<img class=bad src=broken.svg><img class=bad src=other.svg><img class=bad src=typeless.svg>
<script>window.failed = []; for (const i of document.querySelectorAll('.bad')) i.onerror = () => failed.push(i.getAttribute('src'));</script>"""),
}


def png(color, side=1):
    """A PNG file of one color, so many pixels wide and high."""
    out = b"\x89PNG\r\n\x1a\n"
    for kind, data in [(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0)), (b"IDAT", zlib.compress((b"\0" + bytes(color) * side) * side)), (b"IEND", b"")]:
        out += struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return out


# What a style uses comes late: the page has loaded by the time that it is asked for.
FILES["/late.png"] = ("image/png", png(GREEN))
FILES["/late"] = ("text/html", """<!doctype html><style>@font-face{font-family:late;src:url(late.ttf)}
body{margin:0;font:40px late} div{width:40px;height:20px;background:url(late.png)}</style><body onload="atLoad = {value: document.querySelector('span').offsetWidth}"><p style="margin:0"><span>iiii</span></p><div></div>""")
# After the load event script changes what the styles use without an end.
FILES["/later"] = ("text/html", """<!doctype html><div id=d style="width:40px;height:20px"></div><script>let n = 0;
const next = () => { d.style.backgroundImage = 'url(late.png?' + n++ + ')'; }; onload = () => { next(); setInterval(next, 20); };</script>""")
FILES["/gone"] = ("text/html", "<!doctype html><style>@font-face{font-family:g;src:url(gone.ttf)} p{font:20px g;background:url(gone.png)}</style><p>x</p>")
FILES["/held"] = ("text/html", "<!doctype html><style>@font-face{font-family:h;src:url(held.ttf)} p{font:20px h}</style><p>x</p>")
# The first frame's callback asks the server whether the font was asked for, and the page does nothing else until it has the answer.
FILES["/early"] = ("text/html", """<!doctype html><link rel=stylesheet href=early.css><p>x</p><script>requestAnimationFrame(() => {
const x = new XMLHttpRequest; x.open('GET', '/was-asked', false); x.send(); window.early = x.responseText; });</script>""")
FILES["/early.css"] = ("text/css", "@font-face{font-family:e;src:url(early.ttf)} p{font:20px e}")
# Files with a width or a height of zero, and the sizes that WPT's css-sizing/svg-intrinsic-size-zero-img-and-object wants of them.
ZERO = [("width='100' height='0' viewBox='0 0 1 1'", "", [100, 100]), ("width='100' height='0'", "", [100, 0]), ("width='0' height='100' viewBox='0 0 1 1'", "", [0, 100]),
        ("width='0' height='100'", "", [0, 100]), ("width='0' height='0' viewBox='0 0 1 1'", "", [0, 0]),
        ("width='100' height='0' viewBox='0 0 2 1'", "aspect-ratio: 1 / 1", [100, 100]), ("width='100' height='0'", "aspect-ratio: 1 / 1", [100, 100])]
for number, (root, _, _) in enumerate(ZERO):
    FILES[f"/zero{number}.svg"] = (SVG, f"<svg {NS} {root}/>")
FILES["/zero"] = ("text/html", "<!doctype html><style>img { display: block }</style>" + "".join(f"<img src=zero{number}.svg style='{style}'>" for number, (_, style, _) in enumerate(ZERO)))
# Files at two of their pixels to one of the page's, and the natural sizes that they have: the density is of a file's own width and height.
DENSE = [("", [300, 150]), ("width='60'", [30, 150]), ("height='40'", [300, 20]), ("width='60' height='40'", [30, 20]), ("viewBox='0 0 2 1'", [300, 150]),
         ("viewBox='0 0 1 1'", [150, 150]), ("width='60' viewBox='0 0 2 1'", [30, 15]), ("height='40' viewBox='0 0 2 1'", [40, 20])]
for number, (root, _) in enumerate(DENSE):
    FILES[f"/dense{number}.svg"] = (SVG, f"<svg {NS} {root}/>")
FILES["/dense"] = ("text/html", "<!doctype html>" + "".join(f"<img srcset='dense{number}.svg 2x'>" for number in range(len(DENSE))))
# What a script has styles use once the page is laid out: pictures that are only painted, and later one that a box has its size from.
FILES["/repaints"] = ("text/html", """<!doctype html><style>body { margin: 0 } div { position: absolute; top: 0; width: 20px; height: 20px } span { position: absolute; top: 40px }
.go #a { background: url(late.png?a) } .go #b { left: 20px; background: red; mask: url(late.svg?b) } .go #c { left: 40px; border: 5px solid red; border-image: url(late.png?c) 1; width: 10px; height: 10px }
.more span::before { content: url(late.png?d) }</style><div id=a></div><div id=b></div><div id=c></div><span id=d></span><script>
const wait = time => new Promise(r => setTimeout(r, time)), places = () => [a.offsetWidth, b.offsetLeft, c.offsetWidth, d.offsetWidth];
const go = async () => { document.body.className = 'go'; const first = places(); await wait(1000); return [first, places()]; };
const more = async () => { document.body.className += ' more'; const first = d.offsetWidth; for (let i = 0; i < 200 && !d.offsetWidth; i++) await wait(20); return [first, d.offsetWidth > 0]; };</script>""")
# Two images of one picture, of which half comes before the script, and the rest once the page asks for it; a later request for it has nothing until then.
# A lazy one far down asks for it too.
FILES["/pair.js"], FILES["/pair-goes-on"] = ("text/javascript", "0"), ("text/plain", "yes")
FILES["/pair"] = ("text/html", """<!doctype html><img id=one src=pair.png><img id=two src=pair.png><script src=pair.js></script>
<div style="height: 9000px"></div><img id=far loading=lazy src=pair.png><script>
const widths = () => [one, two, far].map(i => i.naturalWidth), seen = [widths(), one.offsetWidth === two.offsetWidth], ended = [];
for (const i of [one, two, far]) i.onload = () => ended.push(i.id);
(async () => { far.scrollIntoView(); await new Promise(r => requestAnimationFrame(() => setTimeout(r, 200))); seen.push(widths()); await fetch('pair-goes-on'); })();</script>""")
# A sheet that blocks rendering comes late: until then the page has no style that a transition goes from.
FILES["/blocked"] = ("text/html", "<!doctype html><link rel=stylesheet href=late.css><p>x</p>")
FILES["/late.css"] = ("text/css", "p { color: green; transition: 100s step-end }")
FILES["/green.png"], FILES["/red.png"], FILES["/late-red.png"], FILES["/pair.png"] = [("image/png", png(color, 40)) for color in (GREEN, RED, RED, GREEN)]
FILES["/shown"] = ("text/html", """<!doctype html><style>body { margin: 0 } img { position: absolute; left: 0 }</style>
<picture><source srcset="green.png 2x"><img id=a style="top: 0"></picture><img id=b src=green.png style="top: 40px">
<img id=c src=green.png style="top: 100px; width: 200px; height: 100px; border: 5px solid; transform: scale(0.5)">""")
FILES["/choosing"] = ("text/html", """<!doctype html><style>body { margin: 0 }</style><picture><source media="(max-width: 200px)" srcset=red.png>
<img src=green.png style="display: block"></picture>""")
FILES["/chooses"] = ("text/html", """<!doctype html><iframe src=choosing style="width: 300px; height: 100px"></iframe>""")
FILES["/lazy"] = ("text/html", """<!doctype html><style>img { width: 40px; height: 40px }</style><img src="green.png?eager"><img loading=lazy src="green.png?near">
<img id=none loading=lazy src="green.png?none" style="display: none"><div style="overflow: hidden; height: 0"><img loading=lazy src="green.png?inside"></div>
<div id=box style="overflow: auto; width: 100px; height: 100px"><div style="height: 9000px"></div><img loading=lazy src="green.png?scrolled"></div>
<div style="height: 9000px"></div><img id=far loading=lazy src="green.png?far"><div style="height: 9000px"></div>
<iframe id=f srcdoc='<img loading=lazy src="green.png?framed">'></iframe>""")
# Masks: each box is red with an icon's left half, but for what it says. OTHER is the origin of a second server.
ICON = f"<svg {NS} viewBox='0 0 2 2'><rect width='1' height='2'/></svg>"
FILES["/icon.svg"] = FILES["/shared.svg"] = FILES["/late.svg"] = (SVG, ICON)
FILES["/view.svg"] = (SVG, f"<svg {NS} viewBox='0 0 2 2'><style>rect:not(:target) {{ display: none }}</style><rect id='a' width='1' height='2'/><rect id='b' x='1' width='1' height='2'/></svg>")
FILES["/masks"] = ("text/html", f"""<!doctype html><style>body {{ margin: 0 }} div {{ position: absolute; top: 0; width: 20px; height: 20px; background: red }}</style>
<div style="left: 0; mask-image: url(icon.svg)"></div><div style="left: 20px; -webkit-mask-image: url(late.svg)"></div>
<div style="left: 40px; mask: url(broken.svg)"></div><div style="left: 60px; mask: url(gone.svg), url(icon.svg)"></div>
<div style="left: 80px; mask: url(OTHER/icon.svg)"></div><div style="left: 100px; mask: url(OTHER/shared.svg)"></div>
<div style="left: 120px; mask: url(green.png) 0 0 / 5px 20px no-repeat"></div><div style="left: 140px; mask: url(&quot;data:image/svg+xml,{ICON.replace('<', '%3C').replace('>', '%3E')}&quot;)"></div>
<div style="left: 160px; mask: url(view.svg#b)"></div><div style="left: 180px; mask: url(view.svg#a)"></div>
<div style="left: 200px; background: url(OTHER/green.png)"></div><div style="left: 220px; mask: image-set(url(late-red.png) type('image/gif'), url(icon.svg) type('image/svg+xml'))"></div>
<div style="left: 240px; mask: url(OTHER/green.png)"></div><div style="left: 260px; mask: url(#none)"></div>
<div style="left: 280px; mask: cross-fade(url(green.png) 100%, url(green.png)) 0 0 / 5px 20px no-repeat"></div>""")
ASKED = []
EARLY = threading.Event()
HELD = threading.Event()
HALF, REST = threading.Event(), threading.Event()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ASKED.append(self.path)
        kind, body = FILES.get(self.path.split("?")[0], ("text/plain", ""))
        if self.path == "/early.ttf":
            EARLY.set()
        if self.path == "/was-asked":
            # Requests of two connections may be read in either order.
            body = "yes" if EARLY.wait(0.3) else "no"
        body = body if isinstance(body, bytes) else body.encode()
        if self.path.startswith("/late."):
            time.sleep(0.3)
        if self.path == "/held.ttf":
            HELD.wait(20)
        if self.path == "/pair.js":
            HALF.wait(5)
            time.sleep(0.3)
        if self.path == "/pair-goes-on":
            REST.set()
        if self.path == "/pair.png" and ASKED.count("/pair.png") > 1:
            REST.wait(5)
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        if self.path == "/shared.svg":
            self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin", "none was given"))
        try:
            self.end_headers()
            if self.path == "/pair.png":
                # All but its end chunk, so that its size is there.
                self.wfile.write(body[:-12])
                HALF.set()
                REST.wait(5)
                body = body[-12:]
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # The page had gone before its late file came.

    def log_message(self, *args):
        pass


def pixels(png):
    """The rows of an RGBA8 PNG whose rows may be filtered in any way."""
    at, data, width = 8, b"", 0
    while at < len(png):
        length, kind = struct.unpack(">I4s", png[at:at + 8])
        if kind == b"IHDR":
            width = struct.unpack(">I", png[at + 8:at + 12])[0]
            assert png[at + 16:at + 18] == b"\x08\x06", "RGBA8"
        if kind == b"IDAT":
            data += png[at + 8:at + 8 + length]
        at += 12 + length
    raw, stride, rows, before = zlib.decompress(data), width * 4, [], bytearray(width * 4)
    for start in range(0, len(raw), stride + 1):
        how, row = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        for i in range(stride):
            a, b, c = row[i - 4] if i > 3 else 0, before[i], before[i - 4] if i > 3 else 0
            p = a + b - c
            paeth = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
            row[i] = (row[i] + [0, a, b, (a + b) // 2, paeth][how]) & 255
        rows.append(row)
        before = row
    return rows


def files(flint, origin):
    """SVG files as `img` elements show them."""
    flint.ask("navigate", url=origin + "/")
    rows = pixels(base64.b64decode(flint.ask("screenshot")["base64"]))
    for x, y, color, what in [
        (39, 19, GREEN, "a file is drawn at its natural size"), (41, 10, WHITE, "and no further"),
        (79, 59, GREEN, "one with a natural size and no view box is scaled whole"),
        (50, 120, WHITE, "object-fit keeps a view box's ratio"), (50, 150, BLUE, "within its box"),
        (10, 210, GREEN, "the URL's fragment is the file's :target"), (10, 230, RED, "and another gives another picture"),
        (5, 250, BLUE, "an element that is used is drawn where it is"), (25, 250, BLUE, "and where it is used"),
        (15, 250, WHITE, "and not between"), (10, 270, GREEN, "a file's script does not run"),
        (99, 349, BLUE, "a width follows from the height and the ratio"), (101, 325, WHITE, "and no more"),
        (210, 10, BLUE, "a file's shapes are over the background of its root"), (239, 19, GREEN, "which covers the picture, in its own color"), (241, 10, WHITE, "and no more"),
        (300, 18, BLUE, "a picture 100 by 12.5 px is as wide as its box wherever that begins"), (399, 18, BLUE, "on both sides"),
        (350, 12, BLUE, "and has no gap to the next"), (350, 13, BLUE, "below"), (350, 25, WHITE, "and ends with it"),
        (19, 409, GREEN, "a 2x source has half its natural size"), (21, 405, WHITE, "in each direction"),
    ]:
        check(tuple(rows[y][x * 4:x * 4 + 3]) == color, what, (x, y, tuple(rows[y][x * 4:x * 4 + 4])))
    check("/asked.png" not in ASKED, "nothing that a file names is fetched", ASKED)
    failed = flint.ask("evaluate", source="() => failed.sort()", args=[])
    check(failed == {"value": ["broken.svg", "other.svg", "typeless.svg"]}, "what is no SVG file fails", failed)


def late(flint, origin):
    """The answer to navigate comes with the fonts and pictures that the page's styles use."""
    flint.ask("navigate", url=origin + "/late")
    seen = flint.ask("screenshot")["base64"]
    asked = [path for path in ASKED if path.startswith("/late.")]
    check(sorted(asked) == ["/late.png", "/late.ttf"], "what the styles use is asked for once", asked)
    wide = "() => document.querySelector('span').offsetWidth"
    width = flint.ask("evaluate", source=wide, args=[])
    check(flint.ask("evaluate", source="() => atLoad.value", args=[]) == width, "the load event comes after them: a page measures its text there", width)
    time.sleep(0.6)
    check(flint.ask("screenshot")["base64"] == seen, "a page is drawn with the font and the picture that came last")
    check(flint.ask("evaluate", source=wide, args=[]) == width, "and measured with them", width)
    began = time.monotonic()
    answer = flint.ask("navigate", url=origin + "/later")
    took = time.monotonic() - began
    check(isinstance(answer, dict) and took < 0.25, "what script has the styles use after the load event is not waited for", (answer, took))
    answer = flint.ask("navigate", url=origin + "/gone")
    check(isinstance(answer, dict), "a font and a picture that are not there do not hold it", answer)


def repaints(flint, origin):
    """Pictures that come after the page was laid out are painted, whether or not they move a box."""
    def row(y):
        shown = pixels(base64.b64decode(flint.ask("screenshot")["base64"]))
        return shown if y is None else [tuple(shown[y][x * 4:x * 4 + 3]) for x in range(len(shown[y]) // 4)]
    flint.ask("navigate", url=origin + "/repaints")
    check(set(row(10)) == {WHITE}, "nothing is there at first")
    answer = flint.ask("evaluate", source="() => go()")
    check(answer == {"value": [[20, 20, 20, 0]] * 2}, "pictures that are only painted move nothing as they come", answer)
    # Nothing else has changed since: these are drawn for the pictures alone.
    found = row(10)
    check((found[10], found[25], found[35], found[42]) == (GREEN, RED, WHITE, WHITE), "a background is painted once it comes, and a mask lets through what its picture covers", found[:60])
    check(row(2)[42] == GREEN, "and a border image of one pixel has the corners, in place of the border")
    answer = flint.ask("evaluate", source="() => more()")
    check(answer == {"value": [0, True]}, "a picture in a content gives its box a size as it comes", answer)
    check([tuple(line[:3]) for line in row(None)[40:80]].count(GREEN) == 1, "and is there")


def early(flint, origin):
    """The fonts of a document's styles are asked for once it is parsed, before its first frame."""
    flint.ask("navigate", url=origin + "/early")
    check(flint.ask("evaluate", source="async () => { while (!window.early) await new Promise(r => setTimeout(r, 5)); return early; }", args=[]).get("value") == "yes",
          "a font is asked for before the first frame's callbacks run", ASKED)


def instead(flint, origin):
    """The text of a picture that does not come stands in its place, in a box as any inline one, which no width or ratio sizes."""
    flint.ask("navigate", url=origin + "/instead")
    sizes = """() => ['a', 'b', 'c'].map(id => { const r = document.getElementById(id).getBoundingClientRect(); return [r.width === 100, r.height === 200]; }).flat()"""
    seen = flint.ask("evaluate", source=sizes, args=[]).get("value")
    check(seen == [False, False, True, True, True, True], "a picture that is missing is its text where it has one", seen)


def zero(flint, origin):
    """A width or a height of zero is a natural size, and the view box's ratio gives a height of zero what the width makes of it."""
    flint.ask("navigate", url=origin + "/zero")
    sizes = "() => [...document.images].map(image => { const box = image.getBoundingClientRect(); return [box.width, box.height]; })"
    seen = flint.ask("evaluate", source=sizes, args=[]).get("value")
    check(seen == [size for _, _, size in ZERO], "a file with a side of zero has the size that its view box and its box give", seen)


def dense(flint, origin):
    """The density divides the width and the height that a file has, not what the default object size gives it."""
    flint.ask("navigate", url=origin + "/dense")
    seen = flint.ask("evaluate", source="() => [...document.images].map(image => [image.naturalWidth, image.naturalHeight])", args=[]).get("value")
    check(seen == [size for _, size in DENSE], "a file at a density of 2 has half of its own sizes and the whole of the default ones", seen)


def blocked(flint, origin):
    """The first styles that count are those with the sheets that block rendering."""
    flint.ask("navigate", url=origin + "/blocked")
    seen = flint.ask("evaluate", source="() => getComputedStyle(document.querySelector('p')).color", args=[]).get("value")
    check(seen == "rgb(0, 128, 0)", "no transition goes from what a page is before its sheets are there", seen)


def shown(flint, origin):
    """An image is drawn and measured by the source that its element has chosen, and stays until the one after it has come."""
    flint.ask("navigate", url=origin + "/shown")
    drawn = lambda: pixels(base64.b64decode(flint.ask("screenshot")["base64"]))
    color = lambda rows, x, y: tuple(rows[y][x * 4:x * 4 + 3])
    rows = drawn()
    check((color(rows, 19, 19), color(rows, 21, 10)) == (GREEN, WHITE), "a picture's 2x source has half its natural size", color(rows, 21, 10))
    sizes = flint.ask("evaluate", source="() => [a.width, b.width, c.width, c.height, c.naturalWidth]", args=[]).get("value")
    check(sizes == [20, 40, 200, 100, 40], "width and height are of the content box, without its transform", sizes)
    seen = flint.ask("evaluate", source="""async () => { b.src = 'late-red.png'; await null; const before = [b.complete, b.naturalWidth, b.currentSrc.endsWith('green.png')];
        window.came = new Promise(r => { b.onload = r }); return before; }""", args=[]).get("value")
    check(seen == [False, 40, True], "an image stays the element's until the one after it has come", seen)
    check(color(drawn(), 30, 60) == GREEN, "and is drawn until then")
    flint.ask("evaluate", source="async () => { await came }", args=[])
    check(color(drawn(), 30, 60) == RED, "when the other takes its place")
    before = ASKED.count("/green.png")
    seen = flint.ask("evaluate", source="() => { const i = new Image; i.src = 'green.png'; return [i.complete, i.naturalWidth]; }", args=[]).get("value")
    time.sleep(0.2)
    check(seen == [True, 40] and ASKED.count("/green.png") == before, "one that the document had is there at once, and is not asked for again", (seen, ASKED))


def chooses(flint, origin):
    """The images of a frame choose among their sources again when it has another size."""
    flint.ask("navigate", url=origin + "/chooses")
    seen = flint.ask("evaluate", source="""async () => { const f = document.querySelector('iframe'), i = f.contentDocument.querySelector('img'), out = [i.currentSrc];
        const came = new Promise(r => { i.onload = r }); f.style.width = '150px'; await came; out.push(i.currentSrc); return out.map(u => u.split('/').pop()); }""", args=[]).get("value")
    check(seen == ["green.png", "red.png"], "another size of the viewport has an image choose again", seen)


def pair(flint, origin):
    """A script finds all the images of one picture with its size or none, however their requests would have been answered: they share one."""
    flint.ask("navigate", url=origin + "/pair")
    seen, ended = flint.ask("evaluate", source="() => [seen, ended]", args=[]).get("value")
    check(seen == [[40, 40, 0], True, [40, 40, 40]], "images of one picture have its size together, and a lazy one once it asks", seen)
    check(ended == ["one", "two", "far"], "each has its load event, in the order in which they asked", ended)
    check(ASKED.count("/pair.png") == 1, "the picture is asked for once", ASKED)


def lazy(flint, origin):
    """A lazy image is asked for once it comes near the viewport, through its scroll containers and frames, and holds no load event."""
    flint.ask("navigate", url=origin + "/lazy")
    asked = lambda: sorted(path.split("?")[1] for path in ASKED if path.startswith("/green.png"))
    flint.ask("evaluate", source="() => new Promise(r => requestAnimationFrame(() => setTimeout(r, 100)))", args=[])
    check(asked() == ["eager", "inside", "near"], "those near the viewport load, and no others", asked())
    for scroll, name, what in [("far.scrollIntoView()", "far", "one that the page is scrolled to"), ("box.scrollTop = 1e6", "scrolled", "one in a scroll container that is"),
                               ("none.style.display = 'inline'", "none", "one that is rendered from then on"), ("f.scrollIntoView()", "framed", "one in a frame that is")]:
        flint.ask("evaluate", source=f"() => {{ {scroll}; scrollTo(0, {'scrollY' if name in ('far', 'framed') else 0}); return new Promise(r => requestAnimationFrame(() => setTimeout(r, 100))) }}", args=[])
        check(name in asked(), f"and so does {what}", asked())
    seen = flint.ask("evaluate", source="""async () => { scrollTo(0, 0); const i = new Image; i.loading = 'lazy'; i.sizes = 'auto'; i.style.cssText = 'width: 30px; height: 10px'; i.srcset = 'green.png?small 40w, red.png?large 400w';
        const next = () => new Promise(r => { i.onload = () => r(i.currentSrc.split('?')[1]) }), first = next(); document.body.prepend(i); const out = [await first], second = next(); i.style.width = '300px';
        out.push(await second); i.style.cssText = 'width: auto; height: auto'; out.push(i.width, i.height); return out; }""", args=[]).get("value")
    check(seen == ["small", "large", 300, 150], "sizes=auto chooses by the width of the element, which its image does not size", seen)


def masks(flint, origin):
    """The images of masks, which are fetched with CORS: one that does not come hides its box."""
    flint.ask("navigate", url=origin + "/masks")
    rows = pixels(base64.b64decode(flint.ask("screenshot")["base64"]))
    left, right, thin, none = (RED, WHITE), (WHITE, RED), (RED, WHITE, WHITE), (WHITE, WHITE)
    for x, expected, what in [
        (0, left, "an SVG file"), (20, left, "one that the load event waits for"), (40, none, "a broken one"), (60, left, "one over a layer that does not come"),
        (80, none, "one of another origin that does not share it"), (100, left, "one of another origin that does"), (120, thin, "a PNG file"),
        (140, left, "a data URL"), (160, right, "a fragment of a file"), (180, left, "another fragment of it"), (200, (GREEN, GREEN), "a background of another origin"),
        (220, left, "the choice of an image-set"), (240, none, "a picture that a background shows, and that is not shared"), (260, none, "an element that is not there"),
        (280, thin, "a cross-fade"),
    ]:
        places = [3, 8, 15] if len(expected) == 3 else [5, 15]
        found = tuple(tuple(rows[10][(x + place) * 4:(x + place) * 4 + 3]) for place in places)
        check(found == expected, "masks: " + what, found)
    for path, times in [("/icon.svg", 2), ("/green.png", 3)]:
        check(ASKED.count(path) == times, f"{path} is asked for {times} times: once of each origin and in each mode", ASKED)


def held(folder, origin):
    """A font that never comes ends the navigation by its deadline, as anything else that a document waits for."""
    flint = Flint(launcher_of(sys.argv[1]), [origin], folder, timeout=1000)
    began = time.monotonic()
    answer = flint.ask("navigate", url=origin + "/held")
    took = time.monotonic() - began
    state = flint.ask("info")["state"]
    check((answer, state) == ("TIMEOUT", "Failed") and 1 <= took < 1.5, "a font that never comes ends navigate by its deadline", (answer, state, took))
    HELD.set()
    flint.close()


PARTS = [files, late, repaints, early, instead, zero, dense, blocked, shown, chooses, pair, lazy, masks]


def main():
    wanted = sys.argv[2:]
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fonts = os.path.join(os.path.dirname(launcher_of(sys.argv[1])), "resources", "fonts")
    with open(os.path.join(fonts, "NotoSansMono-Regular.ttf"), "rb") as font:
        FILES["/late.ttf"] = ("font/ttf", font.read())
    origin = f"http://127.0.0.1:{server.server_port}"
    other = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    elsewhere = f"http://127.0.0.1:{other.server_port}"
    FILES["/masks"] = (FILES["/masks"][0], FILES["/masks"][1].replace("OTHER", elsewhere))
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher_of(sys.argv[1]), [origin, elsewhere], folder)
        for part in PARTS:
            if not wanted or part.__name__ in wanted:
                ASKED.clear()
                part(flint, origin)
        flint.close()
        if not wanted or "held" in wanted:
            held(folder, origin)
    server.shutdown()
    other.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
