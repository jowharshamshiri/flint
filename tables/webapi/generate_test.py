"""Tests of the interface tables' generator (generate.py): the tables of small interfaces, row by row, what it refuses,
and rules that the tables of Flint's profile keep.

    generate_test.py wpt/interfaces/dom.idl
"""

import json
import os
import sys

FAILURES = []


def check(condition, what):
    print(f"{'ok  ' if condition else 'FAIL'} {what}")
    if not condition:
        FAILURES.append(what)


def main(argv):
    sys.dont_write_bytecode = True
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    import bindings
    import generate as g
    import idl

    def tables(text):
        definitions = idl.parse(text)
        names = [d["name"] for d in definitions if d["kind"] in ("interface", "namespace", "callback interface")]
        return g.Tables(bindings.model(definitions, {"files": [], "interfaces": {n: {} for n in names}}))

    def refused(text, fragment, what):
        try:
            g.write(tables(text))
            check(False, what)
        except g.TableError as e:
            check(fragment in str(e), f"{what} ({e})")

    check([g.constant(n) for n in ("innerHTML", "URLSearchParams", "createElementNS", "ELEMENT_NODE", "atob")]
          == ["INNER_HTML", "URL_SEARCH_PARAMS", "CREATE_ELEMENT_NS", "ELEMENT_NODE", "ATOB"], "IDL names as constants")

    t = tables("""
    [Exposed=Window] interface B : A { constructor(long x, optional long y); };
    [Exposed=Window] interface A {
      const unsigned short TEN = 0x0A;
      readonly attribute long size;
      [LegacyUnforgeable] stringifier attribute USVString text;
      [Unscopable] undefined run(long x);
      undefined run(long x, long y);
      static Promise<any> load(DOMString u);
    };
    """)
    check([(i[0], i[1], i[2], i[3], i[5]) for i in t.interfaces] == [("A", 0, 0, 0, 6), ("B", 1, 7, 1, 0)],
          "an interface names its parent, constructor, length and how many members it has")
    check(t.members == [("TEN", g.CONSTANT, 10, 0, 0), ("size", g.ATTRIBUTE, 1, 0, 0),
                        ("text", g.ATTRIBUTE, 2, 3, g.UNFORGEABLE), ("toString", g.STRINGIFIER, 4, 0, g.UNFORGEABLE),
                        ("run", g.OPERATION, 5, 1, g.UNSCOPABLE), ("load", g.OPERATION, 6, 1, g.STATIC)],
          "constants, attributes, a stringifier, overloads together and a static operation")
    check(tables("[Exposed=Window, LegacyWindowAlias=One] interface A {}; [Exposed=Window, LegacyWindowAlias=(Two,Three)] interface B {};").aliases
          == [("One", 0), ("Two", 1), ("Three", 1)], "an interface has one alias or several")
    check([f[0] for f in t.functions] == ["A_SIZE", "A_TEXT", "SET_A_TEXT", "A_TO_STRING", "A_RUN", "STATIC_A_LOAD", "NEW_B"]
          and t.functions[5][4] == g.F_STATIC | g.F_PROMISE and t.functions[6][1:4] == (1, g.F_CONSTRUCTOR, 1),
          "each function has a name, its interface, its kind, what it requires and its flags")

    t = tables("""
    [Exposed=Window] interface L { getter DOMString? item(unsigned long i); iterable<DOMString>; };
    [Exposed=Window] interface P { iterable<DOMString, DOMString>; };
    [Exposed=Window, LegacyOverrideBuiltIns] interface M {
      getter DOMString (DOMString n); setter undefined (DOMString n, DOMString v); deleter undefined (DOMString n);
    };
    """)
    flags = {i[0]: i[6] for i in t.interfaces}
    check(flags == {"L": g.INDEXED | g.VALUES, "P": 0, "M": g.NAMED | g.NAMED_SETTER | g.NAMED_DELETER | g.OVERRIDE},
          "indexed and named properties are flags of the interface")
    check([(m[0], m[3], m[4]) for m in t.members]
          == [("item", 1, 0), ("entries", 0, g.ITERATOR), ("keys", 0, 0), ("values", 0, 0), ("forEach", 1, 0)],
          "only an iterable of pairs has methods of its own")
    t = tables("[Exposed=Window] interface S { setlike<DOMString>; };")
    check([(m[0], m[3], m[4]) for m in t.members if m[0] != "size"]
          == [("entries", 0, 0), ("keys", 0, 0), ("values", 0, g.ITERATOR), ("forEach", 1, 0), ("has", 1, 0), ("add", 1, 0), ("delete", 1, 0), ("clear", 0, 0)]
          and [m[0] for m in t.members][0] == "size", "a setlike has what a set has, and goes over its values")

    t = tables("""
    [Exposed=Window] interface E {
      [Reflect] attribute DOMString lang; [Reflect="for"] attribute DOMString htmlFor; [Reflect] attribute boolean defer;
      [ReflectURL] attribute USVString src; [Reflect] attribute [LegacyNullToEmptyString] DOMString text;
      [PutForwards=lang] readonly attribute E other; [Replaceable] readonly attribute long self;
      attribute H onload; attribute R onerror; [LegacyLenientThis] attribute H onready;
    };
    callback EventHandlerNonNull = any (any e); typedef EventHandlerNonNull? H;
    callback OnErrorEventHandlerNonNull = any (any e); typedef OnErrorEventHandlerNonNull? R;
    """)
    check(t.members == [("lang", g.REFLECTED, 0, 0, 0), ("htmlFor", g.REFLECTED, 1, 0, 0), ("defer", g.REFLECTED, 2, 1, 0),
                        ("src", g.REFLECTED, 3, 2, 0), ("text", g.REFLECTED, 4, 0, g.NULL_EMPTY),
                        ("other", g.FORWARDED, 1, 0, 0), ("self", g.REPLACEABLE, 2, 0, 0), ("onload", g.HANDLER, 0, 0, 0),
                        ("onerror", g.HANDLER, 1, 0, 0), ("onready", g.HANDLER, 2, 1, 0)]
          and t.contents == ["lang", "for", "defer", "src", "text"] and t.forwards == ["lang"]
          and t.handlers == [("onload", 0), ("onerror", 1), ("onready", 0)],
          "attributes that differ only in a name share their functions")

    refused("[Exposed=Window] interface A { [Reflect] attribute double n; };", "reflects a type the tables lack",
            "a reflecting attribute of a type the bindings do not reflect")
    refused("[Exposed=Window] interface A { undefined f(); Promise<any> f(long x); };", "from some overloads only",
            "overloads that disagree on returning a promise")
    refused("[Exposed=Window] interface A { undefined aB(); undefined a_b(); };", "two functions are named A_A_B",
            "two members whose constants are the same")

    with open(os.path.join(here, "profile.json"), encoding="utf-8") as source:
        t = g.Tables(g.read(os.path.dirname(os.path.realpath(argv[0])), json.load(source)))
    text = g.write(t)
    check(all(i[1] <= n for n, i in enumerate(t.interfaces)), "an interface comes after the one it inherits from")
    check([i[4] for i in t.interfaces] == [sum(j[5] for j in t.interfaces[:n]) for n in range(len(t.interfaces))]
          and sum(i[5] for i in t.interfaces) == len(t.members), "the interfaces' members are all of MEMBERS, in order")
    used = [i[2] for i in t.interfaces if i[2]]
    for _, kind, a, b, _ in t.members:
        if kind in (g.ATTRIBUTE, g.OPERATION, g.REPLACEABLE, g.FORWARDED, g.STRINGIFIER):
            used.append(a)
        if kind == g.ATTRIBUTE and b:
            used.append(b)
    check(sorted(used) == list(range(1, len(t.functions) + 1)), "every function belongs to one member or constructor")
    check(max(len(t.interfaces), len(t.handlers), max(f[3] for f in t.functions)) < 256, "the places fit a u8")
    # The notices of the files that it is made from are quoted as they are, in the comments of its head.
    code = "".join(line for line in text.splitlines(True) if not line.startswith("//"))
    check(code.isascii() and '"WebSocket"' not in code, "the text is ASCII and names nothing outside the profile")
    if FAILURES:
        sys.stderr.write(f"generate_test.py: {len(FAILURES)} failed\n")
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
