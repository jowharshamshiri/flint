"""Writes crates/layout/src/casing.rt, the data text-transform needs (CSS Text 3 §2.1), from deps.lock's files.

    casing.py UnicodeData.txt SpecialCasing.txt PropList.txt WordBreakProperty.txt css-text-3/Overview.bs \
        mathml-core/tables/mathvariants-italic.html Scripts.txt EastAsianWidth.txt emoji-data.txt \
        GraphemeBreakProperty.txt DerivedCoreProperties.txt > crates/layout/src/casing.rt

tests: //crates/layout:casing_tables_test runs this on the locked files and compares the output with the file in
the tree, so the tables are always those of the locked data.

CASE_POINTS lists, sorted, every code point whose uppercase, lowercase or titlecase mapping is not itself, and
CASE_UPPER, CASE_LOWER and CASE_TITLE give each one's full mapping (UnicodeData.txt's simple mapping, replaced by
SpecialCasing.txt's unconditional one where it has one): a single code point, or SEQUENCE plus the index in
CASE_SEQUENCES of a length followed by that many code points. SpecialCasing.txt's conditional mappings (Final_Sigma
and the Lithuanian and Turkic ones) are rules in crates/layout/src/transform.rt, not tables.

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
SEQUENCE = 0x80000000
# Class bits.
CLASSES = [
    ("LETTER", "General_Category L*."),
    ("MARK", "General_Category M*."),
    ("NUMBER", "General_Category N*."),
    ("CASED", "Cased (Unicode §3.13): Lowercase, Uppercase or Lt."),
    ("CASE_IGNORABLE", "Case_Ignorable (Unicode §3.13): Mn, Me, Cf, Lm or Sk, or Word_Break MidLetter, MidNumLet or "
     "Single_Quote."),
    ("LOWERCASE", "Lowercase: Ll or Other_Lowercase."),
    ("SOFT_DOTTED", "Soft_Dotted."),
    ("ABOVE", "Canonical_Combining_Class 230, Above."),
    ("NOT_STARTER", "Canonical_Combining_Class other than 0."),
    ("AHLETTER", "Word_Break ALetter or Hebrew_Letter (UAX #29's AHLetter)."),
    ("NUMERIC", "Word_Break Numeric."),
    ("WORD_OTHER", "Word_Break Katakana or ExtendNumLet, which join words as AHLetter and Numeric do."),
    ("EXTEND", "Word_Break Extend, Format or ZWJ, which belong to the character before (UAX #29 WB4)."),
    ("MID_LETTER", "Word_Break MidLetter, MidNumLet or Single_Quote: within a word between two AHLetter (WB6, WB7)."),
    ("MID_NUM", "Word_Break MidNum, MidNumLet or Single_Quote: within a word between two Numeric (WB11, WB12)."),
    ("FORMAT", "General_Category Cf, which letter-spacing ignores (CSS Text 3 §8.2)."),
    ("SPACE_SEPARATOR", "General_Category Zs; all but U+0020 and U+00A0 are CSS Text 3's other space separators."),
    ("CURSIVE", "Script of one of CSS Text 3's cursive scripts (Appendix A), between whose letters letter-spacing puts "
     "no spacing when it cannot elongate them (§8.2.1)."),
    ("NO_BREAK", "A <noBreak> compatibility decomposition: a no-break character, after which UAX #14 forbids a break "
     "(LB12, not tailorable)."),
    ("SPACE_DISCARDING", "In CSS Text 3's space-discarding character set (its draft Appendix F), for Flint's segment "
     "break transformation."),
    ("EAST_ASIAN_WIDE", "East_Asian_Width Fullwidth, Wide or Halfwidth, but an Emoji (which the segment break "
     "transformation takes as Ambiguous)."),
    ("EAST_ASIAN_AMBIGUOUS", "East_Asian_Width Ambiguous, or an Emoji of East_Asian_Width Wide or Neutral."),
    ("HANGUL", "Script Hangul."),
    ("PUNCTUATION_OR_SYMBOL", "General_Category P* or S*."),
    ("EXTENDED_PICTOGRAPHIC", "Extended_Pictographic, for UAX #29's rule GB11."),
]
# UAX #29's Grapheme_Cluster_Break, a field of the class bits from GCB_SHIFT, and Indic_Conjunct_Break, a field from
# INCB_SHIFT; each value's number is its place in the list, from 1 (0 is Other or None).
GCB_SHIFT = 28
GCB_VALUES = ["CR", "LF", "Control", "Extend", "ZWJ", "Regional_Indicator", "Prepend", "SpacingMark", "L", "V", "T",
              "LV", "LVT"]
INCB_SHIFT = 25
INCB_VALUES = ["Consonant", "Linker", "Extend"]
# CSS Text 3's cursive scripts (Appendix A), by their Scripts.txt names.
CURSIVE_SCRIPTS = ["Arabic", "Hanifi_Rohingya", "Mandaic", "Mongolian", "Nko", "Phags_Pa", "Syriac"]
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
    """Each code point's (category, decomposition, upper, lower, title, combining class), ranges expanded."""
    out = {}
    first = None
    for f in rows(path):
        code = int(f[0], 16)
        name = f[1]
        entry = (f[2], f[5], f[12], f[13], f[14], int(f[3]))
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
    decomposition = data.get(code, ("", "", "", "", "", 0))[1]
    if not decomposition or decomposition.startswith("<"):
        return [code]
    out = []
    for c in code_points(decomposition):
        out.extend(decomposed(data, c))
    return out


