"""Tests of the webapi gate (gate.py): its case selection and URLs, on the frozen manifest and the WPT snapshot, and how
it judges a case, partial cases' out-of-profile subtests among them, with the rules file's absent names, each of which
must be outside Flint's binding profile; and which failures it accepts of the page gate's open cases, whose list OPEN is held to the
manifests of that gate.

    gate_test.py MANIFEST LOCALPATHS RULES BINDINGS OPEN PAGE_MANIFEST...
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


def main(argv):
    sys.dont_write_bytecode = True
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import gate

    manifest_path, localpaths, rules_path, bindings_path, open_path, *page_paths = argv
    root = os.path.dirname(os.path.dirname(os.path.realpath(localpaths)))
    sys.path.insert(0, os.path.join(root, "tools"))
    import localpaths  # noqa: F401 (puts the snapshot's tools/third_party on the path)
    from manifest import item

    with open(manifest_path, encoding="utf-8") as source:
        manifest = json.load(source)
    selected = gate.cases(manifest, "webapi")
    check(len(selected) == manifest["counts"]["run_webapi"], f"the gate is the manifest's {len(selected)} webapi cases")
    check([c["id"] for c in selected] == sorted(c["id"] for c in selected), "in id order")
    check(all(c["status"] == "included" for c in selected), "every one included")
    check(len(gate.cases(manifest, "webapi", only="/url/")) < len(selected) and
          all(c["id"].startswith("/url/") for c in gate.cases(manifest, "webapi", only="/url/")), "only keeps a prefix")

    ports = {"http": [8000, 8001], "https": [8443, 8444], "h2": [9000]}
    check(gate.url("/fetch/api/basic/accept-header.any.html", item, ports)
          == "http://web-platform.test:8000/fetch/api/basic/accept-header.any.html", "a plain case over HTTP")
    check(gate.url("/mixed-content/gen/x.https.html?a=1", item, ports)
          == "https://web-platform.test:8443/mixed-content/gen/x.https.html?a=1", "an https case, its query kept")
    check(gate.url("/cookies/x.www.html", item, ports) == "http://www.web-platform.test:8000/cookies/x.www.html",
          "a www case on the subdomain")
    check(gate.url("/fetch/api/basic/status.h2.any.html", item, ports)
          == "https://web-platform.test:9000/fetch/api/basic/status.h2.any.html", "an h2 case on the HTTP/2 server")
    try:
        gate.url("/websockets/x.websocket-h3.html", item, ports)
        check(False, "a WebSocket-over-HTTP/3 case is refused")
    except gate.GateError:
        check(True, "a WebSocket-over-HTTP/3 case is refused")

    # Every case of the gate loads from a file of the snapshot, or from the wrapper WPT's server makes of one.
    missing = []
    for c in selected:
        u = gate.url(c["id"], item, ports)
        path = c["id"].split("?")[0].split("#")[0]
        candidates = [path]
        for wrapper, script in [(".any.html", ".any.js"), (".window.html", ".window.js"), (".html", ".js")]:
            if path.endswith(wrapper):
                candidates.append(path[:-len(wrapper)] + script)
        if not any(os.path.exists(root + p) for p in candidates):
            missing.append(c["id"])
        if not u.startswith(("http://web-platform.test:", "https://web-platform.test:", "http://www.web-platform.test:",
                             "https://www.web-platform.test:")):
            missing.append(u)
    check(missing == [], f"every case loads from the snapshot {missing[:3]}")
    check(sum(1 for c in selected if gate.url(c["id"], item, ports).startswith("https:")) > 0, "some cases are https")
    judging(gate, rules_path, bindings_path, root)
    opening(gate, open_path, page_paths)
    if FAILURES:
        sys.stderr.write(f"gate_test.py: {len(FAILURES)} failed\n")
        sys.exit(1)


def opening(gate, open_path, page_paths):
    """The open cases: the list's form, what is accepted of one, and that the list itself names cases of the page gate."""
    included = {"/a.html", "/b.html"}

    def refused(document, what):
        try:
            gate.open_cases(document, included)
            check(False, what)
        except gate.GateError as error:
            check(True, f"{what}: {error}")

    entry = {"id": "/a.html", "reason": "slow"}
    check(gate.open_cases({"cases": []}, included) == {}, "the list may be empty")
    reasons = gate.open_cases({"cases": [entry]}, included)
    check(reasons == {"/a.html": "slow"}, "an entry gives its case a reason")
    refused({"cases": [entry, {"id": "/c.html", "reason": "slow"}]}, "an entry that names no included case fails the gate")
    refused({"cases": [entry, entry]}, "a case named twice does")
    for wrong in [{"id": "/a.html"}, {"id": "/a.html", "reason": " "}, dict(entry, until="later"), "/a.html"]:
        refused({"cases": [wrong]}, "an entry without its reason, or with more, does")
    refused([entry], "and a list of another form")

    def verdict(status, *subtests, of="/a.html"):
        return gate.judge({"id": of}, {"status": status, "message": None}, [{"name": n, "status": s, "message": None} for n, s in subtests], {})

    ended = [("one", "PASS"), ("two", "TIMEOUT"), ("three", "NOTRUN")]
    for case, what in [(verdict("TIMEOUT", *ended), "with subtests that had not ended"), (verdict("TIMEOUT"), "that told of no subtest")]:
        settled, line = gate.settle(case, reasons)
        check(settled and "fails by its time limit: /a.html: slow" in line, f"an open case may fail by its time limit, {what}, and is told of by name")
    settled, line = gate.settle(verdict("OK", ("one", "PASS")), reasons)
    check(settled and "/a.html" in line and "can go" in line, "one that passes does not fail the gate, which says that its entry can go")
    for case, what in [
        (verdict("OK", ("one", "PASS"), ("two", "FAIL")), "a subtest that fails"),
        (verdict("TIMEOUT", ("one", "FAIL"), ("two", "TIMEOUT")), "a subtest that failed before the time was over"),
        (verdict("ERROR", ("one", "NOTRUN")), "an error"), (verdict("CRASH"), "a crash"), (verdict("OK", ("one", "TIMEOUT")), "a subtest's own time limit"),
    ]:
        settled, line = gate.settle(case, reasons)
        check(not settled and "/a.html" in line, f"{what} fails the gate for an open case too")
    check(gate.settle(verdict("TIMEOUT", *ended, of="/b.html"), reasons) == (False, None), "a time limit fails it for any other case")

    included = set()
    for path in page_paths:
        with open(path, encoding="utf-8") as source:
            included |= {case["id"] for case in gate.cases(json.load(source), "page")}
    with open(open_path, encoding="utf-8") as source:
        try:
            check(True, f"the list has {len(gate.open_cases(json.load(source), included))} open cases, all of the page gate")
        except gate.GateError as error:
            check(False, str(error))


