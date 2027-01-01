"""The codec and font helper's jobs (docs/specification.md §5, §8.3, F11, §12 S04).

    helper_test.py HELPER FONT WPT_FILE

Runs crates/flint/native/codec's helper directly, outside the launcher's sandbox (the sandbox's own checks are flint's
--self-test), with the folder of FONT, one of the bundled fonts, as its fonts folder, and speaks its frames. WPT_FILE is any file of the WPT
snapshot, which locates its root: its images and fonts are the inputs, and each expectation comes from somewhere
other than the libraries under test: PNG pixels from this file's own PNG decoder, JPEG sizes from the file's frame
header, tagged images' sRGB values from CSS Color 4's conversions and from what the tag does (a profile that swaps red
and green), Ahem's glyphs from its design (every glyph a square of 1 em, 0.8 em above the baseline and 0.2 em below),
and bidi levels from UAX #9's rules.
"""

import base64
import json
import os
import random
import resource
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
    def __init__(self, path, fonts, limits=None):
        self.process = subprocess.Popen([path, fonts], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, env={}, preexec_fn=limits)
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


def chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png_of(width, height, rgba, tags=b""):
    """A straight RGBA8 image as a PNG, filter 0, for the encoder's round trip, the limit cases and the color tags:
    `tags`, chunks that go before its pixels."""
    raw = b"".join(b"\x00" + rgba[y * width * 4:(y + 1) * width * 4] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) + tags +
            chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


# --- CSS Color 4's conversions (§10.8's sample code), independent of Little CMS. ------------------------------------

