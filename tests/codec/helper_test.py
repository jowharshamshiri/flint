"""The codec and font helper's jobs (docs/specification.md §5, §8.3, F11, §12 S04).

    helper_test.py HELPER FONT WPT_FILE

Runs native/codec's helper directly, outside the launcher's sandbox (the sandbox's own checks are flint's
--self-test), with the folder of FONT, one of the bundled fonts, as its fonts folder, and speaks its frames. WPT_FILE is any file of the WPT
snapshot, which locates its root: its images and fonts are the inputs, and each expectation comes from somewhere
other than the libraries under test: PNG pixels from this file's own PNG decoder, JPEG sizes from the file's frame
header, Ahem's glyphs from its design (every glyph a square of 1 em, 0.8 em above the baseline and 0.2 em below),
and bidi levels from UAX #9's rules.
"""

import base64
import json
import os
import struct
import subprocess
import sys
import zlib

FAILURES = []


def check(condition, what):
    if not condition:
        FAILURES.append(what)
        print(f"FAIL {what}")
    else:
        print(f"ok   {what}")


class Helper:
    def __init__(self, path, fonts):
        self.process = subprocess.Popen([path, fonts], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, env={})
        self.next_id = 1

    def send(self, kind, payload):
        id_ = self.next_id
        self.next_id += 1
        self.send_raw(json.dumps({"v": 1, "kind": kind, "id": str(id_), "generation": "0",
                                  "payload": payload}).encode())
        return id_

    def send_raw(self, body):
        self.process.stdin.write(struct.pack(">I", len(body)) + body)
        self.process.stdin.flush()

    def frame(self):
        header = self.process.stdout.read(4)
        if len(header) < 4:
            return None
        (length,) = struct.unpack(">I", header)
        return json.loads(self.process.stdout.read(length))

    def job(self, payload):
        """Sends a renderJob and gathers its renderReply and the bytes of its chunks."""
        id_ = self.send("renderJob", payload)
        reply = self.frame()
        assert reply is not None, "the helper ended"
        assert reply["id"] == str(id_) and reply["kind"] == "renderReply", reply
        payload = reply["payload"]
        if payload["ok"]:
            assert set(payload) == {"ok", "streamed", "result"} and len(payload["result"]) == 1, payload
            result, streamed = payload["result"], payload["streamed"]
        else:
            assert set(payload) == {"ok", "error"}, payload
            result, streamed = {"error": payload["error"]}, False
        body = b""
        if streamed:
            sequence = 0
            while True:
                chunk = self.frame()
                assert chunk["kind"] == "chunk" and chunk["id"] == str(id_), chunk
                assert chunk["payload"]["sequence"] == str(sequence), chunk
                sequence += 1
                part = base64.b64decode(chunk["payload"]["bytes"])
                assert len(part) <= 1024 * 1024, "a chunk over 1 MiB"
                body += part
                if chunk["payload"]["eof"]:
                    break
        return result, body

    def close(self):
        self.process.stdin.close()
        return self.process.wait(timeout=10)


# --- An independent PNG decoder: non-interlaced images of every color type and bit depth. ------------------------

