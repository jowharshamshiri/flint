"""Tests of the bindings' model (bindings.py): Flint's profile (profile.json) applied to the WPT snapshot's IDL, and
each rule the model holds a profile to.

    bindings_test.py ANY_IDL_FILE
"""

import json
import os
import sys

FAILURES = []


def check(condition, what):
    if condition:
        print(f"ok   {what}")
    else:
        FAILURES.append(what)
        print(f"FAIL {what}")


def refused(bindings, definitions, profile, fragment, what):
    try:
        bindings.model(definitions, profile)
        check(False, what)
    except bindings.ModelError as e:
        check(fragment in str(e), f"{what} ({e})")


def main(argv):
    sys.dont_write_bytecode = True
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    import bindings
    import idl

    folder = os.path.dirname(os.path.realpath(argv[0]))
    with open(os.path.join(here, "profile.json"), encoding="utf-8") as source:
        profile = json.load(source)
    definitions = []
    for name in profile["files"]:
        with open(os.path.join(folder, name + ".idl"), encoding="utf-8") as source:
            definitions += idl.parse(source.read())
    m = bindings.model(definitions, profile)
    interfaces = {i["name"]: i for i in m["interfaces"]}
    order = [i["name"] for i in m["interfaces"]]
    check(all(i["inherits"] is None or order.index(i["inherits"]) < order.index(i["name"]) for i in m["interfaces"]),
          "each interface comes after the one it inherits from")
    window = {x["name"] for x in interfaces["Window"]["members"]}
    check({"fetch", "setTimeout", "atob", "localStorage", "crypto", "performance", "onload", "open", "postMessage"} <= window,
          "Window has the profile's members, its mixins' among them")
    check(not {"print", "getSelection", "createImageBitmap", "moveTo"} & window,
          "Window has none the profile leaves out")
    timeout = [x for x in interfaces["Window"]["members"] if x["name"] == "setTimeout"][0]
    check(timeout["length"] == 1 and [s["name"] for s in timeout["overloads"][0]["arguments"][0]["type"]["subtypes"]]
          == ["DOMString", "Function"], "setTimeout's handler drops TrustedScript, and its length is 1")
    check([a["type"]["name"] for a in interfaces["FormData"]["constructors"][0]["arguments"]] == ["HTMLFormElement", "HTMLElement"],
          "FormData takes a form and its submitter")
    check(interfaces["File"]["constructors"] == [] and {x["name"] for x in interfaces["File"]["members"]}
          == {"name", "lastModified"}, "File has no constructor, as the manifest's file-reading exclusion says")
    document = {x["name"]: x for x in interfaces["Document"]["members"] if x["kind"] == "operation"}
    check({"write", "writeln", "open", "close"} <= set(document), "dynamic markup insertion is in the profile")
    check([t["name"] for t in [document["write"]["overloads"][0]["arguments"][0]["type"]]] == ["DOMString"]
          and document["write"]["overloads"][0]["arguments"][0]["variadic"], "write takes DOMStrings, TrustedHTML dropped")
    check(interfaces["Headers"]["length"] == 0 and interfaces["Request"]["length"] == 1,
          "constructors' lengths are their fewest required arguments")
    check("body" not in {x.get("name") for x in interfaces["Response"]["members"]}, "streams are left out")
    request = [d for d in m["dictionaries"] if d["name"] == "RequestInit"][0]
    given = {f["name"] for f in request["fields"]}
    check("signal" in given and not {"priority", "duplex"} & given, "a dictionary's left-out fields are gone")
    check(any(e["name"] == "RequestMode" for e in m["enums"]), "the enums members reach are in the model")

    tiny = idl.parse("""
    [Exposed=Window] interface A { attribute B b; undefined f(long x); undefined f(); };
    [Exposed=Window] interface B : C {};
    [Exposed=Window] interface C {};
    [Exposed=Worker] interface W {};
    dictionary D { (DOMString or Dropped) one; };
    [Exposed=Window] interface Dropped {};
    """)
    good = {"files": [], "drop": ["Dropped"], "interfaces": {"A": {}, "B": {}, "C": {}}}
    small = bindings.model(tiny, good)
    f = [x for x in small["interfaces"][0]["members"] if x["name"] == "f"]
    check(small["interfaces"][0]["name"] == "A" and f and f[0]["length"] == 0 and len(f[0]["overloads"]) == 2,
          "overloads go together, the length the fewest")
    drawn = idl.parse("[Exposed=Window] interface A { undefined f(Dropped d, long x); undefined f(long x); }; [Exposed=Window] interface Dropped {};")
    f = bindings.model(drawn, {"files": [], "drop": ["Dropped"], "interfaces": {"A": {}}})["interfaces"][0]["members"][0]
    check(len(f["overloads"]) == 1 and f["length"] == 1, "an overload that needs a dropped type is left out")
    lent = bindings.model(tiny, {**good, "interfaces": {"A": {}, "B": {}, "C": {"also": {"A": ["f"]}}}})["interfaces"]
    f = [x for i in lent if i["name"] == "C" for x in i["members"]]
    check([x["name"] for x in f] == ["f"] and f[0]["length"] == 0 and len(f[0]["overloads"]) == 2, "an interface has another's member where the profile says so")
    refused(bindings, tiny, {**good, "interfaces": {"A": {}, "B": {}, "C": {"also": {"A": ["nope"]}}}}, "A.nope, which A does not have", "giving a member that the other lacks")
    refused(bindings, tiny, {**good, "interfaces": {"A": {"also": {"A": ["f"]}}, "B": {}, "C": {}}}, "which A has itself", "giving a member that there is")
    refused(bindings, tiny, {"interfaces": {"A": {}, "B": {}}}, "B inherits from C", "a parent the profile leaves out")
    refused(bindings, tiny, {"interfaces": {"A": {}}}, "A.b names B", "a member naming an interface left out")
    refused(bindings, tiny, {"interfaces": {"W": {}}}, "not exposed to Window", "an interface not exposed to Window")
    refused(bindings, tiny, {"interfaces": {"Z": {}}}, "which no IDL file defines", "an interface that does not exist")
    refused(bindings, tiny, {"interfaces": {"C": {"except": ["nope"]}}}, "C.nope", "leaving out a member C lacks")
    refused(bindings, tiny, {"interfaces": {"C": {"members": ["nope"]}}}, "keeps C.nope", "keeping a member C lacks")
    refused(bindings, idl.parse("[Exposed=Window] interface A { attribute Q q; };"), {"interfaces": {"A": {}}},
            "names Q, which no file", "a type no file defines")
    if FAILURES:
        sys.stderr.write(f"bindings_test.py: {len(FAILURES)} failed\n")
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
