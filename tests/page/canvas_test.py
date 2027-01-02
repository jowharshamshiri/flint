"""Canvas 2D as scripts and the page's picture show it, through `flint run` (docs/specification.md F11).

    canvas_test.py FLINT [PART...]

The pages are served by this driver on two loopback ports, two origins. FLINT is the launcher of a flint_runtime folder.
"""

import base64
import http.server
import os
import struct
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402
from images_test import pixels  # noqa: E402
from input_test import Page  # noqa: E402

PAGE = """<!doctype html><style>body { margin: 0; background: #fff } canvas { display: block }</style>
<canvas id=c width=100 height=50></canvas><canvas id=big width=20 height=10 style="width: 40px; height: 20px"></canvas>
<img id=own src=/red.svg><img id=other src=OTHER/red.svg>
<script>const $ = id => document.getElementById(id); let c = $('c').getContext('2d');
const at = (x, y, from = c) => [...from.getImageData(x, y, 1, 1).data].join();
const fresh = () => { $('c').width = 100; return c; };
const thrown = f => { try { f(); return 'nothing'; } catch (e) { return e.name; } };</script>"""
# A page whose faces no element's text uses, only its canvas's.
OWN = """<!doctype html><style>@font-face { font-family: own; src: url(/own.ttf) }</style><canvas id=c></canvas><script>const c = document.getElementById('c').getContext('2d');</script>"""
RED = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="5" height="10" fill="#f00"/><rect x="5" width="5" height="10" fill="#00f"/></svg>'


