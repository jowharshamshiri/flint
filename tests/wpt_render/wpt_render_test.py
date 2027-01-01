"""Runs the WPT reftests and crashtests that frozen manifests give to a gate, rendering each page with Flint's layout
and paint through the wpt_render runner and judging them as WPT's runner does (docs/specification.md §14, T04).

    WPT_GATE=GATE [WPT_ONLY=PREFIX] wpt_render_test.py RUNNER CODEC FONT SOURCEFILE MANIFEST...

RUNNER is the wpt_render binary; CODEC is the codec and font helper (crates/flint/native/codec), which this starts with the
folder of FONT, one of the bundled fonts, and gives the runner as its descriptors 3 (the helper's jobs) and 4 (its
replies); SOURCEFILE is the snapshot's tools/manifest/sourcefile.py, which locates the
snapshot's root; each MANIFEST is a frozen manifest (tests/profiles/wpt/*.json). GATE is the `run` value whose
cases run (flow, text, ...). WPT_ONLY keeps the cases whose id starts with PREFIX, for development; the
gate is every case, so a run with it never passes as the gate. The results go to results.json in Bazel's
undeclared outputs, or to WPT_RESULTS.

A reftest passes as wptrunner's RefTestImplementation decides: its references are tried in order, depth first,
each comparison a match (`==`) or a mismatch (`!=`) of the two pages' pixels within the fuzzy ranges WPT's
manifest code reads from the compared page (`<meta name=fuzzy>`), a reference's own references followed in
turn; the test passes when some path of comparisons all holds. The comparisons form the tree wptrunner's
ReftestTest.from_manifest builds: depth first from the test, a reference is left out where its comparison (the
relation and the pair of pages) was already made from a page reached before, so references that name each other
end. A crashtest passes when its page renders.
"""

import json
import os
import struct
import subprocess
import sys

VIEWPORT = (800, 600)


def fail(message):
    sys.stderr.write("wpt_render_test.py: " + message + "\n")
    sys.exit(2)


def load_sourcefile(root):
    sys.dont_write_bytecode = True
    tools = os.path.join(root, "tools")
    for path in [tools, os.path.join(tools, "third_party", "html5lib"), os.path.join(tools, "third_party", "six"),
                 os.path.join(tools, "third_party", "webencodings"), os.path.join(tools, "third_party", "atomicwrites"),
                 root]:
        sys.path.insert(0, path)
    from manifest import sourcefile
    return sourcefile


class Runner:
    def __init__(self, binary, codec, fonts, root):
        jobs_read, jobs_write = os.pipe()
        replies_read, replies_write = os.pipe()
        self.codec = subprocess.Popen([codec, fonts], stdin=jobs_read, stdout=replies_write, env={})
        os.close(jobs_read)
        os.close(replies_write)

        def descriptors():
            # Through numbers above both, so that neither end is overwritten if it already is 3 or 4.
            os.dup2(jobs_write, 100)
            os.dup2(replies_read, 101)
            os.dup2(100, 3)
            os.dup2(101, 4)
            os.close(100)
            os.close(101)

        # Descriptors are closed after descriptors() runs, all but those named here, by their numbers then.
        self.process = subprocess.Popen([binary, root], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        pass_fds=(3, 4), preexec_fn=descriptors)
        os.close(jobs_write)
        os.close(replies_read)

    def compare(self, a, b, viewport):
        """The largest channel difference and differing pixel count of pages a and b, or a failure message."""
        body = b"\x00" + struct.pack(">II", viewport[0], viewport[1])
        for path in (a, b):
            data = path.encode("utf-8")
            body += struct.pack(">I", len(data)) + data
        self.process.stdin.write(struct.pack(">I", len(body)) + body)
        self.process.stdin.flush()
        header = self.process.stdout.read(4)
        if len(header) != 4:
            fail("the runner stopped (exit %s) comparing %s with %s" % (self.process.poll(), a, b))
        (length,) = struct.unpack(">I", header)
        reply = self.process.stdout.read(length)
        if reply[:1] == b"\x01":
            return struct.unpack(">II", reply[1:9]), None
        return None, reply[1:].decode("utf-8", "replace")

    def pixels(self, a, viewport):
        """The RGB pixels of page a, row by row, or a failure message."""
        data = a.encode("utf-8")
        body = b"\x01" + struct.pack(">II", viewport[0], viewport[1]) + struct.pack(">I", len(data)) + data
        self.process.stdin.write(struct.pack(">I", len(body)) + body)
        self.process.stdin.flush()
        (length,) = struct.unpack(">I", self.process.stdout.read(4))
        reply = self.process.stdout.read(length)
        if reply[:1] == b"\x01":
            return reply[1:], None
        return None, reply[1:].decode("utf-8", "replace")

    def close(self):
        self.process.stdin.close()
        code = self.process.wait()
        if code != 0:
            fail("the runner exited with %d" % code)
        # The runner's end closed the helper's input: it ends with 0 between jobs.
        helper = self.codec.wait()
        if helper != 0:
            fail("the codec helper exited with %d" % helper)


def path_of(url):
    return url.split("#")[0].split("?")[0]


