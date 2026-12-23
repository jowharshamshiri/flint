"""Writes crates/js/regexp/src/tables.rt, the Unicode 17.0.0 tables of the JavaScript engine's regular expressions,
from deps.lock's unicode17-* files.

    generate.py PropertyValueAliases.txt UnicodeData.txt Scripts.txt ScriptExtensions.txt PropList.txt \
        DerivedCoreProperties.txt DerivedNormalizationProps.txt DerivedBinaryProperties.txt emoji-data.txt \
        emoji-sequences.txt emoji-zwj-sequences.txt CaseFolding.txt SpecialCasing.txt > src/tables.rt

tests: //crates/js/regexp:tables_test runs this on the locked files and compares the output with the file in the
tree, so the tables are always those of the locked data.

What it writes (ECMA-262 2026 §22.2.2.7.3 Canonicalize and §22.2.2.9 tables 66 to 68):

- FOLD_FROM and FOLD_TO: the simple case folding of CaseFolding.txt (statuses C and S), sorted by the code point
  that folds.
- UPPER_FROM and UPPER_TO: Canonicalize outside Unicode mode, for each code unit that it changes: toUppercase of the
  code unit by the Unicode Default Case Conversion algorithm (SpecialCasing.txt's unconditional mappings, else
  UnicodeData.txt's simple uppercase), kept only if it is one code unit and does not map a non-ASCII unit to ASCII.
- WHITE_SPACE: the code points of WhiteSpace and LineTerminator (§12.2, §12.3), for `\\s`.
- The property names that `\\p{…}` accepts, each with the set it names: General_Category values and their aliases,
  Script values for Script and Script_Extensions, the binary properties of table 67 and the properties of strings
  of table 68.

A set is a byte string of numbers, each written in hexadecimal digits, most significant first: a digit `d` of a
number that goes on is the byte 0x60 | d, and its last digit is the byte 0x40 | d. A set of code points is a list of
ranges, each written as two numbers: how far it starts after the end of the range before it (from 0 for the
first), and its length less one. A list of strings is, for each string, its length and then its code points.
"""

import sys

LAST = 0x10FFFF

# Table 67: the binary properties, each with its aliases, by the file that lists it.
BINARY = [
    ("ASCII", []),
    ("ASCII_Hex_Digit", ["AHex"]),
    ("Alphabetic", ["Alpha"]),
    ("Any", []),
    ("Assigned", []),
    ("Bidi_Control", ["Bidi_C"]),
    ("Bidi_Mirrored", ["Bidi_M"]),
    ("Case_Ignorable", ["CI"]),
    ("Cased", []),
    ("Changes_When_Casefolded", ["CWCF"]),
    ("Changes_When_Casemapped", ["CWCM"]),
    ("Changes_When_Lowercased", ["CWL"]),
    ("Changes_When_NFKC_Casefolded", ["CWKCF"]),
    ("Changes_When_Titlecased", ["CWT"]),
    ("Changes_When_Uppercased", ["CWU"]),
    ("Dash", []),
    ("Default_Ignorable_Code_Point", ["DI"]),
    ("Deprecated", ["Dep"]),
    ("Diacritic", ["Dia"]),
    ("Emoji", []),
    ("Emoji_Component", ["EComp"]),
    ("Emoji_Modifier", ["EMod"]),
    ("Emoji_Modifier_Base", ["EBase"]),
    ("Emoji_Presentation", ["EPres"]),
    ("Extended_Pictographic", ["ExtPict"]),
    ("Extender", ["Ext"]),
    ("Grapheme_Base", ["Gr_Base"]),
    ("Grapheme_Extend", ["Gr_Ext"]),
    ("Hex_Digit", ["Hex"]),
    ("IDS_Binary_Operator", ["IDSB"]),
    ("IDS_Trinary_Operator", ["IDST"]),
    ("ID_Continue", ["IDC"]),
    ("ID_Start", ["IDS"]),
    ("Ideographic", ["Ideo"]),
    ("Join_Control", ["Join_C"]),
    ("Logical_Order_Exception", ["LOE"]),
    ("Lowercase", ["Lower"]),
    ("Math", []),
    ("Noncharacter_Code_Point", ["NChar"]),
    ("Pattern_Syntax", ["Pat_Syn"]),
    ("Pattern_White_Space", ["Pat_WS"]),
    ("Quotation_Mark", ["QMark"]),
    ("Radical", []),
    ("Regional_Indicator", ["RI"]),
    ("Sentence_Terminal", ["STerm"]),
    ("Soft_Dotted", ["SD"]),
    ("Terminal_Punctuation", ["Term"]),
    ("Unified_Ideograph", ["UIdeo"]),
    ("Uppercase", ["Upper"]),
    ("Variation_Selector", ["VS"]),
    ("White_Space", ["space"]),
    ("XID_Continue", ["XIDC"]),
    ("XID_Start", ["XIDS"]),
]