def with_baselines(font, hanging, ideographic):
    """A TrueType font with a BASE table that has these baselines, in its units, for its default script."""
    count = struct.unpack(">H", font[4:6])[0]
    tables = {}
    for at in range(12, 12 + 16 * count, 16):
        tag, _, start, length = struct.unpack(">4sIII", font[at:at + 16])
        tables[tag] = font[start:start + length]
    # Its header, the horizontal axis, the tags, the one script with its values, and the two coordinates.
    tables[b"BASE"] = (struct.pack(">HHHH", 1, 0, 8, 0) + struct.pack(">HH", 4, 14) + struct.pack(">H4s4s", 2, b"hang", b"ideo")
                       + struct.pack(">H4sH", 1, b"DFLT", 8) + struct.pack(">HHH", 6, 0, 0)
                       + struct.pack(">HHHH", 0, 2, 8, 12) + struct.pack(">HhHh", 1, hanging, 1, ideographic))
    head, body = struct.pack(">4sHHHH", font[:4], len(tables), 0, 0, 0), b""
    for tag, data in sorted(tables.items()):
        head += struct.pack(">4sIII", tag, 0, 12 + 16 * len(tables) + len(body), len(data))
        body += data + bytes(-len(data) % 4)
    return head + body


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body, kind = {"/red.svg": (RED, "image/svg+xml"), "/own": (OWN.encode(), "text/html"), "/own.ttf": (self.server.font, "font/ttf")}.get(
            self.path, (PAGE.replace("OTHER", self.server.other).encode(), "text/html"))
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def state(page):
    page.same("() => [$('c').getContext('2d') === c, c.canvas === $('c'), $('c').getContext('webgl'), c instanceof CanvasRenderingContext2D, Object.prototype.toString.call(c)]",
              [True, True, None, True, "[object CanvasRenderingContext2D]"], "an element has one context, for 2d alone")
    page.same("""() => { const e = document.createElement('canvas'); let inner, read = 0; const outer = e.getContext('2d', { get alpha() { read++; inner = e.getContext('2d'); return false; } });
        inner.canvas.width = 1; return [outer === inner, e.getContext('2d') === outer, read]; }""", [True, True, 1], "a context asked for while its options are read is the element's")
    page.same("() => [c.fillStyle, c.strokeStyle, c.lineWidth, c.lineCap, c.lineJoin, c.miterLimit, c.globalAlpha, c.font, c.textAlign, c.textBaseline, c.direction, c.getLineDash()]",
              ["#000000", "#000000", 1, "butt", "miter", 10, 1, "10px sans-serif", "start", "alphabetic", "inherit", []], "its state begins as the standard says")
    page.same("""() => { fresh(); c.save(); c.fillStyle = 'rgb(255 0 0 / 0.5)'; c.strokeStyle = 'hsl(120 100% 50%)'; c.lineWidth = 2.5; c.lineWidth = -1; c.lineWidth = NaN; c.globalAlpha = 2;
        c.lineCap = 'round'; c.lineCap = 'Round'; c.font = 'italic bold 2em Unknown, serif'; c.font = 'nonsense'; c.font = 'inherit'; c.setLineDash([1, 2, 3]); c.setLineDash([1, -1]); c.fillStyle = 'no color';
        const set = [c.fillStyle, c.strokeStyle, c.lineWidth, c.globalAlpha, c.lineCap, c.font, c.getLineDash()]; c.restore(); c.restore();
        return [set, c.fillStyle, c.lineWidth, c.lineCap, c.font, c.getLineDash()]; }""",
              [["rgba(255, 0, 0, 0.5)", "#00ff00", 2.5, 1, "round", "italic 700 32px Unknown, serif", [1, 2, 3, 1, 2, 3]], "#000000", 1, "butt", "10px sans-serif", []],
              "what it takes is kept, what it does not is ignored, and save and restore keep it all")
    page.same("""() => { $('c').width = 0; c.lineWidth = 3; c.save(); c.lineWidth = 5; c.fillStyle = '#f00'; const set = c.lineWidth; c.restore(); const back = [c.lineWidth, c.fillStyle]; c.restore();
        c.scale(2, 3); c.save(); c.rotate(1); c.restore(); const now = c.getTransform(); fresh(); return [set, back, now.a, now.d, c.getTransform().isIdentity]; }""", [5, [3, "#000000"], 2, 3, True], "and so they do for a canvas without a pixel")
    page.same("""() => { fresh(); const set = given => { c.font = '20px serif'; c.font = given; return c.font; }; const root = document.documentElement.style; root.fontSize = '5px'; $('c').style.fontSize = '20px';
        const found = [set('2rem serif'), set('2em serif'), set('var(--x, 10px serif)'), set('attr(data-x type(*), 10px serif)')]; root.fontSize = $('c').style.fontSize = ''; return found; }""",
              ["10px serif", "40px serif", "20px serif", "20px serif"], "a font's lengths are of the element's font or the root's, and a variable is no font")
    page.same("() => { $('c').style.color = 'rgb(1, 2, 3)'; c.fillStyle = 'currentcolor'; return c.fillStyle; }", "#010203", "currentcolor is the element's own")
    page.same("() => { c.fillRect(0, 0, 9, 9); c.scale(2, 2); $('c').height = 50; c.fillRect(0, 0, 1, 1); return [at(0, 0), at(1, 1), $('c').width, c.fillStyle]; }",
              ["0,0,0,255", "0,0,0,0", 100, "#000000"], "setting a size, the same one too, begins anew")
    page.same("() => { const e = document.createElement('canvas'); const d = [e.width, e.height]; e.width = 7; e.setAttribute('height', 'x'); return [d, e.width, e.getAttribute('width'), e.height]; }",
              [[300, 150], 7, "7", 150], "a size that is none is the default")


