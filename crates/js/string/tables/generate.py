"""Writes crates/js/string/src/tables.rt, the Unicode 17.0.0 tables of the JavaScript engine's String case mapping
and normalization, from deps.lock's unicode17-* files.

    generate.py UnicodeData.txt SpecialCasing.txt DerivedCoreProperties.txt DerivedNormalizationProps.txt \
        > src/tables.rt

tests: //crates/js/string:tables_test runs this on the locked files and compares the output with the file in the
tree, so the tables are always those of the locked data.

What it writes:

- LOWER_FROM and LOWER_TO, UPPER_FROM and UPPER_TO: the full case mappings of the Unicode Default Case Conversion
  (Unicode §3.13) for each code point that they change: SpecialCasing.txt's unconditional mapping where it has one,
  else UnicodeData.txt's simple mapping. Each mapping is written as the UTF-16 code units of its code points.
  SpecialCasing.txt's only language-insensitive conditional mapping, Final_Sigma's U+03A3 to U+03C2, is applied by
  the code; this script stops if the file has any other.
- CASED_FIRST and CASED_LAST, CASE_IGNORABLE_FIRST and CASE_IGNORABLE_LAST: the ranges of the properties Cased and
  Case_Ignorable (DerivedCoreProperties.txt), for the Final_Sigma condition.
- CLASS_FIRST, CLASS_LAST and CLASS_VALUE: the ranges of code points of each Canonical_Combining_Class other than 0.
- CANONICAL_FROM and CANONICAL_TO: each code point's full canonical decomposition (Decomposition_Mapping applied
  until nothing is left to decompose, UAX #15 §1.3), in UTF-16 code units. Hangul syllables are left to the
  algorithm of Unicode §3.12.
- COMPAT_FROM and COMPAT_TO: the full compatibility decomposition of each code point where it differs from the
  full canonical one, in UTF-16 code units, with Hangul syllables inside it decomposed.
- COMPOSE_PAIR and COMPOSE_TO: the primary composites (Unicode §3.11 D114): each canonical decomposition of two
  code points whose composite is not Full_Composition_Exclusion (DerivedNormalizationProps.txt), keyed by
  first * 2^21 + second, ascending. Hangul is left to the algorithm.
"""

import sys

LAST = 0x10FFFF

# Unicode §3.12, Conjoining Jamo Behavior.
S_BASE, L_BASE, V_BASE, T_BASE = 0xAC00, 0x1100, 0x1161, 0x11A7
L_COUNT, V_COUNT, T_COUNT = 19, 21, 28
N_COUNT = V_COUNT * T_COUNT
S_COUNT = L_COUNT * N_COUNT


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


def codes(text):
    return [int(code, 16) for code in text.split()]


def utf16(points):
    units = []
    for code in points:
        if code > LAST:
            raise SystemExit(f"U+{code:X} is not a code point")
        if code >= 0x10000:
            code -= 0x10000
            units.extend([0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)])
        else:
            units.append(code)
    return units


def ranges_of(points):
    """The sorted maximal ranges of a set of code points."""
    result = []
    for code in sorted(points):
        if result and result[-1][1] + 1 == code:
            result[-1][1] = code
        else:
            result.append([code, code])
    return result


def unicode_data(path):
    """UnicodeData.txt's simple lowercase and uppercase mappings, combining classes and decomposition mappings,
    each by code point. A range (`<…, First>` to `<…, Last>`) has none of them."""
    lower, upper, classes, decompositions = {}, {}, {}, {}
    for fields in rows(path):
        if len(fields) != 15:
            raise SystemExit(f"{path}: a line of {len(fields)} fields")
        code = int(fields[0], 16)
        if fields[1].endswith(", First>") or fields[1].endswith(", Last>"):
            if fields[3] != "0" or fields[5] or fields[12] or fields[13]:
                raise SystemExit(f"{path}: the range {fields[1]} has a property that ranges are not read for")
            continue
        if int(fields[3]) != 0:
            classes[code] = int(fields[3])
        if fields[5]:
            parts = fields[5].split()
            compatible = parts[0].startswith("<")
            decompositions[code] = (compatible, codes(" ".join(parts[1:] if compatible else parts)))
        if fields[12]:
            upper[code] = [int(fields[12], 16)]
        if fields[13]:
            lower[code] = [int(fields[13], 16)]
    if not lower or not upper or not classes or not decompositions:
        raise SystemExit(f"{path} lists no case mapping, combining class or decomposition")
    return lower, upper, classes, decompositions