PROP_LIST = {
    "ASCII_Hex_Digit", "Bidi_Control", "Dash", "Deprecated", "Diacritic", "Extender", "Hex_Digit",
    "IDS_Binary_Operator", "IDS_Trinary_Operator", "Ideographic", "Join_Control", "Logical_Order_Exception",
    "Noncharacter_Code_Point", "Pattern_Syntax", "Pattern_White_Space", "Quotation_Mark", "Radical",
    "Regional_Indicator", "Sentence_Terminal", "Soft_Dotted", "Terminal_Punctuation", "Unified_Ideograph",
    "Variation_Selector", "White_Space",
}
DERIVED_CORE = {
    "Alphabetic", "Case_Ignorable", "Cased", "Changes_When_Casefolded", "Changes_When_Casemapped",
    "Changes_When_Lowercased", "Changes_When_Titlecased", "Changes_When_Uppercased", "Default_Ignorable_Code_Point",
    "Grapheme_Base", "Grapheme_Extend", "ID_Continue", "ID_Start", "Lowercase", "Math", "Uppercase", "XID_Continue",
    "XID_Start",
}
NORMALIZATION = {"Changes_When_NFKC_Casefolded"}
DERIVED_BINARY = {"Bidi_Mirrored"}
EMOJI = {"Emoji", "Emoji_Component", "Emoji_Modifier", "Emoji_Modifier_Base", "Emoji_Presentation",
         "Extended_Pictographic"}

# Table 68: the binary properties of strings. RGI_Emoji is the union of the other six.
STRING_PROPERTIES = [
    "Basic_Emoji", "Emoji_Keycap_Sequence", "RGI_Emoji_Modifier_Sequence", "RGI_Emoji_Flag_Sequence",
    "RGI_Emoji_Tag_Sequence", "RGI_Emoji_ZWJ_Sequence", "RGI_Emoji",
]

# The General_Category groups of PropertyValueAliases.txt, by the categories that each joins.
GROUPS = {
    "C": ["Cc", "Cf", "Cn", "Co", "Cs"],
    "L": ["Ll", "Lm", "Lo", "Lt", "Lu"],
    "LC": ["Ll", "Lt", "Lu"],
    "M": ["Mc", "Me", "Mn"],
    "N": ["Nd", "Nl", "No"],
    "P": ["Pc", "Pd", "Pe", "Pf", "Pi", "Po", "Ps"],
    "S": ["Sc", "Sk", "Sm", "So"],
    "Z": ["Zl", "Zp", "Zs"],
}

# WhiteSpace (§12.2) without its Zs members, and LineTerminator (§12.3).
SPACE_EXTRA = [0x9, 0xB, 0xC, 0xFEFF, 0xA, 0xD, 0x2028, 0x2029]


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


def ranges_of(points):
    """The sorted maximal ranges of a set of code points."""
    result = []
    for code in sorted(points):
        if result and result[-1][1] + 1 == code:
            result[-1][1] = code
        else:
            result.append([code, code])
    return result


def number(value):
    digits = []
    while True:
        digits.append(value & 0xF)
        value >>= 4
        if value == 0:
            break
    digits.reverse()
    return "".join(chr(0x60 | d) for d in digits[:-1]) + chr(0x40 | digits[-1])


def encode_ranges(points):
    text, after = [], 0
    for first, last in ranges_of(points):
        text.append(number(first - after))
        text.append(number(last - first))
        after = last + 1
    return "".join(text)


def encode_strings(strings):
    text = []
    for string in sorted(strings):
        text.append(number(len(string)))
        text.extend(number(code) for code in string)
    return "".join(text)


