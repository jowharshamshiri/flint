"""Draws the golden PNGs of tests/goldens with a reference writer of its own, independent of Flint (T04): for each
case, NAME.png beside its source. A developer runs it when a golden case is added or changed; golden_test.py reads
only the PNGs, and `generate.py --check` fails unless every PNG is what this file draws.

    generate.py [--check]

It runs on the interpreter deps.lock pins, with its standard library alone, and shares no code with crates/paint.

Each folder of goldens names the kind of source it draws (KINDS):

- flow/NAME.rects: the expected rectangles of flow/NAME.html, worked out by hand from the standards and written
  in the page. Each line is `size WIDTH HEIGHT`, which comes first and once, or `rect X Y WIDTH HEIGHT COLOR
  LABEL...`, an axis-aligned rectangle in CSS pixels filled with an opaque color, `#rrggbb`. The image starts
  white, as a page's canvas does, and the rectangles are filled in order, each over those before it. A line that starts
  with `#` is a comment.
- text/NAME.rects: the same, for text and bidi pages set in Ahem, whose glyphs are boxes of known places.
"""

import os
import re
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import png  # noqa: E402

WHITE = (255, 255, 255)


def fail(message):
    sys.stderr.write("generate.py: " + message + "\n")
    sys.exit(1)


def draw_rects(path):
    """The RGB image a .rects file describes: (width, height, rgb)."""
    size, image = None, None
    with open(path, encoding="utf-8") as f:
        for number, text in enumerate(f, 1):
            words = text.split()
            where = "%s:%d" % (os.path.basename(path), number)
            if not words or words[0].startswith("#"):
                continue
            if words[0] == "size":
                if size is not None or len(words) != 3:
                    fail(where + ": `size WIDTH HEIGHT` comes once, first")
                size = (int(words[1]), int(words[2]))
                if size[0] < 1 or size[1] < 1:
                    fail(where + ": the size must be at least 1x1")
                image = bytearray(WHITE * (size[0] * size[1]))
            elif words[0] == "rect":
                if size is None:
                    fail(where + ": a rect before the size")
                if len(words) < 7:
                    fail(where + ": `rect X Y WIDTH HEIGHT COLOR LABEL...` names what the rectangle is")
                x, y, w, h = (int(v) for v in words[1:5])
                m = re.fullmatch(r"#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})", words[5])
                if m is None:
                    fail(where + ": the color %r is not #rrggbb" % words[5])
                if w < 1 or h < 1 or x < 0 or y < 0 or x + w > size[0] or y + h > size[1]:
                    fail(where + ": the rectangle is empty or leaves the %dx%d image" % size)
                pixel = bytes(int(v, 16) for v in m.groups())
                for row in range(y, y + h):
                    start = (row * size[0] + x) * 3
                    image[start:start + w * 3] = pixel * w
            else:
                fail(where + ": a line is `size ...` or `rect ...`, not %r" % words[0])
    if size is None:
        fail(os.path.basename(path) + " gives no size")
    return size[0], size[1], bytes(image)


# A folder of goldens, and the extension and drawing function of the sources it holds.
KINDS = {
    "flow": (".rects", draw_rects),
    "text": (".rects", draw_rects),
}


def cases():
    """(folder, name, source path, png path) of every golden case, in order."""
    for folder in sorted(KINDS):
        extension, _ = KINDS[folder]
        directory = os.path.join(HERE, folder)
        for entry in sorted(os.listdir(directory)):
            if entry.endswith(extension):
                name = entry[:-len(extension)]
                yield folder, name, os.path.join(directory, entry), os.path.join(directory, name + ".png")


def draw(folder, source):
    return KINDS[folder][1](source)


def stale():
    """The goldens that are missing or are not what this file draws."""
    wrong = []
    for folder, name, source, golden in cases():
        width, height, rgb = draw(folder, source)
        if not os.path.exists(golden):
            wrong.append("%s/%s.png (missing)" % (folder, name))
            continue
        gw, gh, channels, rows = png.read(golden)
        pixels = b"".join(bytes(b for i, b in enumerate(r) if channels == 3 or i % 4 != 3) for r in rows)
        if (gw, gh) != (width, height) or pixels != rgb:
            wrong.append("%s/%s.png" % (folder, name))
    return wrong


def main(argv):
    if argv == ["--check"]:
        wrong = stale()
        if wrong:
            fail("these goldens are not what it draws: " + ", ".join(wrong))
        return
    if argv:
        fail("usage: generate.py [--check]")
    for folder, name, source, golden in cases():
        width, height, rgb = draw(folder, source)
        png.write(golden, width, height, rgb)


if __name__ == "__main__":
    main(sys.argv[1:])
