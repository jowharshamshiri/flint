"""Freezes a profile of WPT cases, with the reason for each exclusion and the gate that runs each included case
(docs/specification.md §14).

    generate.py WPT RULES OUT            writes the manifest to OUT
    generate.py --check WPT RULES FILE   fails unless FILE is the manifest it would write

WPT is the root of deps.lock's WPT snapshot (the folder that holds tools/, dom/, html/, css/ and the rest). RULES
is a profile's rules file (html-dom.rules.json, css.rules.json): the folders in scope, the gates, the named
exclusions with the contract text each maps to, and the rules that apply them. WPT's own manifest code
(tools/manifest/sourcefile.py) says which files are tests, their types and their ids, so a case here is a case as
WPT's runner names it.

Each case is included or excluded. An excluded case names the first rule whose `id` and `type` patterns match its
id and type. An included case lists under `partial` each exclusion whose `content` pattern its source matches:
the subtests that reach for those features are out of profile, reported apart and never counted as passes (§14).

An included case runs at the first of the rules file's `gates` that takes it:

- runner `html5lib`: the html5lib tree-construction cases (html/syntax/parsing/html5lib_url.html, but the
  scripted_*.dat files), which need no script to run; the html crate's data runner checks them. Every html5lib
  wrapper page lists its subtests by name, as resources/test.js names them.
- runner `css-helpers`: a testharness page whose only scripts are WPT's harness, css/support/parsing-testcommon.js
  or computed-testcommon.js, and literal calls of their test functions; the css crate's data runner checks each
  call as the helper does. Such a page lists its subtests, one per call, named as the helper names its test; a
  subtest whose arguments match a `subtests` pattern names that exclusion, and is out of profile.
- `types` (with `without`, `without_pattern`, `with` and `id`): a case of one of those types, none of whose pages
  contains any of the `without` texts or matches any of the `without_pattern` patterns, one of whose pages matches
  one of the `with` patterns if the gate gives them, and whose id matches the `id` pattern. A case's pages are its
  own and, for a reftest, every reference it is compared with, followed through references' own references as
  WPT's runner follows them. A gate with `with` patterns routes the cases that use a feature to the area that owns
  it, ahead of a gate that takes them by folder.
- a gate with no condition takes every case left.

A reftest or crashtest, which has no subtests, is excluded by its first `content` exclusion, unless that exclusion
is one of the rules file's `script_apis`: an absent script API that a page merely touches does not decide it.

A rule excludes a case when each pattern it gives matches: `id` the case's id, `type` its type, `reference` the
URL of one of its references, `source` the text of one of its pages, `linked` a rule (its selector and block) of a
style sheet of the snapshot that one of its pages links and that can apply there: the page has every class, id and
element that one of the rule's selectors names. A rule with `declares` instead excludes a
case one of whose pages declares a CSS property that the list it names (css-properties.json, the css crate's
longhands, shorthands and aliases) does not hold, in a style attribute, a <style> element or a style sheet of the
snapshot that a page links; the rule's `in_profile` list names properties the profile's features name that the
css crate does not support yet, which do not exclude. A declaration of a property in the rule's `about_only` list, or of a vendor-prefixed
one, excludes the case only when the case is about that property: its id or one of its pages' help links names
it. Such declarations are often there only to switch something off, and are harmlessly ignored.

A rule with `values` excludes a case one of whose pages' declarations uses a value outside the css crate: a
function the rule's `functions` list names, a dimension whose unit is in the rule's `units` list (CSS Values'
units) but not among the units the list it names (css-properties.json) holds, or a keyword that the rule's
`keywords` lists for the declared property but that the list's keywords for that property (those the css crate's
grammar parses) do not hold.

A rule with `superseded`, `default_font_metrics`, `linguistic_analysis`, `bundled_font_coverage`, `ua_defined` or
`outside_profile` excludes the one case it names; docs/conformance.md says when each may.
"""

import hashlib
import json
import os
import re
import sys

# The single-case rule kinds, each with the fields that say why its case is excluded, besides the case and its
# case_sha256: bundled_font_coverage, a case that needs glyphs of a script the bundled fonts do not cover (the script,
# and the metric the case assumes); ua_defined, a case that rests on what the frozen standard leaves to the UA (the
# sections, their text and what the case relies on); outside_profile, a case that needs a feature outside the
# profile which no declaration of it names (what it needs).
SINGLE_CASE = {
    "bundled_font_coverage": {"script", "assumes"},
    "ua_defined": {"sections", "quote", "relies_on"},
    "outside_profile": {"needs"},
}

WRAPPER = re.compile(r"^/html/syntax/parsing/html5lib_(url|write|write_single)\.html\?file=([A-Za-z0-9_-]+)$")

