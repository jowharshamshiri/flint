"""The webapi gate's cases and where they load from (docs/conformance.md, "WPT: the event loop, Web APIs, scripts and
security").

    cases(manifest, gate, only=None) -> [case]
    url(case_id, item_module, ports) -> str
    open_cases(document, included) -> {id: reason}
    settle(verdict, reasons) -> (settled, line)

`cases` gives the frozen manifest's included cases that `gate` runs, in id order; `only` keeps those whose id starts
with it, for development (a run with it never passes as the gate). `url` gives the URL a case loads at, as WPT's runner
builds it: WPT's own manifest code (tools/manifest/item.py) reads the flags of the case's file name, `https` (or a
service worker's) choosing the HTTPS server, `h2` the HTTP/2 server (over TLS), and `www` the `www.` subdomain, and
the case loads from the first port of that server under the test server's name. A case that needs a WebSocket server
over HTTP/3 is a GateError: the test server runs none, and the frozen manifest gives webapi none.
"""

import json
import re
from urllib.parse import urlsplit

HOST = "web-platform.test"


class GateError(Exception):
    pass


def cases(manifest, gate, only=None):
    out = []
    for case in manifest["cases"]:
        if case.get("status") != "included" or case.get("run") != gate:
            continue
        if only is not None and not case["id"].startswith(only):
            continue
        out.append(case)
    return sorted(out, key=lambda c: c["id"])


def url(case_id, item_module, ports):
    """The URL of `case_id` on the test server, whose servers listen on `ports` ({"http", "https", "h2": [...]})."""
    if not case_id.startswith("/"):
        raise GateError(f"{case_id} is not a case id")
    item = item_module.TestharnessTest("/", case_id[1:], url_base="/", url=case_id[1:])
    if item.websocket_h3:
        raise GateError(f"{case_id} needs a server the test server does not run")
    # An h2 case loads from the HTTP/2 server, which serves TLS (wptrunner's "h2" protocol).
    server = "h2" if item.h2 else "https" if item.https else "http"
    scheme = "http" if server == "http" else "https"
    host = ("www." + HOST) if item.subdomain else HOST
    split = urlsplit(case_id)
    target = split.path + ("?" + split.query if split.query else "") + ("#" + split.fragment if split.fragment else "")
    return f"{scheme}://{host}:{ports[server][0]}{target}"


# The engine's errors for an absent name, as Flint words them: a ReferenceError's message for an unbound identifier,
# and a TypeError's for a callee that is no function or constructor, or a value that is undefined, each naming the
# expression it reached. An expression is identifiers joined by dots; its name is the last of them.
_IDENTIFIER = r"[A-Za-z_$][A-Za-z0-9_$]*"
_EXPRESSION = rf"{_IDENTIFIER}(?:\.{_IDENTIFIER})*"
_FORMS = [
    ("ReferenceError", re.compile(rf"({_IDENTIFIER}) is not defined")),
    ("TypeError", re.compile(rf"({_EXPRESSION}) is not a function")),
    ("TypeError", re.compile(rf"({_EXPRESSION}) is not a constructor")),
    ("TypeError", re.compile(rf"({_EXPRESSION}) is undefined")),
]
# testharness's message for a promise_test whose promise rejected with an error.
_REJECTION = re.compile(r'promise_test: Unhandled rejection with value: object "(ReferenceError|TypeError): (.*)"', re.S)


def absent_failure(message, names, constructors):
    """Whether a subtest's failure `message` is exactly the engine's error for one of `names`, or for calling one of
    `constructors` (whole expressions) as a constructor: the bare message a step's exception leaves, or the one
    testharness gives a promise_test's rejection."""
    error = None
    wrapped = _REJECTION.fullmatch(message)
    if wrapped is not None:
        error, message = wrapped.group(1), wrapped.group(2)
    for kind, form in _FORMS:
        m = form.fullmatch(message)
        if m is None or (error is not None and error != kind):
            continue
        expression = m.group(1)
        if form.pattern.endswith("is not a constructor") and expression in constructors:
            return True
        return expression.rsplit(".", 1)[-1] in names
    return False


def set_aside(case, name):
    """Whether the manifest sets the subtest `name` aside, whatever it says: it asks for what the profile leaves out."""
    return any(name in entry["names"] if "names" in entry else re.search(entry["subtests"], name) is not None
               for entry in case.get("set_aside", []))


def absent_harness_error(case, harness, names, constructors):
    """Whether a harness error is the uncaught error for an absent name, on a page whose `required` subtests the manifest
    names: testharness.js goes on after one, and those subtests show how far."""
    kind, _, message = (harness.get("message") or "").partition(": ")
    # testharness.js names no error's type where a promise's rejection reaches it.
    return "required" in case and harness["status"] == "ERROR" \
        and any(kind in (error, "Unhandled rejection") and form.fullmatch(message) for error, form in _FORMS) \
        and absent_failure(message, names, constructors)


