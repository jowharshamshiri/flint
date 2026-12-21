"""Writes the N03 fixture (docs/specification.md §11): n03/index.html, a static page of about 100 KiB of HTML with
1000 element nodes and 100 CSS rules, and the three local PNGs it shows (n03/a.png, b.png, c.png), deterministic
so that every run measures the same page.

    make_fixture.py
"""

import os
import struct
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "n03")


def png(path, width, height, seed):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            row += bytes(((x * 7 + seed * 40) % 256, (y * 5 + seed * 90) % 256, ((x ^ y) * 3) % 256))
        rows.append(bytes(row))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def main():
    os.makedirs(OUT, exist_ok=True)
    for i, name in enumerate(("a", "b", "c")):
        png(os.path.join(OUT, name + ".png"), 320, 200, i)
    rules = []
    colors = ["#264653", "#2a9d8f", "#e9c46a", "#f4a261", "#e76f51", "#8ab17d", "#457b9d", "#1d3557", "#a8dadc", "#6d597a"]
    for i in range(100):
        c = colors[i % len(colors)]
        if i % 4 == 0:
            rules.append(".c%d { color: %s; padding: %dpx; border-bottom: 1px solid %s }" % (i, c, i % 7, c))
        elif i % 4 == 1:
            rules.append(".c%d { background: linear-gradient(90deg, %s, white); border-radius: %dpx }" % (i, c, i % 9))
        elif i % 4 == 2:
            rules.append(".c%d { margin: %dpx 0; box-shadow: 0 1px 3px %s; font-size: %dpx }" % (i, i % 5, c, 12 + i % 6))
        else:
            rules.append(".c%d { display: inline-block; width: %dpx; background-color: %s }" % (i, 40 + i % 60, c))
    words = ("flint renders static pages with its own layout and paint, in a proved language, line by line; "
             "every box has a background, borders and text in a known font, ").split()
    body, elements = [], 0
    # 3 images, then sections of paragraphs and spans until 1000 elements (html, head, style, title, body count).
    body.append('<header class="c1"><img src="a.png" alt=""><img src="b.png" alt=""><img src="c.png" alt=""></header>')
    elements += 5 + 4
    i = 0
    while elements < 1000:
        k = i % 100
        text = " ".join(words[(i * 3 + j) % len(words)] for j in range(26))
        if elements + 4 <= 1000:
            body.append('<section class="c%d"><h2 class="c%d">Part %d</h2><p class="c%d">%s <span class="c%d">%s</span></p></section>'
                        % (k, (k + 1) % 100, i, (k + 2) % 100, text, (k + 3) % 100, text))
            elements += 4
        else:
            body.append('<p class="c%d">%s</p>' % (k, text))
            elements += 1
        i += 1
    page = ("<!DOCTYPE html>\n<html lang=en><head><title>N03 fixture</title><style>\nbody { margin: 8px; font: 14px sans-serif }\n"
            + "\n".join(rules[1:]) + "\n</style></head><body>\n" + "\n".join(body) + "\n</body></html>\n")
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print("n03/index.html: %d bytes, %d elements, %d rules" % (len(page.encode()), elements, len(rules)))


if __name__ == "__main__":
    main()
