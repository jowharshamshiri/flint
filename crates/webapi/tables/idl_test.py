"""Tests of the Web IDL parser (idl.py): each form of the grammar it reads, refusals that name the line, and every
IDL file of deps.lock's WPT snapshot, which the bindings' tables are generated from.

    idl_test.py ANY_IDL_FILE

ANY_IDL_FILE is one of the snapshot's interfaces/*.idl, which locates the folder.
"""

import glob
import os
import sys

FAILURES = []


def check(condition, what):
    if condition:
        print(f"ok   {what}")
    else:
        FAILURES.append(what)
        print(f"FAIL {what}")


def main(argv):
    sys.dont_write_bytecode = True
    sys.path.insert(0, os.path.dirname(os.path.abspath(argv[0])))
    import idl

    text = """
    // A comment, and /* another */
    [Exposed=(Window,Worker), LegacyWindowAlias=webkitURL]
    interface URL : Base {
      constructor(USVString url, optional USVString base);
      static boolean canParse(USVString url, optional USVString base = "x");
      stringifier attribute USVString href;
      readonly attribute (Node or DOMString)? either;
      [SameObject, PutForwards=value] readonly attribute DOMTokenList list;
      const unsigned short NONE = 0x10;
      const unrestricted double BIG = -Infinity;
      getter DOMString? (unsigned long index);
      setter undefined named(DOMString name, [LegacyNullToEmptyString] DOMString value);
      iterable<USVString, USVString>;
      Promise<sequence<record<DOMString, long long>>> many(long... values);
      undefined defaults(optional Init init = {}, optional sequence<long> list = [], optional any x = null);
      inherit attribute EventHandler onerror;
      async_iterable<long>;
      undefined required(long async);
    };
    partial interface mixin WindowOrWorkerGlobalScope { readonly attribute boolean isSecureContext; };
    Window includes WindowOrWorkerGlobalScope;
    dictionary Init : Base { required long a; [Clamp] octet b = 7; DOMString c = "s"; };
    enum Kind { "", "one", "two" };
    typedef (Blob or [AllowShared] BufferSource) Part;
    callback Handler = any (Event event);
    callback interface Filter { unsigned short acceptNode(Node node); };
    namespace console { undefined log(any... data); };
    """
    defs = idl.parse(text)
    check([d["kind"] for d in defs] == ["interface", "interface mixin", "includes", "dictionary", "enum", "typedef",
                                        "callback", "callback interface", "namespace"], "every kind of definition")
    url = defs[0]
    check(url["name"] == "URL" and url["inherits"] == "Base", "an interface's name and what it inherits")
    check(url["attributes"][0] == {"name": "Exposed", "value": ["Window", "Worker"]}, "an identifier list attribute")
    check(url["attributes"][1] == {"name": "LegacyWindowAlias", "value": "webkitURL"}, "an identifier attribute")
    members = url["members"]
    kinds = [(m["kind"], m["name"]) for m in members]
    check(kinds == [("constructor", None), ("operation", "canParse"), ("attribute", "href"), ("attribute", "either"),
                    ("attribute", "list"), ("const", "NONE"), ("const", "BIG"), ("operation", None),
                    ("operation", "named"), ("iterable", None), ("operation", "many"), ("operation", "defaults"),
                    ("attribute", "onerror"), ("async_iterable", None), ("operation", "required")], "every member")
    check(members[1]["static"] and members[1]["arguments"][1]["default"] == {"kind": "string", "value": "x"},
          "a static operation and a string default")
    check(members[2]["stringifier"] and not members[2]["readonly"], "a stringifier attribute")
    either = members[3]["type"]
    check(either["name"] == "union" and either["nullable"] and [t["name"] for t in either["subtypes"]] == ["Node", "DOMString"],
          "a nullable union")
    check(members[4]["attributes"][1] == {"name": "PutForwards", "value": "value"}, "a member's attributes")
    check(members[5]["type"]["name"] == "unsigned short" and members[5]["value"] == {"kind": "number", "value": "0x10"},
          "a constant")
    check(members[6]["type"]["name"] == "unrestricted double" and members[6]["value"]["kind"] == "-Infinity",
          "-Infinity")
    check(members[7]["special"] == "getter" and members[7]["type"]["nullable"], "an unnamed getter")
    check(members[8]["arguments"][1]["type"]["attributes"] == [{"name": "LegacyNullToEmptyString", "value": None}],
          "an argument's type attributes")
    check(members[9]["key"]["name"] == "USVString" and members[9]["value"]["name"] == "USVString", "a pair iterable")
    many = members[10]
    check(many["type"]["generic"] == "Promise" and many["type"]["subtypes"][0]["subtypes"][0]["generic"] == "record"
          and many["type"]["subtypes"][0]["subtypes"][0]["subtypes"][1]["name"] == "long long"
          and many["arguments"][0]["variadic"] and many["arguments"][0]["type"]["name"] == "long",
          "nested generics and a variadic argument")
    defaults = [a["default"]["kind"] for a in members[11]["arguments"]]
    check(defaults == ["dictionary", "sequence", "null"], "dictionary, sequence and null defaults")
    check(members[12]["inherit"], "an inherited attribute")
    check(members[14]["arguments"][0]["name"] == "async", "an argument named by a keyword")
    check(defs[1]["partial"] and defs[1]["members"][0]["readonly"], "a partial interface mixin")
    check(defs[2]["target"] == "Window" and defs[2]["mixin"] == "WindowOrWorkerGlobalScope", "an includes statement")
    init = defs[3]["members"]
    check(init[0]["required"] and init[1]["default"]["value"] == "7" and init[1]["attributes"][0]["name"] == "Clamp",
          "dictionary fields")
    check(defs[4]["values"] == ["", "one", "two"], "an enum's values")
    check(defs[5]["type"]["subtypes"][1]["attributes"][0]["name"] == "AllowShared", "a typedef of a union")
    check(defs[6]["type"]["name"] == "any" and defs[6]["arguments"][0]["name"] == "event", "a callback")
    check(defs[8]["members"][0]["arguments"][0]["variadic"], "a namespace")

    for bad, what in [("interface A { attribute long; };", "an attribute without a name"),
                      ("interface A {\n  undefined f(;\n};", "an argument list that does not close"),
                      ("enum E { one };", "an enum value that is not a string"),
                      ("partial enum E { \"a\" };", "a partial enum")]:
        try:
            idl.parse(bad)
            check(False, f"{what} is refused")
        except idl.IdlError as e:
            check(str(e).startswith("line "), f"{what} is refused, naming its line ({e})")

    files = sorted(glob.glob(os.path.join(os.path.dirname(os.path.realpath(argv[1])), "*.idl")))
    failed = []
    for path in files:
        try:
            idl.parse(open(path, encoding="utf-8").read())
        except idl.IdlError as e:
            failed.append(f"{os.path.basename(path)}: {e}")
    check(len(files) > 300 and failed == [], f"all {len(files)} IDL files of the snapshot parse {failed[:3]}")
    if FAILURES:
        sys.stderr.write(f"idl_test.py: {len(FAILURES)} failed\n")
        sys.exit(1)


if __name__ == "__main__":
    main([os.path.join(os.path.dirname(os.path.abspath(__file__)), "idl.py")] + sys.argv[1:2])
