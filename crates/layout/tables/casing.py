"""Writes crates/layout/src/casing.rt, the data text-transform needs (CSS Text 3 §2.1), from deps.lock's files.

    casing.py UnicodeData.txt WordBreakProperty.txt css-text-3/Overview.bs \
        mathml-core/tables/mathvariants-italic.html EastAsianWidth.txt emoji-data.txt \
        GraphemeBreakProperty.txt DerivedCoreProperties.txt > crates/layout/src/casing.rt

tests: //crates/layout:casing_tables_test runs this on the locked files and compares the output with the file in
the tree, so the tables are always those of the locked data.

Case mappings and the properties that the can unicoil has are not here: crates/layout/src/transform.rt asks it.

CLASS_STARTS and CLASS_VALUES are a range table of each code point's class bits, below. WIDE_FROM and WIDE_TO map a
code point to its full-width form (CSS Text 3 §2.1.1): the target of each <wide> decomposition from its decomposed
form, and each <narrow> character to its decomposed form. KANA_FROM and KANA_TO are CSS Text 3's normative Appendix
G, small Kana to full-size Kana, read from the frozen specification. ITALIC_FROM and ITALIC_TO are MathML Core's
italic mappings (Appendix C.1), text-transform: math-auto's table, read from the frozen MathML Core: it is not
UnicodeData.txt's <font> decompositions named MATHEMATICAL ITALIC, which since Unicode 18.0.0 also map U+1DF95 to
U+1D6A6.

GREEK_POINTS and GREEK_DATA describe each Greek letter for the Greek uppercasing that text-transform applies to text
in Greek: its full canonical decomposition's base letter, uppercased, and which of the diacritics in GREEK_MARKS it
carries. GREEK_MARKS and GREEK_MARK_DATA classify those combining diacritics: the accents (tonos, oxia, varia,
perispomeni and their like), which Greek drops from capitals, the dialytika it keeps, and the ypogegrammeni, which
becomes a capital iota; the other Greek diacritics (breathings, macron and breve) are dropped too.
"""

import re
import sys

LAST = 0x10FFFF
# Class bits.
CLASSES = [
    ("AHLETTER", "Word_Break ALetter or Hebrew_Letter (UAX #29's AHLetter)."),
    ("NUMERIC", "Word_Break Numeric."),
    ("WORD_OTHER", "Word_Break Katakana or ExtendNumLet, which join words as AHLetter and Numeric do."),
    ("EXTEND", "Word_Break Extend, Format or ZWJ, which belong to the character before (UAX #29 WB4)."),
    ("MID_LETTER", "Word_Break MidLetter, MidNumLet or Single_Quote: within a word between two AHLetter (WB6, WB7)."),
    ("MID_NUM", "Word_Break MidNum, MidNumLet or Single_Quote: within a word between two Numeric (WB11, WB12)."),
    ("NO_BREAK", "A <noBreak> compatibility decomposition: a no-break character, after which UAX #14 forbids a break "
     "(LB12, not tailorable)."),
    ("SPACE_DISCARDING", "In CSS Text 3's space-discarding character set (its draft Appendix F), for Flint's segment "
     "break transformation."),
    ("EAST_ASIAN_WIDE", "East_Asian_Width Fullwidth, Wide or Halfwidth, but an Emoji (which the segment break "
     "transformation takes as Ambiguous)."),
    ("EAST_ASIAN_AMBIGUOUS", "East_Asian_Width Ambiguous, or an Emoji of East_Asian_Width Wide or Neutral."),
    ("EXTENDED_PICTOGRAPHIC", "Extended_Pictographic, for UAX #29's rule GB11."),
]
# UAX #29's Grapheme_Cluster_Break, a field of the class bits from GCB_SHIFT, and Indic_Conjunct_Break, a field from
# INCB_SHIFT; each value's number is its place in the list, from 1 (0 is Other or None).
GCB_SHIFT = 28
GCB_VALUES = ["CR", "LF", "Control", "Extend", "ZWJ", "Regional_Indicator", "Prepend", "SpacingMark", "L", "V", "T",
              "LV", "LVT"]
INCB_SHIFT = 25
INCB_VALUES = ["Consonant", "Linker", "Extend"]
BIT = {name: 1 << i for i, (name, _) in enumerate(CLASSES)}

