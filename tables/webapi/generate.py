"""Writes crates/webapi/src/interfaces.rt, the tables a realm's Web IDL interfaces are made from, from the binding model
(bindings.py) of Flint's profile and deps.lock's WPT snapshot.

    generate.py wpt/interfaces/dom.idl > crates/webapi/src/interfaces.rt

The argument is any IDL file of the snapshot's folder; the profile names the files read. //tables/webapi:interfaces_test
runs this on the locked snapshot and compares the output with the file in the tree.

Every operation, constructor and accessor the bindings write by hand has a number and a constant that names it. Those
that differ only in a name are not written one by one: event handler attributes, attributes that [Reflect] a content
attribute, and the setters of [Replaceable] and [PutForwards] attributes each have a shared function, which the realm
makes with the member's place in the tables.
"""

import json
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bindings  # noqa: E402
import idl  # noqa: E402

HANDLER_TYPES = {"EventHandlerNonNull": 0, "OnErrorEventHandlerNonNull": 1, "OnBeforeUnloadEventHandlerNonNull": 2}
# Rattle proves tables of at most this many scalars.
LIMIT = 65536

ATTRIBUTE, OPERATION, CONSTANT, HANDLER, REFLECTED, REPLACEABLE, FORWARDED, STRINGIFIER = range(8)
KINDS = ["ATTRIBUTE", "OPERATION", "CONSTANT", "HANDLER", "REFLECTED", "REPLACEABLE", "FORWARDED", "STRINGIFIER"]
STATIC, UNFORGEABLE, UNSCOPABLE, SECURE, ITERATOR, NULL_EMPTY = (1 << i for i in range(6))
CALLBACK, NAMESPACE, GLOBAL, INDEXED, NAMED, NAMED_SETTER, NAMED_DELETER, OVERRIDE, UNENUMERABLE, VALUES = (
    1 << i for i in range(10))
F_CONSTRUCTOR, F_OPERATION, F_GETTER, F_SETTER = range(4)
F_STATIC, F_PROMISE, F_LENIENT = 1, 2, 4
REFLECT_TYPES = {"DOMString": 0, "USVString": 0, "boolean": 1}
REFLECT_URL = 2


class TableError(Exception):
    pass


def constant(name):
    """An IDL name as a constant's: innerHTML is INNER_HTML, URLSearchParams URL_SEARCH_PARAMS, HTMLIFrameElement HTML_IFRAME_ELEMENT,
    CanvasRenderingContext2D CANVAS_RENDERING_CONTEXT_2D."""
    name = name.replace("IFrame", "Iframe").replace("Context2D", "Context_2d")
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return re.sub(r"([A-Z])([A-Z][a-z])", r"\1_\2", name).upper()


def _has(definition, name):
    return any(a["name"] == name for a in definition["attributes"])


def _value(definition, name):
    for a in definition["attributes"]:
        if a["name"] == name:
            return a["value"]
    return None


def _index(names, name):
    if name not in names:
        names.append(name)
    return names.index(name)


