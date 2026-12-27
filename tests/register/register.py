"""Writes the register of what the proofs of the crates that ship assume, and fails on what docs/trust-register.md gives no reason for.

    register.py CRATES TRUST_REGISTER FOLDER [OUTPUT]

CRATES is what tests/register/shipped.bzl writes: each crate that ships, with its rule's attributes and files, whose paths start at FOLDER.
OUTPUT is where the register goes, a Markdown file. It is written even if a reason is missing, and says so there.

An assumption is what a proved build takes without proof, or claims less for: a mark that takes a function out of its crate's claims, a
condition on its end or its panics, a system call that a module may make beside the allocator's, a function of foreign or assembly code,
an axiom, and a module or a crate with no proof. Only what ships counts: a module or an item under `#[cfg(test)]` does not.
"""

import collections
import json
import os
import re
import sys

HEADING = "## Marks and allowances of the crates that ship"
# Attributes that take nothing from what a proof claims. Any other needs a reason, so that a new one is seen.
PLAIN = {"derive", "inline", "non_exhaustive", "targets", "total", "never_panics"}
# The repository of Rattle's own library, which is the toolchain's and has its own rows in the document.
RATTLE = "rattle+"
CHECKED_LOGIC = "//bazel:checked_logic"
ALLOCATOR_ONLY = {"no_more", "heap_aborts", "fallible_allocations", "allocations"}
CLAUSES = ("requires", "ensures", "always", "total_if", "panics_only_if", "spec", "canceled", "ghost", "where")

Assumption = collections.namedtuple("Assumption", "crate module kind")


class Unreadable(Exception):
    """A source that this program can't read, which must not pass as one with no assumption."""


def blanked(text):
    """Rattle's source with comments, and what is inside strings and characters, as spaces."""
    token = re.compile(
        r"""(?P<line>//[^\n]*) | (?P<block>/\*) | (?P<raw>\bb?r(?P<marks>\#*)") | (?P<string>"(?:\\.|[^"\\])*")
        | (?P<char>(?<![\w'])(?:b)?'(?:\\(?:u\{[^}]*\}|x..|.)|[^'\\\n])')""",
        re.X | re.S,
    )
    out, at = [], 0

    def blank(piece, ends=0):
        inside = re.sub(r"[^\n]", " ", piece[ends:len(piece) - ends] if ends else piece)
        return piece[:ends] + inside + piece[len(piece) - ends:] if ends else inside

    while match := token.search(text, at):
        out.append(text[at:match.start()])
        end = match.end()
        if match["block"]:
            depth = 1
            while depth:
                mark = re.compile(r"/\*|\*/").search(text, end)
                if not mark:
                    raise Unreadable("a comment has no end")
                depth, end = depth + (1 if mark[0] == "/*" else -1), mark.end()
            out.append(blank(text[match.start():end]))
        elif match["raw"]:
            close = text.find('"' + match["marks"], end)
            if close < 0:
                raise Unreadable("a raw string has no end")
            end = close + 1 + len(match["marks"])
            out.append('"' + blank(text[match.start() + 1:end - 1]) + '"')
        elif match["string"]:
            out.append(blank(match[0], 1))
        else:
            out.append(blank(match[0]))
        at = end
    out.append(text[at:])
    return "".join(out)


def closed(code, start):
    """The index after the bracket that closes the one at `start`."""
    pairs, open_ones = {"{": "}", "(": ")", "[": "]"}, []
    for at in range(start, len(code)):
        if code[at] in pairs:
            open_ones.append(pairs[code[at]])
        elif code[at] in "})]":
            if open_ones.pop() != code[at]:
                break
            if not open_ones:
                return at + 1
    raise Unreadable(f"line {code.count(chr(10), 0, start) + 1}: a bracket is not closed")


def item_end(code, start):
    """The end of the item at `start`, whose clauses have braces of their own before its body."""
    at = start
    while at < len(code):
        if code[at] == ";":
            return at + 1
        if code[at] in "([":
            at = closed(code, at)
        elif code[at] == "{":
            at = closed(code, at)
            following = re.compile(r"\s*(\{|[\w]+)?").match(code, at)
            if following[1] != "{" and following[1] not in CLAUSES:
                return at
        else:
            at += 1
    raise Unreadable(f"line {code.count(chr(10), 0, start) + 1}: an item has no end")