def special_casing(path):
    """SpecialCasing.txt's unconditional lowercase and uppercase mappings. Of its conditional mappings, those of a
    language are not read, and the only language-insensitive one has to be Final_Sigma's, which the code applies."""
    lower, upper = {}, {}
    for fields in rows(path):
        code = int(fields[0], 16)
        if len(fields) == 5 and fields[4] == "":
            lower[code] = codes(fields[1])
            upper[code] = codes(fields[3])
            continue
        if len(fields) != 6 or fields[5] != "":
            raise SystemExit(f"{path}: the line for U+{code:04X} has {len(fields)} fields")
        conditions = fields[4].split()
        if conditions[0].islower():
            continue
        if conditions != ["Final_Sigma"] or code != 0x3A3 or codes(fields[1]) != [0x3C2] \
                or codes(fields[3]) != [0x3A3]:
            raise SystemExit(f"{path}: a language-insensitive conditional mapping other than Final_Sigma's "
                             f"U+03A3 to U+03C2: {fields}")
    if not lower:
        raise SystemExit(f"{path} has no unconditional mapping")
    return lower, upper


def property_ranges(path, name):
    members = set()
    for fields in rows(path):
        if len(fields) == 2 and fields[1] == name:
            first, last = code_range(fields[0])
            members.update(range(first, last + 1))
    if not members:
        raise SystemExit(f"{path} lists no code point with {name}")
    return ranges_of(members)


def full_mappings(simple, special):
    """The full case mapping of each code point that it changes, by code point."""
    result = {}
    for code in sorted(set(simple) | set(special)):
        mapped = special.get(code, simple.get(code))
        if mapped != [code]:
            result[code] = mapped
    return result


def class_ranges(classes):
    """The maximal ranges of consecutive code points of one combining class other than 0."""
    result = []
    for code in sorted(classes):
        if result and result[-1][1] + 1 == code and result[-1][2] == classes[code]:
            result[-1][1] = code
        else:
            result.append([code, code, classes[code]])
    return result


