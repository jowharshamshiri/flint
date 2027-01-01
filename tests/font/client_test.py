"""flint_font::helper::Helper against the codec helper (docs/specification.md F10, F11): face selection, metrics, shaping,
glyph coverage, bidi levels and line breaks as layout gets them, in layout units (1/64 px, y down).

    client_test.py CLIENT CODEC FONT AHEM VARIABLE STYLED PLAIN_MATH VARIED_MATH

CLIENT is tests/font's font_client; CODEC the codec helper, started with the folder of FONT (one of the bundled
fonts), and with one that has not those for Arabic and Hebrew; AHEM is WPT's Ahem.ttf. The expectations are Ahem's design (every glyph a square of 1 em, 0.8 em above the
baseline, the space blank), CSS Fonts 4's matching, UAX #9 and UAX #14, not what the libraries happen to give.
"""

import os
import shutil
import struct
import subprocess
import sys
import tempfile

FAILURES = []


def check(condition, what):
    print(("ok   " if condition else "FAIL ") + what)
    if not condition:
        FAILURES.append(what)


def marked_font(ahem):
    """Ahem with another character map: A, beh, a fatha and the zero width non-joiner, and no joiner, each drawn as its A."""
    count, = struct.unpack(">H", ahem[4:6])
    tables = {}
    for at in range(12, 12 + 16 * count, 16):
        tag, _, offset, length = struct.unpack(">4sIII", ahem[at:at + 16])
        tables[tag] = ahem[offset:offset + length]
    groups = b"".join(struct.pack(">III", point, point, 1) for point in (0x41, 0x628, 0x64e, 0x200c))
    tables[b"cmap"] = struct.pack(">HHHHI", 0, 1, 3, 10, 12) + struct.pack(">HHIII", 12, 0, 16 + len(groups), 0, len(groups) // 12) + groups
    directory, body, at = b"", b"", 12 + 16 * len(tables)
    for tag, data in sorted(tables.items()):
        directory += struct.pack(">4sIII", tag, 0, at + len(body), len(data))
        body += data + bytes(-len(data) % 4)
    return ahem[:4] + struct.pack(">HHHH", len(tables), 0, 0, 0) + directory + body


def run_client(client, codec, fonts, arguments):
    """What the client printed, each line's values by its name, how it ended, and how the helper did, started with the folder `fonts`."""
    jobs_read, jobs_write = os.pipe()
    replies_read, replies_write = os.pipe()
    helper = subprocess.Popen([codec, fonts], stdin=jobs_read, stdout=replies_write, env={})
    os.close(jobs_read)
    os.close(replies_write)

    def descriptors():
        os.dup2(jobs_write, 100)
        os.dup2(replies_read, 101)
        os.dup2(100, 3)
        os.dup2(101, 4)
        os.close(100)
        os.close(101)

    run = subprocess.run([client, *arguments], stdout=subprocess.PIPE, pass_fds=(3, 4), preexec_fn=descriptors)
    os.close(jobs_write)
    os.close(replies_read)
    got = {}
    for line in run.stdout.decode().splitlines():
        name, *values = line.split()
        got[name] = [int(v) if v.lstrip("-").isdigit() else v for v in values]
    print(run.stdout.decode())
    return got, run.returncode, helper.wait(timeout=10)


def main():
    client, codec, font, ahem, variable, styled, plain_math, varied_math = sys.argv[1:9]
    fonts = os.path.dirname(os.path.abspath(font))
    with tempfile.TemporaryDirectory() as scratch:
        marked = os.path.join(scratch, "marked.ttf")
        with open(ahem, "rb") as source, open(marked, "wb") as made:
            made.write(marked_font(source.read()))
        got, ended, helped = run_client(client, codec, fonts, [ahem, variable, styled, plain_math, varied_math, marked])
        # A helper that is asked for a bundled font and cannot read it ends: with the faces for Arabic and Hebrew gone, it goes on only as long
        # as nobody asks for one of them.
        without = os.path.join(scratch, "fonts")
        os.mkdir(without)
        for name in os.listdir(fonts):
            if name.endswith(".ttf") and "Arabic" not in name and "Hebrew" not in name:
                shutil.copy(os.path.join(fonts, name), without)
        others, _, others_helped = run_client(client, codec, without, ["others"])
        letter, _, letter_helped = run_client(client, codec, without, ["letter"])
    check(others.get("faces") == [0] * 5 and "no-failure" in others and others_helped == 0,
          f"Latin, a Chinese character, an emoji, a joiner and a sign read none of the fonts for Arabic and Hebrew ({others}, {others_helped})")
    check("failure" in letter and letter_helped == 4, f"an Arabic letter does ({letter}, {letter_helped})")
    check(ended == 0, "the client ends with 0")
    check(helped == 0, "the helper ends with 0 when the client is done")

    sans, serif = [10, 10, 10, 10, 14], [12, 12, 12, 12, 16]
    bold = [face + 1 for face in serif]
    for name, faces in {"sans": [*sans, 0], "sans-bold": [face + 1 for face in [*sans, 0]], "sans-italic": [*sans, 2], "serif": [*serif, 4], "serif-bold-italic": [*bold, 7],
                        "monospace": [*sans, 8], "unknown": [*serif, 4], "none": [*bold, 5], "after-ahem": [*sans, 18]}.items():
        check(got.get("letters-" + name) == faces, f"{name}: Arabic's letters and digits, Hebrew's and Latin's, each in its face ({got.get('letters-' + name)})")
    check(got.get("letters-named") == [12], "a generic family that there is not is serif, whatever its name")
    orders = {name: values for name, values in got.items() if name.startswith("order-")}
    check(len(orders) == 16 and all(len(values) > 8 for values in orders.values()), f"each face shapes its text ({ {name: len(values) for name, values in orders.items()} })")
    for name, (rtl, *clusters) in orders.items():
        check(clusters == sorted(clusters, reverse=bool(rtl)), f"{name}: the glyphs are in the order of the text, or against it from the right ({clusters})")
    check(any(len(clusters) > len(set(clusters)) for clusters in orders.values()) and len(set(orders["order-arabic-serif-rtl"][1:])) < 29, "among them letters of several glyphs and several letters of one")
    own = got.get("marked", [-1])[0]
    for name, expected in {"sans-beh-non-joiner": [10, 2], "sans-beh-mark": [10, 2], "sans-shin-marks": [14, 3], "sans-a-joiner": [0, 2], "page-a-mark": [own, 2],
                           "page-a-non-joiner": [own, 2], "page-a-joiner": [own, 2], "page-beh-joiner": [own, 2], "ahem-a-mark": [18, 1]}.items():
        check(got.get("cluster-" + name) == expected, f"the cluster {name} ({got.get('cluster-' + name)})")

    check(got.get("added") == [18], "Ahem is the first face after the 18 bundled ones")
    check(got.get("select-ahem") == [18], "a family that has the character is selected")
    check(got.get("select-hebrew") == [14], "after a family without U+05D0, monospace has it in the sans-serif face for Hebrew")
    check(got.get("select-equivalent") == [18, 2],
          "a and U+0300 come whole from Ahem, which has their canonical equivalent U+00E0, not from monospace")
    check(got.get("select-sans-bold-italic") == [3], "sans-serif at 700 italic is Noto Sans Bold Italic")
    check(got.get("ranged-faces") == [19, 20], "two faces of one family, each with its unicode-range")
    check(got.get("select-ranged") == [19, 20, 4],
          "a composite family gives A and B from the face whose range holds each, C from the next family (serif)")
    check(got.get("first-available") == [18, 4],
          "the first available font is the first face whose unicode-range holds U+0020: Ahem; serif after the ranged faces")
    check(got.get("select-cluster") == [4, 2, 19, 1],
          "a cluster comes whole from the first face that has all of it (serif for B and U+0300); with none, its "
          "longest start from the first face that has that (A from the ranged face)")
    check(got.get("adjusted") == [768, 384, 153, 1536],
          "size-adjust 150% draws Ahem at 1.5em, and the overrides are 50%, 25% and 10% of that")
    sw = got.get("select-width", [])
    check(len(sw) == 4 and sw[2] == sw[0] and sw[3] == sw[1],
          f"semi-condensed text takes the condensed face, semi-expanded the normal one ({sw})")
    va, vf = got.get("variable-advances", []), got.get("variable-faces", [])
    check(len(va) == 6 and va[1] > va[0] > va[2] > 0 and va[3] == va[0] and va[4] == va[0] and va[5] == va[1],
          f"variations: e is wider at wght 900 and narrower at wdth 75% than at 400 and 100%; a face for 400 and 100% "
          f"alone clamps 900 and 125% to them; auto descriptors do not clamp ({va})")
    check(len(vf) == 6 and vf[0] != vf[1] and vf[0] != vf[2] and vf[3] == vf[0] and len(set(vf)) == 5,
          f"variations: each set of axis values is one instance, made once ({vf})")
    ss = got.get("select-style", [])
    check(len(ss) == 10 and ss[4:] == [ss[2], ss[1], ss[1], ss[0], ss[0], ss[3]],
          f"style matching: italic takes the italic face, oblique 20deg and 5deg the oblique one, as 0deg is no angle "
          f"above 0, oblique -5deg and normal the normal one; with no italic face, italic takes the oblique one ({ss})")
    sv = got.get("select-variation", [])
    check(len(sv) == 10 and sv[2:] == [sv[0], 1, sv[1], 2, sv[0], 2, sv[1], 2],
          f"a character with a variation selector comes from the font that has the two; a selector that none has is ignored ({sv})")
    sa = got.get("style-axes", [])
    masks = [tuple(sa[k:k + 4]) for k in range(0, len(sa), 4)]
    check(len(masks) == 6 and all(m[2] > 0 for m in masks) and masks[1] != masks[0] and masks[2] != masks[0] and
          masks[2] != masks[1] and masks[3] == masks[0] and masks[4] == masks[5] and masks[5] != masks[1],
          f"style axes: oblique 10deg sets slnt and italic ital on an auto face; a normal face stays upright; oblique "
          f"30deg on a face for 0deg to 20deg draws at 20deg ({masks})")
    check(got.get("huge") == [419430, 104858, 1, 524288],
          "Ahem at 8192px, past the helper's 4096px: ascent 0.8em, descent 0.2em, advance 1em, and the helper lives")
    m = got.get("metrics", [])
    check(m[:7] == [819, 205, 0, 819, 819, 1024, 1024],
          "Ahem at 16px: ascent 12.8px, descent 3.2px, no gap, x-height and cap height 0.8em, '0' and ' ' 1em")
    check(len(m) == 9 and m[7] > 0 and m[8] > 0, "an underline below the baseline, of some thickness")
    check(got.get("shape-ltr") == [0, 1024, 0, 0, 1, 1024, 0, 0, 2, 1024, 0, 0], "one 1em glyph a code point")
    check(got.get("shape-rtl") == [2, 1, 0], "right to left, in visual order")
    g = got.get("glyph", [])
    # Grid-fitted vertically: the square's 12.8px above the baseline and 3.2px below it snap to 13 and 3.
    check(g[:4] == [16, 16, 0, -13] and all(v == 255 for v in g[4:]),
          f"X's mask grid-fitted: 16x16 px fully covered, its top 13px above the pen ({g[:4]}, rows {sorted(set(g[4:]))})")
    check(got.get("first-face-draws") == [1] and len(g) > 4 and got.get("glyph-256") == g,
          f"face 256 draws Ahem's X, not face 0's cached glyph of that number ({got.get('glyph-256', [])[:4]})")
    check("space-none" in got, "the space has no mask")
    k = got.get("kerning", [])
    check(len(k) == 5 and k[0] < k[4] and k[2] == k[4],
          "Noto Sans kerns AV, and A keeps its own advance with the kern feature off")
    check(got.get("levels") == [0, 0, 1, 1], "Latin is level 0 and Hebrew 1 in an LTR paragraph")
    check(got.get("breaks") == [0, 0, 1, 0, 2], "a break after a space, none before LF, a mandatory one after it")
    check("no-failure" in got, "the helper did not fail")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