def shipped_part(code):
    """The code with each item that only tests have as spaces, and the modules among those."""
    tests = set()
    while match := re.search(r"#\[\s*(cfg\s*\(\s*test\s*\)|test)\s*\]", code):
        end = item_end(code, match.end())
        item = code[match.start():end]
        tests |= set(re.findall(r"^(?:\s|#\[[^\]]*\]|pub\b(?:\s*\([^)]*\))?)*mod\s+(\w+)", item))
        code = code[:match.start()] + re.sub(r"[^\n]", " ", item) + code[end:]
    other = re.search(r"#!?\[\s*cfg(_attr)?\b[^\]]*\]", code)
    if other:
        raise Unreadable(f"{other[0]}: only `#[cfg(test)]` is read")
    return code, tests


def in_place(code):
    """The code with each module that has its code in place as spaces, and the code of each of those, at its lines."""
    found = {}
    while match := re.search(r"\bmod\s+(\w+)\s*(\{)", code):
        end = closed(code, match.start(2))
        found[match[1]] = re.sub(r"[^\n]", " ", code[:match.end()]) + code[match.end():end - 1]
        code = code[:match.start()] + re.sub(r"[^\n]", " ", code[match.start():end]) + code[end:]
    return code, found


def modules(root, sources):
    """Each module of a crate that ships, by its path, with its code; and the paths of those that only tests have."""
    shipped, tests = {}, set()
    folder = os.path.dirname(root)
    ahead = [("", root, None)]
    while ahead:
        path, file, code = ahead.pop()
        try:
            code, only_tests = shipped_part(blanked(sources[file]) if code is None else code)
            code, inner = in_place(code)
        except Unreadable as problem:
            raise Unreadable(f"{file}: {problem}") from None
        shipped[path] = code
        below = path + "::" if path else ""
        tests |= {below + name for name in only_tests}
        ahead += [(below + name, file, its) for name, its in inner.items()]
        for name in re.findall(r"\bmod\s+(\w+)\s*;", code):
            inside = below + name
            at = os.path.join(folder, *inside.split("::"))
            found = [it for it in (at + ".rt", at + "/mod.rt", at + ".rs") if it in sources]
            if len(found) != 1:
                raise Unreadable(f"{file}: `mod {name};` has {len(found)} files")
            ahead.append((inside, found[0], None))
    return shipped, tests


def named_after(code, at):
    """The name of the item whose attributes are at `at`."""
    match = re.compile(r"(?:\s|#\[[^\]]*\])*(?:[\w()]+\s+|\"\s*\"\s*)*?(?:fn|struct|enum|union|type|trait|impl|static|const)\b\s*(\w*)").match(code, at)
    if not match:
        raise Unreadable(f"line {code.count(chr(10), 0, at) + 1}: this program can't read what an attribute is on")
    return match[1] or "impl"


def named_before(code, at):
    names = re.findall(r"\bfn\s+(\w+)", code[:at])
    return names[-1] if names else "?"


def of_module(code, is_root):
    """The assumptions that a module's code shows: pairs of a kind and the name of a function."""
    for match in re.finditer(r"#(!?)\[\s*(\w+)[^\]]*\]", code):
        if match[2] not in PLAIN:
            inner = match[1] and is_root
            yield f"#{match[1]}[{match[2]}]", "the crate" if inner else named_after(code, match.end())
    for clause, nothing in ("total_if", "⊤"), ("panics_only_if", "⊥"):
        for match in re.finditer(rf"\b{clause}\s*\{{", code):
            end = closed(code, match.end() - 1)
            if code[match.end():end - 1].strip() != nothing:
                yield clause, named_before(code, match.start())
    for match in re.finditer(r'\bextern\s*(?:"\s*"\s*)?(?:fn\s+(\w+)|\{)', code):
        if match[1]:
            yield "foreign", match[1]
        else:
            block = code[match.end():closed(code, match.end() - 1)]
            yield from (("foreign", name) for name in re.findall(r"\b(?:fn|static)\s+(\w+)", block) or ["an empty block"])
    for match in re.finditer(r"\basm\s+fn\s+(\w+)", code):
        yield "asm fn", match[1]


def without_antt_comments(text):
    return re.sub(r"--[^\n]*", "", re.sub(r"\{-.*?-\}", "", text, flags=re.S))