def hangul(code):
    """The canonical decomposition of a Hangul syllable (Unicode §3.12), or None for another code point."""
    if not S_BASE <= code < S_BASE + S_COUNT:
        return None
    index = code - S_BASE
    parts = [L_BASE + index // N_COUNT, V_BASE + index % N_COUNT // T_COUNT]
    if index % T_COUNT:
        parts.append(T_BASE + index % T_COUNT)
    return parts


def decompose(code, decompositions, compatible):
    """The full canonical, or with `compatible` the full compatibility, decomposition of `code`."""
    syllable = hangul(code)
    if syllable is not None:
        return syllable
    entry = decompositions.get(code)
    if entry is None or (entry[0] and not compatible):
        return [code]
    result = []
    for part in entry[1]:
        result.extend(decompose(part, decompositions, compatible))
    return result


def exclusions(path):
    members = set()
    for fields in rows(path):
        if len(fields) == 2 and fields[1] == "Full_Composition_Exclusion":
            first, last = code_range(fields[0])
            members.update(range(first, last + 1))
    if not members:
        raise SystemExit(f"{path} lists no Full_Composition_Exclusion")
    return members


def numbers(name, kind, length, items, per_line):
    lines = [f"pub static {name}: [{kind}; {length}] = ["]
    for at in range(0, len(items), per_line):
        lines.append("    " + " ".join(f"{item}," for item in items[at:at + per_line]))
    lines.append("];")
    return "\n".join(lines)


def unit_lists(name, length, lists):
    """A static of slices of code units, as many to a line as fit in 120 columns."""
    lines = [f"pub static {name}: [&[u16]; {length}] = ["]
    line = "   "
    for units in lists:
        item = " &[" + ", ".join(f"0x{unit:x}" for unit in units) + "],"
        if len(line) + len(item) > 120:
            lines.append(line)
            line = "   "
        line += item
    if line.strip():
        lines.append(line)
    lines.append("];")
    return "\n".join(lines)


def mapping_table(prefix, mappings, what):
    keys = sorted(mappings)
    print(f"/// How many code points {what}.")
    print(f"pub const {prefix}_COUNT: usize = {len(keys)};")
    print()
    print(f"/// The code points that {what}, ascending.")
    print(numbers(f"{prefix}_FROM", "u32", f"{prefix}_COUNT", [f"0x{code:x}" for code in keys], 10))
    print()
    print("/// The code units of what each becomes.")
    print(unit_lists(f"{prefix}_TO", f"{prefix}_COUNT", [utf16(mappings[code]) for code in keys]))
    print()


def range_table(prefix, ranges, what):
    print(f"/// How many ranges {what} has.")
    print(f"pub const {prefix}_RANGES: usize = {len(ranges)};")
    print()
    print(f"/// The first and the last code point of each range of {what}, ascending.")
    print(numbers(f"{prefix}_FIRST", "u32", f"{prefix}_RANGES", [f"0x{r[0]:x}" for r in ranges], 10))
    print()
    print(numbers(f"{prefix}_LAST", "u32", f"{prefix}_RANGES", [f"0x{r[1]:x}" for r in ranges], 10))
    print()


def main(unicode_data_file, special_casing_file, derived_core, normalization):
    simple_lower, simple_upper, classes, decompositions = unicode_data(unicode_data_file)
    special_lower, special_upper = special_casing(special_casing_file)
    lower = full_mappings(simple_lower, special_lower)
    upper = full_mappings(simple_upper, special_upper)
    cased = property_ranges(derived_core, "Cased")
    ignorable = property_ranges(derived_core, "Case_Ignorable")

    canonical, compatible = {}, {}
    for code in sorted(decompositions):
        full = decompose(code, decompositions, False)
        if full != [code]:
            canonical[code] = full
        full_compatible = decompose(code, decompositions, True)
        if full_compatible != full:
            compatible[code] = full_compatible

    excluded = exclusions(normalization)
    pairs = {}
    for code in sorted(decompositions):
        compat, parts = decompositions[code]
        if compat or len(parts) != 2 or code in excluded:
            continue
        key = parts[0] * 0x200000 + parts[1]
        if key in pairs:
            raise SystemExit(f"U+{code:04X} and U+{pairs[key]:04X} have one decomposition")
        pairs[key] = code
    classes_by_range = class_ranges(classes)

    print(
        "// Derived from the Unicode Character Database (Unicode-3.0): licenses/unicode.txt.\n"
        "\n"
        "//! Unicode 17.0.0 data of the JavaScript engine's String case mapping and normalization, written by\n"
        "//! crates/js/string/tables/generate.py from deps.lock's unicode17-* files: do not edit.\n"
        "//! //crates/js/string:tables_test checks that it is what they generate.\n"
    )
    mapping_table("LOWER", lower, "toLowercase changes (full mappings, without Final_Sigma)")
    mapping_table("UPPER", upper, "toUppercase changes (full mappings)")
    range_table("CASED", cased, "Cased")
    range_table("CASE_IGNORABLE", ignorable, "Case_Ignorable")
    print("/// How many ranges of one Canonical_Combining_Class other than 0 there are.")
    print(f"pub const CLASS_RANGES: usize = {len(classes_by_range)};")
    print()
    print("/// The first and the last code point of each range, ascending, and its Canonical_Combining_Class.")
    print(numbers("CLASS_FIRST", "u32", "CLASS_RANGES", [f"0x{r[0]:x}" for r in classes_by_range], 10))
    print()
    print(numbers("CLASS_LAST", "u32", "CLASS_RANGES", [f"0x{r[1]:x}" for r in classes_by_range], 10))
    print()
    print(numbers("CLASS_VALUE", "u8", "CLASS_RANGES", [str(r[2]) for r in classes_by_range], 20))
    print()
    mapping_table("CANONICAL", canonical, "have a canonical decomposition (other than Hangul syllables)")
    mapping_table("COMPAT", compatible, "decompose fully by compatibility otherwise than canonically")
    keys = sorted(pairs)
    print("/// How many primary composites there are (other than Hangul syllables).")
    print(f"pub const COMPOSE_COUNT: usize = {len(keys)};")
    print()
    print("/// The two code points that each primary composite decomposes to, as first * 2^21 + second, ascending.")
    print(numbers("COMPOSE_PAIR", "u64", "COMPOSE_COUNT", [f"0x{key:x}" for key in keys], 8))
    print()
    print("/// Each primary composite.")
    print(numbers("COMPOSE_TO", "u32", "COMPOSE_COUNT", [f"0x{pairs[key]:x}" for key in keys], 10))


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit(
            "usage: generate.py UnicodeData.txt SpecialCasing.txt DerivedCoreProperties.txt "
            "DerivedNormalizationProps.txt"
        )
    main(*sys.argv[1:])
