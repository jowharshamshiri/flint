"""Checks that the build's copy of WPT has every file of WPT that an included case names.

    snapshot_files.py LISTING MANIFEST...

LISTING has the path of each file of deps.lock's snapshot, a line each; the copy lies beside it, with the members that
bazel/locked.bzl keeps. Each MANIFEST is a frozen manifest beside this file. A case's files are its own page and, from one to the
next, each page, script and style sheet that is named: in an attribute, a url(), an import, or a string that is a path. A name that the
snapshot has no file for is the case's own doing, such as an image that must not load, and is passed over. A page whose helper is
missing runs without it and may still pass, so no gate would show it.
"""

import json
import os
import posixpath
import re
import sys

COMMENT = re.compile(rb"<!--.*?-->|/\*.*?\*/", re.S)
NAME = re.compile(rb"""["'`(=\s]((?:\.{0,2}/)?[\w@.\-/]+\.(?:html?|xht|xhtml|js|mjs|css|png|jpe?g|gif|webp|svg|[ot]tf|woff2?|py|json|txt))(?=["'`)\s?#>])""")
META = re.compile(rb"^// META: script=(\S+)", re.M)
READ = (".html", ".htm", ".js", ".mjs", ".css", ".svg")


def page_of(case_id):
    """The file that the server makes the case's page of."""
    path = re.split(r"[?#]", case_id)[0]
    return re.sub(r"\.(any|window|worker)(\.\w+)?\.html$", r".\1.js", path)


def names_in(root, path):
    """The paths that a file names, as they resolve in the snapshot."""
    with open(root + path, "rb") as source:
        text = source.read()
    found = META.findall(text) + NAME.findall(COMMENT.sub(b" ", text))
    return {posixpath.normpath(posixpath.join(posixpath.dirname(path), name.decode("ascii", "replace"))) for name in found}


def missing_files(root, listing, cases):
    """Each file that the snapshot has and the copy lacks, with the first case that names it."""
    named, missing = {}, {}
    for case in cases:
        waiting, seen = [page_of(case)], set()
        while waiting:
            path = waiting.pop()
            if path in seen:
                continue
            seen.add(path)
            if not os.path.isfile(root + path):
                if path in listing:
                    missing.setdefault(path, case)
                continue
            if path.endswith(READ):
                if path not in named:
                    named[path] = {name for name in names_in(root, path) if name in listing}
                waiting += named[path]
    return missing


def main(argv):
    listing_path, *manifests = argv
    root = os.path.join(os.path.dirname(os.path.abspath(listing_path)), "wpt")
    with open(listing_path, encoding="utf-8") as source:
        listing = {"/" + line.rstrip("\n").split("/", 1)[1] for line in source if "/" in line}
    if "/resources/testharness.js" not in listing:
        sys.exit("snapshot_files.py: the listing is not of WPT")
    cases = []
    for path in manifests:
        with open(path, encoding="utf-8") as source:
            cases += [case["id"] for case in json.load(source)["cases"] if case["status"] == "included"]
    missing = missing_files(root, listing, sorted(set(cases)))
    for path, case in sorted(missing.items()):
        print(f"bazel/locked.bzl keeps no {path}, which {case} names")
    if missing:
        sys.exit(1)
    print(f"the copy has every file that {len(set(cases))} included cases name")


if __name__ == "__main__":
    main(sys.argv[1:])