def allowances(text, file):
    """The table of a crate's specs/Allows.antt: what each path may do."""
    text = without_antt_comments(text).split("allowances =", 1)
    if len(text) != 2:
        raise Unreadable(f"{file} defines no `allowances`")
    found = {}
    for path, word, calls in re.findall(r'\(\s*"([^"]*)"\s*,\s*(\w+)\s*(?:\[([^\]]*)\]\s*)?\)', text[1]):
        if word == "calls_named":
            found[path] = re.findall(r'"([^"]+)"', calls)
        elif word in ALLOCATOR_ONLY:
            found[path] = []
        elif word == "unrestricted":
            found[path] = ["any call"]
        else:
            raise Unreadable(f"{file}: this program does not know the allowance `{word}`")
    if len(found) != len(re.findall(r'\(\s*"', text[1])):
        raise Unreadable(f"{file}: this program can't read each line of `allowances`")
    return found


def name_of(facts):
    """What the register calls a crate: its package, or `@NAME` for one of another repository, a pinned can or a crate that rack builds, as a BUILD file does."""
    return f"@{facts['name']}" if facts["repository"] else facts["package"]


def folder_of(facts):
    """Where a crate's files are, as the paths of its rule have it."""
    return "/".join(part for part in ("external/" + facts["repository"] if facts["repository"] else "", facts["package"]) if part)


def of_crate(facts, sources):
    """Each assumption of a crate, with the names of what it is on."""
    crate = name_of(facts)
    found = collections.defaultdict(list)

    def add(module, kind, name):
        found[Assumption(crate, module, kind)].append(name)

    for axiom in facts["axioms"]:
        add("", f"axiom {axiom}", "its rule")
    if facts.get("links_foreign_code"):
        add("", "foreign", "its rule")
        return found, []
    if facts["foreign"]:
        add("", "foreign", "its rule")
    if not facts["proved"] or not facts["proves_on_build"]:
        add("", "unproved", "its rule")
    if not facts["logic"].endswith(CHECKED_LOGIC):
        add("", f"logic {facts['logic']}", "its rule")
    for module in facts["unproved"]:
        add(module.replace("-", "::"), "unproved", "its rule")

    own = {path: sources[path] for path in facts["files"]}
    shipped, tests = modules(facts["root"], own)
    marks = set(re.findall(r"#!\[\s*(\w+)\s*\]", shipped[""]))
    if "total" not in marks:
        add("", "not total", "the crate")
    if not marks & {"total", "never_panics"}:
        add("", "may panic", "the crate")
    for module, code in shipped.items():
        try:
            for kind, name in of_module(code, module == ""):
                add(module, kind, name)
        except Unreadable as problem:
            raise Unreadable(f"{crate}, `{module or 'its root'}`: {problem}") from None

    tables = [path for path in own if path == f"{folder_of(facts)}/specs/Allows.antt"]
    table = allowances(own[tables[0]], tables[0]) if tables else {}
    if "" not in table:
        add("", "any call", "the crate")
    for path, calls in table.items():
        parts = path.split("::")
        around = ["::".join(parts[:count]) for count in range(1, len(parts) + 1)]
        if any(it in tests for it in around):
            continue
        # A path is of a module, or of a function or an impl in one.
        inside = next((it for it in reversed([""] + around) if it in shipped))
        rest = path[len(inside):].removeprefix("::").split("::")[0]
        if rest and not rest.startswith("impl-") and not re.search(rf"\b(?:fn|struct|enum|trait)\s+{re.escape(rest)}\b", shipped[inside]):
            raise Unreadable(f"{tables[0]}: the crate has no `{path}`")
        for call in calls:
            add(path, call, "its functions")

    for path, text in own.items():
        if path.endswith(".antt"):
            for name in re.findall(r"^\s*(?:pub\s+)?axiom\s+(?:pub\s+)?(\S+)", without_antt_comments(text), re.M):
                add("", f"axiom {name}", path)
    return found, sorted(marks & {"total", "never_panics"})