def paths(page):
    page.same("() => { fresh(); c.fillStyle = '#0f0'; c.fillRect(10, 10, 20, 20); c.clearRect(15, 15, 5, 5); return [at(9, 9), at(10, 10), at(29, 29), at(30, 30), at(16, 16), at(21, 21)]; }",
              ["0,0,0,0", "0,255,0,255", "0,255,0,255", "0,0,0,0", "0,0,0,0", "0,255,0,255"], "rectangles are filled and cleared")
    page.same("() => { fresh(); c.fillRect(NaN, 0, 9, 9); c.fillRect(0, 0, Infinity, 9); c.strokeStyle = '#f00'; c.lineWidth = 4; c.strokeRect(10, 10, 30, 30); return [at(0, 0), at(9, 9), at(25, 25), at(39, 25)]; }",
              ["0,0,0,0", "255,0,0,255", "0,0,0,0", "255,0,0,255"], "one is stroked around its edge, and what is not finite draws nothing")
    page.same("""() => { fresh(); c.beginPath(); c.moveTo(0, 0); c.lineTo(40, 0); c.lineTo(40, 40); c.lineTo(0, 40); c.closePath(); c.moveTo(10, 10); c.lineTo(30, 10); c.lineTo(30, 30); c.lineTo(10, 30); c.closePath();
        c.fill('evenodd'); const odd = [at(5, 5), at(20, 20)]; c.fill(); return [odd, at(20, 20), thrown(() => c.fill('other'))]; }""",
              [["0,0,0,255", "0,0,0,0"], "0,0,0,255", "TypeError"], "a path is filled by either rule")
    page.same("""() => { fresh(); c.beginPath(); c.arc(25, 25, 20, 0, Math.PI, true); c.fill(); const arc = [at(25, 10), at(25, 40), at(7, 7)];
        c.beginPath(); c.moveTo(50, 0); c.arcTo(100, 0, 100, 50, 40); c.lineTo(50, 50); c.fill(); return [arc, at(97, 2), at(80, 10), at(55, 45), thrown(() => c.arc(0, 0, -1, 0, 1)), thrown(() => c.arcTo(0, 0, 1, 1, -1))]; }""",
              [["0,0,0,255", "0,0,0,0", "0,0,0,0"], "0,0,0,0", "0,0,0,255", "0,0,0,255", "IndexSizeError", "IndexSizeError"], "arcs go the way they are told, and arcTo rounds a corner")
    page.same("""() => { fresh(); c.save(); c.translate(50, 25); c.rotate(Math.PI / 2); c.scale(2, 1); c.fillRect(0, 0, 10, 5); c.restore(); const turned = [at(47, 30), at(47, 44), at(47, 46), at(52, 30)];
        c.setTransform({ a: 2, m22: 2, e: 10 }); c.fillRect(0, 0, 2, 2); c.setTransform(); c.fillRect(0, 40, 1, 1); return [turned, at(13, 3), at(14, 0), at(0, 40), thrown(() => c.setTransform({ a: 1, m11: 2 }))]; }""",
              [["0,0,0,255", "0,0,0,255", "0,0,0,0", "0,0,0,0"], "0,0,0,255", "0,0,0,0", "0,0,0,255", "TypeError"], "transforms turn, scale and move what is drawn")
    page.same("""() => { fresh(); c.save(); c.beginPath(); c.rect(0, 0, 20, 20); c.clip(); c.save(); c.beginPath(); c.rect(10, 10, 20, 20); c.clip(); c.fillStyle = '#f00'; c.fillRect(0, 0, 50, 50); c.restore();
        const inner = [at(5, 5), at(15, 15), at(25, 25)]; c.fillStyle = '#00f'; c.fillRect(0, 0, 50, 50); const outer = [at(5, 5), at(15, 15), at(25, 25)]; c.restore(); c.fillRect(25, 25, 1, 1); return [inner, outer, at(25, 25)]; }""",
              [["0,0,0,0", "255,0,0,255", "0,0,0,0"], ["0,0,255,255", "0,0,255,255", "0,0,0,0"], "0,0,0,255"], "a clip holds until its state is restored, and the one under it then")