def node(sourcefile, root, url, cache):
    """The references and fuzzy ranges of the page at `url`, as WPT's manifest code reads them."""
    path = path_of(url)
    if path not in cache:
        if path == "about:blank":
            cache[path] = ([], {})
        else:
            source = sourcefile.SourceFile(root, path.lstrip("/"), "/")
            cache[path] = (source.references, source.fuzzy)
    return cache[path]


def fuzzy_for(fuzzy, a, b, relation):
    for key in ((a, b, relation), b, None):
        if key in fuzzy and fuzzy[key]:
            return fuzzy[key]
    return None


def equal(stats, fuzzy):
    max_channel, pixels = stats
    if not fuzzy or fuzzy == ((0, 0), (0, 0)):
        return pixels == 0 and max_channel == 0
    (c0, c1), (p0, p1) = fuzzy
    return (pixels == 0 and p0 == 0) or (max_channel == 0 and c0 == 0) or (c0 <= max_channel <= c1 and p0 <= pixels <= p1)


def reference_tree(sourcefile, root, test_url, references, cache):
    """The comparisons of a reftest as wptrunner's ReftestTest.from_manifest builds them: depth first from the test,
    a node for each page each time it is reached, whose references are its page's, less any comparison (its
    relation and its two pages) already made from a page reached before. A node is (url, [(node, relation)])."""
    seen_urls = set()
    seen = set()

    def build(url, refs):
        seen_urls.add(url)
        out = []
        for ref, relation in refs:
            key = (relation,) + tuple(sorted([url, ref]))
            if ref in seen_urls and key in seen:
                continue
            seen.add(key)
            ref_refs = node(sourcefile, root, ref, cache)[0]
            out.append((build(ref, ref_refs), relation))
        return (url, out)

    return build(test_url, references)


def run_reftest(runner, sourcefile, root, test_url, references, cache, viewport):
    test = reference_tree(sourcefile, root, test_url, references, cache)
    stack = [((test, ref), relation) for ref, relation in reversed(test[1])]
    last = None
    while stack:
        (na, nb), relation = stack.pop()
        a, b = na[0], nb[0]
        if path_of(b) == "about:blank":
            b = "/common/blank.html"
        stats, error = runner.compare(path_of(a), path_of(b), viewport)
        if error is not None:
            return False, "%s against %s: %s" % (a, b, error)
        _, fuzzy = node(sourcefile, root, a, cache)
        ok = equal(stats, fuzzy_for(fuzzy, a, b, relation))
        is_pass = ok if relation == "==" else not ok
        last = "%s %s %s: max channel difference %d, %d pixels differ" % (a, relation, b, stats[0], stats[1])
        if is_pass:
            if nb[1]:
                stack.extend(((nb, r), rel) for r, rel in reversed(nb[1]))
            else:
                return True, None
    return False, last


def main(argv):
    gate = os.environ.get("WPT_GATE")
    if not gate:
        fail("WPT_GATE names no gate")
    only = os.environ.get("WPT_ONLY") or None
    outputs = os.environ.get("TEST_UNDECLARED_OUTPUTS_DIR")
    results_path = os.environ.get("WPT_RESULTS") or (os.path.join(outputs, "results.json") if outputs else None)
    if len(argv) < 5:
        fail("usage: WPT_GATE=GATE wpt_render_test.py RUNNER CODEC FONT SOURCEFILE MANIFEST...")
    binary, codec, font, sourcefile_path, manifests = argv[0], argv[1], argv[2], argv[3], argv[4:]
    fonts = os.path.dirname(os.path.abspath(font))
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(sourcefile_path))))
    sourcefile = load_sourcefile(root)
    cases = []
    for m in manifests:
        with open(m, encoding="utf-8") as f:
            for case in json.load(f)["cases"]:
                if case["status"] == "included" and case.get("run") == gate:
                    if only is None or case["id"].startswith(only):
                        cases.append(case)
    runner = Runner(binary, codec, fonts, root + "/")
    cache = {}
    results = []
    passed = 0
    for case in cases:
        url = case["id"]
        source = sourcefile.SourceFile(root, path_of(url).lstrip("/"), "/")
        item_type, items = source.manifest_items()
        item = next((it for it in items if it.id == url), None)
        if item is None:
            fail("%s is not a case of the snapshot" % url)
        viewport = VIEWPORT
        if getattr(item, "viewport_size", None):
            w, h = item.viewport_size.split("x")
            viewport = (int(w), int(h))
        if case["type"] == "crashtest":
            stats, error = runner.compare(path_of(url), path_of(url), viewport)
            ok, message = error is None, error
        else:
            ok, message = run_reftest(runner, sourcefile, root, url, item.references, cache, viewport)
        results.append({"id": url, "status": "PASS" if ok else "FAIL", "message": message})
        if ok:
            passed += 1
        else:
            print("FAIL %s\n  %s" % (url, message))
    runner.close()
    print("%d of %d %s cases pass%s" % (passed, len(cases), gate, "" if only is None else " (only %s: not the gate)" % only))
    if results_path:
        with open(results_path, "w", encoding="utf-8") as f:
            json.dump({"gate": gate, "only": only, "passed": passed, "cases": len(cases), "results": results}, f, indent=1)
    sys.exit(0 if passed == len(cases) else 1)


if __name__ == "__main__":
    main(sys.argv[1:])