def judging(gate, rules_path, bindings_path, root):
    with open(rules_path, encoding="utf-8") as source:
        absent = json.load(source)["absent"]
    ok = {"status": "OK", "message": None}
    workers = {"id": "/x/a.any.html", "partial": ["workers"]}
    plain = {"id": "/x/b.any.html"}

    def subtest(name, status, message=None):
        return {"name": name, "status": status, "message": message}

    # The three cases the ruling names: an out-of-profile failure, a real failure that mentions an excluded name in
    # passing, and a pass.
    v = gate.judge(workers, ok, [subtest("uses a worker", "FAIL", "Worker is not defined"), subtest("s", "PASS")], absent)
    check(v["passed"] and v["out_of_profile"] == ["uses a worker"] and v["failures"] == [],
          "out of profile: the engine's error for an absent name of the case's exclusion")
    v = gate.judge(workers, ok, [subtest("uses a worker", "FAIL", "Worker is not defined")], absent)
    check(not v["passed"] and v["out_of_profile"] == ["uses a worker"], "a case with no subtest in the profile fails")
    check(not gate.judge(plain, ok, [], absent)["passed"], "and so does one that ran none")
    check(gate.judge(dict(plain, type="crashtest"), ok, [], absent)["passed"], "but for a crashtest, which has none")
    # What such a case says is what happened: only subtests that are all out of the profile say that none is in it.
    for harness, message in [
        (ok, "the harness ended without a subtest"),
        ({"status": "TIMEOUT", "message": None}, "the harness did not end, and reported no subtest"),
        ({"status": "ERROR", "message": "TypeError: x is undefined"}, "an exception before the first subtest: TypeError: x is undefined"),
        ({"status": "CRASH", "message": "flint ended with 1"}, "the page ended before it reported a subtest: flint ended with 1"),
    ]:
        check([f["message"] for f in gate.judge(workers, harness, [], absent)["failures"]] == [message], message)
    check([f["message"] for f in v["failures"]] == ["no subtest of the case is in the profile"], "none in the profile")
    v = gate.judge(workers, ok, [subtest("mentions", "FAIL", "assert_equals: Worker is not defined until later")], absent)
    check(not v["passed"] and v["out_of_profile"] == [] and len(v["failures"]) == 1,
          "a real failure that mentions an excluded name in passing is a failure")
    v = gate.judge(workers, ok, [subtest("passes", "PASS")], absent)
    check(v["passed"] and v["passes"] == ["passes"] and v["out_of_profile"] == [], "a pass counts as a pass")

    # The forms, exactly: a promise_test's rejection, a TypeError's expression, a constructor by its whole name.
    rejected = 'promise_test: Unhandled rejection with value: object "ReferenceError: SharedWorker is not defined"'
    check(gate.absent_failure(rejected, {"SharedWorker"}, set()), "a promise_test's rejection with the error")
    check(not gate.absent_failure(rejected.replace("ReferenceError", "TypeError"), {"SharedWorker"}, set()),
          "a rejection whose error type does not fit the message is not")
    check(gate.absent_failure("crypto.subtle is undefined", {"subtle"}, set()), "an undefined property, named last")
    check(gate.absent_failure("navigator.sendBeacon is not a function", {"sendBeacon"}, set()), "a missing function")
    check(gate.absent_failure("File is not a constructor", set(), {"File"}), "File's constructor, as a whole name")
    check(not gate.absent_failure("x.File is not a constructor", set(), {"File"}), "but not another File")
    check(not gate.absent_failure("File is not defined", set(), {"File"}), "nor File's absence, which is not absent")
    check(not gate.absent_failure("WorkerX is not defined", {"Worker"}, set()), "a name matches as a whole identifier")
    check(not gate.absent_failure("Worker is not defined.", {"Worker"}, set()), "the message matches whole")
    check(not gate.absent_failure("Value is not a function", {"Worker"}, set()), "an unnamed TypeError never matches")
    v = gate.judge(plain, ok, [subtest("s", "FAIL", "Worker is not defined")], absent)
    check(not v["passed"], "a case that is not partial has no out-of-profile subtests")
    v = gate.judge({"id": "/x/c.html", "partial": ["streams"]}, ok, [subtest("s", "FAIL", "Worker is not defined")],
                   absent)
    check(not v["passed"], "only the case's own exclusions' names count")
    v = gate.judge(workers, {"status": "ERROR", "message": "uncaught"}, [subtest("s", "PASS")], absent)
    check(not v["passed"], "a harness error fails the case")
    v = gate.judge(workers, ok, [subtest("s", "TIMEOUT", "Worker is not defined")], absent)
    check(v["out_of_profile"] == ["s"], "the status does not matter, only the message")

    # What the manifest sets aside is never counted, whether it passes or not; the case's other subtests are.
    decoding = {"id": "/x/d.any.html", "partial": ["encodings"], "set_aside": [{"exclusion": "encodings", "subtests": "utf-16"}]}
    v = gate.judge(decoding, ok, [subtest("decode: utf-8", "PASS"), subtest("decode: utf-16", "PASS")], absent)
    check(v["passed"] and v["passes"] == ["decode: utf-8"] and v["out_of_profile"] == ["decode: utf-16"], "a set aside pass")
    v = gate.judge(decoding, ok, [subtest("decode: utf-8", "FAIL", "wrong"), subtest("decode: utf-16", "FAIL", "wrong")], absent)
    check(not v["passed"] and [f["name"] for f in v["failures"]] == ["decode: utf-8"], "a failure beside a set aside one")

    # A page whose first script stops on an absent name: the subtests the manifest requires must have run and passed.
    blocked = {"id": "/x/e.html", "partial": ["structured-clone"], "required": ["blocked"],
               "set_aside": [{"exclusion": "structured-clone", "names": ["allowed"]}]}
    error = {"status": "ERROR", "message": "ReferenceError: postMessage is not defined"}
    both = [subtest("allowed", "FAIL", "[object ErrorEvent]"), subtest("blocked", "PASS")]
    check(gate.judge(blocked, error, both, absent)["passed"], "an absent name's uncaught error, with what is required")
    called = {"status": "ERROR", "message": "TypeError: window.postMessage is not a function"}
    check(gate.judge(blocked, called, both, absent)["passed"], "the same through the window, where it is a TypeError")
    check(not gate.judge(blocked, {"status": "ERROR", "message": "RangeError: window.postMessage is not a function"}, both,
                         absent)["passed"], "but no other error of that text")
    elsewhere = dict(blocked, partial=["encodings"], set_aside=[{"exclusion": "encodings", "names": ["allowed"]}])
    check(not gate.judge(elsewhere, called, both, absent)["passed"], "nor on a page that is partial for another exclusion")
    check(not gate.judge(blocked, error, both[:1], absent)["passed"], "a required subtest that did not run")
    check(not gate.judge(blocked, ok, both[:1], absent)["passed"], "nor without a harness error")
    check(not gate.judge(blocked, error, [both[0], subtest("blocked", "FAIL", "ran")], absent)["passed"], "a required failure")
    other = {"status": "ERROR", "message": "ReferenceError: other is not defined"}
    check(not gate.judge(blocked, other, both, absent)["passed"], "another uncaught error fails the case")
    check(not gate.judge({k: v for k, v in blocked.items() if k != "required"}, error, both, absent)["passed"],
          "an uncaught error fails a case that requires no subtest by name")

    rejected = {"status": "ERROR", "message": "Unhandled rejection: postMessage is not defined"}
    check(gate.judge(blocked, rejected, both, absent)["passed"], "the same as a promise's rejection")
    check(not gate.judge(blocked, dict(rejected, message="Unhandled rejection: other is not defined"), both, absent)["passed"],
          "but no other rejection")

    # A page that ends in the error which the manifest gives for what it sets aside.
    ended = {"id": "/x/f.html", "partial": ["encodings"], "required": ["blocked"],
             "set_aside": [{"exclusion": "encodings", "names": ["allowed"], "ends_in": "TypeError: frame is null"}]}
    null = {"status": "ERROR", "message": "TypeError: frame is null"}
    check(gate.judge(ended, null, both, absent)["passed"], "the error that the manifest gives, with what is required")
    check(not gate.judge(ended, dict(null, message="TypeError: frame is null, or so"), both, absent)["passed"], "but no other error")
    check(not gate.judge(ended, dict(null, status="TIMEOUT"), both, absent)["passed"], "nor another end")
    check(not gate.judge(ended, null, both[:1], absent)["passed"], "nor without what is required")
    check(not gate.judge({k: v for k, v in ended.items() if k != "required"}, null, both, absent)["passed"],
          "nor on a page that requires no subtest by name")

    # A page that waits for ever for what the manifest sets aside: only that may be left unended.
    late = {"status": "TIMEOUT", "message": None}
    waits = [subtest("allowed", "TIMEOUT", "Test timed out"), subtest("blocked", "PASS")]
    check(gate.judge(blocked, late, waits, absent)["passed"], "a timeout for a set aside subtest alone")
    check(not gate.judge(blocked, late, [waits[0], subtest("blocked", "TIMEOUT", "Test timed out")], absent)["passed"], "not for another's")
    check(not gate.judge(blocked, late, both, absent)["passed"], "nor one that no subtest explains")
    check(not gate.judge(blocked, late, waits[:1], absent)["passed"], "nor without what is required")
    check(not gate.judge({k: v for k, v in blocked.items() if k != "required"}, late, waits, absent)["passed"],
          "nor on a page that requires no subtest by name")

    # No absent name is anything Flint's profile has.
    sys.path.insert(0, os.path.dirname(os.path.realpath(bindings_path)))
    import bindings
    import idl
    tables = os.path.dirname(os.path.realpath(bindings_path))
    with open(os.path.join(tables, "profile.json"), encoding="utf-8") as source:
        profile = json.load(source)
    definitions = []
    for name in profile["files"]:
        with open(os.path.join(root, "interfaces", name + ".idl"), encoding="utf-8") as source:
            definitions += idl.parse(source.read())
    model = bindings.model(definitions, profile)
    present = set()
    for interface in model["interfaces"]:
        present.add(interface["name"])
        for m in interface["members"]:
            if m.get("name"):
                present.add(m["name"])
    named = {n for entry in absent.values() for n in entry.get("names", [])}
    check(named and not (named & present), f"no absent name is in the profile {sorted(named & present)}")
    for entry in absent.values():
        for c in entry.get("constructors", []):
            interface = [i for i in model["interfaces"] if i["name"] == c]
            check(interface and interface[0]["constructors"] == [], f"{c} is in the profile without a constructor")
    with open(os.path.join(os.path.dirname(os.path.realpath(rules_path)), "webapi.json"), encoding="utf-8") as source:
        partial = {p for c in json.load(source)["cases"] for p in c.get("partial", [])
                   if p not in {a["exclusion"] for a in c.get("set_aside", [])}}
    check(partial - {"cross-origin-documents"} <= set(absent), "every exclusion a case is partial for has its names")


if __name__ == "__main__":
    main(sys.argv[1:])
