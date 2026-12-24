"""Runs the frozen manifest's cases of the webapi gate against WPT's own test server (docs/conformance.md, "WPT: the event
loop, Web APIs, scripts and security").

    wpt_test.py RUNNER HELPER CODEC FONT SERVE LOCALPATHS MANIFEST RULES

The first six are webapi_test.py's; MANIFEST is tests/profiles/wpt/webapi.json and RULES webapi.rules.json. gate.py says
which cases run, where each loads from and how it is judged. A testharness case ends when testharness.js says that it has;
a crash test passes when its load event fires and the page has not ended. A case whose runner ends, or that is not done
within its limit, fails, and the next has a new runner.

    WPT_ONLY   runs only the cases whose id starts with one of these prefixes, separated by spaces: for development, and
               never a pass of the gate
    WPT_JOBS   how many cases run at a time (2)
    WPT_OUT    a file for the whole report, as JSON: each case's verdict, with its subtests' names and messages; beside it,
               the same name with .lines has each verdict as it comes, a line each
"""

import concurrent.futures
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time

REPORT = """
setup({ output: false });
add_completion_callback((tests, status) => {
  window.__flint_report = JSON.stringify({
    harness: { status: ["OK", "ERROR", "TIMEOUT", "PRECONDITION_FAILED"][status.status], message: status.message },
    subtests: tests.map(t => ({ name: t.name, status: ["PASS", "FAIL", "TIMEOUT", "NOTRUN", "PRECONDITION_FAILED"][t.status],
                                message: t.message })),
  });
});
"""

# testharness.js's own limits are 10 s and, for a case that says it is long, 60 s; a page has that and some more.
LIMIT = {False: 15, True: 70}


def beside(name):
    """A module beside this file: Python runs isolated, without its folder on the path."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def is_long(root, case_id):
    path = root + re.sub(r"\.(any|window)\.html$", r".\1.js", re.split(r"[?#]", case_id)[0])
    try:
        with open(path, "rb") as source:
            text = source.read(65536)
    except OSError:
        return False
    return re.search(rb"""(name=["']?timeout["']?\s+content=["']?long|META:\s*timeout=long)""", text) is not None


class Pages:
    """One worker's runner, made again after it ended."""

    def __init__(self, webapi_test, arguments):
        self.webapi_test, self.arguments, self.runner = webapi_test, arguments, None

    def load(self, url, limit, prop):
        if self.runner is None:
            self.runner = self.webapi_test.Runner(*self.arguments)
        runner = self.runner
        # The page's own limit ends it; this is for a runner that does not answer at all.
        watch = threading.Timer(limit + 60, runner.process.kill)
        watch.start()
        try:
            got = runner.load(url, limit, prop)
            if isinstance(got, str):
                # A page that did not load or ended says nothing of the next.
                self.close()
            return got
        except (SystemExit, OSError) as error:
            self.close()
            return f"the runner ended: {error}"
        finally:
            watch.cancel()

    def close(self):
        if self.runner is not None:
            runner, self.runner = self.runner, None
            for process in (runner.process, runner.helper, runner.codec):
                process.kill()
                process.wait()


def main(argv):
    if len(argv) != 8:
        sys.exit("usage: wpt_test.py RUNNER HELPER CODEC FONT SERVE LOCALPATHS MANIFEST RULES")
    binary, helper, codec, font, serve, localpaths, manifest_path, rules_path = (os.path.abspath(p) for p in argv)
    webapi_test, gate = beside("webapi_test"), beside("gate")
    root = os.path.dirname(os.path.dirname(os.path.realpath(localpaths)))
    sys.path.insert(0, os.path.join(root, "tools"))
    import localpaths as _  # noqa: F401 (puts the snapshot's tools/third_party on the path)
    from manifest import item

    with open(manifest_path, encoding="utf-8") as source:
        cases = gate.cases(json.load(source), "webapi")
    with open(rules_path, encoding="utf-8") as source:
        absent = json.load(source)["absent"]
    only = os.environ.get("WPT_ONLY", "").split()
    if only:
        cases = [case for case in cases if case["id"].startswith(tuple(only))]
    if not cases:
        sys.exit("no case was chosen")
    folder = tempfile.mkdtemp(dir=os.environ.get("TEST_TMPDIR"))
    env = webapi_test.sealed_environment(folder)
    reports = os.path.join(folder, "report")
    os.makedirs(reports)
    with open(os.path.join(reports, "testharnessreport.js"), "w") as out:
        out.write(REPORT)
    server = webapi_test.Server(serve, root, folder, env, [{"url-path": "/resources/testharnessreport.js", "local-dir": reports}])
    ca = os.path.join(root, "tools", "certs", "cacert.pem")
    local, made, lock = threading.local(), [], threading.Lock()

    def run(case):
        if not hasattr(local, "pages"):
            local.pages = Pages(webapi_test, (binary, helper, codec, os.path.dirname(font), ca, env))
            with lock:
                made.append(local.pages)
        began = time.monotonic()
        if case["type"] == "reftest":
            got = "a reftest compares pictures, which this runner does not make"
        else:
            limit = LIMIT[is_long(root, case["id"])]
            got = local.pages.load(gate.url(case["id"], item, server.ports), limit,
                                   "__flint_report" if case["type"] == "testharness" else None)
        server.check()
        if isinstance(got, str):
            verdict = gate.judge(case, {"status": "CRASH", "message": got}, [], absent)
        else:
            said, console, loaded = got
            if case["type"] == "crashtest":
                verdict = gate.judge(case, {"status": "OK" if loaded else "TIMEOUT", "message": None}, [], absent)
            elif said is None:
                verdict = gate.judge(case, {"status": "TIMEOUT", "message": "testharness.js did not end"}, [], absent)
            else:
                report = json.loads(said)
                verdict = gate.judge(case, report["harness"], report["subtests"], absent)
            verdict["console"] = [text[:400] for is_error, text in console if is_error][:20]
        verdict["seconds"] = round(time.monotonic() - began, 2)
        if lines is not None:
            with lock:
                lines.write(json.dumps(verdict) + "\n")
                lines.flush()
        return verdict

    # Each verdict is written as it comes, so that a run which is cut short has said what it found.
    lines = open(os.environ["WPT_OUT"] + ".lines", "w") if os.environ.get("WPT_OUT") else None
    try:
        with concurrent.futures.ThreadPoolExecutor(int(os.environ.get("WPT_JOBS", "2"))) as pool:
            verdicts = list(pool.map(run, cases))
        for pages in made:
            pages.close()
    finally:
        server.stop()
    if os.environ.get("WPT_OUT"):
        with open(os.environ["WPT_OUT"], "w") as out:
            json.dump(verdicts, out, indent=1)
    passed = 0
    for verdict in verdicts:
        for name in verdict["out_of_profile"]:
            print(f"out of profile: {verdict['id']}: {name}")
        if verdict["passed"]:
            passed += 1
            continue
        harness = verdict["harness"]
        print(f"FAIL {verdict['id']}: {harness['status']} {(harness['message'] or '')[:200]}")
        for failure in verdict["failures"][:20]:
            print(f"     {failure['status']} {failure['name']}: {(failure['message'] or '')[:200]}")
    print(f"{passed} of {len(verdicts)} cases pass" + (" (a selection, not the gate)" if only else ""))
    shutil.rmtree(folder)
    if only or passed < len(verdicts):
        sys.exit(1 if passed < len(verdicts) else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