def srgb_encode(c):
    c = min(max(c, 0.0), 1.0)
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def srgb_decode(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def multiply(m, v):
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


P3_TO_XYZ = [[608311 / 1250200, 189793 / 714400, 198249 / 1000160],
             [35783 / 156275, 247089 / 357200, 198249 / 2500400],
             [0 / 1, 32229 / 714400, 5220557 / 5000800]]
XYZ_TO_SRGB = [[12831 / 3959, -329 / 214, -1974 / 3959],
               [-851781 / 878810, 1648619 / 878810, 36519 / 878810],
               [705 / 12673, -2585 / 12673, 705 / 667]]


def p3_linear_to_srgb8(linear):
    """Linear-light Display P3 RGB as sRGB8, out-of-gamut values clipped."""
    return [round(255 * srgb_encode(c)) for c in multiply(XYZ_TO_SRGB, multiply(P3_TO_XYZ, linear))]


def near(a, b, tolerance):
    return len(a) == len(b) and all(abs(x - y) <= tolerance for x, y in zip(a, b))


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


def tables_of(font):
    """A TrueType or OpenType font's tables, by their tags."""
    count, = struct.unpack(">H", font[4:6])
    entries = [struct.unpack(">4sIII", font[at:at + 16]) for at in range(12, 12 + 16 * count, 16)]
    return {tag: font[offset:offset + length] for tag, _, offset, length in entries}


def font_of(version, tables):
    """A font of these tables. No checksum is right, which no library here minds."""
    directory, body, at = b"", b"", 12 + 16 * len(tables)
    for tag, data in sorted(tables.items()):
        directory += struct.pack(">4sIII", tag, 0, at + len(body), len(data))
        body += data + bytes(-len(data) % 4)
    return version + struct.pack(">HHHH", len(tables), 0, 0, 0) + directory + body


def multiplying(glyph, replacements):
    """A GSUB table whose feature ccmp, which is always on, replaces `glyph` by `replacements`."""
    script = struct.pack(">H4sH", 1, b"DFLT", 8) + struct.pack(">HH", 4, 0) + struct.pack(">HHHH", 0, 0xffff, 1, 0)
    feature = struct.pack(">H4sH", 1, b"ccmp", 8) + struct.pack(">HHH", 0, 1, 0)
    sequence = struct.pack(">H", len(replacements)) + b"".join(struct.pack(">H", g) for g in replacements)
    subtable = struct.pack(">HHHH", 1, 8 + len(sequence), 1, 8) + sequence + struct.pack(">HHH", 1, 1, glyph)
    lookup = struct.pack(">HH", 1, 4) + struct.pack(">HHHH", 2, 0, 1, 8) + subtable
    return struct.pack(">IHHH", 0x10000, 10, 10 + len(script), 10 + len(script) + len(feature)) + script + feature + lookup


def hostile_fonts(path, fonts, wpt):
    """Fonts that ask for more than there is or name what they have not: each is refused, or drawn without, and the helper goes on. It has the
    address space that the launcher gives it."""
    helper = Helper(path, fonts, lambda: resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30)))
    size = 16 * 64

    def load(font):
        while len(font) > 8 << 20:
            result, _ = helper.job({"part": {"bytes": b64(font[:8 << 20])}})
            assert "part" in result, result
            font = font[8 << 20:]
        return helper.job({"loadFont": {"bytes": b64(font)}})[0]

    def shape(font_id, points):
        return helper.job({"shapeText": {"variations": [], "before": [], "after": [], "script": "Latn", "fontId": font_id, "size": size,
                                         "codePoints": points, "direction": "ltr", "language": "en", "features": []}})[0]

    # Glyph variations of no version that there is.
    variable = wpt("css/css-fonts/resources/avar/DesignSpaceWarpTestAvar1[opsz,wdth,wght].ttf")
    tables = tables_of(variable)
    tables[b"gvar"] = b"\xff\xff" + tables[b"gvar"][2:]
    result = load(font_of(variable[:4], tables))
    check(result.get("error", {}).get("code") == "UNSUPPORTED", f"loadFont of a font with a broken gvar table: UNSUPPORTED ({result})")
    font = load(variable)["font"]["fontId"]
    result, _ = helper.job({"fontMetrics": {"fontId": font, "size": size, "variations": [{"tag": "wght", "value": 900000}]}})
    check("metrics" in result, "fontMetrics of the same font with the table that it has")

    # A font that makes 64 glyphs of one, and 65536 of that one: more glyphs than a frame may tell of.
    ahem = wpt("fonts/Ahem.ttf")
    x = int(shape(load(ahem)["font"]["fontId"], [ord("X")])["glyphs"][0]["glyphId"])
    many = load(font_of(ahem[:4], {**tables_of(ahem), b"GSUB": multiplying(x, [x] * 64)}))["font"]["fontId"]
    check(len(shape(many, [ord("X")]).get("glyphs", [])) == 64, "shapeText: a font makes 64 glyphs of one")
    result = shape(many, [ord("X")] * 65536)
    check(result.get("error", {}).get("code") == "RESOURCE_LIMIT", f"shapeText of more glyphs than a frame holds: RESOURCE_LIMIT ({str(result)[:200]})")

    # A font that makes a glyph that it has none of: .notdef, which can be drawn.
    lacking = load(font_of(ahem[:4], {**tables_of(ahem), b"GSUB": multiplying(x, [0xfffe])}))["font"]["fontId"]
    glyphs = shape(lacking, [ord("X")]).get("glyphs", [])
    check([g["glyphId"] for g in glyphs] == ["0"], f"shapeText of a glyph that the font lacks: .notdef ({glyphs})")

    # A WOFF2 file of 12 MiB whose one table is to take 1.1 GiB: under a hundred times the file, which its decoder allows.
    claimed, packed = 1100 << 20, bytes(12 << 20)
    varint = bytes([0x80 | claimed >> shift & 127 for shift in (28, 21, 14, 7)] + [claimed & 127])
    directory = b"\x3f" + b"abcd" + varint
    length = 48 + len(directory) + len(packed)
    padding = -length % 4
    header = struct.pack(">4s4sIHHIIHHIIIII", b"wOF2", b"\0\1\0\0", length + padding, 1, 0, 1 << 20, len(packed), 1, 0, 0, 0, 0, 0, 0)
    result = load(header + directory + packed + bytes(padding))
    check(result.get("error", {}).get("code") == "RESOURCE_LIMIT", f"loadFont of a WOFF2 file that asks for 1.1 GiB: RESOURCE_LIMIT ({result})")

    check(helper.job({"fontAxes": {"fontId": "0"}})[0].get("axes") == [] and helper.close() == 0, "the helper goes on after each")