# The combining diacritics of Greek uppercasing.
ACCENT = 1 << 16
DIALYTIKA = 1 << 17
YPOGEGRAMMENI = 1 << 18
OTHER = 1 << 19
VOWEL = 1 << 20
GREEK_MARKS = {
    0x0300: ACCENT, 0x0301: ACCENT, 0x0302: ACCENT, 0x0303: ACCENT, 0x0311: ACCENT, 0x0342: ACCENT,
    0x0308: DIALYTIKA, 0x0344: DIALYTIKA | ACCENT, 0x0345: YPOGEGRAMMENI,
    0x0304: OTHER, 0x0306: OTHER, 0x0313: OTHER, 0x0314: OTHER, 0x0343: OTHER,
}
GREEK_VOWELS = {0x0391, 0x0395, 0x0397, 0x0399, 0x039F, 0x03A5, 0x03A9}


def rows(path):
    with open(path, encoding="utf-8") as source:
        for line in source:
            data = line.split("#", 1)[0].strip()
            if data:
                yield [field.strip() for field in data.split(";")]


def unicode_data(path):
    """Each code point's (category, decomposition, upper), ranges expanded."""
    out = {}
    first = None
    for f in rows(path):
        code = int(f[0], 16)
        name = f[1]
        entry = (f[2], f[5], f[12])
        if name.endswith(", First>"):
            first = code
            continue
        if name.endswith(", Last>"):
            for c in range(first, code + 1):
                out[c] = entry
            first = None
            continue
        out[code] = entry
    return out


def properties(path, wanted):
    """The code points of each property in `wanted`, from a UCD property file."""
    out = {name: set() for name in wanted}
    for f in rows(path):
        if f[1] in out:
            first, _, last = f[0].partition("..")
            out[f[1]].update(range(int(first, 16), int(last or first, 16) + 1))
    return out


def decomposed(data, code):
    """The full canonical decomposition of `code`."""
    decomposition = data.get(code, ("", "", ""))[1]
    if not decomposition or decomposition.startswith("<"):
        return [code]
    out = []
    for c in code_points(decomposition):
        out.extend(decomposed(data, c))
    return out


def code_points(text):
    return [int(x, 16) for x in text.split()] if text else []


