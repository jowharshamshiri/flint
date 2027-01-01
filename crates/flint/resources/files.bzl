"""The files of resources/, and what those that are copies are copies of."""

# deps.lock's release of each bundled font family, and the unhinted TrueType faces that flint has of it. The codec helper reads the files by
# these names.
_FAMILIES = [
    ("noto-sans", "NotoSans", ["Regular", "Bold", "Italic", "BoldItalic"]),
    ("noto-serif", "NotoSerif", ["Regular", "Bold", "Italic", "BoldItalic"]),
    ("noto-sans-mono", "NotoSansMono", ["Regular", "Bold"]),
    ("noto-sans-arabic", "NotoSansArabic", ["Regular", "Bold"]),
    ("noto-naskh-arabic", "NotoNaskhArabic", ["Regular", "Bold"]),
    ("noto-sans-hebrew", "NotoSansHebrew", ["Regular", "Bold"]),
    ("noto-serif-hebrew", "NotoSerifHebrew", ["Regular", "Bold"]),
]

# Each bundled font and each family's license, by its path in resources/, and the release's file that it is a copy of.
_FONTS = {
    "fonts/%s-%s.ttf" % (family, style): "@%s//:%s/unhinted/ttf/%s-%s.ttf" % (release, family, family, style)
    for release, family, styles in _FAMILIES
    for style in styles
} | {
    "fonts/OFL-%s.txt" % family: "@%s//:OFL.txt" % release
    for release, family, _ in _FAMILIES
}

FONT_FILES = _FONTS.keys()

# Every copy, by its path in resources/, and the release's file that it is a copy of.
RELEASED = {"ca-bundle.pem": "@ca-bundle//file:downloaded"} | _FONTS

# Every file, by its path in resources/. intl.dat is made from releases (tables/intl).
FILES = RELEASED.keys() + ["intl.dat"]
