"""The F05 profile's Test262 case manifest (docs/specification.md §14).

  manifest.py FEATURES DEPS_LOCK EXCLUSIONS MANIFEST           fails unless MANIFEST is exactly the manifest
  manifest.py --write FEATURES DEPS_LOCK EXCLUSIONS MANIFEST   writes it

FEATURES is the features.txt at the root of deps.lock's test262 snapshot. Every test file under the roots of
EXCLUSIONS is in the manifest, one line each, sorted by path: its path, then its cases (the modes Test262's
INTERPRETING.md runs it in), then "-"; or for a test out of the profile, "-" and the ids of every exclusion of
EXCLUSIONS that matches it.
A test matches an exclusion by one of its features, flags or includes, by a folder it is in, or by its own path.
EXCLUSIONS says under `adopted` which features that Test262 still calls proposed the editions of the contract have, each with where.
An exclusion that rests on what its tests say of themselves has that `line`: it is refused once one of them no longer has it.
"""

import json
import os
import re
import sys

FRONTMATTER = re.compile(r"/\*---\n(.*?)\n---\*/", re.DOTALL)
LIST_KEYS = ("features", "flags", "includes")


class ManifestError(Exception):
    pass


def frontmatter(path, text):
    """The features, flags and includes of a test's frontmatter, each a list."""
    found = FRONTMATTER.search(text)
    if found is None:
        raise ManifestError(f"{path}: no /*--- ---*/ frontmatter")
    fields = {key: [] for key in LIST_KEYS}
    lines = found.group(1).split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        key = line.split(":", 1)[0]
        if key not in LIST_KEYS or line.startswith((" ", "\t")):
            continue
        value = line.split(":", 1)[1].strip()
        if value.startswith("["):
            if not value.endswith("]"):
                raise ManifestError(f"{path}: {key} is an unterminated list")
            fields[key] = [item.strip() for item in value[1:-1].split(",") if item.strip()]
        elif value == "":
            while index < len(lines) and re.match(r"^\s+- ", lines[index]):
                fields[key].append(lines[index].split("- ", 1)[1].strip())
                index += 1
        else:
            raise ManifestError(f"{path}: {key} is neither a list nor a block list: {value}")
    for key in LIST_KEYS:
        for item in fields[key]:
            if not re.fullmatch(r"[A-Za-z0-9_.$\-/]+", item):
                raise ManifestError(f"{path}: {key} holds {item!r}, which is not a plain name")
    return fields


def cases(flags):
    """The modes a test runs in (INTERPRETING.md): a module, raw source, or strict and non-strict code."""
    if "module" in flags:
        return ["module"]
    if "raw" in flags:
        return ["raw"]
    if "onlyStrict" in flags:
        return ["strict"]
    if "noStrict" in flags:
        return ["sloppy"]
    return ["sloppy", "strict"]


def features_txt(test262):
    """The proposed and the other features of Test262's features.txt."""
    proposed, standard = set(), set()
    section = None
    with open(os.path.join(test262, "features.txt"), encoding="utf-8") as listing:
        for line in listing:
            line = line.rstrip("\n")
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            name = line.split("#", 1)[0].strip()
            if not name:
                continue
            if section is None:
                raise ManifestError(f"features.txt names {name} before any section")
            (proposed if section == "Proposed language features" else standard).add(name)
    return proposed, standard


