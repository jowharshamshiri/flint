"""Writes crates/policy/src/unicode.rt, UTS #46's IDNA Mapping Table for Unicode 18.0.0, from deps.lock's file.

    generate.py IdnaMappingTable.txt > crates/policy/src/unicode.rt

tests: //crates/policy:unicode_tables_test runs this on the locked file and compares the output with the file in
the tree, so the tables are always those of the locked data.

The range table starts at code point 0, sorted, so that a binary search for the last start at most a code point
always finds the range that holds it.
"""

import sys

STATUS = {"valid": 0, "ignored": 1, "mapped": 2, "deviation": 3, "disallowed": 4}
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


def array(name, kind, items, per_line):
    out = [f"pub const {name}: [{kind}; {len(items)}] = ["]
    for at in range(0, len(items), per_line):
        out.append("    " + " ".join(f"{item}," for item in items[at:at + per_line]))
    out.append("];")
    return "\n".join(out)


def main():
    idna_path = sys.argv[1]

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

    print("// Derived from the Unicode Character Database (Unicode-3.0): licenses/unicode.txt.")
    print("")
    print("//! UTS #46's IDNA Mapping Table for Unicode 18.0.0 (crates/policy/src/idna.rt), written by")
    print("//! crates/policy/tables/generate.py from deps.lock's unicode-idna-mapping: do not edit.")
    print("//! //crates/policy:unicode_tables_test checks that it is what that file generates.")
    print("//!")
    print("//! IDNA_STARTS is a sorted list of ranges' starts, the first 0; the others give each range's status and mapping.")
    print()
    print("/// IDNA status values (IdnaMappingTable.txt).")
    for name, value in STATUS.items():
        print(f"pub const {name.upper()}: u8 = {value};")
    print()
    print(array("IDNA_STARTS", "u32", idna_starts, 12))
    print(array("IDNA_STATUS", "u8", idna_status, 32))
    print(array("IDNA_OFFSET", "u16", idna_offset, 16))
    print(array("IDNA_LENGTH", "u8", idna_length, 32))
    print(array("IDNA_MAPPINGS", "u32", mappings, 12))


if __name__ == "__main__":
    main()