class Tables:
    """The rows of the tables, made from a model."""

    def __init__(self, model):
        self.interfaces = []
        self.members = []
        self.functions = []
        self.handlers = []
        self.contents = []
        self.forwards = []
        self.aliases = []
        self.order = [i["name"] for i in model["interfaces"]]
        for number, interface in enumerate(model["interfaces"]):
            self._interface(number, interface)

    def _function(self, name, interface, kind, required, flags):
        if any(name == f[0] for f in self.functions):
            raise TableError(f"two functions are named {name}")
        self.functions.append((name, interface, kind, required, flags))
        return len(self.functions)

    def _interface(self, number, interface):
        name = interface["name"]
        flags = {"callback interface": CALLBACK, "namespace": NAMESPACE}.get(interface["kind"], 0)
        if _has(interface, "Global"):
            flags |= GLOBAL
        if _has(interface, "LegacyOverrideBuiltIns"):
            flags |= OVERRIDE
        if _has(interface, "LegacyUnenumerableNamedProperties"):
            flags |= UNENUMERABLE
        alias = _value(interface, "LegacyWindowAlias")
        if alias is not None:
            self.aliases += [(name, number) for name in ([alias] if isinstance(alias, str) else alias)]
        constructor = 0
        if interface["constructors"]:
            constructor = self._function(f"NEW_{constant(name)}", number, F_CONSTRUCTOR, interface["length"], 0)
        first = len(self.members)
        for member in interface["members"]:
            flags |= self._member(number, name, member)
        parent = 0 if interface["inherits"] is None else self.order.index(interface["inherits"]) + 1
        self.interfaces.append((name, parent, constructor, interface["length"], first, len(self.members) - first, flags))

    def _member(self, number, interface, m):
        """Adds a member's rows, and gives the flags it sets on its interface."""
        kind = m["kind"]
        flags = 0
        if m.get("static"):
            flags |= STATIC
        for attribute, flag in (("LegacyUnforgeable", UNFORGEABLE), ("Unscopable", UNSCOPABLE), ("SecureContext", SECURE)):
            if _has(m, attribute):
                flags |= flag
        prefix = constant(interface)
        if kind == "const":
            if m["value"]["kind"] != "number":
                raise TableError(f"{interface}.{m['name']} is a constant that is no number")
            self.members.append((m["name"], CONSTANT, int(m["value"]["value"], 0), 0, flags))
            return 0
        if kind == "attribute":
            self._attribute(number, prefix, m, flags)
            return 0
        if kind == "iterable":
            if m["key"] is None:
                return VALUES
            for name, required in (("entries", 0), ("keys", 0), ("values", 0), ("forEach", 1)):
                f = self._function(f"{prefix}_{constant(name)}", number, F_OPERATION, required, 0)
                self.members.append((name, OPERATION, f, required, ITERATOR if name == "entries" else 0))
            return 0
        if kind == "setlike" and not m["readonly"]:
            # Web IDL §3.7.12: what script has of a set, and what changes it.
            self._attribute(number, prefix, {"name": "size", "type": {"name": "unsigned long", "generic": None, "nullable": False, "attributes": []}, "readonly": True, "stringifier": False, "inherit": False,
                                             "static": False, "attributes": []}, flags)
            for name, required in (("entries", 0), ("keys", 0), ("values", 0), ("forEach", 1), ("has", 1), ("add", 1), ("delete", 1), ("clear", 0)):
                f = self._function(f"{prefix}_{constant(name)}", number, F_OPERATION, required, 0)
                self.members.append((name, OPERATION, f, required, ITERATOR if name == "values" else 0))
            return 0
        if kind == "stringifier":
            self._stringifier(number, prefix, flags)
            return 0
        if kind != "operation":
            raise TableError(f"{interface} has a member of a kind the tables lack, {kind}")
        special = 0
        for o in m.get("overloads", [m]):
            special |= self._special(interface, o)
            if o.get("stringifier"):
                raise TableError(f"{interface} has a stringifier operation, which the tables lack")
        if m["name"] is not None:
            f_flags = F_STATIC if m["static"] else 0
            promises = {o["type"]["name"] == "Promise" or o["type"]["generic"] == "Promise" for o in m["overloads"]}
            if len(promises) != 1:
                raise TableError(f"{interface}.{m['name']} returns a promise from some overloads only")
            if True in promises:
                f_flags |= F_PROMISE
            name = f"{'STATIC_' if m['static'] else ''}{prefix}_{constant(m['name'])}"
            f = self._function(name, number, F_OPERATION, m["length"], f_flags)
            self.members.append((m["name"], OPERATION, f, m["length"], flags))
        return special

    def _special(self, interface, o):
        special = o.get("special")
        if special is None:
            return 0
        key = o["arguments"][0]["type"]["name"]
        found = {("getter", "unsigned long"): INDEXED, ("getter", "DOMString"): NAMED,
                 ("setter", "DOMString"): NAMED_SETTER, ("deleter", "DOMString"): NAMED_DELETER}.get((special, key))
        if found is None:
            raise TableError(f"{interface} has a {special} of {key}, which the tables lack")
        return found

    def _stringifier(self, number, prefix, flags):
        f = self._function(f"{prefix}_TO_STRING", number, F_OPERATION, 0, 0)
        self.members.append(("toString", STRINGIFIER, f, 0, flags & UNFORGEABLE))

    def _attribute(self, number, prefix, m, flags):
        name, t = m["name"], m["type"]
        f_flags = F_STATIC if m["static"] else 0
        if t["name"] == "Promise" or t["generic"] == "Promise":
            f_flags |= F_PROMISE
        if _has(m, "LegacyLenientThis"):
            f_flags |= F_LENIENT
        if t["generic"] is None and t["name"] in HANDLER_TYPES:
            row = (name, HANDLER_TYPES[t["name"]])
            others = [h for h in self.handlers if h[0] == name and h != row]
            # onerror is an OnErrorEventHandler on every target that has the global handlers, and an EventHandler on
            # the others: one name then has a row for each type.
            if row not in self.handlers:
                self.handlers.append(row)
            if len(others) > 1:
                raise TableError(f"{name} has three types of handler")
            self.members.append((name, HANDLER, self.handlers.index(row), 1 if f_flags & F_LENIENT else 0, flags))
            return
        forwards = _value(m, "PutForwards")
        reflects = (_has(m, "Reflect") or _has(m, "ReflectURL")) and forwards is None
        # A number that reflects has its own limits and default, which its functions know.
        if reflects and t["generic"] is None and t["name"] in ("long", "unsigned long"):
            reflects = False
        if reflects:
            if _has(m, "ReflectURL"):
                kind = REFLECT_URL
            elif t["generic"] is None and not t["nullable"] and t["name"] in REFLECT_TYPES:
                kind = REFLECT_TYPES[t["name"]]
            else:
                raise TableError(f"{prefix}.{name} reflects a type the tables lack, {t['name']}")
            if m["readonly"]:
                raise TableError(f"{prefix}.{name} reflects and is read-only, which the tables lack")
            if any(a["name"] == "LegacyNullToEmptyString" for a in t["attributes"]):
                flags |= NULL_EMPTY
            content = _value(m, "ReflectURL") or _value(m, "Reflect")
            content = content.strip('"') if content else name.lower()
            self.members.append((name, REFLECTED, _index(self.contents, content), kind, flags))
        else:
            getter = self._function(f"{prefix}_{constant(name)}", number, F_GETTER, 0, f_flags)
            if forwards is not None:
                self.members.append((name, FORWARDED, getter, _index(self.forwards, forwards), flags))
            elif _has(m, "Replaceable"):
                self.members.append((name, REPLACEABLE, getter, 0, flags))
            else:
                setter = 0
                if not m["readonly"]:
                    setter = self._function(f"SET_{prefix}_{constant(name)}", number, F_SETTER, 1, f_flags & ~F_PROMISE)
                self.members.append((name, ATTRIBUTE, getter, setter, flags))
        if m["stringifier"]:
            self._stringifier(number, prefix, flags)


