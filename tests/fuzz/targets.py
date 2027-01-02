"""The eight fuzz targets of docs/specification.md §14: where each one's inputs come from, how one is changed, what is sent, and what has
to hold of the answers besides that there are any.

An input is a list of byte strings, its parts, of which each target says what they are. `session` gives what to send for an input, a frame's
body at a time, and gets each answer; it raises Fault where one does not hold.
"""

import base64
import json
import math
import os
import re
import struct
import sys
import zlib

import grammars
import mutate
from process import Ended, Fault

sys.setrecursionlimit(20000)


def broken(what, detail=""):
    raise Fault("broken", what, detail if isinstance(detail, str) else repr(detail))


def files_of(root, folders, ends, most=1 << 15):
    """The files below `folders` whose names end so, each no longer than `most`, in an order that is always the same."""
    out = []
    for folder in folders:
        at = os.path.join(root, folder)
        if not os.path.isdir(at):
            raise FileNotFoundError(at)
        for path, below, names in os.walk(at, followlinks=True):
            below.sort()
            for name in sorted(names):
                if name.endswith(ends) and os.path.getsize(os.path.join(path, name)) <= most:
                    with open(os.path.join(path, name), "rb") as file:
                        out.append(file.read())
    if not out:
        raise FileNotFoundError("no %s in %s" % (ends, folders))
    return out


class Target:
    program = None
    # The paths that the program is started with, by their names in `paths`.
    arguments = ()
    cpu_seconds = 10.0
    # The address space of a program, of which 256 MiB is the tables' of Rattle's run time.
    memory = 2 << 30
    # How many of the corpus's inputs each run begins with, before it takes the others in the seed's order.
    first = 0
    # One in so many inputs also runs in the program as it is built for the product, besides each that reaches new code.
    plain_every = 16
    # The program that has a hundredth of the fuel, if a computation's end is made sure of by fuel.
    less = None
    # The program that has as little fuel and collects before each op, if the code has a collector.
    collects = None
    # What an input has whose answers say what was collected.
    weak = None
    # What an input has whose answers may differ from run to run, as those that read a clock do.
    timely = None

    def __init__(self, paths):
        self.paths = paths

    # The statuses that a program ends with at an input, as its protocol says.
    statuses = ()
    # The parts that are no text to be cut down.
    fixed = (0,)
    # Whether the parts after the first are steps, any of which may go.
    steps = False

    def is_out_of_fuel(self, answers):
        return False

    def plain(self, answer):
        """What of an answer has to be the same from another program that was built of the same sources."""
        return answer

    def corpus(self):
        raise NotImplementedError

    def make(self, rng):
        """A new input from a grammar, or None where there is none."""
        return None

    def change(self, rng, parts, other):
        raise NotImplementedError

    def session(self, parts, program):
        raise NotImplementedError


# --- 1. The HTML parser. ------------------------------------------------------------------------------------------------------------