# JavaScript's String.prototype.trim: WhiteSpace and LineTerminator.
JS_SPACE = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a" \
    "\u2028\u2029\u202f\u205f\u3000\ufeff"

# The test functions of css/support/parsing-testcommon.js and computed-testcommon.js that the css data runner
# checks, with the number of arguments each takes at most.
CSS_HELPERS = {
    "test_valid_selector": 2,
    "test_invalid_selector": 1,
    "test_valid_forgiving_selector": 2,
    "test_valid_value": 3,
    "test_invalid_value": 2,
    "test_valid_rule": 2,
    "test_invalid_rule": 1,
    "test_computed_value": 4,
}
CSS_HELPER_SCRIPTS = {
    "/resources/testharness.js",
    "/resources/testharnessreport.js",
    "/css/support/parsing-testcommon.js",
    "/css/support/computed-testcommon.js",
}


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


class NotLiteral(Exception):
    """A script that is not only literal calls of the CSS helpers."""


def js_string(src, i):
    """The JavaScript string literal at src[i] (quoted by ', " or a ` with no substitution): its value, as UTF-16
    code units joined back into a str (a surrogate pair becomes its code point), and where it ends."""
    quote = src[i]
    i += 1
    units = []
    simple = {"n": 0x0A, "t": 0x09, "r": 0x0D, "b": 0x08, "f": 0x0C, "v": 0x0B}
    while True:
        if i >= len(src):
            raise NotLiteral("unterminated string")
        c = src[i]
        if c == quote:
            i += 1
            break
        if c in "\r\n" and quote != "`":
            raise NotLiteral("newline in a string")
        if quote == "`" and src.startswith("${", i):
            raise NotLiteral("template substitution")
        if c != "\\":
            units.extend(utf16(c))
            i += 1
            continue
        i += 1
        if i >= len(src):
            raise NotLiteral("unterminated escape")
        c = src[i]
        if c in simple:
            units.append(simple[c])
            i += 1
        elif c == "0" and not (i + 1 < len(src) and src[i + 1].isdigit()):
            units.append(0)
            i += 1
        elif c == "x":
            units.append(int(hex_digits(src, i + 1, 2), 16))
            i += 3
        elif c == "u" and src.startswith("{", i + 1):
            end = src.find("}", i + 2)
            if end < 0:
                raise NotLiteral("bad \\u{} escape")
            units.extend(utf16(chr(int(hex_digits(src, i + 2, end - i - 2), 16))))
            i = end + 1
        elif c == "u":
            units.append(int(hex_digits(src, i + 1, 4), 16))
            i += 5
        elif c == "\r" and src.startswith("\r\n", i):
            i += 2
        elif c in "\n\r\u2028\u2029":
            i += 1
        elif c.isdigit():
            raise NotLiteral("legacy octal escape")
        else:
            units.extend(utf16(c))
            i += 1
    return from_utf16(units), i


def hex_digits(src, i, n):
    digits = src[i:i + n]
    if n == 0 or len(digits) != n or any(d not in "0123456789abcdefABCDEF" for d in digits):
        raise NotLiteral("bad hex escape")
    return digits


def utf16(ch):
    code = ord(ch)
    if code < 0x10000:
        return [code]
    code -= 0x10000
    return [0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)]


def from_utf16(units):
    out = []
    i = 0
    while i < len(units):
        u = units[i]
        if 0xD800 <= u <= 0xDBFF and i + 1 < len(units) and 0xDC00 <= units[i + 1] <= 0xDFFF:
            out.append(chr(0x10000 + ((u - 0xD800) << 10) + (units[i + 1] - 0xDC00)))
            i += 2
        else:
            out.append(chr(u))
            i += 1
    return "".join(out)


IDENT = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")


def js_space(src, i):
    while i < len(src):
        if src[i] in JS_SPACE:
            i += 1
        elif src.startswith("//", i):
            end = src.find("\n", i)
            i = len(src) if end < 0 else end + 1
        elif src.startswith("/*", i):
            end = src.find("*/", i + 2)
            if end < 0:
                raise NotLiteral("unterminated comment")
            i = end + 2
        else:
            break
    return i


def js_value(src, i):
    """A string literal or an array literal of string literals."""
    i = js_space(src, i)
    if i < len(src) and src[i] in "'\"`":
        return js_string(src, i)
    if i < len(src) and src[i] == "[":
        items = []
        i = js_space(src, i + 1)
        while i < len(src) and src[i] != "]":
            value, i = js_value(src, i)
            items.append(value)
            i = js_space(src, i)
            if i < len(src) and src[i] == ",":
                i = js_space(src, i + 1)
            elif i >= len(src) or src[i] != "]":
                raise NotLiteral("bad array literal")
        if i >= len(src):
            raise NotLiteral("unterminated array literal")
        return items, i + 1
    raise NotLiteral("an argument that is not a string or an array of strings")