def aliases(path):
    """The General_Category and Script values: for each, its names, short name first."""
    categories, scripts = [], []
    for fields in rows(path):
        if fields[0] == "gc":
            categories.append(fields[1:])
        elif fields[0] == "sc":
            scripts.append(fields[1:])
    if not categories or not scripts:
        raise SystemExit(f"{path} lists no General_Category or Script values")
    return categories, scripts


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


def simple_uppercase(path):
    uppers = {}
    for fields in rows(path):
        if fields[12]:
            uppers[int(fields[0], 16)] = [int(fields[12], 16)]
    return uppers


def special_uppercase(path):
    """SpecialCasing.txt's unconditional uppercase mappings."""
    uppers = {}
    for fields in rows(path):
        if len(fields) == 5 and fields[4] == "":
            uppers[int(fields[0], 16)] = [int(code, 16) for code in fields[3].split()]
    if not uppers:
        raise SystemExit(f"{path} has no unconditional mapping")
    return uppers


def binary_property(path, name):
    members = set()
    for fields in rows(path):
        if len(fields) == 2 and fields[1] == name:
            first, last = code_range(fields[0])
            members.update(range(first, last + 1))
    if not members:
        raise SystemExit(f"{path} lists no code point with {name}")
    return members


def scripts_of(path, long_to_short):
    scripts = ["Zzzz"] * (LAST + 1)
    for fields in rows(path):
        first, last = code_range(fields[0])
        if fields[1] not in long_to_short:
            raise SystemExit(f"{path}: unknown script {fields[1]}")
        for code in range(first, last + 1):
            scripts[code] = long_to_short[fields[1]]
    return scripts


def script_extensions(path, scripts, short_names):
    extensions = [None] * (LAST + 1)
    for fields in rows(path):
        first, last = code_range(fields[0])
        names = fields[1].split()
        for name in names:
            if name not in short_names:
                raise SystemExit(f"{path}: unknown script {name}")
        for code in range(first, last + 1):
            extensions[code] = names
    return [extensions[code] or [scripts[code]] for code in range(LAST + 1)]


def case_folding(path):
    folds = {}
    for fields in rows(path):
        if fields[1] in ("C", "S"):
            folds[int(fields[0], 16)] = int(fields[2], 16)
    if not folds:
        raise SystemExit(f"{path} has no simple case folding")
    return folds


def canonical_uppercase(unicode_data, special_casing):
    """Canonicalize (§22.2.2.7.3) outside Unicode mode, for each code unit that it changes."""
    simple = simple_uppercase(unicode_data)
    special = special_uppercase(special_casing)
    result = {}
    for unit in range(0x10000):
        if 0xD800 <= unit <= 0xDFFF:
            continue
        upper = special.get(unit, simple.get(unit, [unit]))
        if len(upper) != 1 or upper[0] > 0xFFFF:
            continue
        if unit >= 128 and upper[0] < 128:
            continue
        if upper[0] != unit:
            result[unit] = upper[0]
    return result


def sequences(path, kinds):
    """The sequences of emoji-sequences.txt or emoji-zwj-sequences.txt by type: single code points (from
    ranges) and strings of two or more."""
    singles = {kind: set() for kind in kinds}
    strings = {kind: set() for kind in kinds}
    for fields in rows(path):
        kind = fields[1]
        if kind not in kinds:
            raise SystemExit(f"{path}: unknown type {kind}")
        if ".." in fields[0]:
            first, last = code_range(fields[0])
            singles[kind].update(range(first, last + 1))
            continue
        codes = tuple(int(code, 16) for code in fields[0].split())
        if len(codes) == 1:
            singles[kind].add(codes[0])
        else:
            strings[kind].add(codes)
    for kind in kinds:
        if not singles[kind] and not strings[kind]:
            raise SystemExit(f"{path} lists nothing of type {kind}")
    return singles, strings


def byte_strings(name, items):
    lines = [f"pub const {name}: [&[u8]; {len(items)}] = ["]
    for item in items:
        lines.append(f'    b"{item}",')
    lines.append("];")
    return "\n".join(lines)