def text(page):
    page.same("""() => { fresh(); c.font = '40px sans-serif'; const near = (a, b) => Math.abs(a - b) < 0.1; const of = base => { c.textBaseline = base; return c.measureText('x'); };
        const [m, top, middle, bottom] = ['alphabetic', 'top', 'middle', 'bottom'].map(of);
        return [near(m.emHeightAscent + m.emHeightDescent, 40), near(m.emHeightAscent / 40, m.fontBoundingBoxAscent / (m.fontBoundingBoxAscent + m.fontBoundingBoxDescent)), m.alphabeticBaseline, m.hangingBaseline > 20,
                near(m.ideographicBaseline, -m.fontBoundingBoxDescent), near(top.emHeightAscent, 0), near(top.alphabeticBaseline, -m.emHeightAscent), near(middle.emHeightAscent, 20), near(bottom.emHeightDescent, 0)]; }""",
              [True, True, 0, True, True, True, True, True, True], "text's metrics have the em square and the baselines")
    page.same("""() => { const e = document.createElement('canvas'), d = e.getContext('2d'); d.font = '20px sans-serif'; const left = () => Math.round(d.measureText('xx').actualBoundingBoxLeft);
        const before = left(); e.dir = 'rtl'; return [before <= 0, left() > 10]; }""", [True, True], "a canvas in no document has the direction of its dir attribute")
    page.same("""() => { fresh(); c.font = '20px sans-serif'; const m = c.measureText('Hello'), twice = c.measureText('HelloHello'); c.fillText('Hello', 5, 30);
        const drawn = c.getImageData(0, 0, 100, 50); let x0 = 99, x1 = 0, y1 = 0; for (let y = 0; y < 50; y++) for (let x = 0; x < 100; x++) if (drawn.data[(y * 100 + x) * 4 + 3] > 40) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
        return [m instanceof TextMetrics, m.width > 35 && m.width < 60, Math.abs(twice.width - 2 * m.width) < 1, x0 >= 5 && x0 <= 9, x1 > 5 + m.width - 5 && x1 <= 5 + m.width + 1, y1 >= 28 && y1 <= 30, m.fontBoundingBoxAscent > 10, c.measureText('').width]; }""",
              [True, True, True, True, True, True, True, 0], "text is drawn on its baseline from its point, as wide as it is measured")
    page.same("""() => { const ink = (set, ...more) => { fresh(); c.font = '20px sans-serif'; set(); c.fillText('Hi', 50, 25, ...more); const d = c.getImageData(0, 0, 100, 50).data; let l = 0, r = 0, u = 0, b = 0;
          for (let i = 0; i < 5000; i++) if (d[i * 4 + 3] > 40) { i % 100 < 50 ? l++ : r++; i < 2500 ? u++ : b++; } return [l > 0, r > 0, u > 0, b > 0]; };
        return [ink(() => {}), ink(() => c.textAlign = 'end'), ink(() => c.direction = 'rtl'), ink(() => c.textBaseline = 'top'), ink(() => {}, 0), ink(() => { c.translate(50, 25); c.rotate(Math.PI); c.translate(-50, -25); })]; }""",
              [[False, True, True, False], [True, False, True, False], [True, False, True, False], [False, True, False, True], [False] * 4, [True, False, False, True]],
              "alignment, direction, baseline and the transform place it, and no width at all shows none")
    page.same("""() => { fresh(); c.font = '50px monospace'; const wide = given => Math.round(c.measureText(given).width / c.measureText('A').width * 10) / 10; return [wide('AAA'), wide('AA\\x0bAA') >= 4, wide('AA\\u2028AA') >= 4, wide('A \\t\\nA')]; }""",
              [3, True, True, 5], "a text is one line whatever is in it, and its white space is spaces that do not collapse")
    page.same("""() => { const of = size => { c.font = size + 'px sans-serif'; const m = c.measureText('H'); return [m.actualBoundingBoxAscent, m.actualBoundingBoxRight, m.actualBoundingBoxLeft].map(v => v / size); };
        const large = of(400); return [2, 9, 30].map(size => of(size).every((v, i) => Math.abs(v - large[i]) < 0.04)); }""", [True, True, True], "small glyphs are measured as exactly as large ones")


def faces(page):
    """The font of a face that only a canvas uses, and its own baselines."""
    page.flint.ask("navigate", url=page.origin + "/own")
    page.same("""() => new Promise(done => { c.font = '50px own, sans-serif'; const wide = () => c.measureText('i').width, before = wide(); let left = 200;
        const look = () => { const now = wide(); now !== before || --left === 0 ? done([before < 20, Math.round(now)]) : setTimeout(look, 10); }; look(); })""",
              [True, 30], "a face that only a canvas uses is asked for, and drawn with once it is there")
    page.same("""() => { const of = base => { c.textBaseline = base; const m = c.measureText('H'); return [m.hangingBaseline, m.alphabeticBaseline, m.ideographicBaseline]; };
        return ['alphabetic', 'hanging', 'ideographic'].map(of); }""", [[25, 0, 5], [0, -25, -20], [20, -5, 0]], "a font's own hanging and ideographic baselines are the text's")


