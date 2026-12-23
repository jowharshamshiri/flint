"""Writes crates/policy/src/unicode.rt, the Unicode 18.0.0 tables that UTS #46 needs, from deps.lock's files.

    generate.py IdnaMappingTable.txt UnicodeData.txt DerivedNormalizationProps.txt DerivedBidiClass.txt \
        DerivedJoiningType.txt > crates/policy/src/unicode.rt

tests: //crates/policy:unicode_tables_test runs this on the locked files and compares the output with the file in
the tree, so the tables are always those of the locked data.

Every range table starts at code point 0, sorted, so that a binary search for the last start at most a code point
always finds the range that holds it.
"""

import sys

STATUS = {"valid": 0, "ignored": 1, "mapped": 2, "deviation": 3, "disallowed": 4}
BIDI = {"L": 0, "R": 1, "AL": 2, "AN": 3, "EN": 4, "ES": 5, "CS": 6, "ET": 7, "ON": 8, "BN": 9, "NSM": 10}
BIDI_OTHER = 11
JOINING = {"U": 0, "D": 1, "R": 2, "L": 3, "T": 4, "C": 5}
LAST = 0x10FFFF
# The long names that the @missing lines use.
LONG_NAMES = {
    "Left_To_Right": "L", "Right_To_Left": "R", "Arabic_Letter": "AL", "European_Terminator": "ET", "Non_Joining": "U",
}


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


def missing_defaults(path):
    """The @missing lines of a derived property file, in order: (first, last, value)."""
    defaults = []
    with open(path, encoding="utf-8") as source:
        for line in source:
            if line.startswith("# @missing:"):
                spec, value = line[len("# @missing:"):].split(";")[:2]
                first, last = code_range(spec.strip())
                value = value.strip()
                if value not in LONG_NAMES:
                    raise SystemExit(f"{path}: an @missing value that this script does not know: {value}")
                defaults.append((first, last, LONG_NAMES[value]))
    return defaults


def property_values(path, names):
    """Each code point's value of a derived property: its @missing defaults, then its listed values."""
    values = [None] * (LAST + 1)
    for first, last, value in missing_defaults(path):
        for code in range(first, last + 1):
            values[code] = value
    for fields in rows(path):
        first, last = code_range(fields[0])
        for code in range(first, last + 1):
            values[code] = fields[1]
    return [names.get(value, None) if value is not None else None for value in values]


def ranges(values):
    """Runs of equal values, as (start, value), the first at 0."""
    runs = []
    for code, value in enumerate(values):
        if not runs or runs[-1][1] != value:
            runs.append((code, value))
    return runs


def array(name, kind, items, per_line):
    out = [f"pub const {name}: [{kind}; {len(items)}] = ["]
    for at in range(0, len(items), per_line):
        out.append("    " + " ".join(f"{item}," for item in items[at:at + per_line]))
    out.append("];")
    return "\n".join(out)