def numbers(name, kind, length, items, per_line):
    lines = [f"pub const {name}: [{kind}; {length}] = ["]
    for at in range(0, len(items), per_line):
        lines.append("    " + " ".join(f"{item}," for item in items[at:at + per_line]))
    lines.append("];")
    return "\n".join(lines)


def main(value_aliases, unicode_data, scripts_file, extensions_file, prop_list, derived_core, normalization,
         derived_binary, emoji_data, emoji_sequences, emoji_zwj, case_folding_file, special_casing):
    category_rows, script_rows = aliases(value_aliases)
    categories = general_categories(unicode_data)

    # General_Category: the sets of the categories and groups, and each name or alias with its set.
    category_sets, category_names = [], []
    for names in category_rows:
        members = set(GROUPS.get(names[0], [names[0]]))
        index = len(category_sets)
        category_sets.append(encode_ranges(code for code in range(LAST + 1) if categories[code] in members))
        category_names.extend((name, index) for name in names)

    # Script and Script_Extensions.
    long_to_short = {names[1]: names[0] for names in script_rows}
    short_names = {names[0] for names in script_rows}
    scripts = scripts_of(scripts_file, long_to_short)
    extensions = script_extensions(extensions_file, scripts, short_names)
    script_sets, extension_sets, script_names = [], [], []
    by_script = {names[0]: [] for names in script_rows}
    by_extension = {names[0]: [] for names in script_rows}
    for code in range(LAST + 1):
        by_script[scripts[code]].append(code)
        for name in extensions[code]:
            by_extension[name].append(code)
    for names in script_rows:
        index = len(script_sets)
        script_sets.append(encode_ranges(by_script[names[0]]))
        extension_sets.append(encode_ranges(by_extension[names[0]]))
        script_names.extend((name, index) for name in names)

    # The binary properties of table 67.
    binary_sets, binary_names = [], []
    for name, short in BINARY:
        if name == "ASCII":
            members = range(0x80)
        elif name == "Any":
            members = range(LAST + 1)
        elif name == "Assigned":
            members = [code for code in range(LAST + 1) if categories[code] != "Cn"]
        elif name in PROP_LIST:
            members = binary_property(prop_list, name)
        elif name in DERIVED_CORE:
            members = binary_property(derived_core, name)
        elif name in NORMALIZATION:
            members = binary_property(normalization, name)
        elif name in DERIVED_BINARY:
            members = binary_property(derived_binary, name)
        elif name in EMOJI:
            members = binary_property(emoji_data, name)
        else:
            raise SystemExit(f"no file lists the binary property {name}")
        index = len(binary_sets)
        binary_sets.append(encode_ranges(members))
        binary_names.extend((each, index) for each in [name] + short)

    # The properties of strings of table 68.
    kinds = STRING_PROPERTIES[:5]
    singles, strings = sequences(emoji_sequences, kinds)
    zwj_singles, zwj_strings = sequences(emoji_zwj, ["RGI_Emoji_ZWJ_Sequence"])
    singles.update(zwj_singles)
    strings.update(zwj_strings)
    singles["RGI_Emoji"] = set().union(*(singles[kind] for kind in STRING_PROPERTIES[:6]))
    strings["RGI_Emoji"] = set().union(*(strings[kind] for kind in STRING_PROPERTIES[:6]))
    string_sets = [encode_ranges(singles[kind]) for kind in STRING_PROPERTIES]
    string_lists = [encode_strings(strings[kind]) for kind in STRING_PROPERTIES]

    folds = case_folding(case_folding_file)
    uppers = canonical_uppercase(unicode_data, special_casing)
    space = sorted(set(SPACE_EXTRA) | {code for code in range(LAST + 1) if categories[code] == "Zs"})
    space_ranges = ranges_of(space)

    print(
        "// Derived from the Unicode Character Database (Unicode-3.0): licenses/unicode.txt.\n"
        "\n"
        "//! Unicode 17.0.0 data of the JavaScript engine's regular expressions, written by\n"
        "//! crates/js/regexp/tables/generate.py from deps.lock's unicode17-* files: do not edit.\n"
        "//! //crates/js/regexp:tables_test checks that it is what they generate.\n"
        "//!\n"
        "//! A set is a byte string of numbers in hexadecimal digits, most significant first: a digit `d` of a\n"
        "//! number that goes on is the byte 0x60 | d, and its last digit is the byte 0x40 | d. A set of code points\n"
        "//! is its ranges, each as how far it starts after the end of the range before it and its length less one.\n"
        "//! A list of strings is each string's length and then its code points, the strings in ascending order.\n"
    )
    print("/// How many code points CaseFolding.txt folds simply (statuses C and S).")
    print(f"pub const FOLD_COUNT: usize = {len(folds)};")
    print()
    print("/// The code points that fold, ascending, and what each folds to.")
    print(numbers("FOLD_FROM", "u32", "FOLD_COUNT", [f"0x{code:x}" for code in sorted(folds)], 10))
    print()
    print(numbers("FOLD_TO", "u32", "FOLD_COUNT", [f"0x{folds[code]:x}" for code in sorted(folds)], 10))
    print()
    print("/// How many code units Canonicalize changes outside Unicode mode.")
    print(f"pub const UPPER_COUNT: usize = {len(uppers)};")
    print()
    print("/// The code units that Canonicalize changes outside Unicode mode, ascending, and what each becomes.")
    print(numbers("UPPER_FROM", "u16", "UPPER_COUNT", [f"0x{code:x}" for code in sorted(uppers)], 10))
    print()
    print(numbers("UPPER_TO", "u16", "UPPER_COUNT", [f"0x{uppers[code]:x}" for code in sorted(uppers)], 10))
    print()
    print("/// How many ranges WhiteSpace and LineTerminator have.")
    print(f"pub const SPACE_RANGES: usize = {len(space_ranges)};")
    print()
    print("/// The first and last code point of each range of WhiteSpace and LineTerminator, ascending.")
    print(numbers("SPACE_FIRST", "u32", "SPACE_RANGES", [f"0x{first:x}" for first, _ in space_ranges], 10))
    print()
    print(numbers("SPACE_LAST", "u32", "SPACE_RANGES", [f"0x{last:x}" for _, last in space_ranges], 10))
    print()
    print("/// The General_Category values and their aliases, and the index in `CATEGORY_SETS` of each.")
    print(byte_strings("CATEGORY_NAMES", [name for name, _ in category_names]))
    print()
    print(numbers("CATEGORY_OF_NAME", "u8", len(category_names), [str(i) for _, i in category_names], 24))
    print()
    print("/// The code points of each General_Category value or group.")
    print(byte_strings("CATEGORY_SETS", category_sets))
    print()
    print("/// The Script values and their aliases, and the index in `SCRIPT_SETS` and `EXTENSION_SETS` of each.")
    print(byte_strings("SCRIPT_NAMES", [name for name, _ in script_names]))
    print()
    print(numbers("SCRIPT_OF_NAME", "u16", len(script_names), [str(i) for _, i in script_names], 20))
    print()
    print("/// The code points of each Script value.")
    print(byte_strings("SCRIPT_SETS", script_sets))
    print()
    print("/// The code points whose Script_Extensions hold each Script value.")
    print(byte_strings("EXTENSION_SETS", extension_sets))
    print()
    print("/// The binary properties of table 67 and their aliases, and the index in `BINARY_SETS` of each.")
    print(byte_strings("BINARY_NAMES", [name for name, _ in binary_names]))
    print()
    print(numbers("BINARY_OF_NAME", "u8", len(binary_names), [str(i) for _, i in binary_names], 24))
    print()
    print("/// The code points of each binary property.")
    print(byte_strings("BINARY_SETS", binary_sets))
    print()
    print("/// The binary properties of strings of table 68, and the code points and the longer strings of each.")
    print(byte_strings("STRING_NAMES", STRING_PROPERTIES))
    print()
    print(byte_strings("STRING_SETS", string_sets))
    print()
    print(byte_strings("STRING_LISTS", string_lists))


if __name__ == "__main__":
    if len(sys.argv) != 14:
        raise SystemExit(
            "usage: generate.py PropertyValueAliases.txt UnicodeData.txt Scripts.txt ScriptExtensions.txt "
            "PropList.txt DerivedCoreProperties.txt DerivedNormalizationProps.txt DerivedBinaryProperties.txt "
            "emoji-data.txt emoji-sequences.txt emoji-zwj-sequences.txt CaseFolding.txt SpecialCasing.txt"
        )
    main(*sys.argv[1:])
