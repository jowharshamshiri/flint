"""Writes crates/font/src/unicode.rt, the Unicode 18.0.0 properties that line breaking (UAX #14) needs, from
deps.lock's files.

    generate.py LineBreak.txt EastAsianWidth.txt emoji-data.txt UnicodeData.txt > crates/font/src/unicode.rt

tests: //crates/font:unicode_tables_test runs this on the locked files and compares the output with the file in the
tree, so the table is always that of the locked data.

Each code point's value packs its line breaking class (the low 6 bits) with the flags that UAX #14's rules ask of
it: East_Asian_Width F, W or H ($EastAsian, LB19a and LB30), General_Category Pi and Pf (LB15a, LB15b and LB19), and
Extended_Pictographic with General_Category Cn (LB30b), and SA, which CSS Text 3 §5.1 breaks between letter units
where no dictionary does. LB1's resolution of AI, SG, XX and SA is made here, as its table gives it: AI, SG and XX are
AL, and SA is CM for Mn and Mc and AL otherwise. CJ is kept, as CSS resolves it
by line-break. The table is a sorted list of range starts, the first 0, and each range's value, so that a binary
search for the last start at most a code point finds its range.
"""

import sys

CLASSES = [
    "BK", "CR", "LF", "NL", "SP", "ZW", "ZWJ", "CM", "WJ", "GL", "OP", "CL", "CP", "QU", "EX", "SY", "IS", "NU",
    "PR", "PO", "AL", "HL", "ID", "IN", "HY", "HH", "BA", "BB", "B2", "NS", "CB", "EB", "EM", "RI", "JL", "JV", "JT",
    "H2", "H3", "CJ", "AK", "AP", "AS", "VF", "VI",
]
RESOLVED = {"AI": "AL", "SG": "AL", "XX": "AL"}
EAST_ASIAN = 1 << 6
PI = 1 << 7
PF = 1 << 8
PICTOGRAPHIC_UNASSIGNED = 1 << 9
SOUTHEAST_ASIAN = 1 << 10
LAST = 0x10FFFF


def rows(path):
    with open(path, encoding="utf-8") as source:
        for line in source:
            data = line.split("#", 1)[0].strip()
            if data:
                yield [field.strip() for field in data.split(";")]


def code_range(text):
    if ".." in text:
        first, last = text.split("..")
        return int(first, 16), int(last, 16)
    return int(text, 16), int(text, 16)


def missing(path):
    """The value of a file's one @missing line, which must cover every code point."""
    found = []
    with open(path, encoding="utf-8") as source:
        for line in source:
            if line.startswith("# @missing:"):
                spec, value = [part.strip() for part in line[len("# @missing:"):].split(";")[:2]]
                found.append((code_range(spec), value))
    if len(found) != 1 or found[0][0] != (0, LAST):
        raise SystemExit(f"{path}: @missing lines that this script does not know: {found}")
    return found[0][1]


def categories(path):
    """Each code point's General_Category from UnicodeData.txt, its First/Last ranges included; Cn where absent."""
    category = ["Cn"] * (LAST + 1)
    first = None
    for fields in rows(path):
        code, name, value = int(fields[0], 16), fields[1], fields[2]
        if name.endswith(", First>"):
            first = code
        elif name.endswith(", Last>"):
            for c in range(first, code + 1):
                category[c] = value
            first = None
        else:
            category[code] = value
    return category


def main():
    line_break, east_asian_width, emoji, unicode_data = sys.argv[1:5]
    category = categories(unicode_data)

    classes = [missing(line_break)] * (LAST + 1)
    for fields in rows(line_break):
        first, last = code_range(fields[0])
        for c in range(first, last + 1):
            classes[c] = fields[1]

    widths = [missing(east_asian_width)] * (LAST + 1)
    for fields in rows(east_asian_width):
        first, last = code_range(fields[0])
        for c in range(first, last + 1):
            widths[c] = fields[1]

    pictographic = [False] * (LAST + 1)
    for fields in rows(emoji):
        if fields[1] == "Extended_Pictographic":
            first, last = code_range(fields[0])
            for c in range(first, last + 1):
                pictographic[c] = True

    values = []
    for c in range(LAST + 1):
        name = classes[c]
        southeast_asian = name == "SA"
        if name == "SA":
            name = "CM" if category[c] in ("Mn", "Mc") else "AL"
        name = RESOLVED.get(name, name)
        if name not in CLASSES:
            raise SystemExit(f"U+{c:04X}: a line breaking class that this script does not know: {name}")
        value = CLASSES.index(name)
        if widths[c] in ("F", "W", "H"):
            value |= EAST_ASIAN
        if category[c] == "Pi":
            value |= PI
        if category[c] == "Pf":
            value |= PF
        if pictographic[c] and category[c] == "Cn":
            value |= PICTOGRAPHIC_UNASSIGNED
        if southeast_asian:
            value |= SOUTHEAST_ASIAN
        values.append(value)

    starts, packed = [], []
    for c, value in enumerate(values):
        if not packed or packed[-1] != value:
            starts.append(c)
            packed.append(value)

    out = sys.stdout
    out.write("// Derived from the Unicode Character Database (Unicode-3.0): licenses/unicode.txt.\n")
    out.write("\n")
    out.write("//! Unicode 18.0.0's line breaking properties (UAX #14), written by crates/font/tables/generate.py from\n")
    out.write("//! deps.lock's unicode-line-break, unicode-east-asian-width, unicode-emoji-data and unicode-data files: do\n")
    out.write("//! not edit. //crates/font:unicode_tables_test checks that it is what they generate.\n")
    out.write("//!\n")
    out.write("//! A value's low 6 bits are a line breaking class, after UAX #14 LB1's resolution of AI, SG, XX and SA; its\n")
    out.write("//! other bits are the flags below. LINE_STARTS is a sorted list of range starts, the first 0, and\n")
    out.write("//! LINE_VALUES each range's value.\n\n")
    for index, name in enumerate(CLASSES):
        out.write(f"pub const {name}: u8 = {index};\n")
    out.write("\n/// The low bits of a value that hold its class.\n")
    out.write("pub const CLASS_MASK: u16 = 63;\n")
    out.write("/// East_Asian_Width F, W or H.\n")
    out.write(f"pub const EAST_ASIAN: u16 = {EAST_ASIAN};\n")
    out.write("/// General_Category Pi.\n")
    out.write(f"pub const PI: u16 = {PI};\n")
    out.write("/// General_Category Pf.\n")
    out.write(f"pub const PF: u16 = {PF};\n")
    out.write("/// Extended_Pictographic and General_Category Cn.\n")
    out.write(f"pub const PICTOGRAPHIC_UNASSIGNED: u16 = {PICTOGRAPHIC_UNASSIGNED};\n")
    out.write("/// Line_Break SA (Southeast Asian), before LB1 resolves it.\n")
    out.write(f"pub const SOUTHEAST_ASIAN: u16 = {SOUTHEAST_ASIAN};\n\n")
    write_array(out, "LINE_STARTS", "u32", starts)
    write_array(out, "LINE_VALUES", "u16", packed)


def write_array(out, name, kind, values):
    out.write(f"pub const {name}: [{kind}; {len(values)}] = [\n")
    for at in range(0, len(values), 12):
        out.write("    " + ", ".join(str(v) for v in values[at:at + 12]) + ",\n")
    out.write("];\n")
    if name == "LINE_STARTS":
        out.write("\n")


if __name__ == "__main__":
    main()