def css_helper_calls(src):
    """The calls of a script that is a sequence of `helper(literal, ...);` statements, after an optional 'use
    strict' directive: [(helper, [argument, ...])]."""
    calls = []
    i = js_space(src, 0)
    for directive in ("'use strict'", '"use strict"'):
        if src.startswith(directive, i):
            i = js_space(src, i + len(directive))
            if src.startswith(";", i):
                i += 1
    while True:
        i = js_space(src, i)
        if i >= len(src):
            return calls
        match = IDENT.match(src, i)
        if match is None or match.group(0) not in CSS_HELPERS:
            raise NotLiteral("a statement other than a helper call")
        name = match.group(0)
        i = js_space(src, match.end())
        if not src.startswith("(", i):
            raise NotLiteral("a helper named without a call")
        args = []
        i = js_space(src, i + 1)
        while i < len(src) and src[i] != ")":
            value, i = js_value(src, i)
            args.append(value)
            i = js_space(src, i)
            if i < len(src) and src[i] == ",":
                i = js_space(src, i + 1)
            elif i >= len(src) or src[i] != ")":
                raise NotLiteral("bad argument list")
        if i >= len(src):
            raise NotLiteral("unterminated call")
        if not 1 <= len(args) <= CSS_HELPERS[name]:
            raise NotLiteral("%s with %d arguments" % (name, len(args)))
        i = js_space(src, i + 1)
        if src.startswith(";", i):
            i += 1
        calls.append((name, args))


def css_helper_page(path, text):
    """The helper calls of the page at PATH (its URL path) whose only scripts are the harness, the helpers and
    literal calls of them, in document order; None for any other page."""
    import html5lib
    import posixpath
    document = html5lib.parse(text, treebuilder="etree", namespaceHTMLElements=False)
    calls = []
    for element in document.iter():
        if not isinstance(element.tag, str):
            continue
        if any(name.lower().startswith("on") for name in element.attrib):
            return None
        if element.tag != "script":
            continue
        src = element.get("src")
        if src is not None:
            if not src.startswith("/"):
                src = posixpath.normpath(posixpath.join(posixpath.dirname(path), src))
            if src not in CSS_HELPER_SCRIPTS:
                return None
            continue
        try:
            calls.extend(css_helper_calls(element.text or ""))
        except NotLiteral:
            return None
    return calls or None


def js_json(text):
    """JSON.stringify of a string."""
    out = ['"']
    for ch in text:
        code = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch in "\b\f\n\r\t":
            out.append({"\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t"}[ch])
        elif code < 0x20 or 0xD800 <= code <= 0xDFFF:
            out.append("\\u%04x" % code)
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def css_subtest_name(helper, args):
    """The name the helper gives its test."""
    if helper in ("test_valid_selector", "test_valid_forgiving_selector"):
        return js_json(args[0]) + " should be a valid selector"
    if helper == "test_invalid_selector":
        return js_json(args[0]) + " should be an invalid selector"
    if helper == "test_valid_value":
        return "e.style['" + args[0] + "'] = " + js_json(args[1]) + " should set the property value"
    if helper == "test_invalid_value":
        return "e.style['" + args[0] + "'] = " + js_json(args[1]) + " should not set the property value"
    if helper == "test_valid_rule":
        return args[0] + " should be a valid rule"
    if helper == "test_invalid_rule":
        return args[0] + " should be an invalid rule"
    if helper == "test_computed_value":
        extra = args[3] if len(args) > 3 and args[3] else ""
        return "Property %s value '%s'%s" % (args[0], args[1], " " + extra if extra else "")
    fail("no name for helper " + helper)


def css_subtests(case_id, calls, subtest_rules):
    subtests = []
    seen = set()
    for helper, args in calls:
        for a in args:
            if not isinstance(a, str) and helper not in ("test_valid_selector", "test_valid_forgiving_selector",
                                                         "test_valid_value", "test_valid_rule",
                                                         "test_computed_value"):
                fail("%s: %s takes no array" % (case_id, helper))
        if not isinstance(args[0], str) or (helper.endswith("_value") and not isinstance(args[1], str)):
            fail("%s: %s with an array where it needs a string" % (case_id, helper))
        name = css_subtest_name(helper, args)
        if name in seen:
            fail("%s: duplicate subtest %r" % (case_id, name))
        seen.add(name)
        subtest = {"name": name}
        text = json.dumps(args, ensure_ascii=False)
        exclusion = next((n for pattern, n in subtest_rules if pattern.search(text)), None)
        if exclusion is not None:
            subtest["exclusion"] = exclusion
        subtests.append(subtest)
    return subtests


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


