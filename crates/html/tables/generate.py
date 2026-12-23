"""Writes crates/html/src/entities.rt, the named character references of the HTML Standard ("Named character
references"), from deps.lock's WPT snapshot.

    generate.py named-character-references-data.js > crates/html/src/entities.rt

The HTML Standard publishes its table as entities.json; WPT's html/syntax/parsing/named-character-references-data.js
is that JSON as a script (`window.data = {...};`), and the snapshot that deps.lock locks is the copy read here.
//crates/html:entity_tables_test runs this on the locked file and compares the output with the file in the tree.

The names are sorted by their bytes and written end to end into NAMES; entry i is NAMES[STARTS[i]..STARTS[i + 1]],
without its leading "&", and stands for the code points FIRST[i] and, where SECOND[i] is not 0, SECOND[i]. Every
name is ASCII, so byte order is the order in which a prefix narrows the entries to one contiguous run.
"""

import re
import sys

ENTRY = re.compile(r"^  '&([A-Za-z0-9;]+)': \{ 'codepoints': \[([0-9A-Fa-fx, ]+)\], 'characters': '[^']*' \},?$")


def entries(path):
    found = []
    with open(path, encoding="utf-8") as source:
        lines = source.read().split("\n")
    if lines[0] != "window.data = {":
        sys.exit("generate.py: %s does not start with `window.data = {`" % path)
    for line in lines[1:]:
        if line in ("};", ""):
            continue
        match = ENTRY.match(line)
        if match is None:
            sys.exit("generate.py: a line of %s is not an entry: %r" % (path, line))
        points = [int(p.strip(), 16) for p in match.group(2).split(",")]
        if not 1 <= len(points) <= 2 or any(p == 0 or p > 0x10FFFF for p in points):
            sys.exit("generate.py: %s has %r" % (match.group(1), points))
        found.append((match.group(1).encode("ascii"), points))
    found.sort()
    for a, b in zip(found, found[1:]):
        if a[0] == b[0]:
            sys.exit("generate.py: %s appears twice" % a[0].decode())
    return found


def table(name, kind, values, per_line):
    out = ["pub const %s: [%s; %d] = [" % (name, kind, len(values))]
    for i in range(0, len(values), per_line):
        out.append("    " + ", ".join(str(v) for v in values[i:i + per_line]) + ",")
    out.append("];")
    return out


def main(path):
    found = entries(path)
    names = b"".join(n for n, _ in found)
    starts = []
    at = 0
    for n, _ in found:
        starts.append(at)
        at += len(n)
    starts.append(at)
    longest = max(len(n) for n, _ in found)
    out = [
        "// Derived from web-platform-tests (BSD-3-Clause): licenses/web-platform-tests.txt.",
        "// Derived from the WHATWG standards (BSD-3-Clause): licenses/whatwg.txt.",
        "",
        "//! The named character references of the HTML Standard, written by crates/html/tables/generate.py from",
        "//! deps.lock's WPT snapshot (html/syntax/parsing/named-character-references-data.js): do not edit.",
        "//! //crates/html:entity_tables_test checks that it is what that file generates.",
        "//!",
        "//! Entry i is the name NAMES[STARTS[i]..STARTS[i + 1]] (its leading & left out), for the code point FIRST[i]",
        "//! and, unless SECOND[i] is 0, SECOND[i]. Names are sorted by their bytes.",
        "",
        "/// How many names there are.",
        "pub const COUNT: usize = %d;" % len(found),
        "",
        "/// The length of the longest name.",
        "pub const LONGEST: usize = %d;" % longest,
        "",
    ]
    out += table("NAMES", "u8", list(names), 24)
    out.append("")
    out += table("STARTS", "u32", starts, 16)
    out.append("")
    out += table("FIRST", "u32", [p[0] for _, p in found], 12)
    out.append("")
    out += table("SECOND", "u32", [p[1] if len(p) == 2 else 0 for _, p in found], 16)
    sys.stdout.write("\n".join(out) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: generate.py named-character-references-data.js")
    main(sys.argv[1])
