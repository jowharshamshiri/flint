"""Compares flint's URL parser, the can slither's as the flint_policy crate reads bytes with it, with WPT's url/resources/urltestdata.json, and the URL API's setters with
setters_tests.json (docs/specification.md F01, F07, T01).

    url_test.py RUNNER URLTESTDATA SETTERSDATA [HOSTDATA...]

RUNNER is tests/url's url_cases; every case of URLTESTDATA goes to it, and each answer is checked against what the
case expects: failure, or the URL's href, origin and the URL API's getters, which the URL standard defines from
the URL record. Each HOSTDATA (toascii.json, IdnaTestV2.json) gives hosts, checked as WPT's harnesses check them.
Each case of SETTERSDATA sets one component of its URL to a new value and is checked against
the getters it expects. Every case is checked and every mismatch printed; the test fails if any case does.
"""

import json
import struct
import subprocess
import sys


def scalar_values(text):
    """The UTF-8 of a JavaScript string as a USVString: each lone surrogate becomes U+FFFD."""
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace").encode("utf-8")


def frame(body):
    return struct.pack(">I", len(body)) + body


def case_frame(case):
    if "setter" in case:
        href = scalar_values(case["href"])
        name = case["setter"].encode("ascii")
        return frame(b"\x02" + struct.pack(">I", len(href)) + href + struct.pack(">I", len(name)) + name
                     + scalar_values(case["new_value"]))
    data = scalar_values(case["input"])
    base = case.get("base")
    if base is None:
        return frame(b"\x00" + struct.pack(">I", len(data)) + data)
    return frame(b"\x01" + struct.pack(">I", len(data)) + data + scalar_values(base))


def read_answers(output):
    answers = []
    at = 0
    while at < len(output):
        (length,) = struct.unpack(">I", output[at:at + 4])
        body = output[at + 4:at + 4 + length]
        at += 4 + length
        if body == b"\x00":
            answers.append(None)
            continue
        fields = []
        p = 1
        while p < len(body):
            if body[p] == 0:
                fields.append(None)
                p += 1
                continue
            (size,) = struct.unpack(">I", body[p + 1:p + 5])
            fields.append(body[p + 5:p + 5 + size].decode("utf-8"))
            p += 5 + size
        answers.append(fields)
    return answers


def getters(fields):
    """The URL API's getters, as the URL standard defines them from the record."""
    scheme, username, password, host, port, path, query, fragment, href, origin = fields
    return {
        "href": href,
        "origin": origin if origin is not None else "null",
        "protocol": scheme + ":",
        "username": username,
        "password": password,
        "host": "" if host is None else host + ("" if port is None else ":" + port),
        "hostname": "" if host is None else host,
        "port": "" if port is None else port,
        "pathname": path,
        "search": "" if not query else "?" + query,
        "hash": "" if not fragment else "#" + fragment,
    }


def host_cases(path):
    """WPT's host data (toascii.json, IdnaTestV2.json): each input as url/toascii.window.js and
    url/IdnaTestV2.any.js test it, through the URL https://INPUT/x. An empty input is skipped, as those harnesses
    skip it: it cannot be written into a URL as a host."""
    with open(path, encoding="utf-8") as data:
        entries = [entry for entry in json.load(data) if isinstance(entry, dict)]
    cases = []
    for entry in entries:
        if entry["input"] == "":
            continue
        case = {"input": f"https://{entry['input']}/x", "base": None}
        if entry["output"] is None:
            case["failure"] = True
        else:
            case.update(host=entry["output"], hostname=entry["output"], pathname="/x",
                        href=f"https://{entry['output']}/x")
        cases.append(case)
    return cases


def setter_cases(path):
    """WPT's setters_tests.json: for each setter, its cases, each with the URL, the new value and the getters it
    expects, as url/url-setters.any.js runs them."""
    with open(path, encoding="utf-8") as data:
        groups = json.load(data)
    cases = []
    for setter, entries in groups.items():
        if setter == "comment":
            continue
        for entry in entries:
            case = {"setter": setter, "href": entry["href"], "new_value": entry["new_value"]}
            case.update(entry["expected"])
            case["input"] = f"{entry['href']} with {setter} = {entry['new_value']!r}"
            cases.append(case)
    return cases


def reads_a_long_file_url(runner):
    """Whether a file URL with a long first segment and 100,000 times "/b/.." after it is read in time. Each ".." read the whole
    first segment once, which took this one 19 s."""
    case = {"input": "file:///" + "a" * 500_000 + "/b/.." * 100_000}
    try:
        run = subprocess.run([runner], input=case_frame(case), capture_output=True, check=False, timeout=10)
    except subprocess.TimeoutExpired:
        print("FAIL a long file URL: not read in 10 s")
        return False
    answers = read_answers(run.stdout) if run.returncode == 0 else []
    if len(answers) != 1 or answers[0] is None or getters(answers[0])["pathname"] != "/" + "a" * 500_000 + "/":
        print("FAIL a long file URL: another answer than expected")
        return False
    return True


def main():
    runner, data_path, setters_path, host_paths = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    with open(data_path, encoding="utf-8") as data:
        cases = [case for case in json.load(data) if isinstance(case, dict)]
    cases.extend(setter_cases(setters_path))
    for path in host_paths:
        cases.extend(host_cases(path))
    stdin = b"".join(case_frame(case) for case in cases)
    run = subprocess.run([runner], input=stdin, capture_output=True, check=False)
    if run.returncode != 0:
        print(f"the runner exited with {run.returncode}", file=sys.stderr)
        return 1
    answers = read_answers(run.stdout)
    if len(answers) != len(cases):
        print(f"{len(cases)} cases but {len(answers)} answers", file=sys.stderr)
        return 1
    failed = 0
    for case, answer in zip(cases, answers):
        described = f"input {case['input']!r} base {case.get('base')!r}"
        if case.get("failure"):
            if answer is not None:
                failed += 1
                print(f"FAIL {described}: expected failure, got {getters(answer)['href']!r}")
            continue
        if answer is None:
            failed += 1
            print(f"FAIL {described}: expected {case['href']!r}, got failure")
            continue
        got = getters(answer)
        for name, value in got.items():
            if name in case and case[name] != value:
                failed += 1
                print(f"FAIL {described}: {name} expected {case[name]!r}, got {value!r}")
                break
    print(f"{len(cases) - failed} of {len(cases)} cases pass")
    if not reads_a_long_file_url(runner):
        failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