def main():
    idna_path, data_path, normalization_path, bidi_path, joining_path = sys.argv[1:6]

    # The IDNA Mapping Table: each code point's status and, if mapped, its mapping.
    status = [STATUS["disallowed"]] * (LAST + 1)
    mapping = [()] * (LAST + 1)
    for fields in rows(idna_path):
        first, last = code_range(fields[0])
        kind = fields[1]
        target = tuple(int(code, 16) for code in fields[2].split()) if len(fields) > 2 and fields[2] else ()
        for code in range(first, last + 1):
            status[code] = STATUS[kind]
            mapping[code] = target if kind in ("mapped", "deviation") else ()
    mappings = []
    where = {}
    idna_runs = []
    for code in range(LAST + 1):
        target = mapping[code] if status[code] == STATUS["mapped"] else ()
        key = (status[code], target)
        if not idna_runs or idna_runs[-1][1] != key:
            idna_runs.append((code, key))
    idna_starts, idna_status, idna_offset, idna_length = [], [], [], []
    for start, (kind, target) in idna_runs:
        if target and target not in where:
            where[target] = len(mappings)
            mappings.extend(target)
        idna_starts.append(start)
        idna_status.append(kind)
        idna_offset.append(where[target] if target else 0)
        idna_length.append(len(target))

    # UnicodeData: combining classes, canonical decompositions and marks.
    combining = [0] * (LAST + 1)
    decomposition = {}
    mark = [0] * (LAST + 1)
    first_of_range = None
    for fields in rows(data_path):
        code = int(fields[0], 16)
        name, category, ccc, decomposed = fields[1], fields[2], int(fields[3]), fields[5]
        span = [code]
        if name.endswith(", First>"):
            first_of_range = code
            continue
        if name.endswith(", Last>"):
            span = range(first_of_range, code + 1)
        for each in span:
            combining[each] = ccc
            mark[each] = 1 if category.startswith("M") else 0
        if decomposed and not decomposed.startswith("<"):
            decomposition[code] = tuple(int(part, 16) for part in decomposed.split())

    def full(code):
        if code not in decomposition:
            return (code,)
        return tuple(part for each in decomposition[code] for part in full(each))

    decompose_codes, decompose_offset, decompose_length, decompose_data = [], [], [], []
    for code in sorted(decomposition):
        parts = full(code)
        decompose_codes.append(code)
        decompose_offset.append(len(decompose_data))
        decompose_length.append(len(parts))
        decompose_data.extend(parts)

    excluded = set()
    for fields in rows(normalization_path):
        if fields[1] == "Full_Composition_Exclusion":
            first, last = code_range(fields[0])
            excluded.update(range(first, last + 1))
    pairs = sorted(
        ((parts[0] << 21) | parts[1], code)
        for code, parts in decomposition.items()
        if len(parts) == 2 and code not in excluded
    )

    # Bidi_Class, Joining_Type and General_Category=Mark, packed as bidi | joining << 4 | mark << 7.
    bidi = property_values(bidi_path, BIDI)
    bidi = [BIDI_OTHER if value is None else value for value in bidi]
    joining = property_values(joining_path, JOINING)
    joining = [JOINING["U"] if value is None else value for value in joining]
    packed = [bidi[code] | (joining[code] << 4) | (mark[code] << 7) for code in range(LAST + 1)]
    property_runs = ranges(packed)
    combining_runs = ranges(combining)

    print("// Derived from the Unicode Character Database (Unicode-3.0): licenses/unicode.txt.")
    print("")
    print("//! Unicode 18.0.0 data for UTS #46 (crates/policy/src/idna.rt), written by crates/policy/tables/generate.py")
    print("//! from deps.lock's unicode-* files: do not edit. //crates/policy:unicode_tables_test checks that it is")
    print("//! what they generate.")
    print("//!")
    print("//! Each range table is a sorted list of starts, the first 0, and the value of each range.")
    print()
    print("/// IDNA status values (IdnaMappingTable.txt).")
    for name, value in STATUS.items():
        print(f"pub const {name.upper()}: u8 = {value};")
    print()
    print("/// Bidi_Class values (DerivedBidiClass.txt); any other class is OTHER_BIDI.")
    for name, value in BIDI.items():
        print(f"pub const BIDI_{name}: u8 = {value};")
    print(f"pub const OTHER_BIDI: u8 = {BIDI_OTHER};")
    print()
    print("/// Joining_Type values (DerivedJoiningType.txt).")
    for name, value in JOINING.items():
        print(f"pub const JOINING_{name}: u8 = {value};")
    print()
    print(array("IDNA_STARTS", "u32", idna_starts, 12))
    print(array("IDNA_STATUS", "u8", idna_status, 32))
    print(array("IDNA_OFFSET", "u16", idna_offset, 16))
    print(array("IDNA_LENGTH", "u8", idna_length, 32))
    print(array("IDNA_MAPPINGS", "u32", mappings, 12))
    print("/// Bidi_Class | Joining_Type << 4 | (General_Category is a Mark) << 7.")
    print(array("PROPERTY_STARTS", "u32", [start for start, _ in property_runs], 12))
    print(array("PROPERTY_VALUES", "u8", [value for _, value in property_runs], 32))
    print(array("COMBINING_STARTS", "u32", [start for start, _ in combining_runs], 12))
    print(array("COMBINING_VALUES", "u8", [value for _, value in combining_runs], 32))
    print("/// Code points with a canonical decomposition (Hangul syllables aside), and their full decompositions.")
    print(array("DECOMPOSE_CODES", "u32", decompose_codes, 12))
    print(array("DECOMPOSE_OFFSET", "u16", decompose_offset, 16))
    print(array("DECOMPOSE_LENGTH", "u8", decompose_length, 32))
    print(array("DECOMPOSE_DATA", "u32", decompose_data, 12))
    print("/// Primary composites: first << 21 | second, sorted, and the composite of each pair.")
    print(array("COMPOSE_PAIRS", "u64", [pair for pair, _ in pairs], 8))
    print(array("COMPOSE_VALUES", "u32", [code for _, code in pairs], 12))


if __name__ == "__main__":
    main()