def png_rgba(data):
    """The image's straight RGBA8 pixels, (width, height, bytes). 16-bit samples keep their high byte."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    at, idat, palette, alpha = 8, b"", None, None
    while at < len(data):
        (length,) = struct.unpack(">I", data[at:at + 4])
        kind, body = data[at + 4:at + 8], data[at + 8:at + 8 + length]
        at += 12 + length
        if kind == b"IHDR":
            width, height, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", body)
            assert interlace == 0, "interlaced"
        elif kind == b"PLTE":
            palette = [body[i:i + 3] for i in range(0, len(body), 3)]
        elif kind == b"tRNS":
            alpha = body
        elif kind == b"IDAT":
            idat += body
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    bits = channels * depth
    unit = max(1, bits // 8)
    stride = (width * bits + 7) // 8
    raw = zlib.decompress(idat)
    previous, at, out = bytearray(stride), 0, bytearray()
    for _ in range(height):
        kind, line = raw[at], bytearray(raw[at + 1:at + 1 + stride])
        at += 1 + stride
        for i in range(stride):
            a = line[i - unit] if i >= unit else 0
            b = previous[i]
            c = previous[i - unit] if i >= unit else 0
            if kind == 1:
                line[i] = (line[i] + a) & 255
            elif kind == 2:
                line[i] = (line[i] + b) & 255
            elif kind == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        previous = line

        def sample(x, k):
            """Sample k of pixel x, as read: an integer of `depth` bits."""
            n = x * channels + k
            if depth == 8:
                return line[n]
            if depth == 16:
                return line[2 * n] << 8 | line[2 * n + 1]
            return (line[n * depth // 8] >> (8 - depth - (n * depth) % 8)) & ((1 << depth) - 1)

        def level(v):
            return v >> 8 if depth == 16 else v * 255 // ((1 << depth) - 1)

        for x in range(width):
            v = [sample(x, k) for k in range(channels)]
            if color == 3:
                index = v[0]
                out += palette[index] + bytes([alpha[index] if alpha and index < len(alpha) else 255])
                continue
            transparent = alpha is not None and color in (0, 2) and v == (
                [struct.unpack(">H", alpha[0:2])[0]] if color == 0 else list(struct.unpack(">HHH", alpha[0:6])))
            if color == 0:
                out += bytes([level(v[0])] * 3 + [0 if transparent else 255])
            elif color == 4:
                out += bytes([level(v[0])] * 3 + [level(v[1])])
            elif color == 2:
                out += bytes([level(v[0]), level(v[1]), level(v[2]), 0 if transparent else 255])
            else:
                out += bytes(level(x) for x in v)
    return width, height, bytes(out)


def premultiplied(rgba):
    out = bytearray(rgba)
    for i in range(0, len(out), 4):
        a = out[i + 3]
        for c in range(3):
            out[i + c] = (out[i + c] * a + 127) // 255
    return bytes(out)


def png_of(width, height, rgba):
    """A straight RGBA8 image as a PNG, filter 0, for the encoder's round trip and the limit cases."""
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    raw = b"".join(b"\x00" + rgba[y * width * 4:(y + 1) * width * 4] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def jpeg_size(data):
    """The width and height of a JPEG's frame header."""
    at = 2
    while at < len(data):
        marker, length = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
        if 0xc0 <= marker <= 0xcf and marker not in (0xc4, 0xc8, 0xcc):
            height, width = struct.unpack(">HH", data[at + 5:at + 9])
            return width, height
        at += 2 + length
    raise ValueError("no frame header")


def b64(data):
    return base64.b64encode(data).decode()


def main():
    helper_path, font, wpt_file = sys.argv[1:4]
    fonts = os.path.dirname(os.path.abspath(font))
    root = os.path.abspath(wpt_file)
    while os.path.basename(root) != "wpt":
        root = os.path.dirname(root)

    def wpt(path):
        with open(os.path.join(root, path), "rb") as f:
            return f.read()

    helper = Helper(helper_path, fonts)

    # PNG decoding: every pixel of each image, premultiplied, as this file's decoder reads it.
    for name in ["green-1x1.png", "green-16x16.png", "threecolors.png", "transparent50.png", "redtransparent.png",
                 "smiley.png", "blue96x96.png"]:
        data = wpt("images/" + name)
        width, height, rgba = png_rgba(data)
        result, pixels = helper.job({"decodeImage": {"mime": "image/png", "bytes": b64(data)}})
        image = result.get("image", {})
        check(image.get("width") == width and image.get("height") == height and image.get("stride") == width * 4,
              f"decodeImage {name}: {width}x{height}, stride {width * 4}")
        check(pixels == premultiplied(rgba), f"decodeImage {name}: every pixel, premultiplied")

    for name in ["undecodable.png", "broken.png"]:
        result, _ = helper.job({"decodeImage": {"mime": "image/png", "bytes": b64(wpt("images/" + name))}})
        check(result.get("error", {}).get("code") == "UNSUPPORTED", f"decodeImage {name}: UNSUPPORTED")

    # A header that promises more than 16 MiB decoded is refused before its pixels are read.
    huge = png_of(1, 1, b"\0\0\0\0").replace(struct.pack(">II", 1, 1), struct.pack(">II", 2049, 2048), 1)
    ihdr = huge[12:12 + 4 + 13]
    huge = huge[:8 + 8 + 13] + struct.pack(">I", zlib.crc32(ihdr)) + huge[8 + 8 + 13 + 4:]
    result, _ = helper.job({"decodeImage": {"mime": "image/png", "bytes": b64(huge)}})
    check(result.get("error", {}).get("code") == "RESOURCE_LIMIT", "decodeImage of 2049x2048: RESOURCE_LIMIT")
    exact = png_of(1, 1, b"\0\0\0\0").replace(struct.pack(">II", 1, 1), struct.pack(">II", 2048, 2048), 1)
    result, _ = helper.job({"decodeImage": {"mime": "image/png", "bytes": b64(exact)}})
    check(result.get("error", {}).get("code") != "RESOURCE_LIMIT", "decodeImage of 2048x2048 is within the limit")

    # JPEG decoding: the frame header's size, opaque pixels.
    for name in ["images/computer.jpg", "css/css-backgrounds/support/table-head.jpg",
                 "css/css-images/support/intrinsic-size.jpg"]:
        data = wpt(name)
        width, height = jpeg_size(data)
        result, pixels = helper.job({"decodeImage": {"mime": "image/jpeg", "bytes": b64(data)}})
        image = result.get("image", {})
        check(image.get("width") == width and image.get("height") == height and len(pixels) == width * height * 4,
              f"decodeImage {name}: {width}x{height}")
        check(all(pixels[i] == 255 for i in range(3, len(pixels), 4)), f"decodeImage {name}: opaque")
    result, _ = helper.job({"decodeImage": {"mime": "image/jpeg", "bytes": b64(wpt("images/computer.jpg")[:300])}})
    check(result.get("error", {}).get("code") == "UNSUPPORTED", "decodeImage of a truncated JPEG: UNSUPPORTED")
    result, _ = helper.job({"decodeImage": {"mime": "image/jpeg", "bytes": b64(wpt("images/green.png"))}})
    check(result.get("error", {}).get("code") == "UNSUPPORTED", "decodeImage of a PNG as image/jpeg: UNSUPPORTED")

    # PNG encoding: premultiplied pixels in, a PNG whose straight pixels this file's decoder reads back.
    straight = bytes([255, 0, 0, 255, 0, 255, 0, 128, 0, 0, 255, 0, 10, 20, 30, 255, 200, 100, 50, 64,
                      1, 2, 3, 255])
    pre = premultiplied(straight)
    result, encoded = helper.job({"encodePng": {"width": 3, "height": 2, "bytes": b64(pre)}})
    check("png" in result and encoded[:8] == b"\x89PNG\r\n\x1a\n", "encodePng: a PNG")
    width, height, back = png_rgba(encoded)
    check((width, height) == (3, 2) and premultiplied(back) == pre, "encodePng: its pixels, premultiplied, are the input")

    # Fonts. Ahem, loaded from TrueType: every glyph is a square of 1 em, ascent 0.8 em, descent 0.2 em.
    result, _ = helper.job({"loadFont": {"bytes": b64(wpt("fonts/Ahem.ttf"))}})
    ahem = result.get("font", {}).get("fontId")
    check(ahem == "10", "loadFont Ahem.ttf: the first fontId after the 10 bundled fonts")
    size = 16 * 64
    result, _ = helper.job({"fontMetrics": {"variations": [], "fontId": ahem, "size": size}})
    m = result.get("metrics", {})
    check(m.get("ascent") == round(0.8 * size) and m.get("descent") == round(0.2 * size),
          f"fontMetrics Ahem 16px: ascent 12.8px, descent 3.2px ({m})")
    check(m.get("zeroAdvance") == size and m.get("spaceAdvance") == size, "fontMetrics Ahem 16px: '0' and ' ' are 1 em")
    text = [ord(c) for c in "AbX"]
    result, _ = helper.job({"shapeText": {"variations": [], "before": [], "after": [], "script": "Latn", "fontId": ahem, "size": size, "codePoints": text, "direction": "ltr",
                                          "language": "en", "features": []}})
    glyphs = result.get("glyphs", [])
    check([g["cluster"] for g in glyphs] == ["0", "1", "2"] and all(g["advance"] == size for g in glyphs) and
          all(g["x"] == 0 and g["y"] == 0 for g in glyphs), "shapeText Ahem ltr: one 1 em glyph a code point, in order")
    result, _ = helper.job({"shapeText": {"variations": [], "before": [], "after": [], "script": "Latn", "fontId": ahem, "size": size, "codePoints": text, "direction": "rtl",
                                          "language": "en", "features": []}})
    check([g["cluster"] for g in result.get("glyphs", [])] == ["2", "1", "0"], "shapeText rtl: visual order")
    x_glyph = glyphs[2]["glyphId"]

    # Ahem's X at 16px is a 16px square from 12.8px above the baseline to 3.2px below it. Light hinting fits it to
    # the pixel grid vertically: 13 whole rows above the baseline and 3 below, all fully covered.
    result, _ = helper.job({"rasterGlyph": {"variations": [], "fontId": ahem, "glyphId": x_glyph, "size": size, "x": 0}})
    mask = result.get("mask", {})
    alpha = base64.b64decode(mask.get("alpha", ""))
    w, h = mask.get("width"), mask.get("height")
    check((w, h, mask.get("left"), mask.get("top")) == (16, 16, 0, 13) and all(v == 255 for v in alpha),
          f"rasterGlyph Ahem X grid-fitted: 16x16 at (0, 13), fully covered ({w}, {h}, {mask.get('left')}, "
          f"{mask.get('top')}, coverages {sorted(set(alpha))})")
    # At half a pixel right, the square spans 17 columns, the outer ones half covered.
    result, _ = helper.job({"rasterGlyph": {"variations": [], "fontId": ahem, "glyphId": x_glyph, "size": size, "x": 32}})
    mask = result.get("mask", {})
    alpha = base64.b64decode(mask.get("alpha", ""))
    check(mask.get("width") == 17 and abs(alpha[17 * 5] - 128) <= 1 and alpha[17 * 5 + 8] == 255 and
          abs(alpha[17 * 5 + 16] - 128) <= 1, "rasterGlyph Ahem X at x 32/64: 17 columns, half covered at each side")
    result, _ = helper.job({"rasterGlyph": {"variations": [], "fontId": ahem, "glyphId": "65535", "size": size, "x": 0}})
    check(result.get("error", {}).get("code") == "INVALID_REQUEST", "rasterGlyph of a glyph the font lacks")

    # WOFF2: a real font decodes; bytes that are not a font do not.
    result, _ = helper.job({"loadFont": {"bytes": b64(wpt("tools/wave/www/webfonts/fa-solid-900.woff2"))}})
    awesome = result.get("font", {}).get("fontId")
    check(awesome == "11", "loadFont of a WOFF2 font")
    result, _ = helper.job({"covers": {"fontId": awesome, "codePoints": [0xf00c, ord("A")]}})
    check(base64.b64decode(result.get("covers", {}).get("covered", "")) == b"\x01\x00",
          "covers: the WOFF2 font has U+F00C and no A")
    # WOFF (version 1): M+ 1p, a Japanese font whose ideographs are 1 em wide, as full-width forms are. Shaping
    # and coverage see the decoded font's tables.
    result, _ = helper.job({"loadFont": {"bytes": b64(wpt("fonts/mplus-1p-regular.woff"))}})
    mplus = result.get("font", {}).get("fontId")
    check(mplus == "12", "loadFont of a WOFF font")
    result, _ = helper.job({"covers": {"fontId": mplus, "codePoints": [0x4e2d, 0x0e01]}})
    check(base64.b64decode(result.get("covers", {}).get("covered", "")) == b"\x01\x00",
          "covers: the WOFF font has U+4E2D and no Thai")
    result, _ = helper.job({"shapeText": {"variations": [], "before": [], "after": [], "script": "Hani", "fontId": mplus, "size": size, "codePoints": [0x4e2d, 0x6587],
                                          "direction": "ltr", "language": "ja", "features": []}})
    glyphs = result.get("glyphs", [])
    check(len(glyphs) == 2 and all(g["advance"] == size and g["glyphId"] != "0" for g in glyphs),
          "shapeText of the WOFF font: two ideographs of 1 em, neither .notdef")
    # Context: U+0639 ARABIC LETTER AIN alone takes its isolated form; with the same letter before and after it as
    # context, which gives no glyphs, its medial form.
    result, _ = helper.job({"loadFont": {"bytes": b64(wpt("fonts/noto/NotoNaskhArabic-regular.woff2"))}})
    naskh = result.get("font", {}).get("fontId")
    def ain(before, after):
        result, _ = helper.job({"shapeText": {"variations": [], "before": before, "after": after, "script": "Arab", "fontId": naskh, "size": size,
                                              "codePoints": [0x639], "direction": "rtl", "language": "ar",
                                              "features": []}})
        return [(g["glyphId"], g["cluster"]) for g in result.get("glyphs", [])]
    isolated, medial = ain([], []), ain([0x639], [0x639])
    check(len(isolated) == 1 and len(medial) == 1 and medial[0][1] == "0" and medial[0][0] != isolated[0][0],
          f"shapeText takes the context around a run: ain alone {isolated}, between two ains {medial}")
    # The script: a no-break space with two Arabic marks, shaped as Arabic, comes right to left with the marks
    # before their base, which they sit on; shaped as Common, HarfBuzz reverses the run as left to right and the
    # marks follow it.
    def advances_in(script):
        result, _ = helper.job({"shapeText": {"variations": [], "before": [], "after": [], "script": script, "fontId": naskh,
                                              "size": size, "codePoints": [0xa0, 0x654, 0x670], "direction": "rtl",
                                              "language": "ar", "features": []}})
        return [g["advance"] > 0 for g in result.get("glyphs", [])]
    check(advances_in("Arab") == [False, False, True] and advances_in("Zyyy") == [True, False, False],
          f"shapeText shapes in the run's script ({advances_in('Arab')}, {advances_in('Zyyy')})")
    result, _ = helper.job({"loadFont": {"bytes": b64(wpt("css/WOFF2/support/header-signature-001.woff2"))}})
    check(result.get("error", {}).get("code") == "UNSUPPORTED", "loadFont of a WOFF2 file with a bad signature")
    result, _ = helper.job({"loadFont": {"bytes": b64(b"wOF2" + bytes(60))}})
    check(result.get("error", {}).get("code") == "UNSUPPORTED", "loadFont of a broken WOFF2 header")
    result, _ = helper.job({"unloadFont": {"fontId": awesome}})
    check(result.get("font", {}).get("fontId") == awesome, "unloadFont")
    result, _ = helper.job({"covers": {"fontId": awesome, "codePoints": [65]}})
    check(result.get("error", {}).get("code") == "INVALID_REQUEST", "an unloaded font is gone")

    # The bundled fonts: sans (0), serif (4) and monospace (8) have Latin and no Hebrew; monospace advances are
    # equal.
    for font_id in ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"]:
        result, _ = helper.job({"covers": {"fontId": font_id, "codePoints": [ord("A"), 0x5d0]}})
        check(base64.b64decode(result.get("covers", {}).get("covered", "")) == b"\x01\x00",
              f"bundled font {font_id}: has A, not U+05D0")
    result, _ = helper.job({"shapeText": {"variations": [], "before": [], "after": [], "script": "Latn", "fontId": "8", "size": size, "codePoints": [ord(c) for c in "iWm."],
                                          "direction": "ltr", "language": "en", "features": []}})
    advances = {g["advance"] for g in result.get("glyphs", [])}
    check(len(advances) == 1 and len(result["glyphs"]) == 4, "monospace: four glyphs of one advance")
    # Kerning: Noto Sans kerns "AV" closer than A's own advance; with the kern feature off, each glyph has the
    # advance it has alone.
    def advances(points, features):
        result, _ = helper.job({"shapeText": {"variations": [], "before": [], "after": [], "script": "Latn", "fontId": "0", "size": size, "codePoints": points, "direction": "ltr",
                                              "language": "en", "features": features}})
        return [g["advance"] for g in result.get("glyphs", [])]
    alone = advances([ord("A")], []) + advances([ord("V")], [])
    kerned = advances([ord("A"), ord("V")], [])
    unkerned = advances([ord("A"), ord("V")], [{"tag": "kern", "value": 0}])
    check(len(kerned) == 2 and kerned[0] < alone[0], f"shapeText kerns AV by default ({kerned} against {alone})")
    check(unkerned == alone, f"shapeText with kern off: the advances of A and V alone ({unkerned})")
    helper_ok = helper.job({"shapeText": {"variations": [], "before": [], "after": [], "script": "Latn", "fontId": "0", "size": size, "codePoints": [65], "direction": "ltr",
                                          "language": "en", "features": [{"tag": "liga", "value": 1}] * 64}})
    check("glyphs" in helper_ok[0], "shapeText takes 64 features")
    result, _ = helper.job({"fontMetrics": {"variations": [], "fontId": "0", "size": size}})
    m = result.get("metrics", {})
    check(0 < m.get("xHeight", 0) < m.get("capHeight", 0) < m.get("ascent", 0) and m.get("descent", 0) > 0 and
          m.get("underlineThickness", 0) > 0 and m.get("underlinePosition", 0) > 0, "sans metrics are plausible")
    result, _ = helper.job({"fontFeatures": {"fontId": "0"}})
    check("ccmp" in result.get("features", []), f"fontFeatures: Noto Sans's GSUB lists ccmp ({result})")
    result, _ = helper.job({"fontFeatures": {"fontId": ahem}})
    check(result.get("features") == [], f"fontFeatures: Ahem has no GSUB features ({result})")
    # Variations (CSS Fonts 4 §7.2): Inter's wght axis at 900 draws a wider and darker "a" than at 100, and its
    # metrics at both; a value past the axis's end is clamped to it, an axis the font lacks is ignored, and a job's
    # variations hold for it alone.
    result, _ = helper.job({"loadFont": {"bytes": b64(wpt("css/css-fonts/variations/resources/Inter.var.subset.ttf"))}})
    inter = result.get("font", {}).get("fontId")
    result, _ = helper.job({"fontAxes": {"fontId": inter}})
    check("wght" in result.get("axes", []), f"fontAxes: Inter lists wght ({result})")
    result, _ = helper.job({"fontAxes": {"fontId": ahem}})
    check(result.get("axes") == [], f"fontAxes: Ahem has no axes ({result})")

    def drawn_a(variations):
        result, _ = helper.job({"shapeText": {"variations": variations, "before": [], "after": [], "script": "Latn",
                                              "fontId": inter, "size": size, "codePoints": [ord("a")],
                                              "direction": "ltr", "language": "", "features": []}})
        glyph = (result.get("glyphs") or [{}])[0]
        result, _ = helper.job({"rasterGlyph": {"variations": variations, "fontId": inter,
                                                "glyphId": glyph.get("glyphId"), "size": size, "x": 0}})
        ink = sum(base64.b64decode(result.get("mask", {}).get("alpha", "")))
        result, _ = helper.job({"fontMetrics": {"variations": variations, "fontId": inter, "size": size}})
        return glyph.get("advance"), ink, "metrics" in result

    default = drawn_a([])
    light = drawn_a([{"tag": "wght", "value": 100000}])
    heavy = drawn_a([{"tag": "wght", "value": 900000}])
    check(light[0] < default[0] < heavy[0] and light[1] < default[1] < heavy[1] and light[2] and heavy[2],
          f"variations: Inter's a is wider and darker at wght 900 than 400, and at 400 than 100 ({light}, {default}, "
          f"{heavy})")
    check(drawn_a([{"tag": "wght", "value": 5000000}, {"tag": "XXXX", "value": -5000}]) == heavy,
          "variations: wght 5000 is clamped to the axis's end, 900, and an axis Inter lacks is ignored")
    check(drawn_a([]) == default, "variations: a job without variations draws the default instance")
    result, _ = helper.job({"fontMetrics": {"variations": [], "fontId": "99", "size": size}})
    check(result.get("error", {}).get("code") == "INVALID_REQUEST", "fontMetrics of no font")

    # Bidi (UAX #9): Latin is level 0 and Hebrew 1 in an LTR paragraph; European digits after Hebrew in an RTL
    # paragraph are 2; auto takes the first strong character.
    alef, bet = 0x5d0, 0x5d1
    for points, direction, level, levels in [
        ([ord("a"), ord("b"), 32, alef, bet], "ltr", 0, [0, 0, 0, 1, 1]),
        ([alef, 32, ord("1"), ord("2")], "rtl", 1, [1, 1, 2, 2]),
        ([alef, ord("a")], "auto", 1, [1, 2]),
        ([ord("a"), alef], "auto", 0, [0, 1]),
        ([], "ltr", 0, []),
    ]:
        result, _ = helper.job({"bidiLevels": {"codePoints": points, "direction": direction}})
        bidi = result.get("bidi", {})
        check(bidi.get("paragraphLevel") == level and list(base64.b64decode(bidi.get("levels", ""))) == levels,
              f"bidiLevels {points} {direction}: paragraph {level}, levels {levels} ({bidi})")

    # A frame that is not the protocol's ends the helper with status 2.
    helper.send("renderJob", {"shapeText": {"variations": [], "before": [], "after": [], "script": "Latn", "fontId": "0"}})
    check(helper.frame() is None and helper.process.wait(timeout=10) == 2, "a job missing members ends the helper")

    helper = Helper(helper_path, fonts)
    helper.send("request", {"fetch": {}})
    check(helper.frame() is None and helper.process.wait(timeout=10) == 2, "a request kind ends the helper")
    helper = Helper(helper_path, fonts)
    helper.job({"bidiLevels": {"codePoints": [], "direction": "ltr"}})
    helper.next_id = 1
    helper.send("renderJob", {"bidiLevels": {"codePoints": [], "direction": "ltr"}})
    check(helper.frame() is None and helper.process.wait(timeout=10) == 2, "a reused id ends the helper")
    helper = Helper(helper_path, fonts)
    helper.send("renderJob", {"shapeText": {"variations": [], "before": [], "after": [], "script": "Ar1b", "fontId": "0", "size": 1024,
                                            "codePoints": [65], "direction": "ltr", "language": "", "features": []}})
    check(helper.frame() is None and helper.process.wait(timeout=10) == 2,
          "a shapeText script that is not four letters ends the helper")
    helper = Helper(helper_path, fonts)
    check(helper.close() == 0, "the end of input between frames ends the helper with 0")

    if FAILURES:
        print(f"{len(FAILURES)} failed")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
