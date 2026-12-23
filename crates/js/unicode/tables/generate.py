"""Writes crates/js/unicode/src/tables.rt, the Unicode 17.0.0 tables of the JavaScript engine, from deps.lock's
unicode17-* files.

    generate.py UnicodeData.txt DerivedCoreProperties.txt > crates/js/unicode/src/tables.rt

tests: //crates/js/unicode:tables_test runs this on the locked files and compares the output with the file in the
tree, so the tables are always those of the locked data.

A range table is a sorted list of starts, the first 0, and the value of each range, so that a binary search for the
last start at most a code point finds the range that holds it.
"""

import sys

LAST = 0x10FFFF

# The bits of a code point's identifier class (ECMA-262 §12.7: IdentifierStartChar and IdentifierPartChar use
# ID_Start and ID_Continue; WhiteSpace includes every Space_Separator).
ID_START = 1
ID_CONTINUE = 2
SPACE_SEPARATOR = 4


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


def general_categories(path):
    """Each code point's General_Category from UnicodeData.txt; Cn where it lists none."""
    categories = ["Cn"] * (LAST + 1)
    first = None
    for fields in rows(path):
        code, name, category = int(fields[0], 16), fields[1], fields[2]
        if name.endswith(", First>"):
            first = code
            continue
        if name.endswith(", Last>"):
            if first is None:
                raise SystemExit(f"{path}: {name} without its First line")
            for each in range(first, code + 1):
                categories[each] = category
            first = None
            continue
        categories[code] = category
    return categories


def binary_property(path, name):
    """The code points that a file lists with the binary property `name`."""
    members = set()
    for fields in rows(path):
        if len(fields) >= 2 and fields[1] == name:
            first, last = code_range(fields[0])
            members.update(range(first, last + 1))
    if not members:
        raise SystemExit(f"{path} lists no code point with {name}")
    return members


def ranges(values):
    """The starts and values of the runs of `values`, the first at 0."""
    starts, run_values = [], []
    for code, value in enumerate(values):
        if not run_values or run_values[-1] != value:
            starts.append(code)
            run_values.append(value)
    return starts, run_values


def table(name, kind, length, items, per_line):
    lines = [f"pub const {name}: [{kind}; {length}] = ["]
    for at in range(0, len(items), per_line):
        lines.append("    " + " ".join(f"{item}," for item in items[at:at + per_line]))
    lines.append("];")
    return "\n".join(lines)


def main(unicode_data, derived_core):
    categories = general_categories(unicode_data)
    id_start = binary_property(derived_core, "ID_Start")
    id_continue = binary_property(derived_core, "ID_Continue")
    classes = [0] * (LAST + 1)
    for code in range(LAST + 1):
        bits = 0
        if code in id_start:
            bits |= ID_START
        if code in id_continue:
            bits |= ID_CONTINUE
        if categories[code] == "Zs":
            bits |= SPACE_SEPARATOR
        classes[code] = bits
    starts, values = ranges(classes)
    print(
        "// Derived from the Unicode Character Database (Unicode-3.0): licenses/unicode.txt.\n"
        "\n"
        "//! Unicode 17.0.0 data of the JavaScript engine, written by crates/js/unicode/tables/generate.py from\n"
        "//! deps.lock's unicode17-* files: do not edit. //crates/js/unicode:tables_test checks that it is what they\n"
        "//! generate.\n"
        "//!\n"
        "//! Each range table is a sorted list of starts, the first 0, and the value of each range.\n"
    )
    print("/// The bits of `IDENTIFIER_VALUES`: ID_Start, ID_Continue and General_Category Space_Separator.")
    print(f"pub const ID_START: u8 = {ID_START};")
    print(f"pub const ID_CONTINUE: u8 = {ID_CONTINUE};")
    print(f"pub const SPACE_SEPARATOR: u8 = {SPACE_SEPARATOR};")
    print()
    print("/// How many ranges the identifier table has.")
    print(f"pub const IDENTIFIER_RANGES: usize = {len(starts)};")
    print()
    print(table("IDENTIFIER_STARTS", "u32", "IDENTIFIER_RANGES", [f"0x{start:x}" for start in starts], 10))
    print()
    print(table("IDENTIFIER_VALUES", "u8", "IDENTIFIER_RANGES", [str(value) for value in values], 24))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: generate.py UnicodeData.txt DerivedCoreProperties.txt")
    main(*sys.argv[1:])
