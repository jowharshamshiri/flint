"""Writes crates/session/src/suffixes.rt, the Public Suffix List's rules, from deps.lock's frozen list.

    generate.py public_suffix_list.dat > crates/session/src/suffixes.rt

//crates/session:suffix_tables_test runs this on the locked list and compares the output with the file in the
tree. Both the ICANN and the private sections count, as browsers count them for cookies.

Each rule is written in ASCII, as cookies' domains are: each label that is not ASCII as "xn--" and its Punycode
(the list's labels are lowercase and normalized, so this is their UTS #46 ToASCII). The rules' names are sorted
bytewise, each once, with a mask of what they are: a rule itself (1), the name under a wildcard rule "*.NAME" (2),
or an exception rule "!NAME" (4).
"""

import sys

RULE, WILDCARD, EXCEPTION = 1, 2, 4
# The most bytes of names in one chunk, and how many chunks there are.
LIMIT = 65536
CHUNKS = 4


def ascii_name(name):
    labels = []
    for label in name.split("."):
        if label.isascii():
            labels.append(label)
        else:
            if label != label.lower():
                raise SystemExit(f"a rule's label is not lowercase: {label}")
            labels.append("xn--" + label.encode("punycode").decode("ascii"))
    return ".".join(labels)


def main():
    kinds = {}
    with open(sys.argv[1], encoding="utf-8") as source:
        for line in source:
            rule = line.split()[0] if line.split() else ""
            if not rule or rule.startswith("//"):
                continue
            if rule.startswith("!"):
                kind, name = EXCEPTION, rule[1:]
            elif rule.startswith("*."):
                kind, name = WILDCARD, rule[2:]
            else:
                kind, name = RULE, rule
            if "*" in name or "!" in name:
                raise SystemExit(f"a rule with a wildcard or exception that is not leftmost: {rule}")
            name = ascii_name(name)
            kinds[name.encode("ascii")] = kinds.get(name.encode("ascii"), 0) | kind
    names = sorted(kinds)
    # Rattle proves tables of at most 65,536 scalars, so the names go into CHUNKS chunks, each a run of the sorted
    # names of at most that many bytes.
    chunks = [[]]
    size = 0
    for name in names:
        if size + len(name) > LIMIT:
            chunks.append([])
            size = 0
        chunks[-1].append(name)
        size += len(name)
    if len(chunks) > CHUNKS:
        raise SystemExit(f"the list needs {len(chunks)} chunks of names; raise CHUNKS here and in site.rt")
    while len(chunks) < CHUNKS:
        chunks.append([])
    print("// Derived from the Public Suffix List (MPL-2.0): licenses/public-suffix-list.txt.")
    print("//")
    print("// This Source Code Form is subject to the terms of the Mozilla Public")
    print("// License, v. 2.0. If a copy of the MPL was not distributed with this")
    print("// file, You can obtain one at https://mozilla.org/MPL/2.0/.")
    print("")
    print("//! The Public Suffix List's rules (deps.lock: public-suffix-list), written by crates/session/tables/generate.py:")
    print("//! do not edit. //crates/session:suffix_tables_test checks that it is what the locked list generates.")
    print("//!")
    print(f"//! The rules' names, sorted bytewise, are in {CHUNKS} chunks, each a run of them. In chunk k, name i is")
    print("//! NAMES_k[STARTS_k[i]..STARTS_k[i + 1]] and KINDS_k[i] says what it is: a rule (1), the name under a wildcard")
    print("//! rule (2), an exception rule's name (4). A chunk may be empty.")
    print()
    print(f"pub const RULE: u8 = {RULE};")
    print(f"pub const WILDCARD: u8 = {WILDCARD};")
    print(f"pub const EXCEPTION: u8 = {EXCEPTION};")
    for k, chunk in enumerate(chunks):
        starts = [0]
        for name in chunk:
            starts.append(starts[-1] + len(name))
        print()
        print(f"pub const NAMES_{k}: &[u8] = b\"{b''.join(chunk).decode('ascii')}\";")
        print(f"pub const STARTS_{k}: [u32; {len(starts)}] = [")
        for at in range(0, len(starts), 12):
            print("    " + " ".join(f"{start}," for start in starts[at:at + 12]))
        print("];")
        print(f"pub const KINDS_{k}: [u8; {len(chunk)}] = [")
        for at in range(0, len(chunk), 32):
            print("    " + " ".join(f"{kinds[name]}," for name in chunk[at:at + 32]))
        print("];")


if __name__ == "__main__":
    main()
