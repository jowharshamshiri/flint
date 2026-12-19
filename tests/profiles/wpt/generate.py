"""Freezes the WPT cases of HTML parsing and DOM core, with the reason for each exclusion (docs/specification.md
§14, F03, F04).

    generate.py WPT RULES OUT            writes the manifest to OUT
    generate.py --check WPT RULES FILE   fails unless FILE is the manifest it would write

WPT is the root of deps.lock's WPT snapshot (the folder that holds tools/, dom/, html/ and the rest). RULES is
html-dom.rules.json: the folders in scope, the named exclusions with the contract text each maps to, and the
rules that apply them. WPT's own manifest code (tools/manifest/sourcefile.py) says which files are tests, their
types and their ids, so a case here is a case as WPT's runner names it.

Each case is included or excluded. An excluded case names the first rule whose `id` pattern matches its id. An
included case lists under `partial` each exclusion whose `content` pattern its source matches: the subtests that
reach for those features are out of profile, reported apart and never counted as passes (§14). An included case
says where it runs: `html-tree` for the html5lib tree-construction cases that need no script to run, which the html
crate's data runner checks, and `page` for everything that needs WPT's testharness.js in a page.

The html5lib wrapper pages (html/syntax/parsing/html5lib_*.html) run one subtest per entry of a .dat file;
those subtests are listed by name, as resources/test.js names them, so the manifest is case-level for them.
"""

import json
import os
import re
import sys

WRAPPER = re.compile(r"^/html/syntax/parsing/html5lib_(url|write|write_single)\.html\?file=([A-Za-z0-9_-]+)$")

# JavaScript's String.prototype.trim: WhiteSpace and LineTerminator.
JS_SPACE = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a" \
    "\u2028\u2029\u202f\u205f\u3000\ufeff"


def fail(message):
    sys.stderr.write("generate.py: " + message + "\n")
    sys.exit(1)


def load_wpt_manifest_code(wpt):
    sys.dont_write_bytecode = True
    tools = os.path.join(wpt, "tools")
    for path in [tools, os.path.join(tools, "third_party", "html5lib"), os.path.join(tools, "third_party", "six"),
                 os.path.join(tools, "third_party", "webencodings"), os.path.join(tools, "third_party", "atomicwrites"),
                 wpt]:
        sys.path.insert(0, path)
    from manifest import sourcefile
    return sourcefile


def fetch_text(data):
    """What fetch(...).text() gives for the bytes: UTF-8 decoded with replacement, a leading BOM dropped."""
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return data.decode("utf-8", "replace")


def parse_dat(text):
    """resources/test.js's parseDat, step by step."""
    if text.endswith("\n"):
        text = text[:-1]
    file_lines = text.split("\n")
    cases = []
    data = None
    key = None

    def heading_of(line):
        if not line.startswith("#"):
            return None
        heading = line[1:].strip(JS_SPACE)
        return heading or None

    def normalise(obj):
        return {k: (v[:-1] if v.endswith("\n") else v) for k, v in obj.items()}

    for i, raw in enumerate(file_lines):
        line = raw + ("" if i == len(file_lines) - 1 else "\n")
        heading = heading_of(line)
        if heading:
            if data is not None and (heading == "description" or (heading == "data" and key != "description")):
                if key is not None and len(data[key]) > 0:
                    data[key] = data[key][:-1]
                cases.append(normalise(data))
                data = None
            if data is None:
                data = {}
            key = heading
            data[key] = ""
        elif key is not None:
            data[key] += line
    if data is not None:
        cases.append(normalise(data))
    return [{
        "description": c.get("description"),
        "data": c.get("data", ""),
        "document": c.get("document", ""),
        "fragment": c.get("document-fragment"),
        "script_off": "script-off" in c,
    } for c in cases]


def escape_for_name(text):
    def one(ch):
        code = ord(ch)
        if code == 0x0A:
            return "\\n"
        if code == 0x0D:
            return "\\r"
        if code == 0x09:
            return "\\t"
        return "\\x%02x" % code
    return re.sub(r"[\x00-\x1f]", lambda m: one(m.group(0)), text)