def matrices(page):
    page.same("""() => { fresh(); const m = c.getTransform(); c.scale(2, 3); c.translate(1, -1); const n = c.getTransform(); return [m instanceof DOMMatrix, m instanceof DOMMatrixReadOnly, m.isIdentity, m.is2D, n.isIdentity,
        [...n.toFloat32Array()], n.toFloat64Array().constructor.name, [n.a, n.b, n.c, n.d, n.e, n.f], [n.m11, n.m22, n.m33, n.m41, n.m42, n.m44], m.a, m !== c.getTransform()]; }""",
              [True, True, True, True, False, [2, 0, 0, 0, 0, 3, 0, 0, 0, 0, 1, 0, 2, -3, 0, 1], "Float64Array", [2, 0, 0, 3, 2, -3], [2, 3, 1, 2, -3, 1], 1, True], "getTransform gives the transform as it is then, as a DOMMatrix")
    page.same("""() => { fresh(); const m = c.getTransform(); m.a = 0.1; m.m42 = 7; const both = [m.m11, m.f, m.toFloat32Array()[0] === Math.fround(0.1), m.toFloat64Array()[0]]; c.setTransform(m); c.fillStyle = '#f00'; c.setTransform(c.getTransform());
        c.fillRect(0, 0, 100, 1); const seen = [at(5, 7), at(5, 6), at(12, 7)]; return [both, seen]; }""",
              [[0.1, 7, True, 0.1], ["255,0,0,255", "0,0,0,0", "0,0,0,0"]], "a and m11 are one number, and setTransform takes the matrix back")
    page.same("""() => { const flat = set => { const m = c.getTransform(); set(m); return m.is2D; }; fresh(); const m = c.getTransform(); m.m13 = 5; m.m13 = 0; const o = c.getTransform(); o.m12 = -0;
        return [flat(m => m.m13 = 1), flat(m => m.m34 = NaN), flat(m => m.m33 = 0), flat(m => m.m44 = 2), flat(m => { m.m13 = -0; m.m33 = 1; m.m21 = 4; m.m41 = Infinity; }), m.is2D, m.isIdentity, o.isIdentity, Object.is(o.b, -0)]; }""",
              [False, False, False, False, True, False, True, True, True], "a number that no 2D transform has makes a matrix 3D for good, and a zero of either sign is none")
    page.same("""() => [thrown(() => new DOMMatrix()), 'multiply' in DOMMatrixReadOnly.prototype, WebKitCSSMatrix === DOMMatrix, SVGMatrix === DOMMatrix, thrown(() => { 'use strict'; c.getTransform().is2D = 1; })]""",
              ["TypeError", False, True, True, "TypeError"], "what the profile leaves out of the interface is absent")