class Parser(Target):
    """Parts: flags (scripting; 0 a document, else a fragment and its context's namespace), the context's name, cuts, the input."""

    program = "html5lib_cases"
    NAMES = [b"div", b"template", b"select", b"table", b"tbody", b"tr", b"td", b"title", b"textarea", b"script", b"style", b"plaintext", b"noscript", b"frameset", b"html",
             b"head", b"body", b"svg", b"foreignObject", b"desc", b"math", b"mi", b"annotation-xml", b"option", b"colgroup", b"caption", b"form"]
    WORDS = [b"<" + name + b">" for name in NAMES] + [b"</" + name + b">" for name in NAMES] + [b"<!--", b"-->", b"--!>", b"<![CDATA[", b"]]>", b"&amp", b"&#x0;", b"<!DOCTYPE", b"/>", b"<p>", b"</p>", b"</br>", b"<a>", b"<b>", b"<nobr>", b"<li>", b"<h1>", b"\0"]

    def corpus(self):
        out = []
        for data in files_of(self.paths["wpt"], ["html/syntax/parsing/resources"], ".dat", 1 << 20):
            for case in data.split(b"\n\n#data\n"):
                text, _, rest = case.removeprefix(b"#data\n").partition(b"\n#errors")
                found = re.search(rb"\n#document-fragment\n(?:(svg|math) )?(\S+)", rest)
                flags = bytes([1, 0])
                name = b""
                if found:
                    flags, name = bytes([1, 1 + {None: 0, b"svg": 1, b"math": 2}[found.group(1)]]), found.group(2)
                out.append([flags, name, b"", text])
        for data in files_of(self.paths["wpt"], ["html/syntax", "domparsing", "dom/nodes"], (".html", ".htm"), 1 << 13):
            out.append([b"\1\0", b"", b"", data])
        return out

    def make(self, rng):
        return self._frame(rng, grammars.html(rng))

    def _frame(self, rng, data):
        fragment = rng.random() < 0.3
        cuts = b"".join(struct.pack(">H", rng.choice((0, 1, 1, 2, 3, rng.randrange(1 + min(len(data), 0xFFFF))))) for _ in range(rng.choice((1, 3, 30, 255))))
        return [bytes([rng.randrange(2), 1 + rng.randrange(3) if fragment else 0]), rng.choice(self.NAMES) if fragment else b"", cuts, data]

    def change(self, rng, parts, other):
        data = mutate.mixed(rng, parts[3], other[3], self.WORDS)
        if rng.random() < 0.3 or not parts[2]:
            return self._frame(rng, data)
        return parts[:3] + [data]

    def session(self, parts, program):
        flags, name, cuts, data = parts
        scripting, how = flags[0] & 1, flags[1] % 4
        if how:
            whole = yield bytes([scripting, 1, how - 1]) + struct.pack(">I", len(name)) + name + data
            answers = [whole]
        else:
            cuts = cuts[:510 - len(cuts) % 2][:len(cuts) // 2 * 2]
            whole = yield bytes([scripting, 0]) + data
            pieces = yield bytes([scripting, 2, len(cuts) // 2]) + cuts + data
            answers = [whole, pieces]
        for answer in answers:
            if answer[:1] != b"\1" and answer not in (b"\0ResourceLimit", b"\0TreeTooLong"):
                broken("the parser says " + answer[1:].decode())
        if answers[0] != answers[-1]:
            broken("a document that comes in pieces is another tree", answers)


# --- 2. The JavaScript lexer, compiler and virtual machine. -------------------------------------------------------------------------

def callbacks():
    """The scripts of callbacks.txt: each has a builtin or an op read what script gives it, makes garbage meanwhile, and says what came of it."""
    out, prelude = [], None
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "callbacks.txt"), encoding="utf-8") as file:
        for line in file.read().split("\n"):
            kind, _, text = line.partition(" ")
            if kind == "prelude":
                prelude = text + " var out;"
            elif kind == "value":
                out.append(prelude + " try { out = (" + text + "); } catch (e) { out = 'C' + J(e) + (e && e.message); } throw Error(J(out));")
            elif kind == "later":
                out.append(prelude + " " + text + "; Promise.resolve().then(function f(n) { n = n | 0; if (n < 80) return Promise.resolve(n + 1).then(f); print(J(out)); });")
            elif line and not line.startswith("#"):
                raise ValueError("callbacks.txt: " + line)
    # What is told later is so of a module as well, whose promise its host holds meanwhile.
    return [[b"script", script.encode()] for script in out] + [[b"module", script.encode()] for script in out if "print(J(out))" in script]


class Js(Target):
    """Parts: script or module, the source."""

    program = "test262"
    arguments = ("intl",)
    cpu_seconds = 20.0
    memory = 3 << 30
    timely = re.compile(rb"\bDate\b|\bnow\b|random")
    less = "test262"
    collects = "test262"
    weak = re.compile(rb"WeakRef|FinalizationRegistry")
    # What Test262's harness has, in short: its own checks are Test262's to make.
    PRELUDE = b"""
function Test262Error(m) { this.message = m || ''; }
function assert(x) { return x; }
assert.sameValue = assert.notSameValue = assert.compareArray = assert._isSameValue = assert.deepEqual = function (a, b) { return a === b; };
assert.throws = function (c, f) { try { f(); } catch (e) { return e; } };
function $DONE() {} function $DONOTEVALUATE() {} function verifyProperty(o, k, d) { return Object.getOwnPropertyDescriptor(o, k); }
var verifyNotEnumerable = verifyProperty, verifyWritable = verifyProperty, verifyConfigurable = verifyProperty, verifyEnumerable = verifyProperty, verifyNotWritable = verifyProperty;
function compareArray(a, b) { return a.length === b.length; } function asyncTest(f) { return f(); } function fnGlobalObject() { return this; }
function testWithTypedArrayConstructors(f) { [Uint8Array, Float32Array, BigInt64Array].forEach(function (T) { f(T); }); }
function isConstructor(f) { try { Reflect.construct(function () {}, [], f); } catch (e) { return false; } return true; }
"""
    WORDS = [b"function", b"class", b"=>", b"async", b"await", b"yield", b"super", b"new.target", b"...", b"?.", b"??=", b"**", b"let", b"static", b"get", b"set", b"#p", b"using", b"import(", b"import.meta", b"export", b"with", b"arguments", b"eval", b"`", b"${", b"\\u{", b"/", b"<!--", b"\n",
             b"Symbol.species", b"__proto__", b"Proxy", b"Reflect", b".length", b"valueOf", b"toString", b"undefined", b"null", b"NaN", b"-0", b"1n", b"'use strict'", b"$262.gc()", b"Intl.", b".format(", b".formatToParts(", b".resolvedOptions()", b"toLocaleString(", b"'de-AT-u-nu-arab'", b"{style: 'long'}", b"timeZone: 'Asia/Tehran'", b"$262.detachArrayBuffer(", b".resize("]
    FRONT = re.compile(rb"/\*---\n(.*?)\n---\*/", re.DOTALL)

    def __init__(self, paths):
        super().__init__(paths)
        self.callbacks = callbacks()
        self.first = len(self.callbacks)

    def corpus(self):
        out = list(self.callbacks)
        for data in files_of(self.paths["test262"], ["test/language", "test/built-ins", "test/annexB", "test/intl402"], ".js", 1 << 13):
            front = self.FRONT.search(data)
            module = front is not None and b"module" in front.group(1).partition(b"flags:")[2].partition(b"\n")[0]
            data = re.sub(rb"/\*---.*?---\*/|^//.*$", b"", data, flags=re.DOTALL | re.MULTILINE).strip()
            out.append([b"module" if module else b"script", data])
        return out

    def make(self, rng):
        return [b"script", grammars.js(rng)]

    def change(self, rng, parts, other):
        return [parts[0] if rng.random() < 0.95 else rng.choice((b"script", b"module")), mutate.mixed(rng, parts[1], other[1], self.WORDS)]

    @staticmethod
    def _body(fields):
        return b"".join(struct.pack(">I", len(field)) + field for field in fields)

    @staticmethod
    def _fields(body):
        out, at = [], 0
        while at < len(body):
            (length,) = struct.unpack_from(">I", body, at)
            out.append(body[at + 4:at + 4 + length])
            at += 4 + length
        return out

    def is_out_of_fuel(self, answers):
        return self._fields(answers[-1])[:2] == [b"done", b"fuel"]

    def session(self, parts, program):
        answer = yield self._body([b"case", parts[0], b"a.js", parts[1], self.PRELUDE])
        loads = 0
        while True:
            fields = self._fields(answer)
            if fields[0] == b"done":
                break
            if fields[0] != b"load" or loads > 10000:
                broken("the runner asks for what is no module", answer)
            loads += 1
            # A module that imports itself or one that there is none of.
            if fields[2].endswith(b"a.js"):
                answer = yield self._body([b"file", b"a.js", parts[1]])
            elif fields[2].endswith(b"b.js"):
                answer = yield self._body([b"file", b"b.js", b"import * as a from './a.js'; export { a as default }; export * from './a.js'; export let x = 1;"])
            else:
                answer = yield self._body([b"missing", b"there is none"])
        if fields[1] == b"defect":
            broken("the engine finds itself broken", fields[3].decode("utf-16-le", "replace") if len(fields) > 3 else "")


# --- 3. CSS. ------------------------------------------------------------------------------------------------------------------------

def differing(first, second):
    """Where two texts of CSS part: the name of the declaration, or the at-rule or selector, that it is in, so that faults are told apart."""
    if first == second:
        return ""
    at = len(os.path.commonprefix([first, second]))
    start = max(first.rfind(c, 0, at) for c in ";{}\n") + 1
    name = re.match(r"\s*([@:]*[\w-]*)", first[start:]).group(1)
    return ": at " + ("--*" if name.startswith("--") else name.lower() or "a selector")


def checked_answer(answer):
    if answer[:1] == b"\2":
        what, _, seen = answer[1:].partition(b"\0")
        first, _, second = seen.partition(b"\0")
        # A longhand whose shorthand waits for its variables has the empty text (CSS Variables 1 §3.2), which no declaration parses from.
        if re.search(rb"[\w-]+: *(?:!important)?;", first):
            return b""
        # A hex color as an origin is written as rgb() with commas, and an rgb() with spaces (CSS Color 5, "Serializing Origin Colors").
        # Another text of the same case is then not seen.
        def spaced(text):
            return re.sub(rb"rgba?\(([\d.]+), ([\d.]+), ([\d.]+)(?:, ([\d.]+))?\)", lambda m: b"rgb(" + b" ".join(m.group(1, 2, 3)) + (b" / " + m.group(4) if m.group(4) else b"") + b")", text)
        if first != second and spaced(first) == spaced(second):
            return b""
        broken(what.decode() + differing(first.decode(), second.decode()), "%s\n%s" % (first.decode(), second.decode()))
    if answer[:1] != b"\1":
        broken("an answer that is none", answer[:80])
    return answer[1:]


class Css(Target):
    """Parts: quirks mode or not, styles or not and an SVG attribute or not, the CSS or the attribute's value."""

    program = "fuzz_cases"
    WORDS = [b"!important", b"var(--v)", b"calc(", b"inherit", b"/*", b"*/", b"url(", b"@media", b"@supports", b"@layer", b"@import", b"@keyframes", b"@font-face", b"@namespace", b":is(", b":not(", b":nth-child(", b"::before", b"\\", b"\\0", b"\"", b"'", b"{", b"}", b";", b"&", b"none", b"auto", b"color-mix(in lab, ",
             b"rgb(from red ", b"attr(", b"min(", b"infinity", b"e", b"px", b"%", b"--v:", b"revert-layer", b"url(\"", b"U+", b"span 2", b"[a]", b"repeat(auto-fill, "]
    SVG_WORDS = [b"M", b"m", b"L", b"l", b"H", b"v", b"C", b"c", b"S", b"s", b"Q", b"T", b"t", b"A", b"a", b"Z", b"z", b"0 1", b"01", b"-", b".5.5", b"1e39", b"1e308", b"1e-320", b"-0", b",", b"translate(", b"matrix(", b"rotate(", b"skewX(", b")",
                 b"xMidYMid", b"none", b"slice", b"meet", b"%", b"em", b"mm", b"deg", b"grad", b"NaN", b"\n"]

    def corpus(self):
        out = []
        folders = ["css/css-values", "css/selectors", "css/css-syntax", "css/css-cascade", "css/css-color", "css/css-variables", "css/cssom", "css/mediaqueries", "css/css-grid", "css/css-backgrounds", "css/css-transforms", "css/css-images",
                   "css/css-transitions", "css/css-fonts", "css/css-conditional", "css/css-align", "css/css-flexbox", "css/css-text", "css/css-ui", "css/css-masking"]
        for data in files_of(self.paths["wpt"], folders, (".html", ".css")):
            sheets = re.findall(rb"<style[^>]*>(.*?)</style>", data, re.DOTALL) or ([data] if b"<" not in data[:200] else [])
            out.extend([b"\0", sheet.strip()] for sheet in sheets if sheet.strip())
            # The values that WPT's cases test, each as a declaration.
            for name, value in re.findall(rb"test_(?:valid|invalid|computed)_value\(\s*[\"']([\w-]+)[\"'],\s*[\"']([^\"'\n]+)[\"']", data):
                out.append([b"\0", name + b": " + value])
        values = set()
        for data in files_of(self.paths["wpt"], ["svg/path", "svg/shapes", "svg/painting"], (".svg", ".html")):
            values.update(re.findall(rb"\b(?:d|points|transform|viewBox|preserveAspectRatio|gradientTransform)=[\"']([^\"'<]+)[\"']", data))
        out.extend([b"\4", value] for value in sorted(values))
        return out

    def make(self, rng):
        return [self._how(rng), grammars.css(rng)]

    @staticmethod
    def _how(rng):
        return bytes([rng.randrange(2) + rng.choice((0, 2, 2))])

    def change(self, rng, parts, other):
        if parts[0] == b"\4":
            return [parts[0], mutate.mixed(rng, parts[1], other[1], self.SVG_WORDS)]
        return [self._how(rng), mutate.mixed(rng, parts[1], other[1], self.WORDS)]

    def session(self, parts, program):
        checked_answer((yield b"\1" + parts[0][:1].ljust(1, b"\0") + parts[1]))


# --- 4. Sequences of DOM operations. ------------------------------------------------------------------------------------------------

class Dom(Target):
    """Parts: HTML or XML, and operations of eight bytes each (src/dom_cases.rt)."""

    program = "fuzz_cases"
    fixed = ()
    # What has the program read a page as XML.
    XML = b"<?xml"
    XML_WORDS = [b"<!DOCTYPE a [", b"]>", b"<!ENTITY b '", b"<!ENTITY b '&#60;c>&b;'>", b"<!ENTITY % d ''>", b"<!ATTLIST a x CDATA 'y'>", b"<!ELEMENT a ANY>", b"&b;", b"&amp;", b"&#x10FFFF;", b"&#0;",
                 b"<![CDATA[", b"]]>", b"<!--", b"-->", b"<?p ", b"?>", b"<a>", b"</a>", b"<a/>", b" xmlns='u'", b" xmlns=''", b" xmlns:x='u'", b" x:y='z'", b"<x:a>", b" xml:space='preserve'",
                 b" encoding='UTF-16'", b" standalone='yes'", b"\xef\xbb\xbf", b"\r\n", b"\xc3\xa9"]

    def corpus(self):
        parser = Parser(self.paths)
        pages = [parts[3] for parts in parser.corpus() if len(parts[3]) < 2000]
        for data in files_of(self.paths["wpt"], ["dom", "domparsing", "html/syntax", "html/dom", "svg/path", "svg/shapes", "svg/painting", "css/selectors"], (".xml", ".xhtml", ".xht", ".svg"), 2000):
            pages.append(data if data.startswith(self.XML) else self.XML + b" version='1.0'?>" + data)
        return [[page, bytes((i * 7 + j * 31 + j * j) % 256 for j in range(160))] for i, page in enumerate(pages)]

    def _operations(self, rng):
        out = b""
        for _ in range(rng.choice((1, 4, 16, 64, 200))):
            out += struct.pack(">BHHHB", rng.randrange(40), *(rng.choice((rng.randrange(8), rng.randrange(40), rng.getrandbits(16))) for _ in range(3)), rng.randrange(256))
        return out

    def make(self, rng):
        return [grammars.html(rng), self._operations(rng)]

    def change(self, rng, parts, other):
        page, operations = parts
        way = rng.randrange(6)
        if way == 0:
            page = mutate.mixed(rng, page, other[0], self.XML_WORDS if page.startswith(self.XML) else Parser.WORDS)
        elif way == 1:
            operations += self._operations(rng)
        elif way == 2:
            operations = other[1][:8 * rng.randrange(1 + len(other[1]) // 8)] + operations
        elif way == 3 and operations:
            at = 8 * rng.randrange(1 + len(operations) // 8)
            operations = operations[:at] + operations[at + 8 * rng.choice((1, 2, 10)):]
        elif way == 4:
            at = 8 * rng.randrange(1 + len(operations) // 8)
            operations = operations[:at] + self._operations(rng)[:8 * rng.choice((1, 2, 5))] + operations[at:]
        else:
            operations = mutate.bytes_of(rng, operations, other[1])
        return [page, operations[:8 * 256]]

    def session(self, parts, program):
        checked_answer((yield b"\2" + struct.pack(">I", len(parts[0])) + parts[0] + parts[1]))


# --- 5. URLs. -----------------------------------------------------------------------------------------------------------------------

class Url(Target):
    """Parts: the input, a base or nothing, a setter's name or nothing, the value that it is given."""

    program = "url_cases"
    fixed = (2,)
    SETTERS = [b"href", b"protocol", b"username", b"password", b"host", b"hostname", b"port", b"pathname", b"search", b"hash"]
    WORDS = [b"://", b"//", b"/", b"\\", b":", b"@", b"?", b"#", b"[", b"]", b"..", b"%2e", b"%", b"xn--", b"C|", b"C:", b"file:", b"http:", b"\t", b" ", b"0x", b"::", b"1.2.3.4", "\u00df".encode(), "\u200d".encode(), "\uff0e".encode()]

    def corpus(self):
        def load(name):
            with open(os.path.join(self.paths["wpt"], "url/resources", name), encoding="utf-8") as file:
                return json.load(file)

        def text(value):
            return value.encode("utf-8", "replace")

        out = []
        for case in load("urltestdata.json"):
            if isinstance(case, dict):
                out.append([text(case["input"]), text(case.get("base") or ""), b"", b""])
        for setter, cases in load("setters_tests.json").items():
            if setter != "comment":
                out.extend([text(case["href"]), b"", setter.encode(), text(case["new_value"])] for case in cases)
        for name in ("toascii.json", "IdnaTestV2.json"):
            out.extend([b"https://" + text(case["input"]) + b"/x", b"", b"", b""] for case in load(name) if isinstance(case, dict))
        return out

    def make(self, rng):
        setter = rng.choice(self.SETTERS) if rng.random() < 0.4 else b""
        return [grammars.url(rng), grammars.url(rng) if rng.random() < 0.4 else b"", setter, grammars.url(rng) if setter else b""]

    def change(self, rng, parts, other):
        parts = list(parts)
        at = rng.choice((0, 0, 1, 3, 3))
        parts[at] = mutate.mixed(rng, parts[at] or other[at], other[rng.choice((0, 1, 3))], self.WORDS)
        if rng.random() < 0.2:
            parts[2] = rng.choice([b""] + self.SETTERS)
        return parts

    @staticmethod
    def _fields(answer):
        """The answer's ten fields, or None for no URL."""
        if answer == b"\0":
            return None
        out, at = [], 1
        for _ in range(10):
            if answer[at] == 0:
                out.append(None)
                at += 1
                continue
            (length,) = struct.unpack_from(">I", answer, at + 1)
            out.append(answer[at + 5:at + 5 + length])
            at += 5 + length
        if answer[0] != 1 or at != len(answer):
            broken("an answer that is none", answer)
        return out

    @staticmethod
    def _with_drive_letter(fields):
        """What the text of a URL parses to that the protocol setter made one of a file. "Scheme state" with a state override sets the scheme and
        returns, so that a path from before keeps `C|`; "path state" replaces the second code point of a Windows drive letter with `:` where the
        scheme is "file" and the path is empty yet (URL Standard, "basic URL parser")."""
        path = fields[5]
        if fields[0] != b"file" or not re.match(rb"/[A-Za-z]\|(/|$)", path):
            return fields
        out, mended, front = list(fields), path[:2] + b":" + path[3:], b"file://" + (fields[3] or b"")
        if not fields[8].startswith(front + path):
            broken("a serialized URL has not its own host and path", fields[8])
        out[5], out[8] = mended, front + mended + fields[8][len(front + path):]
        return out

    def _again(self, fields, wanted=None):
        """The URL's serialization is a URL, and the same one, or `wanted`."""
        href = fields[8]
        if not href.isascii() or re.search(rb"[\0-\x1f\x7f]", href):
            broken("a serialized URL has what it cannot", href)
        answer = yield b"\0" + struct.pack(">I", len(href)) + href
        again = self._fields(answer)
        if again is None:
            broken("a serialized URL is no URL", href)
        if again != (wanted or fields):
            broken("a serialized URL is another URL", (fields, again))

    def session(self, parts, program):
        given, base, setter, value = parts
        head = struct.pack(">I", len(given)) + given
        fields = self._fields((yield (b"\1" + head + base) if base else (b"\0" + head)))
        if fields is None:
            return
        yield from self._again(fields)
        if setter:
            href = fields[8]
            # A page's string becomes text of scalar values before a setter gets it (Web IDL's USVString).
            value = value.decode("utf-8", "replace").encode()
            answer = yield b"\2" + struct.pack(">I", len(href)) + href + struct.pack(">I", len(setter)) + setter + value
            fields = self._fields(answer)
            if fields is not None:
                yield from self._again(fields, self._with_drive_letter(fields) if setter == b"protocol" else None)


# --- 6. The external protocol. ------------------------------------------------------------------------------------------------------

class Refused(Exception):
    pass


def strict_json(data):
    """The nodes of a JSON text as src/wire_cases.rt lists them, by Python's reader and the rules of §8.2: UTF-8, no repeated key, no lone
    surrogate, at most 256 deep. None if it is refused."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    # The depth, counted before Python recurses.
    depth = deepest = 0
    in_string = escaped = False
    for c in text:
        if in_string:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                in_string = False
        elif c == '"':
            in_string = True
        elif c in "[{":
            depth += 1
            deepest = max(deepest, depth)
        elif c in "]}":
            depth -= 1
    if deepest > 256:
        return None

    class Number(str):
        pass

    class Members(list):
        pass

    def refuse(_):
        raise Refused()

    try:
        value = json.JSONDecoder(object_pairs_hook=Members, parse_float=Number, parse_int=Number, parse_constant=refuse).decode(text)
    except (ValueError, Refused):
        return None
    out = []
    work = [("", value)]
    while work:
        key, value = work.pop()
        if any(0xD800 <= ord(c) < 0xE000 for c in key):
            return None
        if value is None or value is True or value is False:
            out.append(({None: "null", True: "true", False: "false"}[value], 0, key, None))
        elif isinstance(value, Number):
            out.append(("number", 0, key, str(value)))
        elif isinstance(value, str):
            if any(0xD800 <= ord(c) < 0xE000 for c in value):
                return None
            out.append(("string", 0, key, value))
        elif isinstance(value, Members):
            if len({name for name, _ in value}) != len(value):
                return None
            out.append(("object", len(value), key, None))
            work.extend(reversed(value))
        else:
            out.append(("array", len(value), key, None))
            work.extend(("", item) for item in reversed(value))
    return out


def listed(answer):
    """What src/wire_cases.rt says of a JSON text, as strict_json gives it."""
    text = answer.decode("utf-8")
    if text.startswith("refused"):
        return None
    out = []
    reader = json.JSONDecoder()
    for line in text.split("\n")[1:]:
        kind, count, rest = line.split(" ", 2)
        key, end = reader.raw_decode(rest)
        rest = rest[end + 1:]
        out.append((kind, int(count), key, json.loads(rest) if kind == "string" else rest if kind == "number" else None))
    return out


JSON_WORDS = [b'"id"', b'"method"', b'"params"', b'"\\ud800"', b'"\\u0000"', b'"\\ud83d\\ude00"', b"[", b"]", b"{", b"}", b"{}", b"[]", b",", b":", b"null", b"true", b"1e5", b"-0", b"01", b"NaN", b'"', b"\\", b"\n", b"\t", b"\x0b",
              b'"a"', b"\xef\xbb\xbf", b"[" * 255, b"[" * 257, b"]" * 256]


class Wire(Target):
    """Parts: how (src/wire_cases.rt), the number that the cuts come from, the bytes; for a configuration, an origin too."""

    program = "fuzz_cases"
    fixed = (0, 1)
    METHODS = [("info", {}), ("navigate", {"url": "https://a.example/", "wait": "load"}), ("back", {}), ("forward", {}), ("reload", {}), ("viewport", {"width": 800, "height": 600}), ("query", {"selector": "#a"}),
               ("queryAll", {"selector": "p"}), ("text", {"node": {"generation": "1", "nodeId": "2"}}), ("attribute", {"node": {"generation": "1", "nodeId": "18446744073709551615"}, "name": "id"}), ("click", {"node": {"generation": "0", "nodeId": "0"}}),
               ("type", {"text": "\u00e9"}), ("key", {"key": "Shift+Tab"}),
               ("input", {"events": [{"type": "down", "x": 1, "y": 2.5, "button": "left", "modifiers": ["Shift"]}, {"type": "keyDown", "key": "v", "command": "paste", "text": "\u00e9"}]}), ("scroll", {"x": 1.5, "y": -2}), ("evaluate", {"source": "() => 1", "args": [1, None]}), ("wait", {"selector": "a", "state": "visible", "timeoutMs": 100}),
               ("screenshot", {"fullPage": True}), ("exportState", {}), ("importState", {"snapshot": {}}), ("handOver", {}), ("takeBack", {}), ("close", {})]
    CONFIGURATION = {"version": 1, "allowOrigins": ["https://127.0.0.1:8443", "http://[::1]"], "viewport": {"width": 1280, "height": 720}, "timeoutMs": 30000, "maxParallelRequests": 8, "limits": {"memoryMiB": 1024, "taskSteps": 20000000}, "caBundle": "/a.pem", "timeZone": "Europe/Berlin", "locale": "fa-IR"}
    ORIGINS = [b"https://example.com:8443", b"http://127.0.0.1", b"https://[2001:db8::1]", b"https://a-b.example:1", b"https://1.2.3"]

    def corpus(self):
        lines = [json.dumps({"id": "r%d" % i, "method": method, "params": params}, ensure_ascii=i % 2 == 0).encode() for i, (method, params) in enumerate(self.METHODS)]
        out = [[b"\0", b"\0\0", line] for line in lines]
        out += [[b"\0", b"\0\0", data] for data in files_of(self.paths["schemas"], ["."], ".json", 1 << 16)]
        out += [[b"\1", struct.pack(">H", i), b"\n".join(lines[i:i + 4] + lines[i:i + 1]) + b"\n"] for i in range(len(lines))]
        out += [[b"\2", struct.pack(">H", i), b"".join(struct.pack(">I", len(line)) + line for line in lines[i:i + 3])] for i in range(len(lines))]
        out += [[b"\3", b"\0\0", json.dumps(self.CONFIGURATION).encode(), origin] for origin in self.ORIGINS]
        return out

    def change(self, rng, parts, other):
        parts = list(parts)
        if rng.random() < 0.3:
            parts[1] = struct.pack(">H", rng.getrandbits(16))
        at = 3 if len(parts) > 3 and rng.random() < 0.4 else 2
        parts[at] = mutate.mixed(rng, parts[at], other[-1], JSON_WORDS)
        return parts

    def session(self, parts, program):
        how, cuts, data = parts[:3]
        head = b"\3" + how + cuts
        if how == b"\3":
            checked_answer((yield head + struct.pack(">I", len(data)) + data + parts[3]))
            return
        answer = checked_answer((yield head + data))
        if how == b"\0":
            expected = strict_json(data)
            got = listed(answer)
            if (expected is None) != (got is None):
                broken("a JSON text is %s that is %s" % (("refused", "sound") if got is None else ("accepted", "none")), data)
            if expected != got:
                broken("a JSON text gives other values than it has", (expected, got))


# --- 7. The internal protocol. ------------------------------------------------------------------------------------------------------

KINDS = ["request", "reply", "chunk", "cancel", "storageRead", "storageWrite", "renderJob", "renderReply", "fatal", "view"]
CODES = ["INVALID_REQUEST", "DUPLICATE_ID", "UNSUPPORTED", "POLICY_DENIED", "TLS_ERROR", "NETWORK_ERROR", "TIMEOUT", "RESOURCE_LIMIT", "NO_DOCUMENT", "NO_HISTORY", "INVALID_SELECTOR", "STALE_NODE", "NOT_INTERACTABLE", "JS_EXCEPTION",
         "SERIALIZATION", "PROCESS_CRASH", "NO_HOST", "HANDED_OVER", "INTERNAL"]
COUNTER = re.compile(r"0|[1-9][0-9]{0,19}")
BASE64 = re.compile(r"(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?")


class Violation(Exception):
    pass


def counter(value):
    if type(value) is not str or not COUNTER.fullmatch(value) or int(value) >= 1 << 64:
        raise Violation("malformed")
    return int(value)


class Model:
    """What §8.3 says of a channel, written for this from the specification and schemas/ipc-v1.json, not from crates/wire."""

    MAY_SEND = [{"reply", "chunk", "fatal"}, {"reply", "chunk", "fatal", "storageWrite", "request"}, {"renderReply", "chunk", "fatal"}]

    def __init__(self, role, generation):
        self.role, self.generation = role, generation
        self.sent = 0
        self.open = {}
        self.asked, self.asked_open = 0, set()

    @staticmethod
    def frame(body):
        """The frame's kind, id, generation and payload."""
        if not body:
            raise Violation("length")
        if strict_json(body) is None:
            raise Violation("malformed")

        class Number(str):
            pass

        frame = json.loads(body, parse_int=Number, parse_float=Number)
        if type(frame) is not dict or set(frame) != {"v", "kind", "id", "generation", "payload"}:
            raise Violation("malformed")
        if type(frame["v"]) is not Number or frame["v"] != "1" or type(frame["kind"]) is not str:
            raise Violation("malformed")
        if frame["kind"] not in KINDS:
            raise Violation("kind")
        number, generation = counter(frame["id"]), counter(frame["generation"])
        if type(frame["payload"]) is not dict:
            raise Violation("malformed")
        return frame["kind"], number, generation, frame["payload"]

    @staticmethod
    def error(value):
        if type(value) is not dict or set(value) != {"code", "message"} or type(value["code"]) is not str or type(value["message"]) is not str or value["code"] not in CODES:
            raise Violation("malformed")
        return value["code"]

    def request(self):
        if len(self.open) >= 64:
            return "full"
        self.sent += 1
        self.open[self.sent] = None
        return "sent %d" % self.sent

    def child(self, body):
        kind, number, generation, payload = self.frame(body)
        if kind not in self.MAY_SEND[self.role]:
            raise Violation("kind")
        if generation != self.generation:
            raise Violation("generation")
        if kind in ("reply", "renderReply"):
            if number not in self.open or self.open[number] is not None:
                raise Violation("id")
            if payload.get("ok") is True:
                if set(payload) != {"ok", "streamed", "result"} or type(payload["streamed"]) is not bool or type(payload["result"]) is not dict:
                    raise Violation("malformed")
                if payload["streamed"]:
                    self.open[number] = (0, 0)
                else:
                    del self.open[number]
                return "reply %d ok%s" % (number, " streamed" if payload["streamed"] else "")
            if payload.get("ok") is not False or set(payload) != {"ok", "error"}:
                raise Violation("malformed")
            self.error(payload["error"])
            del self.open[number]
            return "reply %d failed" % number
        if kind == "chunk":
            if self.open.get(number) is None:
                raise Violation("id")
            following, before = self.open[number]
            if not {"sequence", "bytes", "eof"} <= set(payload) <= {"sequence", "bytes", "eof", "error"}:
                raise Violation("malformed")
            sequence, data, eof = counter(payload["sequence"]), payload["bytes"], payload["eof"]
            if type(data) is not str or not BASE64.fullmatch(data) or type(eof) is not bool:
                raise Violation("malformed")
            if "error" in payload:
                if not eof:
                    raise Violation("malformed")
                self.error(payload["error"])
            if sequence != following:
                raise Violation("sequence")
            length = len(data) // 4 * 3 - data.count("=")
            if length > 1 << 20 or before + length > 32 << 20:
                raise Violation("budget")
            if eof:
                del self.open[number]
            else:
                self.open[number] = (following + 1, before + length)
            return "chunk %d of %d%s%s" % (number, length, " eof" if eof else "", " failed" if "error" in payload else "")
        if kind == "fatal":
            return "fatal " + self.error(payload)
        return "write" if kind == "storageWrite" else "page"

    def page(self, body):
        kind, number, generation, _ = self.frame(body)
        if generation != self.generation:
            raise Violation("generation")
        if kind == "cancel":
            if not 1 <= number <= self.asked:
                raise Violation("id")
            return "cancelled %d" % number
        if kind != ("renderJob" if self.role == 2 else "request"):
            raise Violation("kind")
        if number != self.asked + 1 or len(self.asked_open) >= 64:
            raise Violation("id")
        self.asked = number
        self.asked_open.add(number)
        return "asked %d" % number

    def launcher(self, body, number):
        kind, got, generation, payload = self.frame(body)
        for sound, why in ((kind == "reply", "kind"), (got == number, "id"), (generation == self.generation, "generation"), (type(payload.get("ok")) is bool, "malformed")):
            if not sound:
                raise Violation(why)
        return "done" if payload["ok"] else "refused"


class Ipc(Target):
    """Parts: the role and generation (3 bytes), then a step each (src/ipc_cases.rt): its byte, a 2-byte id where it has one, and a frame's
    body where it has one, without its length."""

    program = "fuzz_cases"
    steps = True

    def _payload(self, rng):
        return rng.choice([
            {"ok": True, "streamed": False, "result": {}}, {"ok": True, "streamed": True, "result": {"a": [1]}}, {"ok": True, "streamed": True, "result": {}}, {"ok": False, "error": {"code": rng.choice(CODES), "message": "m"}},
            {"ok": True, "result": {}}, {"ok": None}, {}, {"code": rng.choice(CODES), "message": ""}, {"error": {"code": "INTERNAL", "message": "x"}}, {"code": "?", "message": 1},
            *[{"sequence": str(rng.choice((0, 0, 1, 2, 1 << 63))), "bytes": base64.b64encode(bytes(rng.choice((0, 1, 2, 3, 1000)))).decode(), "eof": rng.random() < 0.3} for _ in range(6)],
            {"sequence": "0", "bytes": rng.choice(("=", "A", "AA=A", "AAA=AAAA", "A===", "====", "AA==", "AAAA\n")), "eof": True}, {"sequence": 0, "bytes": "", "eof": False},
            {"sequence": "0", "bytes": "", "eof": True, "error": {"code": "TIMEOUT", "message": "m"}}, {"sequence": "0", "bytes": "", "eof": False, "error": {"code": "TIMEOUT", "message": "m"}}])

    def _frame(self, rng, generation, kinds):
        frame = {"v": 1, "kind": rng.choice(kinds) if rng.random() < 0.95 else rng.choice(KINDS + ["shout"]), "id": str(rng.choice((1, 1, 1, 2, 2, 3, 4, 64, 65, 0))),
                 "generation": str(generation if rng.random() < 0.98 else rng.choice((0, generation + 1, (1 << 64) - 1, 1 << 64))), "payload": self._payload(rng)}
        return json.dumps(frame).encode()

    def _step(self, rng, role, generation):
        way = rng.choice((0, 0, 1, 1, 1, 1, 1, 2, 3, 3, 4, 5))
        if way == 0:
            return b"\0"
        if way in (2, 4):
            return bytes([way]) + struct.pack(">H", rng.randrange(5))
        if way == 1:
            return b"\1" + self._frame(rng, generation, sorted(Model.MAY_SEND[role]))
        if way == 3:
            return b"\3" + self._frame(rng, generation, ["renderJob" if role == 2 else "request", "cancel"])
        return b"\5" + struct.pack(">H", 1) + self._frame(rng, generation, ["reply"])

    def make(self, rng):
        role, generation = rng.randrange(3), rng.choice((0, 7, 65535))
        return [struct.pack(">BH", role, generation)] + [self._step(rng, role, generation) for _ in range(rng.choice((2, 6, 20, 150)))]

    def corpus(self):
        import random
        rng = random.Random(0)
        return [self.make(rng) for _ in range(200)]

    def change(self, rng, parts, other):
        parts = list(parts)
        role, generation = struct.unpack(">BH", parts[0])
        at = 1 + rng.randrange(len(parts))
        way = rng.randrange(5)
        if way == 0:
            parts.insert(at, self._step(rng, role % 3, generation))
        elif way == 1 and at < len(parts):
            del parts[at]
        elif way == 2 and at < len(parts):
            parts.insert(at, parts[1 + rng.randrange(len(parts) - 1)])
        elif way == 3 and at < len(parts) and parts[at][0] in (1, 3, 5):
            head = 3 if parts[at][0] == 5 else 1
            parts[at] = parts[at][:head] + mutate.mixed(rng, parts[at][head:], other[-1], JSON_WORDS)
        else:
            parts[at:] = other[1 + rng.randrange(len(other)):] + parts[at:]
        return parts[:400]

    def session(self, parts, program):
        role, generation = struct.unpack(">BH", parts[0])
        role %= 3
        model = Model(role, generation)
        sent, expected = [], []
        for part in parts[1:]:
            if not part:
                continue
            way = part[0] % 6
            if way in (2, 4, 5):
                part = part[:3].ljust(3, b"\0") + part[3:]
            number = struct.unpack(">H", part[1:3])[0] if way in (2, 4, 5) else 0
            body = part[3 if way == 5 else 1:]
            sent.append(part[:3 if way in (2, 4, 5) else 1] + (struct.pack(">I", len(body)) + body if way in (1, 3, 5) else b""))
            ended = False
            try:
                if way == 0:
                    says = model.request()
                elif way == 1:
                    says = model.child(body)
                elif way == 2:
                    says = "cancel" if number in model.open else "no cancel"
                elif way == 3:
                    says = model.page(body)
                elif way == 4:
                    says = "closed" if number in model.asked_open else "was closed"
                    model.asked_open.discard(number)
                else:
                    says = model.launcher(body, number)
            except Violation as why:
                says = "violation %s" % why
                ended = way != 5
            expected.append("%s, open %d" % (says, len(model.open)))
            if ended:
                break
        answer = checked_answer((yield b"\4" + bytes([role]) + parts[0][1:] + b"".join(sent))).decode()
        for i, (says, line) in enumerate(zip(expected + ["nothing"], answer.split("\n"))):
            if says != line and (says != "nothing" or line):
                broken("a channel gives %s where it is to give %s" % (re.sub(r"\d+", "N", line), re.sub(r"\d+", "N", says)), "step %d: %s, not %s" % (i, line, says))


# --- 8. The view. ------------------------------------------------------------------------------------------------------------------

def view_says(body):
    """What schemas/view-v1.json says that a frame of a host's or of a worker's is, as src/view_cases.rt writes it: written for this from the schema,
    not from crates/wire. None for what is no frame of theirs."""
    if body[:1] == b"\2":
        if len(body) < 55:
            return None
        page, generation, layer, last, number, width, height, x, y, across, down, later = struct.unpack(">IQBBQIIIIIIQ", body[1:55])
        if layer > 1 or last > 1 or later or width > 3840 or height > 2160 or not across or not down or x + across > width or y + down > height or len(body) - 55 != across * down * 4:
            return None
        return "picture " + " ".join(map(str, (page, generation, layer, last, number, width, height, x, y, across, down)))
    if body[:1] != b"\1" or strict_json(body[1:]) is None:
        return None

    class Number(str):
        pass

    def has(value, needed, other=()):
        if type(value) is not dict or not set(needed) <= set(value) <= set(needed) | set(other):
            raise Violation("malformed")

    def one_of(value, names):
        if type(value) is not str or value not in names:
            raise Violation("malformed")
        return value

    def whole(value, low, high):
        if type(value) is not Number or not re.fullmatch("0|[1-9][0-9]*", value) or not low <= int(value[:12]) <= high or len(value) > 12:
            raise Violation("malformed")
        return int(value)

    def real(value):
        if type(value) is not Number or not math.isfinite(float(value)):
            raise Violation("malformed")
        return float(value)

    def flag(value):
        if type(value) is not bool:
            raise Violation("malformed")
        return int(value)

    def text(value, least, most):
        if type(value) is not str or not least <= len(value.encode()) <= most:
            raise Violation("malformed")
        return value

    STEPS = [a + b for a in ("move", "select") for b in ("Backward", "Forward", "WordBackward", "WordForward", "LineStart", "LineEnd", "Start", "End", "Up", "Down")]
    STEPS += ["delete" + b for b in ("Backward", "Forward", "WordBackward", "WordForward", "LineStart", "LineEnd")]
    MODIFIERS = ["Shift", "Control", "Alt", "Meta", "AltGraph", "CapsLock", "NumLock"]

    def pasted(event):
        if one_of(event["command"], ["copy", "cut", "paste", "selectAll"] + STEPS) == "paste":
            return text(event.get("text"), 0, 65536)
        if "text" in event:
            raise Violation("malformed")
        return ""

    def event(it):
        if type(it) is not dict:
            raise Violation("malformed")
        kind = one_of(it.get("type"), ["move", "down", "up", "out", "wheel", "keyDown", "keyUp", "text", "edit"])
        modifiers, strings, more = 0, [], []
        if kind in ("move", "down", "up", "wheel"):
            has(it, ["type", "x", "y"] + {"wheel": ["dx", "dy"], "move": []}.get(kind, ["button"]), ["modifiers"])
            for name in set(it) & {"x", "y", "dx", "dy"}:
                real(it[name])
            if "button" in it:
                one_of(it["button"], ["left", "middle", "right", "back", "forward"])
        elif kind == "out":
            has(it, ["type"], ["modifiers"])
        elif kind == "text":
            has(it, ["type", "text"])
            strings = [text(it["text"], 1, 65536)]
        elif kind == "edit":
            has(it, ["type", "command"], ["text"])
            strings = [pasted(it)]
        else:
            has(it, ["type", "key"], ["code", "modifiers"] + (["text", "repeat", "command"] if kind == "keyDown" else []))
            strings = [text(it["key"], 1, 64), text(it.get("code", ""), 0, 64), pasted(it) if "command" in it else text(it.get("text", ""), 0, 64)]
            more = [flag(it.get("repeat", False)), int("command" in it)]
        given = it.get("modifiers", [])
        if type(given) is not list:
            raise Violation("malformed")
        for name in given:
            modifiers += 1 << MODIFIERS.index(one_of(name, MODIFIERS))
        if len(set(given)) != len(given):
            raise Violation("malformed")
        return " ".join([kind] + [json.dumps(string, ensure_ascii=False) for string in strings] + [str(number) for number in more + [modifiers]])

    try:
        root = json.loads(body[1:], parse_int=Number, parse_float=Number)
        if type(root) is not dict or len(root) != 1:
            return None
        (name, it), = root.items()
        members = {"show": (["page", "width", "height", "scale"], ["dialogs"]), "hide": (["page"], []), "done": (["page"], []), "focus": (["page", "has"], ["from"]), "answer": (["page", "dialog", "accept"], ["text"]),
                   "input": (["page", "number", "generation", "events"], [])}
        if name not in members:
            return None
        has(it, *members[name])
        out, end = [whole(it["page"], 0, 1000000)], ""
        if name == "show":
            width, height, scale = whole(it["width"], 1, 3840), whole(it["height"], 1, 2160), real(it["scale"])
            if not 1 <= scale <= 4:
                return None
            parts = math.floor(scale * 120 + 0.5)
            across, down = (width * parts + 60) // 120, (height * parts + 60) // 120
            if across > 3840 or down > 2160:
                return None
            out += [width, height, parts, flag(it.get("dialogs", False)), across, down]
        elif name == "focus":
            out += [flag(it["has"]), 0]
            if "from" in it:
                out[-1] = 1 + ["start", "end"].index(one_of(it["from"], ["start", "end"]))
                if not it["has"]:
                    return None
        elif name == "answer":
            out += [counter(it["dialog"]), flag(it["accept"])]
            end = " " + json.dumps(text(it.get("text", ""), 0, 65536), ensure_ascii=False)
        elif name == "input":
            out += [counter(it["number"]), counter(it["generation"])]
            if type(it["events"]) is not list or not 1 <= len(it["events"]) <= 256:
                return None
            end = "".join("\n" + event(one) for one in it["events"])
        return name + " " + " ".join(map(str, out)) + end
    except Violation:
        return None


class View(Target):
    """Parts: a frame's body, which is all of a case (src/view_cases.rt)."""

    program = "fuzz_cases"
    fixed = ()
    EVENTS = [{"type": "move", "x": 1, "y": -2.5, "modifiers": ["Shift", "NumLock"]}, {"type": "down", "x": 1e2, "y": 2, "button": "left"}, {"type": "up", "x": 0, "y": 2, "button": "forward", "modifiers": []}, {"type": "out"},
              {"type": "wheel", "x": 1, "y": 2, "dx": 0, "dy": 120}, {"type": "keyDown", "key": "\u00e9", "code": "KeyE", "text": "\u00e9", "repeat": True, "modifiers": ["AltGraph"]}, {"type": "keyDown", "key": "v", "command": "paste", "text": "a\nb"},
              {"type": "keyDown", "key": "ArrowLeft", "command": "selectWordBackward", "modifiers": ["Control", "Shift"]}, {"type": "keyUp", "key": "a"}, {"type": "text", "text": "\u6f22"}, {"type": "edit", "command": "copy"}, {"type": "edit", "command": "paste", "text": ""}]
    WORDS = [b'"page"', b'"show"', b'"hide"', b'"input"', b'"focus"', b'"answer"', b'"done"', b'"from":"end"', b'"start"', b'"dialogs":true', b'"scale":1.25', b'"type"', b'"modifiers":["Alt"]', b'"CapsLock"', b'"command":"deleteLineEnd"',
             b'"moveUp"', b'"deleteUp"', b'"paste"', b'"text":""', b'"repeat":false', b'"key":""', b"3840", b"2160", b"1000001", b"4.004", b"0.997", b"1e999", b"18446744073709551616", b"1.0"]

    def corpus(self):
        words = [{"show": {"page": 0, "width": 800, "height": 600, "scale": 1}}, {"show": {"page": 1000000, "width": 3072, "height": 1728, "scale": 1.25, "dialogs": True}}, {"show": {"page": 0, "width": 960, "height": 540, "scale": 4, "dialogs": False}},
                 {"hide": {"page": 1}}, {"done": {"page": 0}}, {"focus": {"page": 0, "has": False}}, {"focus": {"page": 0, "has": True, "from": "start"}}, {"focus": {"page": 0, "has": True, "from": "end"}},
                 {"answer": {"page": 0, "dialog": "18446744073709551615", "accept": True, "text": "me"}}, {"answer": {"page": 0, "dialog": "1", "accept": False}}]
        # At the edges of what is taken, and past them.
        words += [{"show": {"page": 0, "width": width, "height": height, "scale": scale}} for width, height, scale in ((10, 10, 0.997), (10, 10, 4.003), (3840, 2160, 1.004), (3840, 2160, 1.005), (960, 540, 4), (961, 540, 4), (0, 1, 1))]
        words += [{"input": {"page": 0, "number": str(i), "generation": "7", "events": self.EVENTS[i:i + 3]}} for i in range(len(self.EVENTS))]
        out = [[b"\1" + json.dumps(word, ensure_ascii=i % 2 == 0).encode()] for i, word in enumerate(words)]
        for whole, at, size in (((4, 3), (0, 0), (4, 3)), ((3840, 2160), (3838, 2159), (2, 1)), ((5, 5), (1, 2), (2, 3))):
            out.append([struct.pack(">BIQBBQIIIIIIQ", 2, 0, 9, at[0] % 2, at[1] % 2, 12, *whole, *at, *size, 0) + bytes(range(size[0] * size[1] * 4))])
        return out

    def change(self, rng, parts, other):
        return [mutate.mixed(rng, parts[0], other[0], JSON_WORDS + self.WORDS)]

    def session(self, parts, program):
        answer = checked_answer((yield b"\5" + parts[0])).decode("utf-8")
        said = view_says(parts[0]) or "none"

        def plain(text):
            # A string may be escaped in more than one way.
            return re.sub(r'"(?:[^"\\]|\\.)*"', lambda found: repr(json.loads(found[0])), text)

        if plain(answer) != plain(said):
            broken("a frame of the view says something else than its schema", (said, answer))


# --- 9. The codec and font helper. --------------------------------------------------------------------------------------------------

def png_mended(data):
    """The PNG with the length and checksum that each of its chunks is to have, as far as its chunks can be told apart."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return data
    out, at = data[:8], 8
    while at + 8 <= len(data):
        (length,) = struct.unpack_from(">I", data, at)
        kind = data[at + 4:at + 8]
        body = data[at + 8:at + 8 + length]
        out += struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        at += 12 + length
    return out


def chunks_of(data):
    at, out = 8, []
    while at + 8 <= len(data):
        (length,) = struct.unpack_from(">I", data, at)
        out.append((at, data[at + 4:at + 8], data[at + 8:at + 8 + length]))
        at += 12 + length
    return out


class Codec(Target):
    """Parts: what (image, font, text, frame), its MIME type or nothing, the file or the frame, and a number that the jobs after it come from."""

    program = "codec"
    arguments = ("fonts",)
    cpu_seconds = 60.0
    memory = None
    statuses = (2,)
    first = 1
    # The helper keeps the parts of a file, the rows of a picture and a font that is not unloaded for the jobs after them, so that both
    # programs have to run the same jobs.
    plain_every = 1
    fixed = (0, 1, 3)
    FRAMES = [{"selfTest": {}}, {"part": {"bytes": "AAAA"}}, {"encodePng": {"width": 2, "height": 1, "bytes": "AAAAAAAAAAA="}}, {"unloadFont": {"fontId": "18"}}, {"fontFeatures": {"fontId": "0"}}, {"fontAxes": {"fontId": "3"}},
              {"fontMetrics": {"fontId": "0", "size": 1024, "variations": []}}, {"covers": {"fontId": "0", "codePoints": [97, 65039, 1114111]}}, {"bidiLevels": {"codePoints": [1488, 40, 97, 41], "direction": "auto"}},
              {"rasterGlyph": {"fontId": "0", "glyphId": "40", "size": 1024, "x": 3, "variations": []}}]

    def plain(self, answer):
        # The sanitized helper has the coverage map for a descriptor, so that those which selfTest opens have other numbers. An error's
        # number is negative, and stays.
        return re.sub(rb'"(openPasswd|openWrite|socket)":[0-9]+', b"", re.sub(rb'"(id|fontId|pid|parentPid)":"?-?[0-9]+"?', b"", answer))

    def corpus(self):
        wpt = self.paths["wpt"]
        out = []
        # Its ICC profile makes Little CMS's interpolation add signed numbers past 32 bits: a build without -fwrapv is seen by it.
        with open(os.path.join(wpt, "images/wide-gamut-pattern.png"), "rb") as file:
            out.append([b"image", b"image/png", file.read(), b"\0\0"])
        for mime, ends in ((b"image/png", ".png"), (b"image/jpeg", ".jpg")):
            out += [[b"image", mime, data, b"\0\0"] for data in files_of(wpt, ["images", "css/css-color", "css/css-images", "css/css-backgrounds", "css/support"], ends)]
        for data in files_of(wpt, ["fonts", "css/css-fonts", "css/WOFF2", "css/css-values"], (".ttf", ".otf", ".woff2", ".woff"), 1 << 16):
            out.append([b"font", b"", data, b"\0\0"])
        out += [[b"text", b"", text.encode("utf-32-le"), b"\0\0"] for text in ("abc fi", "\u0627\u0644\u0633\u0644\u0627\u0645 (abc) 123", "\u05d0\u202eb\u202c\u2067c\u2069", "\u0915\u094d\u0937\u093f", "e\u0301\ufe0f\u200d\U0001f468")]
        out += [[b"frame", b"", json.dumps(frame).encode(), b"\0\0"] for frame in self.FRAMES]
        return out

    def _png(self, rng, data, other):
        """A PNG with one of its chunks changed, dropped, doubled or taken from another, its pixels changed before they are deflated."""
        chunks = [(kind, body) for _, kind, body in chunks_of(data)]
        if not chunks:
            return data
        at = rng.randrange(len(chunks))
        kind, body = chunks[at]
        way = rng.randrange(6)
        if way == 0 and kind in (b"IDAT", b"iCCP", b"zTXt"):
            head = body.find(b"\0") + 2 if kind != b"IDAT" else 0
            whole = zlib.decompressobj()
            try:
                raw = whole.decompress(body[head:], 1 << 20)
            except zlib.error:
                raw = b""
            chunks[at] = (kind, body[:head] + zlib.compress(mutate.bytes_of(rng, raw, body)))
        elif way == 1:
            del chunks[at]
        elif way == 2:
            chunks.insert(rng.randrange(len(chunks)), chunks[at])
        elif way == 3 and other[:4] == b"\x89PNG":
            others = chunks_of(other)
            if others:
                chunks.insert(1 + rng.randrange(len(chunks)), others[rng.randrange(len(others))][1:])
        elif kind == b"IHDR" and len(body) == 13:
            fields = list(struct.unpack(">IIBBBBB", body))
            i = rng.randrange(7)
            fields[i] = rng.choice(((0, 1, 2, 3, 7, 9, 31, 2048, 1 << 31) if i < 2 else (0, 1, 2, 3, 4, 6, 8, 16)))
            chunks[at] = (kind, struct.pack(">IIBBBBB", *fields))
        else:
            chunks[at] = (kind, mutate.bytes_of(rng, body, other))
        return data[:8] + b"".join(struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body)) for kind, body in chunks)

    def change(self, rng, parts, other):
        what, mime, data, _ = parts
        number = struct.pack(">H", rng.getrandbits(16))
        if what == b"frame":
            return [what, mime, mutate.mixed(rng, data, other[2][:200], JSON_WORDS), number]
        if what == b"text":
            points = data
            for _ in range(rng.choice((1, 3))):
                points = mutate.bytes_of(rng, points, struct.pack("<8I", *(rng.choice((rng.randrange(0x3000), 0x202A + rng.randrange(5), 0x2066 + rng.randrange(4), 0x590 + rng.randrange(0x200), rng.randrange(0x110000))) for _ in range(8))))
            return [what, mime, points, number]
        if data[:4] == b"\x89PNG" and rng.random() < 0.7:
            return [what, mime, self._png(rng, data, other[2]), number]
        for _ in range(rng.choice((1, 1, 2, 6))):
            data = mutate.bytes_of(rng, data, other[2])
        # A font's tables are found by a directory at its start, where a change does the most.
        if what == b"font" and rng.random() < 0.4 and len(data) > 300:
            data = mutate.bytes_of(rng, data[:300], other[2][:300])[:300].ljust(300, b"\0") + data[300:]
        return [what, mime, png_mended(data) if rng.random() < 0.8 else data, number]

    def _job(self, program, job):
        """Sends a job and gives its result's name and value, and what it streams."""
        number = program.next_id
        program.next_id += 1
        body = json.dumps({"v": 1, "kind": "renderJob", "id": str(number), "generation": "0", "payload": job}).encode()
        frame = self._reply((yield body), number, "renderReply")
        if frame["ok"] is not True:
            error = frame["error"]
            if error["code"] not in ("UNSUPPORTED", "RESOURCE_LIMIT") and not ("rasterGlyph" in job and error["code"] == "INVALID_REQUEST"):
                broken("a job fails with %s: %s" % (error["code"], error["message"]))
            return "error", frame["error"], b""
        ((name, value),) = frame["result"].items()
        return name, value, (yield from self._streamed(number, frame))

    def _streamed(self, number, frame):
        """What the job's answer `frame` streams after itself, to its end."""
        streamed, following, data = frame["streamed"], 0, b""
        while streamed:
            chunk = self._reply((yield None), number, "chunk")
            if chunk["sequence"] != str(following):
                broken("a chunk is out of its order")
            following += 1
            data += base64.b64decode(chunk["bytes"], validate=True)
            streamed = not chunk["eof"]
        return data

    @staticmethod
    def _reply(answer, number, kind):
        nodes = strict_json(answer) if len(answer) < 4096 else True
        if nodes is None:
            broken("a frame of the helper's is not the protocol's", answer[:200])
        frame = json.loads(answer)
        if set(frame) != {"v", "kind", "id", "generation", "payload"} or frame["kind"] != kind or frame["id"] != str(number):
            broken("a frame of the helper's is not the one that is due", answer[:200])
        return frame["payload"]

    def session(self, parts, program):
        import random
        what, mime, data, number = parts
        rng = random.Random(number)
        if what == b"frame":
            # Whatever it is: the helper answers it, or ends as at a frame that is not the protocol's.
            identity = program.next_id
            program.next_id += 1
            payload = data if b'"payload"' in data else b'{"v":1,"kind":"renderJob","id":"%d","generation":"0","payload":%s}' % (identity, data)
            if not payload:
                return
            try:
                answer = yield payload
            except Ended:
                if program.status != 2:
                    raise
                return
            if strict_json(answer) is None:
                broken("a frame of the helper's is not the protocol's", answer[:200])
            answer = json.loads(answer)
            if answer["payload"]["ok"] is True:
                yield from self._streamed(answer["id"], answer["payload"])
            return
        if what == b"image":
            name, value, pixels = yield from self._job(program, {"decodeImage": {"mime": mime.decode(), "bytes": base64.b64encode(data).decode()}})
            if name == "image":
                if value["stride"] != 4 * value["width"] or len(pixels) != value["stride"] * value["height"] or not 0 < len(pixels) <= 16 << 20:
                    broken("a picture has not the pixels that it says", str(value))
                if any(max(pixels[i:i + 3]) > pixels[i + 3] for i in range(0, min(len(pixels), 4000), 4)):
                    broken("a picture's pixels are not premultiplied")
            return
        points = [97, 102, 105, 32, 0x627, 0x644, 0x915, 0x94D, 0x937, 0x301, 0xFE0F, 0x1F468, 0x200D, 48]
        face = "0"
        loaded = None
        if what == b"font":
            name, value, _ = yield from self._job(program, {"loadFont": {"bytes": base64.b64encode(data).decode()}})
            if name == "error":
                return
            face = loaded = value["fontId"]
            rng.shuffle(points)
        else:
            points = [point for (point,) in struct.iter_unpack("<I", data[:len(data) // 4 * 4]) if point < 0xD800 or 0xE000 <= point < 0x110000][:4000]
            face = str(rng.randrange(18))
            name, value, _ = yield from self._job(program, {"bidiLevels": {"codePoints": points, "direction": rng.choice(("ltr", "rtl", "auto"))}})
            if name != "bidi" or len(base64.b64decode(value["levels"])) != len(points):
                broken("a paragraph has not a level for each code point")
        size = rng.choice((1, 64, 640, 1024, 1024, 6400, 262144))
        variations = [{"tag": rng.choice(("wght", "wdth", "opsz", "XXXX")), "value": rng.choice((0, 400000, 900000, -32768000, 32768000))} for _ in range(rng.choice((0, 0, 1, 3)))]
        yield from self._job(program, {"fontMetrics": {"fontId": face, "size": size, "variations": variations}})
        yield from self._job(program, {"fontFeatures": {"fontId": face}})
        yield from self._job(program, {"fontAxes": {"fontId": face}})
        yield from self._job(program, {"covers": {"fontId": face, "codePoints": points}})
        cut = rng.randrange(1 + min(len(points), 8))
        features = [{"tag": tag, "value": rng.choice((0, 1, 65535))} for tag in rng.sample(["liga", "kern", "smcp", "frac", "ss01", "init", "calt"], rng.randrange(4))]
        name, value, _ = yield from self._job(program, {"shapeText": {"fontId": face, "size": size, "codePoints": points, "before": points[:cut], "after": points[-cut:] if cut else [], "direction": rng.choice(("ltr", "rtl")), "script": rng.choice(("Latn", "Arab", "Deva", "Zyyy")),
                                                                       "language": rng.choice(("en", "ar", "tr")), "features": features, "variations": variations}})
        glyphs = [rng.randrange(8), rng.getrandbits(16)] + self._glyphs(value)[:6]
        for glyph in glyphs:
            name, value, _ = yield from self._job(program, {"rasterGlyph": {"fontId": face, "glyphId": str(glyph), "size": size, "x": rng.randrange(64), "variations": variations}})
            if name == "mask" and len(base64.b64decode(value["alpha"])) != value["width"] * value["height"]:
                broken("a glyph's mask has not the size that it says", str(value)[:200])
        if loaded is not None:
            yield from self._job(program, {"unloadFont": {"fontId": loaded}})

    @staticmethod
    def _glyphs(value):
        """The glyph numbers of a shaped run."""
        glyphs = value.get("glyphs") if isinstance(value, dict) else value
        if isinstance(glyphs, list):
            return [glyph["glyphId"] for glyph in glyphs][:100]
        return []


TARGETS = {"parser": Parser, "js": Js, "css": Css, "dom": Dom, "url": Url, "wire": Wire, "ipc": Ipc, "view": View, "codec": Codec}