def load_exclusions(path, test262):
    with open(path, encoding="utf-8") as source:
        catalogue = json.load(source)
    proposed, standard = features_txt(test262)
    known = proposed | standard
    ids = set()
    for exclusion in catalogue["exclusions"]:
        for field in ("id", "contract", "reason", "features", "flags", "includes", "paths", "tests"):
            if field not in exclusion:
                raise ManifestError(f"exclusion {exclusion.get('id')}: no {field}")
        if exclusion["id"] in ids:
            raise ManifestError(f"exclusion {exclusion['id']} is named twice")
        ids.add(exclusion["id"])
        for feature in exclusion["features"]:
            if feature not in known:
                raise ManifestError(f"exclusion {exclusion['id']}: features.txt has no feature {feature}")
        for include in exclusion["includes"]:
            if not os.path.isfile(os.path.join(test262, "harness", include)):
                raise ManifestError(f"exclusion {exclusion['id']}: harness/ has no {include}")
        for prefix in exclusion["paths"]:
            if not prefix.endswith("/") or not os.path.isdir(os.path.join(test262, prefix)):
                raise ManifestError(f"exclusion {exclusion['id']}: {prefix} is not a folder of the snapshot")
        for test in exclusion["tests"]:
            if not os.path.isfile(os.path.join(test262, test)):
                raise ManifestError(f"exclusion {exclusion['id']}: the snapshot has no test {test}")
            if "line" in exclusion:
                with open(os.path.join(test262, test), encoding="utf-8") as source:
                    if exclusion["line"] not in source.read().split("\n"):
                        raise ManifestError(f"exclusion {exclusion['id']}: {test} no longer has the line {exclusion['line']!r}, on which it rests")
    excluded = {feature for exclusion in catalogue["exclusions"] for feature in exclusion["features"]}
    for feature in catalogue["adopted"]:
        if feature not in proposed or feature in excluded:
            raise ManifestError(f"{feature} is adopted, but Test262 does not propose it or an exclusion names it")
    unexcluded = sorted(proposed - excluded - set(catalogue["adopted"]))
    if unexcluded:
        raise ManifestError(f"Test262 proposes features that no exclusion names: {', '.join(unexcluded)}")
    for root in catalogue["roots"]:
        if not os.path.isdir(os.path.join(test262, root)):
            raise ManifestError(f"the snapshot has no root {root}")
    return catalogue


def test_files(test262, roots):
    for root in roots:
        for folder, subfolders, files in os.walk(os.path.join(test262, root)):
            subfolders.sort()
            for name in files:
                if name.endswith(".js") and not name.endswith("_FIXTURE.js"):
                    yield os.path.relpath(os.path.join(folder, name), test262).replace(os.sep, "/")


def manifest(test262, deps_lock, exclusions_path):
    with open(deps_lock, encoding="utf-8") as source:
        entries = [entry for entry in json.load(source)["entries"] if entry["name"] == "test262"]
    if len(entries) != 1:
        raise ManifestError("deps.lock has no single entry named test262")
    catalogue = load_exclusions(exclusions_path, test262)
    lines = [
        "# The F05 profile's Test262 cases (docs/specification.md §14), generated by manifest.py from",
        f"# test262 {entries[0]['commit']} (tree {entries[0]['tree']}) and exclusions.json.",
        "# Derived from Test262 (BSD-3-Clause): licenses/test262.txt.",
        "# path<TAB>cases<TAB>exclusions: a test in the profile has its cases and -, one out of it - and its exclusions.",
    ]
    for path in sorted(test_files(test262, catalogue["roots"])):
        with open(os.path.join(test262, path), encoding="utf-8") as source:
            fields = frontmatter(path, source.read())
        matched = [
            exclusion["id"]
            for exclusion in catalogue["exclusions"]
            if set(fields["features"]) & set(exclusion["features"])
            or set(fields["flags"]) & set(exclusion["flags"])
            or set(fields["includes"]) & set(exclusion["includes"])
            or any(path.startswith(prefix) for prefix in exclusion["paths"])
            or path in exclusion["tests"]
        ]
        if matched:
            lines.append(f"{path}\t-\t{','.join(matched)}")
        else:
            lines.append(f"{path}\t{','.join(cases(fields['flags']))}\t-")
    return "\n".join(lines) + "\n"


def main(arguments):
    write = arguments[:1] == ["--write"]
    if write:
        arguments = arguments[1:]
    if len(arguments) != 4 or os.path.basename(arguments[0]) != "features.txt":
        raise ManifestError("usage: manifest.py [--write] FEATURES DEPS_LOCK EXCLUSIONS MANIFEST")
    features, deps_lock, exclusions_path, output = arguments
    test262 = os.path.dirname(os.path.abspath(features))
    text = manifest(test262, deps_lock, exclusions_path)
    if write:
        with open(output, "w", encoding="utf-8", newline="\n") as target:
            target.write(text)
        return
    with open(output, encoding="utf-8") as source:
        frozen = source.read()
    if frozen != text:
        frozen_lines, lines = frozen.splitlines(), text.splitlines()
        differing = next(
            (i for i, pair in enumerate(zip(frozen_lines, lines)) if pair[0] != pair[1]),
            min(len(frozen_lines), len(lines)),
        )
        raise ManifestError(
            f"{output} is not the manifest of the snapshot: line {differing + 1} differs "
            f"(frozen {frozen_lines[differing] if differing < len(frozen_lines) else 'end'!r}, "
            f"generated {lines[differing] if differing < len(lines) else 'end'!r})"
        )


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except ManifestError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(1)