def case_pages(wpt, sourcefile, rel, text):
    """The case's pages: its own path and text, then each reference WPT's runner compares it with, references'
    own references included, in the order they are reached. about:blank is an empty page; any other reference
    that is not in the snapshot is an error."""
    pages = [("/" + rel, text)]
    seen = {"/" + rel}
    queue = [rel]
    while queue:
        current = queue.pop(0)
        for url, _ in sourcefile.SourceFile(wpt, current, "/").references:
            path = url.split("?")[0].split("#")[0]
            if path in seen:
                continue
            seen.add(path)
            if path == "about:blank":
                pages.append((path, ""))
                continue
            file = os.path.join(wpt, path.lstrip("/"))
            if not os.path.isfile(file):
                fail("%s: reference %s is not in the snapshot" % (rel, url))
            with open(file, "rb") as f:
                pages.append((path, f.read().decode("utf-8", "replace")))
            queue.append(path.lstrip("/"))
    return pages


STYLE_ATTRIBUTE = re.compile(r"""\sstyle\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
STYLE_ELEMENT = re.compile(r"<style[^>]*>(.*?)</style>", re.I | re.S)
LINKED_SHEET = re.compile(r"""<link\b[^>]*\brel\s*=\s*["']?stylesheet["']?[^>]*>""", re.I)
HREF = re.compile(r"""\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", re.I)
HELP = re.compile(r"""<link\b[^>]*\brel\s*=\s*["']?help["']?[^>]*>""", re.I)
# At-rules whose blocks hold descriptors (CSS Fonts 4, CSS Paged Media 3, CSS Counter Styles 3, CSS Properties and
# Values API 1): their names are not properties.
DESCRIPTOR_RULE = re.compile(r"^@(font-face|page|counter-style|property|font-feature-values|font-palette-values|view-transition|position-try)\b")
DECLARATION = re.compile(r"^\s*(-?[a-zA-Z][a-zA-Z0-9-]*)\s*:")


def declared(wpt, path, text):
    """The property names that a page's CSS declares: in its style attributes, its <style> elements and the
    snapshot's style sheets it links, inside rule blocks only (not in selectors or @supports conditions)."""
    return {name for name, _ in declarations(wpt, path, text)}


def linked_sheets(wpt, path, text):
    """The texts of the snapshot's style sheets that a page links."""
    sheets = []
    for link in LINKED_SHEET.finditer(text):
        h = HREF.search(link.group(0))
        if h is None:
            continue
        href = next(g for g in h.groups() if g is not None)
        if "//" in href or href.startswith("data:"):
            continue
        import posixpath
        target = href if href.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(path), href))
        file = os.path.join(wpt, target.lstrip("/").split("?")[0])
        if os.path.isfile(file):
            with open(file, "rb") as f:
                sheets.append(f.read().decode("utf-8", "replace"))
    return sheets


CLASS_ATTRIBUTE = re.compile(r"""\sclass\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>"']+))""", re.I)
ID_ATTRIBUTE = re.compile(r"""\sid\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>"']+))""", re.I)
ELEMENT = re.compile(r"<([a-zA-Z][a-zA-Z0-9-]*)")
# What a selector names: a class, an id, or an element type; attribute selectors and pseudo-classes and -elements,
# with their arguments, name none.
NOT_NAMES = re.compile(r"\[[^\]]*\]|::?[a-zA-Z-]+(?:\([^()]*\))?")
SELECTOR_NAME = re.compile(r"([.#]?)(-?[_a-zA-Z][\w-]*)")


def linked_rules(wpt, path, text):
    """The rules of the style sheets a page links that can apply to it, each as its selector and its block."""
    def values(pattern):
        return {v for m in pattern.finditer(text) for v in next(g for g in m.groups() if g is not None).split()}

    present = {".": values(CLASS_ATTRIBUTE), "#": values(ID_ATTRIBUTE),
               "": {m.group(1).lower() for m in ELEMENT.finditer(text)} | {"html", "head", "body"}}
    out = []
    for sheet in linked_sheets(wpt, path, text):
        sheet = re.sub(r"/\*.*?\*/", "", sheet, flags=re.S)
        for m in re.finditer(r"\{([^{}]*)\}", sheet):
            prelude = re.split(r"[{};]", sheet[:m.start()])[-1].strip()
            if prelude.startswith("@"):
                continue
            for selector in prelude.split(","):
                names = SELECTOR_NAME.findall(NOT_NAMES.sub(" ", selector))
                if all((name if kind else name.lower()) in present[kind] for kind, name in names):
                    out.append(selector.strip() + " {" + m.group(1) + "}")
    return out


def declarations(wpt, path, text):
    """The declarations of a page's CSS, as (property, value): those `declared` names, with their values."""
    sheets = [m.group(1) for m in STYLE_ELEMENT.finditer(text)] + linked_sheets(wpt, path, text)
    bodies = [next(g for g in m.groups() if g is not None) for m in STYLE_ATTRIBUTE.finditer(text)]
    for sheet in sheets:
        sheet = re.sub(r"/\*.*?\*/", "", sheet, flags=re.S)
        for m in re.finditer(r"\{([^{}]*)\}", sheet):
            # The block's prelude: an at-rule whose block holds descriptors, not declarations, is skipped.
            prelude = re.split(r"[{};]", sheet[:m.start()])[-1].strip().lower()
            if DESCRIPTOR_RULE.match(prelude):
                continue
            bodies.append(m.group(1))
    out = []
    for body in bodies:
        for part in body.split(";"):
            m = DECLARATION.match(part)
            if m is not None and not m.group(1).startswith("--"):
                out.append((m.group(1).lower(), part[m.end():]))
    return out


QUOTED = re.compile(r""""[^"]*"|'[^']*'|\burl\([^)]*\)""", re.I)
DIMENSION = re.compile(r"(?<![\w#.-])[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?([a-zA-Z]+)\b")
FUNCTION = re.compile(r"(?<![\w-])([a-zA-Z][a-zA-Z0-9-]*)\(")
CSS_IDENT = re.compile(r"(?<![\w#.-])(-?[a-zA-Z][a-zA-Z0-9-]*)(?![\w(-])")


def value_outside(declarations_of, functions, units, keywords):
    """Whether one of the declarations uses a value outside the css crate (see the `values` rule)."""
    for prop, value in declarations_of:
        bare = QUOTED.sub(" ", value)
        outside = keywords.get(prop)
        if outside:
            for m in CSS_IDENT.finditer(bare):
                if m.group(1).lower() in outside:
                    return True
        for m in FUNCTION.finditer(bare):
            if m.group(1).lower() in functions:
                return True
        for m in DIMENSION.finditer(bare):
            if m.group(1).lower() in units:
                return True
    return False


def is_about(property_name, case_id, pages):
    """Whether a case is about a property: its id, or one of its pages' help links, names it."""
    if property_name in case_id:
        return True
    for _, text in pages:
        for link in HELP.finditer(text):
            if property_name in link.group(0):
                return True
    return False


def generate(wpt, rules, rules_name, rules_dir):
    sourcefile = load_wpt_manifest_code(wpt)
    rule_fields = ("id", "type", "reference", "source", "linked")
    # Every rule in order: ("patterns", patterns, name), ("declares", (known, about_only), name),
    # ("values", (functions, units and keywords by property outside the css crate), name), ("case", case id, name)
    # for a superseded, contradicts_frozen, open_issue or default-font-metrics rule, or ("unmatchable", (case id,
    # linked reference), name).
    id_rules = []
    for r in rules["rules"]:
        if "unmatchable" in r:
            # One reftest whose linked reference cannot match it in any engine: the rule gives the case, the
            # reference, each file's SHA-256 and where each renders, and holds only while both files are those.
            fields = {"unmatchable", "linked_reference", "case_sha256", "reference_sha256", "case_renders",
                      "reference_renders", "exclusion"}
            if set(r) != fields:
                fail("an unmatchable rule for %r takes %s, all of them" % (r["exclusion"], ", ".join(sorted(fields - {"exclusion"}))))
            for key, digest in (("unmatchable", "case_sha256"), ("linked_reference", "reference_sha256")):
                file_path = os.path.join(wpt, r[key].lstrip("/"))
                if not os.path.isfile(file_path):
                    fail("an unmatchable rule names %s, which the snapshot does not hold" % r[key])
                with open(file_path, "rb") as f:
                    if hashlib.sha256(f.read()).hexdigest() != r[digest]:
                        fail("an unmatchable rule's %s is for another %s: the rule no longer holds" % (digest, r[key]))
            id_rules.append(("unmatchable", (r["unmatchable"], r["linked_reference"]), r["exclusion"]))
            continue
        if "contradicts_frozen" in r:
            # One case whose expectation the frozen standard's normative text contradicts, where no snapshot case
            # asserts the frozen behaviour: the rule quotes the sections, gives the values the case expects and the
            # standard gives, and holds only while the case is the file it names.
            fields = {"contradicts_frozen", "sections", "quote", "expected", "standard_gives", "case_sha256", "exclusion"}
            if set(r) != fields:
                fail("a contradicts_frozen rule for %r takes %s, all of them" % (r["exclusion"], ", ".join(sorted(fields - {"exclusion"}))))
            file_path = os.path.join(wpt, r["contradicts_frozen"].lstrip("/"))
            if not os.path.isfile(file_path):
                fail("a contradicts_frozen rule names %s, which the snapshot does not hold" % r["contradicts_frozen"])
            with open(file_path, "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() != r["case_sha256"]:
                    fail("a contradicts_frozen rule's case_sha256 is for another %s: the rule no longer holds" % r["contradicts_frozen"])
            id_rules.append(("case", r["contradicts_frozen"], r["exclusion"]))
            continue
        if "open_issue" in r:
            # One case whose expectation rests on behaviour that the frozen standard leaves open with an issue: the
            # rule quotes the issue and the normative text around it, says what the case relies on that no frozen
            # text gives, and holds only while the case is the file it names.
            fields = {"open_issue", "sections", "quote", "relies_on", "case_sha256", "exclusion"}
            if set(r) != fields:
                fail("an open_issue rule for %r takes %s, all of them" % (r["exclusion"], ", ".join(sorted(fields - {"exclusion"}))))
            file_path = os.path.join(wpt, r["open_issue"].lstrip("/"))
            if not os.path.isfile(file_path):
                fail("an open_issue rule names %s, which the snapshot does not hold" % r["open_issue"])
            with open(file_path, "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() != r["case_sha256"]:
                    fail("an open_issue rule's case_sha256 is for another %s: the rule no longer holds" % r["open_issue"])
            id_rules.append(("case", r["open_issue"], r["exclusion"]))
            continue
        if "superseded" in r:
            # One case that asserts behaviour a frozen standard replaced: the rule names the frozen section it
            # contradicts and the snapshot's case that asserts the frozen behaviour.
            if set(r) != {"superseded", "contradicts", "asserted_by", "exclusion"}:
                fail("a superseded rule for %r takes superseded, contradicts and asserted_by, all three"
                     % r["exclusion"])
            for case_path in (r["superseded"], r["asserted_by"]):
                if not os.path.isfile(os.path.join(wpt, case_path.lstrip("/"))):
                    fail("a superseded rule names %s, which the snapshot does not hold" % case_path)
            id_rules.append(("case", r["superseded"], r["exclusion"]))
            continue
        if "default_font_metrics" in r:
            # One case whose result depends on a default font's metrics other than the bundled face's, with which
            # Flint renders it as the standards say: the rule names the face and the metric layout uses, and the
            # metric the case assumes.
            if set(r) != {"default_font_metrics", "face", "uses", "assumes", "exclusion"}:
                fail("a default_font_metrics rule for %r takes default_font_metrics, face, uses and assumes, all four"
                     % r["exclusion"])
            if not os.path.isfile(os.path.join(wpt, r["default_font_metrics"].lstrip("/"))):
                fail("a default_font_metrics rule names %s, which the snapshot does not hold" % r["default_font_metrics"])
            id_rules.append(("case", r["default_font_metrics"], r["exclusion"]))
            continue
        kind = next((k for k in SINGLE_CASE if k in r), None)
        if kind is not None:
            # One case, held by the file whose hash the rule gives, that a single-case class excludes: see
            # SINGLE_CASE for what each says of it.
            fields = SINGLE_CASE[kind] | {kind, "case_sha256", "exclusion"}
            if set(r) != fields:
                fail("a %s rule for %r takes %s, all of them" % (kind, r["exclusion"], ", ".join(sorted(fields - {"exclusion"}))))
            file_path = os.path.join(wpt, r[kind].lstrip("/"))
            if not os.path.isfile(file_path):
                fail("a %s rule names %s, which the snapshot does not hold" % (kind, r[kind]))
            with open(file_path, "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() != r["case_sha256"]:
                    fail("a %s rule's case_sha256 is for another %s: the rule no longer holds" % (kind, r[kind]))
            id_rules.append(("case", r[kind], r["exclusion"]))
            continue
        if "linguistic_analysis" in r:
            # One case whose expectation needs a language's phrase analysis, which the frozen standard makes a
            # should with a fallback Flint takes: the rule quotes the section and says what the case needs.
            if set(r) != {"linguistic_analysis", "sections", "quote", "needs", "exclusion"}:
                fail("a linguistic_analysis rule for %r takes linguistic_analysis, sections, quote and needs, all four"
                     % r["exclusion"])
            if not os.path.isfile(os.path.join(wpt, r["linguistic_analysis"].lstrip("/"))):
                fail("a linguistic_analysis rule names %s, which the snapshot does not hold" % r["linguistic_analysis"])
            id_rules.append(("case", r["linguistic_analysis"], r["exclusion"]))
            continue
        if "values" in r:
            if set(r) - {"values", "functions", "units", "keywords", "exclusion"}:
                fail("a values rule for %r takes only values, functions, units and keywords" % r["exclusion"])
            with open(os.path.join(rules_dir, r["values"]), encoding="utf-8") as f:
                listed = json.load(f)
            outside = {u.lower() for u in r.get("units", [])} - set(listed["units"])
            outside_keywords = {}
            for prop, words in r.get("keywords", {}).items():
                if prop not in listed["keywords"]:
                    fail("a values rule lists keywords of %r, whose grammar %s does not list" % (prop, r["values"]))
                outside_keywords[prop] = {w.lower() for w in words} - set(listed["keywords"][prop])
            id_rules.append(("values", ({f.lower() for f in r.get("functions", [])}, outside, outside_keywords),
                             r["exclusion"]))
            continue
        if "declares" in r:
            if set(r) - {"declares", "about_only", "in_profile", "exclusion"}:
                fail("a declares rule for %r takes only declares, about_only and in_profile" % r["exclusion"])
            with open(os.path.join(rules_dir, r["declares"]), encoding="utf-8") as f:
                listed = json.load(f)
            known = set(listed["longhands"]) | set(listed["shorthands"]) | set(listed["aliases"]) | set(r.get("in_profile", []))
            id_rules.append(("declares", (known, set(r.get("about_only", []))), r["exclusion"]))
            continue
        if not any(k in r for k in rule_fields) or set(r) - set(rule_fields) - {"exclusion"}:
            fail("a rule for %r must give some of %s and nothing else" % (r["exclusion"], ", ".join(rule_fields)))
        id_rules.append(("patterns", {k: re.compile(r[k]) for k in rule_fields if k in r}, r["exclusion"]))
    content_rules = [(re.compile(r["pattern"]), r["exclusion"]) for r in rules["content"]]
    script_apis = set(rules.get("script_apis", []))
    subtest_rules = [(re.compile(r["pattern"]), r["exclusion"]) for r in rules.get("subtests", [])]
    for name in [r[-1] for r in id_rules + content_rules + subtest_rules]:
        if name not in rules["exclusions"]:
            fail("a rule names exclusion %r, which is not defined" % name)
    gates = rules["gates"]
    runners = {g.get("runner") for g in gates} - {None}
    if not runners <= {"html5lib", "css-helpers"} or set(gates[-1]) != {"gate", "why"}:
        fail("the gates must use known runners and end with one that takes every case")
    for g in gates:
        if "without" in g and not isinstance(g["without"], list):
            fail("gate %s: without must be a list of texts" % g["gate"])
        if "without_pattern" in g and (not isinstance(g["without_pattern"], list) or "types" not in g):
            fail("gate %s: without_pattern must be a list of patterns, beside types" % g["gate"])
        if "with" in g and (not isinstance(g["with"], list) or "types" not in g):
            fail("gate %s: with must be a list of patterns, beside types" % g["gate"])
    gate_with = [[re.compile(p) for p in g.get("with", [])] for g in gates]
    gate_without = [[re.compile(p) for p in g.get("without_pattern", [])] for g in gates]

    def excluded(case_id, item_type, pages):
        declared_props = None
        page_declarations = None
        page_linked = None
        for kind, patterns, name in id_rules:
            if kind == "values":
                functions, outside, outside_keywords = patterns
                if page_declarations is None:
                    page_declarations = [d for path, text in pages for d in declarations(wpt, path, text)]
                if value_outside(page_declarations, functions, outside, outside_keywords):
                    return name
                continue
            if kind == "declares":
                known, about_only = patterns
                if declared_props is None:
                    declared_props = set()
                    for path, text in pages:
                        declared_props |= declared(wpt, path, text)
                for prop in sorted(declared_props - known):
                    if not (prop.startswith("-") or prop in about_only) or is_about(prop.lstrip("-"), case_id, pages):
                        return name
                continue
            if kind == "case":
                if case_id == patterns:
                    return name
                continue
            if kind == "unmatchable":
                unmatchable, linked = patterns
                if case_id == unmatchable:
                    if linked not in [path for path, _ in pages[1:]]:
                        fail("%s no longer links %s, which its unmatchable rule names" % (case_id, linked))
                    return name
                continue
            if "id" in patterns and not patterns["id"].search(case_id):
                continue
            if "type" in patterns and not patterns["type"].search(item_type):
                continue
            if "reference" in patterns and not any(patterns["reference"].search(path) for path, _ in pages[1:]):
                continue
            if "source" in patterns and not any(patterns["source"].search(text) for _, text in pages):
                continue
            if "linked" in patterns:
                if page_linked is None:
                    page_linked = [rule for path, text in pages for rule in linked_rules(wpt, path, text)]
                if not any(patterns["linked"].search(rule) for rule in page_linked):
                    continue
            return name
        return None

    def gate_of(case_id, item_type, text, pages):
        for g, with_patterns, without_patterns in zip(gates, gate_with, gate_without):
            runner = g.get("runner")
            if runner == "html5lib":
                wrapper = WRAPPER.match(case_id)
                if wrapper is not None and not wrapper.group(2).startswith("scripted_"):
                    return g["gate"], None
            elif runner == "css-helpers":
                if item_type == "testharness":
                    calls = css_helper_page(case_id.split("?")[0], text)
                    if calls is not None:
                        return g["gate"], calls
            elif "types" in g:
                if item_type in g["types"] \
                        and not any(w in page for w in g.get("without", []) for _, page in pages) \
                        and not any(p.search(page) for p in without_patterns for _, page in pages) \
                        and (not with_patterns or any(p.search(page) for p in with_patterns for _, page in pages)) \
                        and ("id" not in g or re.search(g["id"], case_id)):
                    return g["gate"], None
            else:
                return g["gate"], None
        fail("no gate takes " + case_id)

    cases = []
    for rel in scope_files(wpt, rules["scope"]):
        source = sourcefile.SourceFile(wpt, rel, "/")
        item_type, items = source.manifest_items()
        if item_type == "support":
            continue
        with open(os.path.join(wpt, rel), "rb") as f:
            text = f.read().decode("utf-8", "replace")
        pages = case_pages(wpt, sourcefile, rel, text) if item_type in ("reftest", "print-reftest") \
            else [("/" + rel, text)]
        for item in sorted(items, key=lambda i: i.id):
            case = {"id": item.id, "type": item_type}
            exclusion = excluded(item.id, item_type, pages)
            wrapper = WRAPPER.match(item.id) if "html5lib" in runners else None
            calls = None
            if exclusion is not None:
                case["status"] = "excluded"
                case["exclusion"] = exclusion
            else:
                case["status"] = "included"
                gate, calls = gate_of(item.id, item_type, text, pages)
                partial = sorted({name for pattern, name in content_rules if pattern.search(text)})
                whole = [p for p in partial if p not in script_apis]
                if whole and item_type in ("reftest", "crashtest"):
                    # A reftest or crashtest has no subtests to set apart: the whole case reaches for the feature.
                    # A script API outside the profile is absent, so a page that only touches it (reading
                    # offsetTop to flush layout) still runs: those exclusions do not take it out.
                    case["status"] = "excluded"
                    case["exclusion"] = whole[0]
                    cases.append(case)
                    continue
                if item_type in ("reftest", "crashtest"):
                    partial = []
                if wrapper is not None or calls is not None:
                    # An html5lib wrapper's own harness (test.js) is what reaches for iframes and blob URLs, the
                    # .dat data it runs being plain markup; a helper page's subtests carry their own exclusions.
                    partial = []
                if partial:
                    case["partial"] = partial
                case["run"] = gate
            if wrapper is not None:
                case["subtests"] = html5lib_subtests(wpt, wrapper.group(1), wrapper.group(2))
            if calls is not None:
                case["subtests"] = css_subtests(item.id, calls, subtest_rules)
            cases.append(case)

    counts = {"cases": len(cases), "included": 0, "excluded": 0}
    for g in gates:
        counts["run_" + g["gate"]] = 0
    for g in gates:
        if g.get("runner") is not None:
            counts["subtests_" + g["gate"]] = 0
            if g["runner"] == "css-helpers":
                counts["subtests_out_of_profile_" + g["gate"]] = 0
    by_exclusion = {name: 0 for name in rules["exclusions"]}
    for case in cases:
        counts[case["status"]] += 1
        if case["status"] == "excluded":
            by_exclusion[case["exclusion"]] += 1
            continue
        counts["run_" + case["run"]] += 1
        if "subtests_" + case["run"] in counts:
            for subtest in case["subtests"]:
                if isinstance(subtest, dict) and "exclusion" in subtest:
                    counts["subtests_out_of_profile_" + case["run"]] += 1
                else:
                    counts["subtests_" + case["run"]] += 1
    return {
        "profile": rules["profile"],
        "suite": rules["suite"],
        "commit": rules["commit"],
        "generated_by": "tests/profiles/wpt/generate.py from tests/profiles/wpt/" + rules_name,
        "scope": rules["scope"],
        "gates": gates,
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
    text = render(generate(wpt, rules, os.path.basename(rules_path), os.path.dirname(os.path.abspath(rules_path))))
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
