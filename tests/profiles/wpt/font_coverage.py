"""Says which code points of WPT cases no font Flint would have covers: the evidence a bundled-font-coverage rule
of layout-paint.rules.json rests on (docs/conformance.md).

    font_coverage.py WPT FONTS CASE...
    font_coverage.py --generic GENERIC WPT FONTS CASE...

WPT is the snapshot's root, FONTS the folder of the bundled fonts (runtime/fonts), and each CASE a case id such as
/css/css-text/white-space/trailing-ogham-001.html. For each case it reads the text of the case and of its
references (their markup's text, with character references resolved, outside style, script and comments), and the
cmap of every bundled font and of every TrueType, OpenType or WOFF font the pages load with @font-face from the
snapshot; it prints the case, then each code point that none of them maps, with its name, or "covered" when there
is none. A case whose pages load a WOFF2 font, whose Brotli-compressed glyphs this script does not read, is "loads a
web font": no case of the bundle's coverage. Spaces, controls and default-ignorable code points, which draw no glyph, are left
out.

With --generic, it checks each case's text against the bundled faces of generic family GENERIC alone (system-ui is
sans-serif's), whatever fonts the pages load: the evidence for a case that assumes that generic covers its text,
such as a mismatch test whose reference differs from it only by not naming the generic.

It runs on the interpreter deps.lock pins, with its standard library alone.
"""

import html
import os
import re
import struct
import sys
import unicodedata
import zlib


def cmap_table(path):
    """The cmap table of a TrueType, OpenType or WOFF (1.0) font: WOFF stores each table zlib-compressed when that is
    smaller."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] == b"wOF2":
        raise SystemExit("font_coverage.py: %s is a WOFF2 font, which this script does not read" % path)
    if data[:4] == b"wOFF":
        count = struct.unpack(">H", data[12:14])[0]
        for k in range(count):
            tag, offset, compressed, original, _ = struct.unpack(">4sIIII", data[44 + 20 * k:64 + 20 * k])
            if tag == b"cmap":
                table = data[offset:offset + compressed]
                return zlib.decompress(table) if compressed < original else table
        raise SystemExit("font_coverage.py: %s has no cmap" % path)
    count = struct.unpack(">H", data[4:6])[0]
    for k in range(count):
        tag, _, offset, length = struct.unpack(">4sIII", data[12 + 16 * k:28 + 16 * k])
        if tag == b"cmap":
            return data[offset:offset + length]
    raise SystemExit("font_coverage.py: %s has no cmap" % path)


def cmap_of(path):
    """The code points a TrueType, OpenType or WOFF font's Unicode cmap subtables map."""
    data = cmap_table(path)
    cmap = 0
    covered = set()
    tables = struct.unpack(">H", data[cmap + 2:cmap + 4])[0]
    for k in range(tables):
        platform, encoding, offset = struct.unpack(">HHI", data[cmap + 4 + 8 * k:cmap + 12 + 8 * k])
        if not (platform == 0 or platform == 3 and encoding in (1, 10)):
            continue
        at = cmap + offset
        fmt = struct.unpack(">H", data[at:at + 2])[0]
        if fmt == 4:
            segments = struct.unpack(">H", data[at + 6:at + 8])[0] // 2
            ends = struct.unpack(">%dH" % segments, data[at + 14:at + 14 + 2 * segments])
            base = at + 16 + 2 * segments
            starts = struct.unpack(">%dH" % segments, data[base:base + 2 * segments])
            deltas = struct.unpack(">%dh" % segments, data[base + 2 * segments:base + 4 * segments])
            ranges_at = base + 4 * segments
            offsets = struct.unpack(">%dH" % segments, data[ranges_at:ranges_at + 2 * segments])
            for s in range(segments):
                for c in range(starts[s], ends[s] + 1):
                    if c == 0xFFFF:
                        continue
                    if offsets[s] == 0:
                        glyph = (c + deltas[s]) & 0xFFFF
                    else:
                        where = ranges_at + 2 * s + offsets[s] + 2 * (c - starts[s])
                        glyph = struct.unpack(">H", data[where:where + 2])[0]
                        if glyph:
                            glyph = (glyph + deltas[s]) & 0xFFFF
                    if glyph:
                        covered.add(c)
        elif fmt == 12:
            groups = struct.unpack(">I", data[at + 12:at + 16])[0]
            for g in range(groups):
                first, last, glyph = struct.unpack(">III", data[at + 16 + 12 * g:at + 28 + 12 * g])
                for c in range(first, last + 1):
                    if glyph + (c - first):
                        covered.add(c)
    return covered


def page_text(path):
    """The text of a page's markup outside style, script and comments, character references resolved."""
    with open(path, encoding="utf-8", errors="replace") as f:
        source = f.read()
    body = re.sub(r"<!--.*?-->", "", source, flags=re.S)
    body = re.sub(r"<(style|script|title)\b.*?</\1>", "", body, flags=re.S | re.I)
    body = re.sub(r"<[^>]*>", "", body)
    return html.unescape(body)


def references_of(path):
    """The match and mismatch references a page links, as paths relative to the snapshot's root."""
    with open(path, encoding="utf-8", errors="replace") as f:
        source = f.read()
    return re.findall(r"<link[^>]*rel=[\"']?(?:match|mismatch)[\"']?[^>]*href=[\"']([^\"']+)[\"']", source)


