"""Runs the subtests that the frozen CSS manifest gives to the css-values gate through the flint_css crate, checking each as WPT's
css/support/parsing-testcommon.js and computed-testcommon.js check it (docs/specification.md F09, §14, T04).

    wpt_css_test.py RUNNER MANIFEST GENERATE PAGE

RUNNER is tests/wpt_css's wpt_css_cases; MANIFEST is tests/profiles/wpt/css.json; GENERATE is
tests/profiles/wpt/generate.py, whose reading of the helper calls and subtest names this reuses; PAGE is any file of
the WPT snapshot, which locates its root.

Every case that the manifest marks `"run": "css-values"` is read again from the snapshot, and its calls must give exactly
the manifest's subtests. Each call runs; a subtest in profile must pass, and one the manifest marks out of
profile is reported apart and never counted as a pass (§14). Every failure is printed; the test fails if any
subtest in profile does.
"""

import importlib.util
import json
import os
import struct
import subprocess
import sys

HELPERS = [
    "test_valid_selector",
    "test_invalid_selector",
    "test_valid_forgiving_selector",
    "test_valid_value",
    "test_invalid_value",
    "test_valid_rule",
    "test_invalid_rule",
    "test_computed_value",
]


def load_generate(path):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("generate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def frame(body):
    return struct.pack(">I", len(body)) + body


def encode(s):
    data = s.encode("utf-8", "surrogatepass")
    return struct.pack(">I", len(data)) + data


def request(helper, page, args):
    body = bytes([HELPERS.index(helper)]) + encode(page)
    body += struct.pack(">I", len(args))
    for a in args:
        if isinstance(a, str):
            body += b"\x00" + struct.pack(">I", 1) + encode(a)
        else:
            body += b"\x01" + struct.pack(">I", len(a)) + b"".join(encode(x) for x in a)
    return frame(body)


def read_answers(output):
    answers = []
    at = 0
    while at < len(output):
        (length,) = struct.unpack(">I", output[at:at + 4])
        body = output[at + 4:at + 4 + length]
        at += 4 + length
        answers.append((body[:1] == b"\x01", body[1:].decode("utf-8", "replace")))
    return answers


def main(argv):
    runner, manifest_path, generate_path, page_path = argv
    generate = load_generate(generate_path)
    # The page is under <root>/css/...; the snapshot's root holds css/.
    root = os.path.dirname(page_path)
    while not os.path.isdir(os.path.join(root, "css")) or not os.path.isdir(os.path.join(root, "tools")):
        parent = os.path.dirname(root)
        if parent == root:
            sys.exit("wpt_css_test.py: no WPT root above " + page_path)
        root = parent
    # The snapshot's html5lib, which generate.py reads pages with.
    generate.load_wpt_manifest_code(root)
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    subtests = []
    frames = []
    for case in manifest["cases"]:
        if case["status"] != "included" or case.get("run") != "css-values":
            continue
        path = case["id"].split("?")[0]
        with open(os.path.join(root, path.lstrip("/")), "rb") as f:
            text = f.read().decode("utf-8", "replace")
        calls = generate.css_helper_page(path, text)
        if calls is None:
            sys.exit("wpt_css_test.py: %s is no longer only helper calls" % case["id"])
        names = [generate.css_subtest_name(h, a) for h, a in calls]
        if names != [s["name"] for s in case["subtests"]]:
            sys.exit("wpt_css_test.py: the calls of %s are not the manifest's subtests" % case["id"])
        for (helper, args), entry in zip(calls, case["subtests"]):
            subtests.append((case["id"], entry, helper, args))
            frames.append(request(helper, text, args))

    result = subprocess.run([runner], input=b"".join(frames), capture_output=True)
    if result.returncode != 0:
        sys.exit("wpt_css_test.py: the runner exited with %d: %s" % (result.returncode, result.stderr.decode("utf-8", "replace")))
    answers = read_answers(result.stdout)
    if len(answers) != len(frames):
        sys.exit("wpt_css_test.py: %d answers for %d subtests" % (len(answers), len(frames)))

    passed = failed = out_passed = out_failed = 0
    for (case_id, entry, helper, args), (ok, message) in zip(subtests, answers):
        if "exclusion" in entry:
            if ok:
                out_passed += 1
            else:
                out_failed += 1
            continue
        if ok:
            passed += 1
        else:
            failed += 1
            print("FAIL %s | %s" % (case_id, entry["name"]))
            print("  %s" % message)
    pages = len({s[0] for s in subtests})
    print("%d of %d in-profile subtests pass (%d css-values pages); %d out of profile, reported apart (%d of them pass)" % (
        passed, passed + failed, pages, out_passed + out_failed, out_passed))
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