def points(page):
    """isPointInPath and isPointInStroke (HTML, "drawing paths to the canvas"): of the context's own path, in pixels of the canvas."""
    page.same("""() => { fresh(); const no = [c.isPointInPath(0, 0), c.isPointInStroke(0, 0)]; c.rect(0, 0, 20, 20); return [no, c.isPointInPath(10, 10), c.isPointInPath(0, 0), c.isPointInPath(20, 20), c.isPointInPath(20, 10),
        c.isPointInPath(20.01, 10), c.isPointInPath(30, 30), c.isPointInStroke(20.4, 10), c.isPointInStroke(10, 10)]; }""",
              [[False, False], True, True, True, True, False, False, True, False], "a point is in the path, and on its edges, and in its stroke")
    page.same("""() => { fresh(); c.rect(0, 0, 30, 30); c.rect(10, 10, 10, 10); return [c.isPointInPath(15, 15), c.isPointInPath(15, 15, 'nonzero'), c.isPointInPath(15, 15, 'evenodd'), c.isPointInPath(5, 5, 'evenodd')]; }""",
              [True, True, False, True], "by either rule")
    page.same("""() => { fresh(); c.translate(50, 0); c.scale(2, 1); c.rect(0, 0, 10, 10); c.lineWidth = 4; const moved = [c.isPointInPath(60, 5), c.isPointInPath(5, 5), c.isPointInStroke(73, 5), c.isPointInStroke(60, 13)];
        c.resetTransform(); return [moved, c.isPointInPath(60, 5), c.isPointInStroke(73, 5), c.isPointInStroke(71.9, 5)]; }""",
              [[True, False, True, False], True, False, True], "the transform is the path's and the pen's, and never the point's")
    page.same("""() => { fresh(); c.moveTo(10, 10); c.lineTo(90, 10); c.lineWidth = 0.01; const hair = [c.isPointInStroke(50, 10), c.isPointInStroke(50, 10.01)]; c.lineWidth = 6; c.setLineDash([10, 10]);
        return [hair, c.isPointInStroke(15, 12), c.isPointInStroke(25, 12), c.isPointInStroke(35, 12)]; }""", [[True, False], True, False, True], "a line as thin as a hair is found, and dashes are gone by")
    page.same("""() => { fresh(); c.rect(0, 0, 20, 20); return [c.isPointInPath(NaN, 5), c.isPointInPath(5, Infinity), c.isPointInStroke(-Infinity, 0), c.isPointInPath('10', '5'), thrown(() => c.isPointInPath(5, 5, 'other')),
        thrown(() => c.isPointInPath(NaN, 5, 'other')), thrown(() => c.isPointInPath(5)), thrown(() => c.isPointInStroke()), thrown(() => c.isPointInPath(null, 5, 5))]; }""",
              [False, False, False, True, "TypeError", "TypeError", "TypeError", "TypeError", "TypeError"], "numbers that are not finite are nowhere, and a rule that there is not is refused")
    page.same("""() => [0, 100000].map(size => { const e = document.createElement('canvas'); e.width = e.height = size; const d = e.getContext('2d'); d.save(); d.translate(5, 5); d.lineWidth = 6; d.rect(0, 0, 20, 20);
        const held = [d.isPointInPath(10, 10), d.isPointInPath(3, 3), d.isPointInStroke(3, 3), d.isPointInPath(5, 5)]; d.restore(); const pen = d.isPointInStroke(3, 3); d.beginPath(); return [held, pen, d.isPointInPath(10, 10), d.lineWidth]; })""",
              [[[True, False, True, True], False, False, 1]] * 2, "a context without a bitmap has its path and its pen too")
    # Each question is paid by the length of the path: a task of them over a long one is stopped, and ten thousand of a short one are not.
    page.same("() => { fresh(); c.rect(0, 0, 20, 20); c.lineWidth = 2; let n = 0; for (let i = 0; i < 10000; i++) n += c.isPointInPath(10, 10) + c.isPointInStroke(20, 10); return n; }", 20000, "ten thousand of each are within a task's steps")
    page.run("""() => { window.asked = 0; setTimeout(() => { fresh(); for (let i = 0; i < 20000; i++) c.lineTo(i % 100, i % 50); for (; window.asked < 1e6; window.asked++) c.isPointInPath(500, 500); }); }""")
    page.same("() => new Promise(done => setTimeout(() => done(window.asked > 10 && window.asked < 1000), 20))", True, "and questions of a long path without end are stopped")


def costs(page):
    # Were each paid as a fill of the whole bitmap, of 4 million pixels, 1,360 of them would be a task's 10 million steps.
    page.same("""() => { const e = document.createElement('canvas'); e.width = e.height = 2000; const d = e.getContext('2d'); d.fillStyle = '#f00'; for (let i = 0; i < 20000; i++) { d.beginPath(); d.rect(i % 1900, 5, 10, 10); d.fill(); }
        return at(1000, 10, d); }""", "255,0,0,255", "many small fills of a large canvas are within a task's steps")
    # Each costs what it could touch, 7,353 steps, though its color shows nothing. A task of them takes some ten seconds.
    page.run("""() => { window.filled = 0; setTimeout(() => { const e = document.createElement('canvas'); e.width = e.height = 2000; const d = e.getContext('2d'); d.fillStyle = 'transparent';
        for (; window.filled < 100000; window.filled++) d.fillRect(0, 0, 2000, 2000); }); }""")
    page.same("() => new Promise(done => setTimeout(() => done(window.filled > 1300 && window.filled < 1400), 20))", True, "and fills of all of it without end are stopped")