def reasons(document):
    """The rows of the document's table: the assumptions that each is for, by crate and modules and kind, with its reason."""
    if document.count(f"\n{HEADING}\n") != 1:
        raise Unreadable(f"docs/trust-register.md needs one heading `{HEADING}`")
    section = document.split(f"\n{HEADING}\n")[1].split("\n## ")[0]
    lines = [line for line in section.splitlines() if line.startswith("|")][2:]
    rows = []
    for line in lines:
        cells = [cell.strip() for cell in line.strip().strip("|").split(" | ")]
        where = re.fullmatch(r"`([^`]+)`(?:: (.+))?", cells[0]) if len(cells) == 3 else None
        kinds = re.findall(r"`([^`]+)`", cells[1]) if where else []
        names = re.findall(r"`([^`]+)`", where[2]) if where and where[2] else [None]
        if not where or not kinds or not names:
            raise Unreadable(f"docs/trust-register.md: a row of `{HEADING}` is not `crate`: `module`, .. | `kind`, .. | reason: {line[:80]}")
        rows.append((where[1], names, kinds, cells[2]))
    return rows


def matched(assumptions, rows):
    """The reason of each assumption, and what is wrong with the rows."""
    given, problems = {}, []
    for crate, names, kinds, why in rows:
        for module in names:
            for kind in kinds:
                # A row for a whole crate is for each of its modules.
                fits = [it for it in assumptions if it.crate == crate and it.kind == kind and module in (None, it.module or "the root")]
                where = crate + (f": {module}" if module else "")
                if not why:
                    problems.append(f"{where}, `{kind}`: its row gives no reason")
                elif not fits:
                    problems.append(f"{where}, `{kind}`: docs/trust-register.md gives a reason for it, but nothing that ships has it")
                for it in fits:
                    if it in given:
                        problems.append(f"{where}, `{kind}`: two rows give its reason")
                    given[it] = why
    return given, problems


def said(it):
    return f"{it.crate}{'::' + it.module if it.module else ''}"


def written(crates, assumptions, given):
    """The register, as Markdown."""
    lines = [
        "# What the proofs of the crates that ship assume",
        "",
        "Written by tests/register/register.py from the crates' rules, sources and specs. The reasons are those of docs/trust-register.md.",
        "",
        "| Crate | Its claims |",
        "|---|---|",
    ]
    lines += [f"| `{crate}` | {', '.join(f'`#![{mark}]`' for mark in marks) or 'none'} |" for crate, marks in sorted(crates.items())]
    totals = collections.Counter()
    for it, names in assumptions.items():
        totals[it.kind] += len(names)
    lines += ["", "| Kind | Modules | Places |", "|---|---|---|"]
    lines += [f"| `{kind}` | {sum(it.kind == kind for it in assumptions)} | {count} |" for kind, count in sorted(totals.items())]
    lines += ["", "| Where | Kind | On | Reason |", "|---|---|---|---|"]
    for it, names in sorted(assumptions.items()):
        lines.append(f"| `{said(it)}` | `{it.kind}` | {len(names)}: {', '.join(names)} | {given.get(it) or '**none**'} |")
    return "\n".join(lines) + "\n"


def main():
    crates_file, document, folder = sys.argv[1:4]
    crates, assumptions = {}, {}
    with open(crates_file, encoding="utf-8") as file:
        facts = json.load(file)
    own = [it for it in facts if it["repository"] != RATTLE]
    if not own:
        raise Unreadable(f"{crates_file} has no crate but Rattle's")
    for it in own:
        sources = {}
        for path in it.get("files", []):
            if path.endswith((".rt", ".rs", ".antt")):
                with open(os.path.join(folder, path), encoding="utf-8") as file:
                    sources[path] = file.read()
        it["files"] = list(sources)
        found, marks = of_crate(it, sources)
        assumptions |= found
        if name_of(it) in crates:
            raise Unreadable(f"{crates_file} has two crates called {name_of(it)}")
        crates[name_of(it)] = marks
    with open(document, encoding="utf-8") as file:
        given, problems = matched(assumptions, reasons(file.read()))
    problems += [f"{said(it)}: `{it.kind}` ({', '.join(names[:5])}{', ..' if len(names) > 5 else ''}) has no reason in docs/trust-register.md"
                 for it, names in sorted(assumptions.items()) if it not in given]
    if len(sys.argv) > 4:
        with open(sys.argv[4], "w", encoding="utf-8") as file:
            file.write(written(crates, assumptions, given))
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    print(f"{len(crates)} crates ship, with {len(assumptions)} assumptions, {len(assumptions) - len(given)} of them without a reason")
    return 1 if problems else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Unreadable as problem:
        sys.exit(f"error: {problem}")