def page_fonts(path, root):
    """The snapshot's TrueType, OpenType and WOFF files a page loads with @font-face, directly or through a linked
    style sheet, and whether it loads a WOFF2 font too."""
    with open(path, encoding="utf-8", errors="replace") as f:
        source = f.read()
    sheets = [source]
    for href in re.findall(r"<link[^>]*rel=[\"']?stylesheet[\"']?[^>]*href=[\"']([^\"']+)[\"']", source):
        sheet = resolve(href, path, root)
        if sheet and os.path.isfile(sheet):
            with open(sheet, encoding="utf-8", errors="replace") as f:
                sheets.append(f.read())
    fonts, woff = [], False
    for sheet in sheets:
        for url in re.findall(r"url\(\s*[\"']?([^\"')]+)[\"']?\s*\)", sheet):
            if re.search(r"\.woff2$", url, re.I):
                woff = True
            elif re.search(r"\.(ttf|otf|woff)$", url, re.I):
                font = resolve(url, path, root)
                if font and os.path.isfile(font):
                    fonts.append(font)
    return fonts, woff


def resolve(href, page, root):
    if re.match(r"^[a-z]+:", href):
        return None
    if href.startswith("/"):
        return os.path.join(root, href.lstrip("/"))
    return os.path.normpath(os.path.join(os.path.dirname(page), href))


def draws_nothing(c):
    category = unicodedata.category(chr(c))
    return chr(c).isspace() or category in ("Cc", "Cf", "Zl", "Zp") or 0xFE00 <= c <= 0xFE0F or 0xE0100 <= c <= 0xE01EF


# The bundled faces of each generic family, by their files' names, as the font helper gives a generic its faces:
# system-ui and ui-sans-serif are sans-serif, ui-monospace monospace, and each has those for Arabic and Hebrew beside its own.
SANS_LETTERS = ("NotoSansArabic-", "NotoSansHebrew-")
SERIF_LETTERS = ("NotoNaskhArabic-", "NotoSerifHebrew-")
GENERIC_FACES = {
    "sans-serif": ("NotoSans-", *SANS_LETTERS), "system-ui": ("NotoSans-", *SANS_LETTERS), "ui-sans-serif": ("NotoSans-", *SANS_LETTERS),
    "serif": ("NotoSerif-", *SERIF_LETTERS), "ui-serif": ("NotoSerif-", *SERIF_LETTERS),
    "monospace": ("NotoSansMono-", *SANS_LETTERS), "ui-monospace": ("NotoSansMono-", *SANS_LETTERS),
}


def generic_main(generic, root, fonts_dir, cases):
    """--generic: the code points of each case's text that the bundled faces of generic family `generic` do not
    map, whatever other fonts the pages load: the evidence for a case that needs that generic to cover them."""
    if generic not in GENERIC_FACES:
        raise SystemExit("font_coverage.py: %s is not a generic family with bundled faces" % generic)
    faces = set()
    for name in sorted(os.listdir(fonts_dir)):
        if name.startswith(GENERIC_FACES[generic]) and re.search(r"\.(ttf|otf)$", name, re.I):
            faces |= cmap_of(os.path.join(fonts_dir, name))
    if not faces:
        raise SystemExit("font_coverage.py: no bundled face of %s in %s" % (generic, fonts_dir))
    for case in cases:
        path = os.path.join(root, case.lstrip("/"))
        pages = [path] + [p for p in (resolve(r, path, root) for r in references_of(path)) if p and os.path.isfile(p)]
        text = "".join(page_text(page) for page in pages)
        missing = sorted({ord(ch) for ch in text if ord(ch) not in faces and not draws_nothing(ord(ch))})
        print(case)
        if not missing:
            print("  covered by %s" % generic)
        for c in missing:
            print("  U+%04X %s" % (c, unicodedata.name(chr(c), "unnamed")))


def main(argv):
    if len(argv) >= 2 and argv[0] == "--generic":
        if len(argv) < 5:
            raise SystemExit("usage: font_coverage.py --generic GENERIC WPT FONTS CASE...")
        generic_main(argv[1], argv[2], argv[3], argv[4:])
        return
    if len(argv) < 3:
        raise SystemExit("usage: font_coverage.py WPT FONTS CASE...")
    root, fonts_dir, cases = argv[0], argv[1], argv[2:]
    bundled = set()
    for name in sorted(os.listdir(fonts_dir)):
        if re.search(r"\.(ttf|otf)$", name, re.I):
            bundled |= cmap_of(os.path.join(fonts_dir, name))
    for case in cases:
        path = os.path.join(root, case.lstrip("/"))
        pages = [path] + [p for p in (resolve(r, path, root) for r in references_of(path)) if p and os.path.isfile(p)]
        covered = set(bundled)
        text = ""
        woff = False
        for page in pages:
            fonts, loads_woff = page_fonts(page, root)
            woff = woff or loads_woff
            for font in fonts:
                covered |= cmap_of(font)
            text += page_text(page)
        if woff:
            print(case)
            print("  loads a web font")
            continue
        missing = sorted({ord(ch) for ch in text if ord(ch) not in covered and not draws_nothing(ord(ch))})
        print(case)
        if not missing:
            print("  covered")
        for c in missing:
            print("  U+%04X %s" % (c, unicodedata.name(chr(c), "unnamed")))


if __name__ == "__main__":
    main(sys.argv[1:])