def main():
    (data_path, word_path, spec_path, italic_path, width_path, emoji_path, grapheme_path, derived_path) = sys.argv[1:9]
    data = unicode_data(data_path)
    words = properties(word_path, ["ALetter", "Hebrew_Letter", "Numeric", "Katakana", "ExtendNumLet", "Extend",
                                   "Format", "ZWJ", "MidLetter", "MidNumLet", "Single_Quote", "MidNum"])
    classes = [0] * (LAST + 1)
    for code, (_, decomposition, _) in data.items():
        if decomposition.startswith("<noBreak>"):
            classes[code] |= BIT["NO_BREAK"]
    for code in properties(emoji_path, ["Extended_Pictographic"])["Extended_Pictographic"]:
        classes[code] |= BIT["EXTENDED_PICTOGRAPHIC"]
    grapheme = properties(grapheme_path, GCB_VALUES)
    for number, value in enumerate(GCB_VALUES, 1):
        if not grapheme[value]:
            sys.exit(f"casing.py: GraphemeBreakProperty.txt has no code point of {value}")
        for code in grapheme[value]:
            classes[code] |= number << GCB_SHIFT
    conjunct = {value: set() for value in INCB_VALUES}
    for f in rows(derived_path):
        if len(f) > 2 and f[1] == "InCB" and f[2] in conjunct:
            first, _, last = f[0].partition("..")
            conjunct[f[2]].update(range(int(first, 16), int(last or first, 16) + 1))
    for number, value in enumerate(INCB_VALUES, 1):
        if not conjunct[value]:
            sys.exit(f"casing.py: DerivedCoreProperties.txt has no code point of InCB={value}")
        for code in conjunct[value]:
            classes[code] |= number << INCB_SHIFT
    # East_Asian_Width: N where the file lists nothing (its @missing line), and Emoji of W or N taken as A.
    widths = properties(width_path, ["F", "W", "H", "A", "N", "Na"])
    emoji = properties(emoji_path, ["Emoji"])["Emoji"]
    for value in ["F", "W", "H", "A"]:
        if not widths[value]:
            sys.exit(f"casing.py: EastAsianWidth.txt has no code point of width {value}")
    for code in range(LAST + 1):
        wide_width = code in widths["F"] or code in widths["W"] or code in widths["H"]
        neutral = not (wide_width or code in widths["A"] or code in widths["Na"])
        if code in emoji and (code in widths["W"] or neutral):
            classes[code] |= BIT["EAST_ASIAN_AMBIGUOUS"]
        elif wide_width:
            classes[code] |= BIT["EAST_ASIAN_WIDE"]
        elif code in widths["A"]:
            classes[code] |= BIT["EAST_ASIAN_AMBIGUOUS"]
    with open(spec_path, encoding="utf-8") as source:
        draft = source.read()
    draft = draft[draft.index('<h2 id="space-discard-set"'):]
    draft = draft[:draft.index("</table>")]
    discarding = re.findall(r"<td>U\+([0-9A-F]{4,6})\.\.U\+([0-9A-F]{4,6})", draft)
    if not discarding:
        sys.exit("casing.py: no space-discarding blocks in the specification's draft Appendix F")
    for first, last in discarding:
        for code in range(int(first, 16), int(last, 16) + 1):
            classes[code] |= BIT["SPACE_DISCARDING"]
    for name, bit in [("ALetter", "AHLETTER"), ("Hebrew_Letter", "AHLETTER"), ("Numeric", "NUMERIC"),
                      ("Katakana", "WORD_OTHER"), ("ExtendNumLet", "WORD_OTHER"), ("Extend", "EXTEND"),
                      ("Format", "EXTEND"), ("ZWJ", "EXTEND"), ("MidLetter", "MID_LETTER"),
                      ("MidNumLet", "MID_LETTER"), ("Single_Quote", "MID_LETTER"), ("MidNum", "MID_NUM"),
                      ("MidNumLet", "MID_NUM"), ("Single_Quote", "MID_NUM")]:
        for code in words[name]:
            classes[code] |= BIT[bit]
    starts, values = [], []
    for code in range(LAST + 1):
        if code == 0 or classes[code] != classes[code - 1]:
            starts.append(code)
            values.append(classes[code])

    wide = {}
    for code, (_, decomposition, _) in data.items():
        if decomposition.startswith("<wide> "):
            source = code_points(decomposition[len("<wide> "):])
            if len(source) == 1:
                wide[source[0]] = code
        elif decomposition.startswith("<narrow> "):
            target = code_points(decomposition[len("<narrow> "):])
            if len(target) == 1:
                wide[code] = target[0]
    wide_from = sorted(wide)

    with open(spec_path, encoding="utf-8") as source:
        spec = source.read()
    appendix = spec[spec.index('<h2 id="small-kana"'):]
    appendix = appendix[:appendix.index("</table>")]
    pairs = re.findall(r"<td>[^<]*U\+([0-9A-F]{4,6})\s*<td>[^<]*U\+([0-9A-F]{4,6})", appendix)
    kana = sorted((int(a, 16), int(b, 16)) for a, b in pairs)
    if not kana:
        sys.exit("casing.py: no small Kana mappings in the specification's Appendix G")

    greek = {}
    for code, (category, _, _) in data.items():
        if not category.startswith("L") or not (0x0370 <= code <= 0x03FF or 0x1F00 <= code <= 0x1FFF):
            continue
        parts = decomposed(data, code)
        base = parts[0]
        upper = data.get(base, ("", "", ""))[2]
        capital = int(upper, 16) if upper else base
        if not 0x0391 <= capital <= 0x03A9:
            continue
        bits = capital
        if capital in GREEK_VOWELS:
            bits |= VOWEL
        for mark in parts[1:]:
            if mark not in GREEK_MARKS:
                sys.exit(f"casing.py: U+{code:04X} decomposes with U+{mark:04X}, which is not a Greek diacritic")
            bits |= GREEK_MARKS[mark]
        greek[code] = bits
    greek_points = sorted(greek)

    with open(italic_path, encoding="utf-8") as source:
        italic = sorted((int(a, 16), int(b, 16)) for a, b in
                        re.findall(r"<td>[^<]*U\+([0-9A-F]{4,6})</td><td>[^<]*U\+([0-9A-F]{4,6})</td>", source.read()))
    if not italic:
        sys.exit("casing.py: no italic mappings in MathML Core's table")

    out = sys.stdout
    out.write("// Derived from the Unicode Character Database (Unicode-3.0): licenses/unicode.txt.\n")
    out.write("// Derived from the W3C specifications (W3C-Software-2023): licenses/w3c-software.txt.\n")
    out.write("// This software or document includes material copied from or derived from\n")
    out.write("// CSS Text Module Level 3, https://drafts.csswg.org/css-text-3/;\n")
    out.write("// MathML Core, https://w3c.github.io/mathml-core/.\n")
    out.write("// Copyright © 2026 World Wide Web Consortium. https://www.w3.org/copyright/software-license-2023/\n")
    out.write("\n")
    out.write("//! Generated by crates/layout/tables/casing.py from deps.lock's Unicode 18.0.0 UnicodeData.txt,\n")
    out.write("//! WordBreakProperty.txt, EastAsianWidth.txt, emoji-data.txt, GraphemeBreakProperty.txt and\n")
    out.write("//! DerivedCoreProperties.txt, CSS Text 3's Appendix G and draft Appendix F and\n")
    out.write("//! MathML Core's Appendix C.1: do not edit.\n")
    out.write("//! //crates/layout:casing_tables_test checks that it is what they generate.\n\n")
    for name, what in CLASSES:
        out.write(f"/// {what}\npub const {name}: u32 = {BIT[name]};\n")
    out.write(f"/// Where a class value's Grapheme_Cluster_Break field starts (four bits; 0 is Other).\npub const GCB_SHIFT: u32 = {GCB_SHIFT};\n")
    for number, value in enumerate(GCB_VALUES, 1):
        out.write(f"/// Grapheme_Cluster_Break={value}.\npub const GCB_{value.upper()}: u32 = {number};\n")
    out.write(f"/// Where a class value's Indic_Conjunct_Break field starts (two bits; 0 is None).\npub const INCB_SHIFT: u32 = {INCB_SHIFT};\n")
    for number, value in enumerate(INCB_VALUES, 1):
        out.write(f"/// Indic_Conjunct_Break={value}.\npub const INCB_{value.upper()}: u32 = {number};\n")
    for name, bit, what in [("ACCENT", ACCENT, "A Greek accent: tonos, oxia, varia, perispomeni or their like."),
                            ("DIALYTIKA", DIALYTIKA, "The dialytika."),
                            ("YPOGEGRAMMENI", YPOGEGRAMMENI, "The ypogegrammeni."),
                            ("OTHER", OTHER, "Another Greek diacritic: a breathing, macron or breve."),
                            ("VOWEL", VOWEL, "A Greek vowel.")]:
        out.write(f"/// GREEK_DATA and GREEK_MARK_DATA: {what}\npub const {name}: u32 = {bit};\n")
    out.write("/// GREEK_DATA: the uppercase base letter.\n")
    out.write("pub const GREEK_BASE: u32 = 65535;\n\n")
    write_array(out, "CLASS_STARTS", "u32", starts)
    write_array(out, "CLASS_VALUES", "u32", values)
    write_array(out, "WIDE_FROM", "u32", wide_from)
    write_array(out, "WIDE_TO", "u32", [wide[c] for c in wide_from])
    write_array(out, "KANA_FROM", "u32", [a for a, _ in kana])
    write_array(out, "KANA_TO", "u32", [b for _, b in kana])
    write_array(out, "ITALIC_FROM", "u32", [a for a, _ in italic])
    write_array(out, "ITALIC_TO", "u32", [b for _, b in italic])
    write_array(out, "GREEK_POINTS", "u32", greek_points)
    write_array(out, "GREEK_DATA", "u32", [greek[c] for c in greek_points])
    marks = sorted(GREEK_MARKS)
    write_array(out, "GREEK_MARKS", "u32", marks)
    write_array(out, "GREEK_MARK_DATA", "u32", [GREEK_MARKS[c] for c in marks], last=True)


def write_array(out, name, kind, values, last=False):
    out.write(f"pub const {name}: [{kind}; {len(values)}] = [\n")
    for at in range(0, len(values), 12):
        out.write("    " + ", ".join(str(v) for v in values[at:at + 12]) + ",\n")
    out.write("];\n")
    if not last:
        out.write("\n")


if __name__ == "__main__":
    main()