HEADER = '''// Derived from web-platform-tests (BSD-3-Clause): licenses/web-platform-tests.txt.
// Derived from the WHATWG standards (BSD-3-Clause): licenses/whatwg.txt.
// Derived from the W3C specifications (W3C-Software-2023): licenses/w3c-software.txt.
// This software or document includes material copied from or derived from
// CSS Object Model (CSSOM), https://drafts.csswg.org/cssom-1/;
// CSSOM View Module Level 1, https://drafts.csswg.org/cssom-view-1/;
// File API, https://w3c.github.io/FileAPI/;
// High Resolution Time, https://w3c.github.io/hr-time/;
// Web Cryptography API Level 2, https://w3c.github.io/webcrypto/;
// Content Security Policy Level 3, https://w3c.github.io/webappsec-csp/;
// Referrer Policy, https://w3c.github.io/webappsec-referrer-policy/;
// Scalable Vector Graphics (SVG) 2, https://w3c.github.io/svgwg/svg2-draft/;
// MathML Core, https://w3c.github.io/mathml-core/;
// Geometry Interfaces Module Level 1, https://drafts.csswg.org/geometry-1/;
// UI Events, https://w3c.github.io/uievents/;
// Pointer Events, https://w3c.github.io/pointerevents/;
// Input Events Level 2, https://w3c.github.io/input-events/;
// Intersection Observer, https://w3c.github.io/IntersectionObserver/;
// Performance Timeline, https://w3c.github.io/performance-timeline/;
// User Timing, https://w3c.github.io/user-timing/;
// Resource Timing, https://w3c.github.io/resource-timing/;
// Navigation Timing Level 2, https://w3c.github.io/navigation-timing/;
// Resize Observer Module Level 1, https://drafts.csswg.org/resize-observer-1/.
// Copyright © 2026 World Wide Web Consortium. https://www.w3.org/copyright/software-license-2023/

//! The Web IDL interfaces a page's realm has, written by tables/webapi/generate.py from Flint's profile
//! (tables/webapi/profile.json) and deps.lock's WPT snapshot (interfaces/*.idl): do not edit.
//! //tables/webapi:interfaces_test checks that it is what they generate.
//!
//! An interface comes after the one it inherits from. A function's number is one of the constants at the end; 0 is
//! no function.
'''


