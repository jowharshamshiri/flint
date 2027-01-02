"""Measures the pages of the table under "Limits" in crates/flint/docs/api-reference.md, and prints its rows.

    large_pages.py [--runs N] [--script FILE] FLINT [PAGE...]

`scripts/bazel run //tests/budgets:large_pages -- FLINT` runs it. Every page is made here, so that anyone can make it again; --script adds a page of one script from a file, such as
TypeScript's compiler. Without a PAGE it measures all. FLINT is the launcher of a runtime. Each page is loaded in a session of its own, whose
memory.peak is the most memory that all of its processes had together, as the kernel counts it: once the page has loaded, and once a picture of it
was taken. A row has the most of its runs, three unless --runs says so.
"""

import argparse
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from workloads import MIB, Flint, Server  # noqa: E402

HEAD = "<!doctype html><meta charset=utf-8><title>page</title>"


def shown(count):
    return HEAD + "<div>text</div>" * count


def hidden(count):
    """`count` nodes, elements with a text in each, within one element that is not displayed."""
    return HEAD + "<div hidden>" + "<b>text</b>" * (count // 2) + "</div>"


def styled(count):
    """Each element with a margin that no other has, under a root with 200 custom properties."""
    given = "".join(f"--property-{i}: {i}px; " for i in range(200))
    return HEAD + f"<style>:root {{ {given}}}</style>" + "".join(f"<div style='margin-left: {i / 64}px'>text</div>" for i in range(count))


DECLARATIONS = ["color: red", "margin-top: 1px", "margin-left: 2px", "width: 3px", "height: 4px", "top: 5px", "left: 6px", "right: 7px", "bottom: 8px",
                "opacity: 0.5", "z-index: 9", "font-size: 10px", "line-height: 11px", "text-indent: 12px", "min-width: 13px", "max-width: 14px", "min-height: 15px"]


def alike(count, declarations):
    """Rules that differ by their selector alone."""
    body = "; ".join(DECLARATIONS[:declarations])
    return HEAD + "<style>" + "".join(f".c{i} {{ {body} }}\n" for i in range(count)) + "</style><p>text</p>"


def differing(count):
    """Rules of five declarations, of whose values none is in another rule."""
    return HEAD + "<style>" + "".join(f".c{i} {{ width: {i}px; height: {i}.1px; top: {i}.2px; left: {i}.3px; margin-top: {i}.4px }}\n" for i in range(count)) + "</style><p>text</p>"


# Of each page: what its row says, its markup, and whether a picture of it is of interest.
PAGES = {
    "shown-5000": ("5,000 short `div` elements, shown", lambda: shown(5000), True),
    "shown-10000": ("10,000 shown", lambda: shown(10000), True),
    "shown-20000": ("20,000 shown", lambda: shown(20000), True),
    "shown-49990": ("49,990 shown, as many as a document may have with their texts", lambda: shown(49990), True),
    "hidden-99800": ("99,800 nodes within an element that is not displayed", lambda: hidden(99800), False),
    "styled-3200": ("3,200 shown, each with a style of its own and 200 custom properties that it inherits", lambda: styled(3200), True),
    "alike-58000": ("58,000 CSS rules that differ by their selectors alone, 17 declarations each", lambda: alike(58000, 17), False),
    "alike-100000": ("100,000 of those, 7 declarations each", lambda: alike(100000, 7), False),
    "differing-100000": ("100,000 that all differ, 5 declarations each", lambda: differing(100000), False),
}


def measure(launcher, files):
    """The session's most memory once the page has loaded and once it was drawn, and what it had at the end."""
    server = Server(files)
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, server.origin, folder, 60000)
        flint.ask("navigate", url=server.origin + "/")
        loaded = flint.memory()
        flint.ask("screenshot")
        drawn = flint.memory()
        flint.close()
    server.end()
    rest = sum(process["now"] for process in loaded["processes"].values())
    return loaded["peak"], drawn["peak"], rest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--script")
    parser.add_argument("flint")
    parser.add_argument("pages", nargs="*")
    given = parser.parse_args()
    unknown = set(given.pages) - set(PAGES)
    if unknown:
        parser.error(f"no such page: {', '.join(sorted(unknown))}")
    launcher = os.path.abspath(given.flint)

    def most(files):
        runs = [measure(launcher, files) for _ in range(given.runs)]
        return [round(max(run[i] for run in runs) / MIB) for i in range(3)]

    print("| Page | Memory of the session |\n|---|---|")
    for name, (words, make, has_picture) in PAGES.items():
        if given.pages and name not in given.pages:
            continue
        loaded, drawn, _ = most({"/": ("text/html", make().encode())})
        print(f"| {words} | {loaded} MiB{f', and {drawn} with a picture' if has_picture else ''} |", flush=True)
    if given.script:
        with open(given.script, "rb") as file:
            script = file.read()
        loaded, _, rest = most({"/": ("text/html", (HEAD + "<script src=/script.js></script>").encode()), "/script.js": ("text/javascript", script)})
        print(f"| One script of {len(script) / 1e6:.1f} MB | {loaded} MiB while it is compiled and runs, {rest} after |")


if __name__ == "__main__":
    main()