def pictures(page):
    page.same("""() => { fresh(); c.drawImage($('own'), 0, 0); const whole = [at(2, 5), at(7, 5), at(11, 5)]; c.drawImage($('own'), 5, 0, 5, 10, 20, 0, 20, 20); c.drawImage($('own'), 50, 0, 40, 40);
        return [whole, at(22, 10), at(38, 10), at(60, 20), at(80, 20)]; }""",
              [["255,0,0,255", "0,0,255,255", "0,0,0,0"], "0,0,255,255", "0,0,255,255", "255,0,0,255", "0,0,255,255"], "an img is drawn whole, scaled, or a part of it")
    page.same("() => [thrown(() => c.drawImage({}, 0, 0)), thrown(() => c.drawImage($('own'), 0, 0, 1)), thrown(() => { const e = document.createElement('canvas'); e.width = 0; c.drawImage(e, 0, 0); })]",
              ["TypeError", "TypeError", "InvalidStateError"], "what is no picture is refused")
    page.same("""() => { const e = document.createElement('canvas'), d = e.getContext('2d'); d.drawImage($('other'), 0, 0); const own = thrown(() => d.getImageData(0, 0, 1, 1)); const f = document.createElement('canvas').getContext('2d');
        f.drawImage(e, 0, 0); const passed = thrown(() => f.getImageData(0, 0, 1, 1)); f.canvas.width = 5; return [own, passed, thrown(() => f.getImageData(0, 0, 1, 1))]; }""",
              ["SecurityError", "SecurityError", "nothing"], "a picture of another origin closes a canvas, and those that it is drawn on, until they begin anew")
    page.same("""() => { fresh(); const made = c.createImageData(2, 3), n = new ImageData(new Uint8ClampedArray(16), 2); made.data.fill(200); c.putImageData(made, 10, 10, 1, 1, 1, 1); history.replaceState({ made }, '');
        const kept = history.state.made; made.data[0] = 1; return [made.width, made.height, made.data.constructor.name, made.data.length, n.height, at(10, 10), at(11, 11), at(11, 12), kept instanceof ImageData, kept.width, kept.data[0]]; }""",
              [2, 3, "Uint8ClampedArray", 24, 2, "0,0,0,0", "200,200,200,200", "0,0,0,0", True, 2, 200], "an ImageData is made, put in part, and cloned")
    page.same("""() => [thrown(() => c.getImageData(0, 0, 0, 1)), thrown(() => new ImageData(new Uint8ClampedArray(5), 1)), thrown(() => new ImageData(new Uint8ClampedArray(16), 3)), thrown(() => new ImageData(1e5, 1e5)),
        thrown(() => c.getImageData(2 ** 31, 0, 1, 1)), at(-1, -1), c.getImageData(5, 5, -2, -2).width]""",
              ["IndexSizeError", "InvalidStateError", "IndexSizeError", "RangeError", "TypeError", "0,0,0,0", 2], "a size that is none, or too large, is refused")
    page.same("""() => { const e = document.createElement('canvas'); e.width = e.height = 60000; const d = e.getContext('2d'); d.fillRect(0, 0, 1, 1); const o = document.createElement('canvas').getContext('2d', { alpha: false });
        return [at(0, 0, d), at(0, 0, o)]; }""", ["0,0,0,0", "0,0,0,255"], "one past the limit has no pixels, and one without alpha is over black")
    page.run("() => { fresh(); c.fillStyle = '#f00'; c.fillRect(0, 0, 50, 50); const b = $('big').getContext('2d'); b.fillStyle = '#00f'; b.fillRect(0, 0, 10, 10); }")
    rows = pixels(base64.b64decode(page.flint.ask("screenshot")["base64"]))
    seen = [tuple(rows[y][x * 4:x * 4 + 3]) for x, y in [(10, 10), (60, 10), (5, 60), (18, 68), (30, 60)]]
    check(seen == [(255, 0, 0), (255, 255, 255), (0, 0, 255), (0, 0, 255), (255, 255, 255)], "the page shows each canvas's bitmap in its box, scaled to it", seen)