def b64(data):
    return base64.b64encode(data).decode()


def color_management(helper, wpt):
    """Tagged images are converted to sRGB, untagged and invalidly tagged ones left as they are (CSS Color 4 §4.2,
    §4.3; PNG 3 §4.3's precedence: cICP, iCCP, sRGB, then gAMA and cHRM). Little CMS computes in 8 bits, so a
    converted channel may differ from the exact value by 1."""
    def decode(mime, data):
        result, pixels = helper.job({"decodeImage": {"mime": mime, "bytes": b64(data)}})
        return result, pixels

    # Opaque pixels of every hue and level, and translucent ones.
    width, height = 16, 16
    rgba = bytearray()
    for y in range(height):
        for x in range(width):
            rgba += bytes([x * 17, y * 17, (x * 7 + y * 11) % 256, 255 if y < 12 else 128])
    rgba = bytes(rgba)
    swapped = bytearray(rgba)
    for i in range(0, len(swapped), 4):
        swapped[i], swapped[i + 1] = rgba[i + 1], rgba[i]
    profile = wpt("css/css-color/support/swapped.icc")

    def iccp(body):
        return chunk(b"iCCP", b"swapped\0\0" + zlib.compress(body))

    # iCCP: a profile whose red and green colorants are sRGB's green and red swaps the channels; alpha stays.
    result, pixels = decode("image/png", png_of(width, height, rgba, iccp(profile)))
    check(near(pixels, premultiplied(bytes(swapped)), 1), "decodeImage: a PNG's iCCP profile converts it to sRGB")
    _, pixels = decode("image/png", wpt("css/css-color/support/swap-990000-iCCP.png"))
    check(near(pixels[:4], [0, 0x99, 0, 255], 1), "decodeImage: WPT's #990000 in the swapped profile is #009900")
    # iCCP wins over sRGB.
    _, pixels = decode("image/png", png_of(width, height, rgba, iccp(profile) + chunk(b"sRGB", b"\0")))
    check(near(pixels, premultiplied(bytes(swapped)), 1), "decodeImage: iCCP takes precedence over sRGB")
    # An invalid profile, or one of another color space (gray, for RGB pixels), leaves the image sRGB.
    for body, what in [(b"not a profile" * 20, "an invalid"), (profile[:200], "a truncated")]:
        result, pixels = decode("image/png", png_of(width, height, rgba, iccp(body)))
        check(pixels == premultiplied(rgba), f"decodeImage: {what} iCCP profile leaves the PNG untagged")

    # cICP: Display P3 (12) with sRGB's transfer (13), full range.
    p3 = png_of(width, height, rgba, chunk(b"cICP", bytes([12, 13, 0, 1])))
    _, pixels = decode("image/png", p3)
    expected = bytearray()
    for i in range(0, len(rgba), 4):
        expected += bytes(p3_linear_to_srgb8([srgb_decode(c / 255) for c in rgba[i:i + 3]]) + [rgba[i + 3]])
    check(near(pixels, premultiplied(bytes(expected)), 1), "decodeImage: cICP Display P3 converts to sRGB")
    # cICP: BT.709 primaries in linear light (8).
    _, pixels = decode("image/png", png_of(1, 1, bytes([128, 64, 0, 255]), chunk(b"cICP", bytes([1, 8, 0, 1]))))
    check(near(pixels, [round(255 * srgb_encode(c / 255)) for c in (128, 64, 0)] + [255], 1),
          "decodeImage: cICP linear light encodes as sRGB")
    # cICP: sRGB in the narrow range 16–235 widens to the full range.
    _, pixels = decode("image/png", png_of(1, 1, bytes([16, 235, 126, 255]), chunk(b"cICP", bytes([1, 13, 0, 0]))))
    check(near(pixels, [0, 255, round((126 - 16) / 219 * 255), 255], 1), "decodeImage: cICP's narrow range widens")
    # cICP wins over iCCP; cICP with a matrix (not RGB) is invalid, and the iCCP after it applies.
    _, pixels = decode("image/png", png_of(width, height, rgba, chunk(b"cICP", bytes([1, 13, 0, 1])) + iccp(profile)))
    check(pixels == premultiplied(rgba), "decodeImage: cICP takes precedence over iCCP")
    _, pixels = decode("image/png", png_of(width, height, rgba, chunk(b"cICP", bytes([1, 13, 1, 1])) + iccp(profile)))
    check(near(pixels, premultiplied(bytes(swapped)), 1), "decodeImage: a cICP of YCbCr is ignored")

    # gAMA and cHRM: an exponent of 1 (linear light) and Display P3's chromaticities.
    chrm = chunk(b"cHRM", struct.pack(">8I", 31270, 32900, 68000, 32000, 26500, 69000, 15000, 6000))
    _, pixels = decode("image/png", png_of(width, height, rgba, chunk(b"gAMA", struct.pack(">I", 100000)) + chrm))
    expected = bytearray()
    for i in range(0, len(rgba), 4):
        expected += bytes(p3_linear_to_srgb8([c / 255 for c in rgba[i:i + 3]]) + [rgba[i + 3]])
    check(near(pixels, premultiplied(bytes(expected)), 1), "decodeImage: gAMA and cHRM convert to sRGB")
    # sRGB wins over gAMA; a gAMA of 45455 alone is PNG 3's mark of sRGB.
    _, pixels = decode("image/png", png_of(width, height, rgba, chunk(b"sRGB", b"\0") +
                                          chunk(b"gAMA", struct.pack(">I", 100000))))
    check(pixels == premultiplied(rgba), "decodeImage: sRGB takes precedence over gAMA")
    _, pixels = decode("image/png", png_of(width, height, rgba, chunk(b"gAMA", struct.pack(">I", 45455))))
    check(pixels == premultiplied(rgba), "decodeImage: a gAMA of 45455 is sRGB")

    # JPEG: an APP2 ICC_PROFILE marker after SOI.
    jpeg = wpt("images/computer.jpg")
    app2 = b"ICC_PROFILE\0\x01\x01" + profile
    tagged = jpeg[:2] + b"\xff\xe2" + struct.pack(">H", len(app2) + 2) + app2 + jpeg[2:]
    _, plain = decode("image/jpeg", jpeg)
    result, pixels = decode("image/jpeg", tagged)
    swapped_jpeg = bytearray(plain)
    for i in range(0, len(plain), 4):
        swapped_jpeg[i], swapped_jpeg[i + 1] = plain[i + 1], plain[i]
    check("image" in result and near(pixels, swapped_jpeg, 1), "decodeImage: a JPEG's ICC profile converts it to sRGB")
    bad = b"ICC_PROFILE\0\x01\x01" + b"not a profile" * 20
    result, pixels = decode("image/jpeg", jpeg[:2] + b"\xff\xe2" + struct.pack(">H", len(bad) + 2) + bad + jpeg[2:])
    check("image" in result and pixels == plain, "decodeImage: an invalid JPEG profile leaves the image untagged")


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

    # A file in parts is the file, and what it has of them is over with it.
    data = wpt("images/threecolors.png")
    width, height, rgba = png_rgba(data)
    for piece in [data[:10], data[10:50]]:
        result, _ = helper.job({"part": {"bytes": b64(piece)}})
        check(result.get("part") == {}, "part is taken")
    result, pixels = helper.job({"decodeImage": {"mime": "image/png", "bytes": b64(data[50:])}})
    check(pixels == premultiplied(rgba), "decodeImage of a file in parts: every pixel")
    result, pixels = helper.job({"decodeImage": {"mime": "image/png", "bytes": b64(data)}})
    check(pixels == premultiplied(rgba), "the next file has none of them")
    for size, taken in [(9, True), (8, False)]:
        result, _ = helper.job({"part": {"bytes": b64(bytes(size * 1024 * 1024))}})
        check(("part" in result) == taken, "parts are at most 16 MiB together")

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

    color_management(helper, wpt)

    # PNG encoding: premultiplied pixels in, a PNG whose straight pixels this file's decoder reads back.
    straight = bytes([255, 0, 0, 255, 0, 255, 0, 128, 0, 0, 255, 0, 10, 20, 30, 255, 200, 100, 50, 64,
                      1, 2, 3, 255])
    pre = premultiplied(straight)
    result, encoded = helper.job({"encodePng": {"width": 3, "height": 2, "bytes": b64(pre)}})
    check("png" in result and encoded[:8] == b"\x89PNG\r\n\x1a\n", "encodePng: a PNG")
    width, height, back = png_rgba(encoded)
    check((width, height) == (3, 2) and premultiplied(back) == pre, "encodePng: its pixels, premultiplied, are the input")
    # A full 1280x720 screenshot that compresses as badly as a page can, every byte noise: the PNG still holds every
    # pixel and stays within a stream's 32 MiB.
    noise = premultiplied(random.Random(7).randbytes(1280 * 720 * 4))
    result, encoded = helper.job({"encodePng": {"width": 1280, "height": 720, "bytes": b64(noise)}})
    check("png" in result and len(encoded) <= 32 * 1024 * 1024, f"encodePng 1280x720 noise: a PNG within 32 MiB ({len(encoded)} bytes)")
    width, height, back = png_rgba(encoded)
    check((width, height) == (1280, 720) and premultiplied(back) == noise,
          "encodePng 1280x720 noise: its pixels, premultiplied, are the input")
    # A picture whose rows come in several jobs is the one that comes in one; the next begins anew.
    row = 1280 * 4
    parts = [noise[:row], noise[row:500 * row], noise[500 * row:]]
    answers = [helper.job({"encodePng": {"width": 1280, "height": 720, "bytes": b64(part)}}) for part in parts]
    check([list(result) for result, _ in answers] == [["rows"], ["rows"], ["png"]] and answers[2][1] == encoded, "encodePng of rows in three jobs: the same PNG")
    check(helper.job({"encodePng": {"width": 1280, "height": 720, "bytes": b64(noise)}})[1] == encoded, "encodePng after it: the same again")

    hostile_fonts(helper_path, fonts, wpt)

    # Fonts. Ahem, loaded from TrueType: every glyph is a square of 1 em, ascent 0.8 em, descent 0.2 em.
    result, _ = helper.job({"loadFont": {"bytes": b64(wpt("fonts/Ahem.ttf"))}})
    ahem = result.get("font", {}).get("fontId")
    check(ahem == "18", "loadFont Ahem.ttf: the first fontId after the 18 bundled fonts")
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
    check(awesome == "19", "loadFont of a WOFF2 font")
    result, _ = helper.job({"covers": {"fontId": awesome, "codePoints": [0xf00c, ord("A")]}})
    check(base64.b64decode(result.get("covers", {}).get("covered", "")) == b"\x01\x00",
          "covers: the WOFF2 font has U+F00C and no A")
    # WOFF (version 1): M+ 1p, a Japanese font whose ideographs are 1 em wide, as full-width forms are. Shaping
    # and coverage see the decoded font's tables.
    result, _ = helper.job({"loadFont": {"bytes": b64(wpt("fonts/mplus-1p-regular.woff"))}})
    mplus = result.get("font", {}).get("fontId")
    check(mplus == "20", "loadFont of a WOFF font")
    result, _ = helper.job({"covers": {"fontId": mplus, "codePoints": [0x4e2d, 0x0e01]}})
    check(base64.b64decode(result.get("covers", {}).get("covered", "")) == b"\x01\x00",
          "covers: the WOFF font has U+4E2D and no Thai")
    result, _ = helper.job({"shapeText": {"variations": [], "before": [], "after": [], "script": "Hani", "fontId": mplus, "size": size, "codePoints": [0x4e2d, 0x6587],
                                          "direction": "ltr", "language": "ja", "features": []}})
    glyphs = result.get("glyphs", [])
    check(len(glyphs) == 2 and all(g["advance"] == size and g["glyphId"] != "0" for g in glyphs),
          "shapeText of the WOFF font: two ideographs of 1 em, neither .notdef")
    # A variation selector is covered with the character before it (cmap format 14).
    result, _ = helper.job({"loadFont": {"bytes": b64(wpt("css/css-fonts/resources/vs/STIXTwoMath-Regular_with-cmap14-subset.ttf"))}})
    math = result.get("font", {}).get("fontId")
    result, _ = helper.job({"covers": {"fontId": math, "codePoints": [0x2205, 0xfe00, 0x2205, 0xfe01, 0xfe00]}})
    check(base64.b64decode(result.get("covers", {}).get("covered", "")) == b"\x01\x01\x01\x00\x00", "covers: the font has U+2205 with U+FE00 and not with U+FE01")
    helper.job({"unloadFont": {"fontId": math}})
    # AAT: a font with both kinds of layout tables ligates f and i by `morx` alone, once the directory names no `GSUB`, and by nothing without
    # the two.
    exo = wpt("css/css-fonts/support/fonts/Exo-DemiBold.otf")
    def ligates(*hidden):
        font = bytearray(exo)
        for at in range(12, 12 + 16 * struct.unpack(">H", exo[4:6])[0], 16):
            if exo[at:at + 4] in hidden:
                font[at + 3] = ord("X")
        result, _ = helper.job({"loadFont": {"bytes": b64(bytes(font))}})
        loaded = result.get("font", {}).get("fontId")
        result, _ = helper.job({"shapeText": {"variations": [], "before": [], "after": [], "script": "Latn", "fontId": loaded, "size": size,
                                              "codePoints": [0x66, 0x69], "direction": "ltr", "language": "en", "features": []}})
        helper.job({"unloadFont": {"fontId": loaded}})
        return len(result.get("glyphs", [])) == 1
    check(ligates(b"GSUB") and not ligates(b"GSUB", b"morx"), "shapeText shapes by a font's AAT tables")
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
    # Those for Arabic, each with Persian's letters and both kinds of digits, and those for Hebrew, whose letters the others lack.
    for font_id, arabic, hebrew in [(n, n < 14, n >= 14) for n in range(10, 18)]:
        result, _ = helper.job({"covers": {"fontId": str(font_id), "codePoints": [0x627, 0x67e, 0x686, 0x698, 0x6af, 0x6a9, 0x6cc, 0x660, 0x6f0, 0x5d0]}})
        check(base64.b64decode(result.get("covers", {}).get("covered", "")) == bytes([arabic] * 9 + [hebrew]),
              f"bundled font {font_id}: the letters of {'Arabic' if arabic else 'Hebrew'} alone")
    # Persian's own letters join: each alone, before, between and after beh is drawn by other glyphs, but for jeh, which joins to none after it.
    def drawn(font_id, text, at):
        result, _ = helper.job({"shapeText": {"variations": [], "before": [], "after": [], "script": "Arab", "fontId": font_id, "size": size, "codePoints": [ord(c) for c in text],
                                              "direction": "rtl", "language": "fa", "features": []}})
        return [g["glyphId"] for g in result.get("glyphs", []) if g["cluster"] == str(at)]
    for font_id in ["10", "11", "12", "13"]:
        for letter in "\u067e\u0686\u0698\u06af\u06a9\u06cc":
            forms = [drawn(font_id, letter, 0), drawn(font_id, letter + "\u0628", 0), drawn(font_id, "\u0628" + letter + "\u0628", 1), drawn(font_id, "\u0628" + letter, 1)]
            glyphs = [glyph for form in forms for glyph in form]
            joins = [forms[0] != forms[3], forms[1] != forms[2], forms[0] != forms[1], forms[2] != forms[3]]
            check("0" not in glyphs and all(forms) and joins == [True, True] + [letter != "\u0698"] * 2, f"bundled font {font_id}: U+{ord(letter):04X} in its joined forms ({forms})")
        apart, joined = drawn(font_id, "\u0645\u06cc\u200c\u062e", 1), drawn(font_id, "\u0645\u06cc\u062e", 1)
        check(apart == drawn(font_id, "\u0645\u06cc", 1) != joined, f"bundled font {font_id}: the zero width non-joiner ends a yeh's joining ({apart}, {joined})")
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

    # A frame's strings are read as JSON says: escapes stand for their characters, a backslash right before the
    # closing quote among them. The feature tag below is four characters, a quote, a backslash, "a" and a backslash.
    helper = Helper(helper_path, fonts)
    helper.send_raw(b'{"v":1,"kind":"renderJob","id":"\\u0031","generation":"0","payload":{"shapeText":'
                    b'{"fontId":"0","size":1024,"codePoints":[65],"before":[],"after":[],"direction":"ltr","script":"Lat\\u006e","language":"e\\u006e",'
                    b'"features":[{"tag":"\\"\\\\a\\\\","value":1}],"variations":[]}}}')
    reply = helper.frame()
    check(reply is not None and reply["id"] == "1" and reply["payload"].get("ok") is True and
          len(reply["payload"]["result"].get("glyphs", [])) == 1, "escaped strings in a frame read as their characters")
    check(helper.close() == 0, "the helper goes on after a frame of escaped strings")

    # Job bytes are canonical padded base64 alone: anything else, in any group, ends the helper.
    for text, what in [("AAAA*AAAAAAA", "a byte outside the alphabet in a middle group"),
                       ("AA==AAAAAAAA", "padding in a group before the last"),
                       ("AAAAAAAAAAB=", "padding over bits that are not zero")]:
        helper = Helper(helper_path, fonts)
        helper.send("renderJob", {"encodePng": {"width": 2, "height": 1, "bytes": text}})
        check(helper.frame() is None and helper.process.wait(timeout=10) == 2, f"job bytes with {what} end the helper")
    # So do rows that are none of the picture's.
    for jobs, what in [([(2, 2, 4)], "half a row"), ([(2, 2, 24)], "more rows than the picture has"), ([(2, 2, 8), (1, 2, 4)], "rows of another picture"),
                       ([(2, 2, 8), (2, 2, 16)], "more rows than are left"), ([(2, 2, 0)], "no row")]:
        helper = Helper(helper_path, fonts)
        for width, height, length in jobs[:-1]:
            check("rows" in helper.job({"encodePng": {"width": width, "height": height, "bytes": b64(bytes(length))}})[0], "encodePng takes a first row")
        width, height, length = jobs[-1]
        helper.send("renderJob", {"encodePng": {"width": width, "height": height, "bytes": b64(bytes(length))}})
        check(helper.frame() is None and helper.process.wait(timeout=10) == 2, f"encodePng of {what} ends the helper")
    helper = Helper(helper_path, fonts)
    _, encoded = helper.job({"encodePng": {"width": 2, "height": 1, "bytes": "AAAAAAAAAAA="}})
    check(png_rgba(encoded)[2] == bytes(8), "canonical job bytes ending in padding decode")
    helper.close()

    if FAILURES:
        print(f"{len(FAILURES)} failed")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
