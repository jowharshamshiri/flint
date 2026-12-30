"""Runs WPT's html5lib tree-construction cases that the frozen manifest gives to the html-tree gate through the flint_html crate's
parser, and checks each tree as WPT's html/syntax/parsing/resources/test.js checks it (docs/specification.md F03,
§14, T01).

    html5lib_test.py RUNNER MANIFEST GENERATE DAT

RUNNER is tests/html5lib's html5lib_cases; MANIFEST is tests/profiles/wpt/html-dom.json; GENERATE is
tests/profiles/wpt/generate.py, whose port of test.js's .dat reader and test names this reuses; DAT is any .dat file
of the WPT snapshot's html/syntax/parsing/resources, the folder the cases are read from.

Every subtest of every case that the manifest marks `"run": "html-tree"` runs, with the scripting flag on as in a
browsing context: a document case is parsed as a document, a #document-fragment case as innerHTML of its context
element. The names of the cases run must be exactly the manifest's subtests. The #script-off cases of the same
files, which test.js does not run, run as well with the scripting flag off, as extra T01 fixtures. Every mismatch is
printed; the test fails if any case does.
"""

import importlib.util
import json
import os
import struct
import subprocess
import sys


def load_generate(path):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("generate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def frame(body):
    return struct.pack(">I", len(body)) + body


def case_frame(case, scripting):
    data = case["data"].encode("utf-8", "surrogatepass")
    flag = b"\x01" if scripting else b"\x00"
    if case["fragment"] is None:
        return frame(flag + b"\x00" + data)
    parts = case["fragment"].split(" ")
    if len(parts) > 1:
        namespace = {"svg": b"\x01", "math": b"\x02"}[parts[0]]
        local = parts[1].encode("utf-8")
    else:
        namespace = b"\x00"
        local = parts[0].encode("utf-8")
    return frame(flag + b"\x01" + namespace + struct.pack(">I", len(local)) + local + data)


def read_answers(output):
    answers = []
    at = 0
    while at < len(output):
        (length,) = struct.unpack(">I", output[at:at + 4])
        body = output[at + 4:at + 4 + length]
        at += 4 + length
        if body[:1] == b"\x01":
            answers.append((True, body[1:].decode("utf-8")))
        else:
            answers.append((False, body[1:].decode("utf-8")))
    return answers


def main(argv):
    runner, manifest_path, generate_path = argv[:3]
    folder = os.path.dirname(argv[3])
    dat_paths = {n[:-len(".dat")]: os.path.join(folder, n) for n in os.listdir(folder) if n.endswith(".dat")}
    generate = load_generate(generate_path)
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    cases = []
    extra = []
    for entry in manifest["cases"]:
        if entry["status"] != "included" or entry.get("run") != "html-tree":
            continue
        match = generate.WRAPPER.match(entry["id"])
        if match is None or match.group(1) != "url":
            sys.exit("html5lib_test.py: an html-tree case is not an html5lib_url page: " + entry["id"])
        name = match.group(2)
        if name not in dat_paths:
            sys.exit("html5lib_test.py: no %s.dat among the inputs" % name)
        with open(dat_paths[name], "rb") as f:
            parsed = generate.parse_dat(generate.fetch_text(f.read()))
        names = []
        for c in parsed:
            if c["script_off"]:
                extra.append((name, c))
                continue
            base = generate.escape_for_name(c["data"])
            if c["fragment"] is not None:
                base = "%s (innerHTML in %s)" % (base, c["fragment"])
            subtest = "%s: %s" % (base, generate.escape_for_name(c["description"])) if c["description"] else base
            names.append(subtest)
            cases.append((entry["id"], subtest, c))
        if names != entry["subtests"]:
            sys.exit("html5lib_test.py: the cases of %s are not the manifest's subtests" % entry["id"])

    frames = [case_frame(c, True) for _, _, c in cases] + [case_frame(c, False) for _, c in extra]
    result = subprocess.run([runner], input=b"".join(frames), capture_output=True)
    if result.returncode != 0:
        sys.exit("html5lib_test.py: the runner exited with %d: %s" % (result.returncode, result.stderr.decode("utf-8", "replace")))
    answers = read_answers(result.stdout)
    if len(answers) != len(frames):
        sys.exit("html5lib_test.py: %d answers for %d cases" % (len(answers), len(frames)))

    def check(c, answer):
        ok, text = answer
        if not ok:
            return "the parser threw " + text
        lines = text.split("\n")
        if c["fragment"] is not None:
            lines[0] = "#document"
        actual = "\n".join(lines)
        expected = "#document\n" + c["document"]
        return None if actual == expected else actual

    failed = 0
    for (case_id, subtest, c), answer in zip(cases, answers[:len(cases)]):
        problem = check(c, answer)
        if problem is not None:
            failed += 1
            print("FAIL %s | %s" % (case_id, subtest))
            print("  input:    %r" % c["data"])
            print("  expected: %r" % ("#document\n" + c["document"]))
            print("  actual:   %r" % problem)
    extra_failed = 0
    for (name, c), answer in zip(extra, answers[len(cases):]):
        problem = check(c, answer)
        if problem is not None:
            extra_failed += 1
            print("FAIL %s.dat #script-off | %r" % (name, c["data"]))
            print("  expected: %r" % ("#document\n" + c["document"]))
            print("  actual:   %r" % problem)
    print("%d of %d WPT subtests pass (%d manifest cases); %d of %d #script-off fixtures pass" % (
        len(cases) - failed, len(cases), len({i for i, _, _ in cases}), len(extra) - extra_failed, len(extra)))
    if failed or extra_failed:
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