def code_points(text):
    return [int(x, 16) for x in text.split()] if text else []


def main():
    (data_path, special_path, prop_path, word_path, spec_path, italic_path, scripts_path, width_path,
     emoji_path, grapheme_path, derived_path, extensions_path, aliases_path) = sys.argv[1:14]
    data = unicode_data(data_path)
    props = properties(prop_path, ["Other_Lowercase", "Other_Uppercase", "Soft_Dotted"])
    words = properties(word_path, ["ALetter", "Hebrew_Letter", "Numeric", "Katakana", "ExtendNumLet", "Extend",
                                   "Format", "ZWJ", "MidLetter", "MidNumLet", "Single_Quote", "MidNum"])
    upper, lower, title = {}, {}, {}
    for code, (_, _, u, l, t, _) in data.items():
        if u:
            upper[code] = [int(u, 16)]
        if l:
            lower[code] = [int(l, 16)]
        # A missing titlecase mapping is the uppercase one.
        if t:
            title[code] = [int(t, 16)]
        elif u:
            title[code] = [int(u, 16)]
    for f in rows(special_path):
        # code; lower; title; upper; (condition_list;)
        if len(f) > 4 and f[4]:
            continue
        code = int(f[0], 16)
        lower[code] = code_points(f[1])
        title[code] = code_points(f[2])
        upper[code] = code_points(f[3])
    points = sorted(c for c in set(upper) | set(lower) | set(title)
                    if upper.get(c, [c]) != [c] or lower.get(c, [c]) != [c] or title.get(c, [c]) != [c])
    sequences = []

    def value(mapping, c):
        m = mapping.get(c, [c])
        if len(m) == 1:
            return m[0]
        index = len(sequences)
        sequences.append(len(m))
        sequences.extend(m)
        return SEQUENCE | index

    uppers = [value(upper, c) for c in points]
    lowers = [value(lower, c) for c in points]
    titles = [value(title, c) for c in points]

    classes = [0] * (LAST + 1)
    for code, (category, decomposition, _, _, _, combining) in data.items():
        bits = 0
        if category.startswith("L"):
            bits |= BIT["LETTER"]
        if category.startswith("M"):
            bits |= BIT["MARK"]
        if category.startswith("N"):
            bits |= BIT["NUMBER"]
        if category == "Ll":
            bits |= BIT["LOWERCASE"]
        if category in ("Lu", "Ll", "Lt"):
            bits |= BIT["CASED"]
        if category in ("Mn", "Me", "Cf", "Lm", "Sk"):
            bits |= BIT["CASE_IGNORABLE"]
        if category == "Cf":
            bits |= BIT["FORMAT"]
        if category == "Zs":
            bits |= BIT["SPACE_SEPARATOR"]
        if decomposition.startswith("<noBreak>"):
            bits |= BIT["NO_BREAK"]
        if category[0] in "PS":
            bits |= BIT["PUNCTUATION_OR_SYMBOL"]
        if combining == 230:
            bits |= BIT["ABOVE"]
        if combining != 0:
            bits |= BIT["NOT_STARTER"]
        classes[code] = bits
    for code in props["Other_Lowercase"]:
        classes[code] |= BIT["LOWERCASE"] | BIT["CASED"]
    for code in props["Other_Uppercase"]:
        classes[code] |= BIT["CASED"]
    for code in props["Soft_Dotted"]:
        classes[code] |= BIT["SOFT_DOTTED"]
    scripts = properties(scripts_path, CURSIVE_SCRIPTS)
    for name in CURSIVE_SCRIPTS:
        if not scripts[name]:
            sys.exit(f"Scripts.txt has no code point of the cursive script {name}")
        for code in scripts[name]:
            classes[code] |= BIT["CURSIVE"]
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
    for code in properties(scripts_path, ["Hangul"])["Hangul"]:
        classes[code] |= BIT["HANGUL"]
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
    for name in ["MidLetter", "MidNumLet", "Single_Quote"]:
        for code in words[name]:
            classes[code] |= BIT["CASE_IGNORABLE"]
    starts, values = [], []
    for code in range(LAST + 1):
        if code == 0 or classes[code] != classes[code - 1]:
            starts.append(code)
            values.append(classes[code])

    wide = {}
    for code, (_, decomposition, _, _, _, _) in data.items():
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
    for code, (category, _, _, _, _, _) in data.items():
        if not category.startswith("L") or not (0x0370 <= code <= 0x03FF or 0x1F00 <= code <= 0x1FFF):
            continue
        parts = decomposed(data, code)
        base = parts[0]
        capital = upper.get(base, [base])
        if len(capital) != 1 or not 0x0391 <= capital[0] <= 0x03A9:
            continue
        bits = capital[0]
        if capital[0] in GREEK_VOWELS:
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

    # Each code point's Script, as an index in SCRIPT_TAGS (ISO 15924 codes, PropertyValueAliases.txt's short
    # names), and its Script_Extensions where ScriptExtensions.txt lists them, as an index in SCX_OFFSETS.
    short = {}
    for f in rows(aliases_path):
        if f[0] == "sc":
            short[f[2]] = f[1]
            for alias in f[3:]:
                short[alias] = f[1]
    if short.get("Arabic") != "Arab" or short.get("Common") != "Zyyy" or short.get("Inherited") != "Zinh":
        sys.exit("casing.py: PropertyValueAliases.txt has no sc aliases for Arabic, Common or Inherited")
    tags = ["Zzzz", "Zyyy", "Zinh"] + sorted(set(short.values()) - {"Zzzz", "Zyyy", "Zinh"})
    index = {tag: i for i, tag in enumerate(tags)}
    script = {}
    for f in rows(scripts_path):
        if f[1] not in short:
            sys.exit(f"casing.py: Scripts.txt's script {f[1]} has no short name in PropertyValueAliases.txt")
        first, _, last = f[0].partition("..")
        for code in range(int(first, 16), int(last or first, 16) + 1):
            script[code] = index[short[f[1]]]
    if script.get(0x0627) != index["Arab"] or script.get(0x0654) != index["Zinh"]:
        sys.exit("casing.py: Scripts.txt does not give U+0627 Arabic and U+0654 Inherited")
    script_starts, script_values = ranges(script, 0)
    sets = [()]
    set_of = {(): 0}
    extension = {}
    for f in rows(extensions_path):
        if not f[1].split() or any(t not in index for t in f[1].split()):
            sys.exit(f"casing.py: ScriptExtensions.txt lists {f[1]!r}, not ISO 15924 codes it knows")
        members = tuple(sorted(index[t] for t in f[1].split()))
        if members not in set_of:
            set_of[members] = len(sets)
            sets.append(members)
        first, _, last = f[0].partition("..")
        for code in range(int(first, 16), int(last or first, 16) + 1):
            extension[code] = set_of[members]
    if not {index["Arab"], index["Syrc"]} <= set(sets[extension.get(0x0654, 0)]):
        sys.exit("casing.py: ScriptExtensions.txt does not give U+0654 Arabic and Syriac")
    scx_starts, scx_values = ranges(extension, 0)
    scx_offsets, scx_members = [], []
    for members in sets:
        scx_offsets.append(len(scx_members))
        scx_members.extend(members)
    scx_offsets.append(len(scx_members))

    out = sys.stdout
    out.write("// Derived from the Unicode Character Database (Unicode-3.0): licenses/unicode.txt.\n")
    out.write("// Derived from the W3C specifications (W3C-Software-2023): licenses/w3c-software.txt.\n")
    out.write("// This software or document includes material copied from or derived from\n")
    out.write("// CSS Text Module Level 3, https://drafts.csswg.org/css-text-3/;\n")
    out.write("// MathML Core, https://w3c.github.io/mathml-core/.\n")
    out.write("// Copyright © 2026 World Wide Web Consortium. https://www.w3.org/copyright/software-license-2023/\n")
    out.write("\n")
    out.write("//! Generated by crates/layout/tables/casing.py from deps.lock's Unicode 18.0.0 UnicodeData.txt,\n")
    out.write("//! SpecialCasing.txt, PropList.txt, WordBreakProperty.txt, Scripts.txt, EastAsianWidth.txt, emoji-data.txt,\n")
    out.write("//! GraphemeBreakProperty.txt, DerivedCoreProperties.txt, ScriptExtensions.txt and PropertyValueAliases.txt,\n")
    out.write("//! CSS Text 3's Appendix G and draft Appendix F and\n")
    out.write("//! MathML Core's Appendix C.1: do not edit.\n")
    out.write("//! //crates/layout:casing_tables_test checks that it is what they generate.\n\n")
    out.write("/// A CASE_UPPER, CASE_LOWER or CASE_TITLE value with this bit is an index in CASE_SEQUENCES.\n")
    out.write(f"pub const SEQUENCE: u32 = {SEQUENCE};\n")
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
    out.write("/// SCRIPT_TAGS' index of Unknown (Zzzz), Common (Zyyy) and Inherited (Zinh).\n")
    out.write("pub const SCRIPT_UNKNOWN: u32 = 0;\npub const SCRIPT_COMMON: u32 = 1;\npub const SCRIPT_INHERITED: u32 = 2;\n\n")
    write_array(out, "CASE_POINTS", "u32", points)
    write_array(out, "CASE_UPPER", "u32", uppers)
    write_array(out, "CASE_LOWER", "u32", lowers)
    write_array(out, "CASE_TITLE", "u32", titles)
    write_array(out, "CASE_SEQUENCES", "u32", sequences)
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
    write_array(out, "GREEK_MARK_DATA", "u32", [GREEK_MARKS[c] for c in marks])
    # Each ISO 15924 code as its four ASCII letters, big-endian.
    write_array(out, "SCRIPT_TAGS", "u32", [int.from_bytes(t.encode("ascii"), "big") for t in tags])
    write_array(out, "SCRIPT_STARTS", "u32", script_starts)
    write_array(out, "SCRIPT_VALUES", "u32", script_values)
    write_array(out, "SCX_STARTS", "u32", scx_starts)
    write_array(out, "SCX_VALUES", "u32", scx_values)
    write_array(out, "SCX_OFFSETS", "u32", scx_offsets)
    write_array(out, "SCX_MEMBERS", "u32", scx_members, last=True)


def ranges(values, default):
    """The starts of the runs of equal values over all code points, and each run's value: `default` where
    `values` has none."""
    starts, out = [], []
    for code in range(0x110000):
        v = values.get(code, default)
        if not out or out[-1] != v:
            starts.append(code)
            out.append(v)
    return starts, out


def write_array(out, name, kind, values, last=False):
    out.write(f"pub const {name}: [{kind}; {len(values)}] = [\n")
    for at in range(0, len(values), 12):
        out.write("    " + ", ".join(str(v) for v in values[at:at + 12]) + ",\n")
    out.write("];\n")
    if not last:
        out.write("\n")


if __name__ == "__main__":
    main()