def _table(out, doc, name, row, rows):
    out.append("")
    out += [f"/// {line}" for line in doc]
    out.append(f"pub const {name}: [{row}; {len(rows)}] = [")
    out += [f"    {r}," for r in rows]
    out.append("];")


def _flags(out, doc, prefix, names, type_):
    out.append("")
    out.append(f"/// {doc}")
    for i, name in enumerate(names):
        out.append(f"pub const {prefix}{name}: {type_} = {1 << i};")


def write(tables):
    out = [HEADER.rstrip("\n")]
    scalars = sum(len(r[0]) + 6 for r in tables.interfaces) + sum(len(r[0]) + 4 for r in tables.members)
    if scalars > LIMIT:
        raise TableError(f"the tables have {scalars} scalars, more than {LIMIT}")
    out.append("")
    out.append("/// The kinds of member, and what a member's two numbers are: an attribute's getter and setter; an operation's or")
    out.append("/// a stringifier's function and length; a constant's value; an event handler attribute's place in HANDLERS, and 1")
    out.append("/// if it is [LegacyLenientThis]; a reflecting attribute's place in CONTENT_ATTRIBUTES and its REFLECT type; a")
    out.append("/// [Replaceable] attribute's getter; a [PutForwards] attribute's getter and its place in FORWARDS.")
    for i, name in enumerate(KINDS):
        out.append(f"pub const {name}: u8 = {i};")
    _flags(out, "A member's flags. ITERATOR: the function is @@iterator too. NULL_EMPTY: setting null sets the empty string.",
           "", ["STATIC", "UNFORGEABLE", "UNSCOPABLE", "SECURE_CONTEXT", "ITERATOR", "NULL_EMPTY"], "u8")
    _flags(out, "An interface's flags. VALUES: it is iterable by its indexed values, with Array.prototype's methods.",
           "", ["CALLBACK", "NAMESPACE", "GLOBAL", "INDEXED_GETTER", "NAMED_GETTER", "NAMED_SETTER", "NAMED_DELETER",
                "OVERRIDE_BUILTINS", "UNENUMERABLE_NAMES", "VALUES"], "u16")
    out.append("")
    out.append("/// The kinds of function.")
    for i, name in enumerate(["CONSTRUCTOR", "METHOD", "GETTER", "SETTER"]):
        out.append(f"pub const {name}: u8 = {i};")
    _flags(out, "A function's flags: it needs no this, it returns a promise (which what it throws rejects), or it returns\n"
           "/// undefined for a this of another interface.", "", ["NO_THIS", "PROMISE", "LENIENT_THIS"], "u8")
    out.append("")
    out.append("/// The types a reflecting attribute may have.")
    for i, name in enumerate(["REFLECT_STRING", "REFLECT_BOOLEAN", "REFLECT_URL"]):
        out.append(f"pub const {name}: u32 = {i};")
    out.append("")
    out.append("/// The types of event handler: an ordinary one, onerror's and onbeforeunload's.")
    for i, name in enumerate(["HANDLER_EVENT", "HANDLER_ERROR", "HANDLER_BEFORE_UNLOAD"]):
        out.append(f"pub const {name}: u8 = {i};")
    _table(out, ["Each interface: its name, 1 more than the place of the one it inherits from or 0, its constructor or 0, its",
                 "length, its first member's place in MEMBERS and how many it has, and its flags."],
           "INTERFACES", "(&[u8], u8, u32, u32, u32, u32, u16)",
           [f'(b"{n}", {p}, {c}, {l}, {first}, {count}, {f})' for n, p, c, l, first, count, f in tables.interfaces])
    _table(out, ["The members, each interface's together: name, kind, its two numbers and its flags."],
           "MEMBERS", "(&[u8], u8, u32, u32, u8)",
           [f'(b"{n}", {k}, {a}, {b}, {f})' for n, k, a, b, f in tables.members])
    _table(out, ["Function n is entry n - 1: its interface's place, its kind, how many arguments it requires, and its flags."],
           "FUNCTIONS", "(u8, u8, u8, u8)", [f"({i}, {k}, {r}, {f})" for _, i, k, r, f in tables.functions])
    _table(out, ["The event handler attributes and their types."], "HANDLERS", "(&[u8], u8)",
           [f'(b"{n}", {t})' for n, t in tables.handlers])
    _table(out, ["The content attributes that attributes reflect."], "CONTENT_ATTRIBUTES", "&[u8]",
           [f'b"{n}"' for n in tables.contents])
    _table(out, ["The attributes that [PutForwards] attributes set."], "FORWARDS", "&[u8]",
           [f'b"{n}"' for n in tables.forwards])
    _table(out, ["The interfaces a Window has under a second name: the name and the interface's place."],
           "WINDOW_ALIASES", "(&[u8], u8)", [f'(b"{n}", {i})' for n, i in tables.aliases])
    out.append("")
    out.append("/// The interfaces' places.")
    for i, (name, *_) in enumerate(tables.interfaces):
        out.append(f"pub const I_{constant(name)}: u8 = {i};")
    out.append("")
    out.append("/// The functions' numbers.")
    for i, (name, *_) in enumerate(tables.functions):
        out.append(f"pub const {name}: u32 = {i + 1};")
    names = re.findall(r"^pub const (\w+):", "\n".join(out), re.M)
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise TableError(f"constants defined twice: {', '.join(twice)}")
    return "\n".join(out) + "\n"


def read(folder, profile):
    definitions = []
    for name in profile["files"]:
        with open(os.path.join(folder, name + ".idl"), encoding="utf-8") as source:
            definitions += idl.parse(source.read())
    return bindings.model(definitions, profile)


def main(arguments):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "profile.json"), encoding="utf-8") as source:
        profile = json.load(source)
    sys.stdout.write(write(Tables(read(os.path.dirname(os.path.realpath(arguments[0])), profile))))


if __name__ == "__main__":
    main(sys.argv[1:])