def dashes(page):
    """The first point of a closed subpath is a join before its dashes are cut (HTML, "trace a path"), so a dash that runs over it turns there
    as at any other corner. SVG 2 §13.5.7 cuts each dash by itself, with its two ends there.

    The path goes around from (20, 10) to (60, 10), (60, 40) and (20, 40): 140 units, 10 wide. Its first line covers y 5 to 15 from x 20 on, its
    closing line x 15 to 25 from y 10 down. What is left of the corner is the square from (15, 5) to (20, 10), which a join alone paints: a
    miter all of it, a round join within 5 of (20, 10), and a bevel the triangle (20, 10), (20, 5), (15, 10), where x + y > 25. The pixels
    looked at are (15, 5), whose center is 6.4 from (20, 10); (16, 7), 4.3 from it with x + y = 24; and (19, 8), within all three."""
    page.run("""() => { window.corner = (lengths, offset, join, draw) => { fresh(); c.lineWidth = 10; c.lineJoin = join; c.setLineDash(lengths); c.lineDashOffset = offset;
      if (draw == 'rect') c.strokeRect(20, 10, 40, 30); else { c.beginPath(); c.moveTo(20, 10); c.lineTo(60, 10); c.lineTo(60, 40); c.lineTo(20, 40);
        if (draw == 'open') c.lineTo(20, 10); else c.closePath(); c.stroke(); }
      return [[15, 5], [16, 7], [19, 8]].map(([x, y]) => +(c.getImageData(x, y, 1, 1).data[3] > 127)); }; }""")
    whole, none = [1, 1, 1], [0, 0, 0]
    for lengths, offset, join, draw, wanted, what in [
        # The pattern is 35 long, four times in 140: 10 of a dash are after the start and 10 before it.
        ([20, 15], 10, "miter", "path", whole, "a dash over the start of a closed path has its miter there"),
        ([20, 15], 10, "round", "path", [0, 1, 1], "or its round join"),
        ([20, 15], 10, "bevel", "path", [0, 0, 1], "or its bevel"),
        ([20, 15], 10, "miter", "rect", whole, "and so has a rectangle's"),
        ([20, 15], 10, "miter", "open", none, "a path that comes back to its start and is not closed has two ends there"),
        ([500, 5], 0, "miter", "path", whole, "a dash that is longer than the path goes all around"),
        # 45 three times and 5 of a dash: a dash is at both ends.
        ([30, 15], 0, "miter", "path", whole, "a dash that ends at the start joins the one that begins there"),
        ([30, 15], -45, "miter", "path", whole, "with an offset of a whole pattern back too"),
        ([30, 15], 45, "miter", "path", none, "but not where a gap ends at the start: 45 is not more than the pattern, so the last gap comes before 0"),
        ([5, 5, 30, 5], 10, "miter", "path", none, "nor where a gap within the pattern does"),
        # 40 three times and a dash of 20, whose end is the path's.
        ([20, 20], 0, "miter", "path", none, "nor where one begins at the end"),
        ([20, 15], 25, "miter", "path", none, "and nothing is there where a gap is over the start"),
    ]:
        page.same(f"() => corner({lengths}, {offset}, '{join}', '{draw}')", wanted, what)
    page.same("() => { corner([20, 15], 10, 'miter', 'path'); return [[29, 10], [31, 10], [20, 19], [20, 21], [20, 7]].map(([x, y]) => +(c.getImageData(x, y, 1, 1).data[3] > 127)); }",
              [1, 0, 1, 0, 1], "that dash is 10 long on each side of the corner")

    for lengths in ["20 15", "500 5"]:
        page.run(f"""() => {{ document.body.insertAdjacentHTML('beforeend', '<svg id=v width=100 height=50 style="position: absolute; left: 0; top: 0; background: #fff"><path d="M20 10h40v30h-40z" fill="none" stroke="#000" stroke-width="10" stroke-dasharray="{lengths}" stroke-dashoffset="10"/></svg>'); }}""")
        rows = pixels(base64.b64decode(page.flint.ask("screenshot")["base64"]))
        seen = [rows[y][x * 4] < 128 for x, y in [(15, 5), (16, 7), (19, 8), (25, 10), (20, 15)]]
        check(seen == [False, False, False, True, True], f"SVG's dashes of {lengths} have two ends at the start", seen)
        page.run("() => { $('v').remove(); }")


def main():
    servers = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) for _ in range(2)]
    origins = [f"http://127.0.0.1:{server.server_port}" for server in servers]
    with open(os.path.join(os.path.dirname(launcher_of(sys.argv[1])), "resources", "fonts", "NotoSansMono-Regular.ttf"), "rb") as file:
        font = with_baselines(file.read(), 500, 100)
    for server, other in zip(servers, reversed(origins)):
        server.other, server.font = other, font
        threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher_of(sys.argv[1]), origins, folder, 30000)
        flint.ask("navigate", url=origins[0] + "/")
        for part in [state, paths, dashes, text, matrices, points, costs, pictures, faces]:
            if sys.argv[2:] and part.__name__ not in sys.argv[2:]:
                continue
            try:
                part(Page(flint, origins[0]))
            except (AssertionError, KeyError, TypeError, ValueError) as error:
                check(False, f"{part.__name__} went to its end", repr(error))
        check(flint.close() == 0, "flint ends with 0")
    for server in servers:
        server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