def set_aside_error(case, harness):
    """Whether a harness error is, exactly and as a whole, the uncaught error that the manifest says an exclusion costs the page
    (`ends_in`), on a page whose `required` subtests it names."""
    return "required" in case and harness["status"] == "ERROR" \
        and any(harness.get("message") == entry["ends_in"] for entry in case.get("set_aside", []) if "ends_in" in entry)


def set_aside_timeout(case, harness, subtests):
    """Whether a harness timed out for nothing but subtests that the manifest sets aside, on a page whose `required` subtests it
    names: one of them never ended, and each of the others did."""
    unended = [s["name"] for s in subtests if s["status"] in ("TIMEOUT", "NOTRUN")]
    return "required" in case and harness["status"] == "TIMEOUT" and unended != [] \
        and all(set_aside(case, name) for name in unended)


def open_cases(document, included):
    """The cases of tests/profiles/wpt/open.json, each with the reason why it is open: included cases that Flint does not pass yet
    for their time limit. `included` are the ids of the gate's cases. A list that is not of that form, or that names what is no
    included case, is a GateError."""
    entries = document.get("cases") if isinstance(document, dict) and set(document) == {"cases"} else None
    if not isinstance(entries, list):
        raise GateError("open.json is not {\"cases\": [...]}")
    reasons = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"id", "reason"} or not all(isinstance(v, str) and v.strip() for v in entry.values()):
            raise GateError(f"open.json: an entry has an id and a reason, and nothing else: {json.dumps(entry)}")
        if entry["id"] in reasons:
            raise GateError(f"open.json names {entry['id']} twice")
        if entry["id"] not in included:
            raise GateError(f"open.json names {entry['id']}, which is no included case of this gate")
        reasons[entry["id"]] = entry["reason"]
    return reasons


def by_time_limit(verdict):
    """Whether a case failed for its time alone: its time ended, and every subtest that did not pass had not ended by then."""
    return not verdict["passed"] and verdict["harness"]["status"] == "TIMEOUT" \
        and all(failure["status"] in ("TIMEOUT", "NOTRUN") for failure in verdict["failures"])


def settle(verdict, reasons):
    """Whether the gate goes on after this verdict, and what it says of the case if that is an open one, else None. An open case may fail by
    its time limit, and by nothing else."""
    reason = reasons.get(verdict["id"])
    if reason is None:
        return verdict["passed"], None
    if verdict["passed"]:
        return True, f"open, but passes: {verdict['id']}: its entry in open.json can go"
    if by_time_limit(verdict):
        return True, f"open, fails by its time limit: {verdict['id']}: {reason}"
    return False, f"open, but fails otherwise than by its time limit: {verdict['id']}"


# Why a page reported no subtest, by its harness's status.
_WITHOUT_SUBTESTS = {
    "OK": "the harness ended without a subtest",
    "TIMEOUT": "the harness did not end, and reported no subtest",
    "ERROR": "an exception before the first subtest",
    "CRASH": "the page ended before it reported a subtest",
}


def judge(case, harness, subtests, absent):
    """A case's verdict, as wptrunner reads a testharness result: the harness's status must be OK, and every subtest
    must pass, but for a partial case's subtests whose failure is the engine's error for one of its exclusions'
    absent names (`absent`, the rules file's field) and those the manifest sets aside, which are out of profile, reported by
    name and never counted as passes. A subtest that the manifest requires must have run. `harness` is {"status", "message"}; each subtest {"name", "status", "message"}."""
    names, constructors = set(), set()
    for exclusion in case.get("partial", []):
        entry = absent.get(exclusion, {})
        names |= set(entry.get("names", []))
        constructors |= set(entry.get("constructors", []))
    passes, failures, out_of_profile = [], [], []
    for s in subtests:
        if set_aside(case, s["name"]):
            out_of_profile.append(s["name"])
        elif s["status"] == "PASS":
            passes.append(s["name"])
        elif absent_failure(s.get("message") or "", names, constructors):
            out_of_profile.append(s["name"])
        else:
            failures.append({"name": s["name"], "status": s["status"], "message": s.get("message")})
    ran = {s["name"] for s in subtests}
    for name in case.get("required", []):
        if name not in ran:
            failures.append({"name": name, "status": "NOTRUN", "message": "the manifest requires this subtest"})
    # A case none of whose subtests is in the profile checks nothing, and the manifest should leave it out.
    # One that reported no subtest says nothing of the profile: its failure is what happened instead.
    if not passes and not failures and case.get("type", "testharness") == "testharness":
        failures.append({"name": "", "status": "NOTRUN", "message": "no subtest of the case is in the profile" if out_of_profile
                         else _WITHOUT_SUBTESTS.get(harness["status"], "the harness ended with " + harness["status"])
                         + (": " + harness["message"] if harness.get("message") else "")})
    sound = harness["status"] == "OK" or absent_harness_error(case, harness, names, constructors) \
        or set_aside_error(case, harness) or set_aside_timeout(case, harness, subtests)
    passed = sound and not failures
    return {"id": case["id"], "passed": passed, "harness": harness, "passes": passes, "failures": failures,
            "out_of_profile": out_of_profile}