def html5lib_subtests(wpt, run_type, name):
    """The subtest names resources/test.js gives the entries of resources/NAME.dat under RUN_TYPE."""
    path = os.path.join(wpt, "html", "syntax", "parsing", "resources", name + ".dat")
    with open(path, "rb") as f:
        cases = [c for c in parse_dat(fetch_text(f.read())) if not c["script_off"]]
    names = []
    seen = set()
    for c in cases:
        if c["fragment"] is not None and run_type != "url":
            continue
        if c["fragment"] is not None:
            base = "%s (innerHTML in %s)" % (escape_for_name(c["data"]), c["fragment"])
        else:
            base = escape_for_name(c["data"])
        subtest = "%s: %s" % (base, escape_for_name(c["description"])) if c["description"] else base
        if subtest in seen:
            fail("duplicate test in %s.dat: %r" % (name, subtest))
        seen.add(subtest)
        names.append(subtest)
    if not names:
        fail("%s.dat has no tests for run_type=%s" % (name, run_type))
    return names


def scope_files(wpt, scope):
    files = []
    for prefix in scope:
        # A prefix ending in / is a folder; any other names files in its parent folder by their start.
        base = os.path.join(wpt, prefix if prefix.endswith("/") else os.path.dirname(prefix))
        if not os.path.isdir(base):
            fail("scope %s: no folder %s in the snapshot" % (prefix, base))
        for root, dirs, names in os.walk(base):
            dirs.sort()
            for n in sorted(names):
                rel = os.path.relpath(os.path.join(root, n), wpt).replace(os.sep, "/")
                if rel.startswith(prefix):
                    files.append(rel)
    return sorted(set(files))


def generate(wpt, rules):
    sourcefile = load_wpt_manifest_code(wpt)
    id_rules = [(re.compile(r["id"]), r["exclusion"]) for r in rules["rules"]]
    content_rules = [(re.compile(r["pattern"]), r["exclusion"]) for r in rules["content"]]
    for _, name in id_rules + content_rules:
        if name not in rules["exclusions"]:
            fail("a rule names exclusion %r, which is not defined" % name)

    cases = []
    for rel in scope_files(wpt, rules["scope"]):
        source = sourcefile.SourceFile(wpt, rel, "/")
        item_type, items = source.manifest_items()
        if item_type == "support":
            continue
        with open(os.path.join(wpt, rel), "rb") as f:
            text = f.read().decode("utf-8", "replace")
        for item in sorted(items, key=lambda i: i.id):
            case = {"id": item.id, "type": item_type}
            exclusion = next((name for pattern, name in id_rules if pattern.search(item.id)), None)
            wrapper = WRAPPER.match(item.id)
            if exclusion is not None:
                case["status"] = "excluded"
                case["exclusion"] = exclusion
            else:
                case["status"] = "included"
                partial = sorted({name for pattern, name in content_rules if pattern.search(text)})
                if wrapper is not None:
                    # The wrapper's own harness (test.js) is what reaches for iframes and blob URLs; the .dat
                    # data it runs is plain markup.
                    partial = []
                if partial:
                    case["partial"] = partial
                case["run"] = "html-tree" if wrapper is not None and not wrapper.group(2).startswith("scripted_") \
                    else "page"
            if wrapper is not None:
                case["subtests"] = html5lib_subtests(wpt, wrapper.group(1), wrapper.group(2))
            cases.append(case)

    counts = {"cases": len(cases), "included": 0, "excluded": 0, "run_html-tree": 0, "run_page": 0,
              "html5lib_subtests_html-tree": 0}
    by_exclusion = {name: 0 for name in rules["exclusions"]}
    for case in cases:
        counts[case["status"]] += 1
        if case["status"] == "excluded":
            by_exclusion[case["exclusion"]] += 1
        else:
            counts["run_" + case["run"]] += 1
            if case["run"] == "html-tree":
                counts["html5lib_subtests_html-tree"] += len(case["subtests"])
    return {
        "profile": rules["profile"],
        "suite": rules["suite"],
        "commit": rules["commit"],
        "generated_by": "tests/profiles/wpt/generate.py from tests/profiles/wpt/html-dom.rules.json",
        "scope": rules["scope"],
        "exclusions": rules["exclusions"],
        "counts": counts,
        "excluded_by": by_exclusion,
        "cases": cases,
    }


def render(manifest):
    return json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def main(argv):
    check = argv[:1] == ["--check"]
    args = argv[1:] if check else argv
    if len(args) != 3:
        fail("usage: generate.py [--check] WPT RULES OUT")
    wpt, rules_path, out = args
    with open(rules_path, encoding="utf-8") as f:
        rules = json.load(f)
    text = render(generate(wpt, rules))
    if check:
        with open(out, encoding="utf-8") as f:
            frozen = f.read()
        if frozen != text:
            fail("%s is not what the snapshot and %s give; regenerate it with generate.py" % (out, rules_path))
        return
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    main(sys.argv[1:])
