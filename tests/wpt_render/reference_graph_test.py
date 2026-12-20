"""Tests the WPT render harness's reftest walk: the tree of comparisons it builds from pages' references, as
wptrunner's ReftestTest.from_manifest builds it, and that a reftest whose references name each other ends.

    reference_graph_test.py HARNESS

HARNESS is tests/wpt_render/wpt_render_test.py. Pages' references are given through the harness's reference cache,
so no WPT snapshot is read; a fake runner answers each comparison and stops a walk that does not end.
"""

import importlib.util
import sys

COMPARISONS = 100


class Stop(Exception):
    pass


class FakeRunner:
    """Answers comparisons: pages listed in `same` render alike, all others differently."""

    def __init__(self, same):
        self.same = same
        self.made = []

    def compare(self, a, b, viewport):
        self.made.append((a, b))
        if len(self.made) > COMPARISONS:
            raise Stop()
        alike = frozenset((a, b)) in self.same or a == b
        return ((0, 0) if alike else (255, 100)), None


def load(path):
    spec = importlib.util.spec_from_file_location("wpt_render_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cache_of(pages):
    """The harness's reference cache, holding each page's references and no fuzzy ranges."""
    return {url: (refs, {}) for url, refs in pages.items()}


def check(name, condition, failures):
    if not condition:
        failures.append(name)


def main(argv):
    h = load(argv[0])
    failures = []

    # Two pages that are each other's mismatch references (css-transforms' 2d-rotate-notref and 2d-rotate-ref): the
    # graph keeps A != B once, and the walk ends after that one comparison.
    pages = {"/a.html": [("/b.html", "!=")], "/b.html": [("/a.html", "!=")]}
    graph = h.reference_tree(None, "/", "/a.html", pages["/a.html"], cache_of(pages))
    check("a cycle of two keeps one comparison", graph == ("/a.html", [(("/b.html", []), "!=")]), failures)
    runner = FakeRunner(set())
    try:
        ok, _ = h.run_reftest(runner, None, "/", "/a.html", pages["/a.html"], cache_of(pages), (800, 600))
        check("a cycle of two passes when the pages differ", ok, failures)
        check("a cycle of two compares once", runner.made == [("/a.html", "/b.html")], failures)
    except Stop:
        failures.append("a cycle of two never ends")

    # A != B != C != A: the last comparison is not one made before, so the graph keeps it (wptrunner's own example).
    pages = {"/a.html": [("/b.html", "!=")], "/b.html": [("/c.html", "!=")], "/c.html": [("/a.html", "!=")]}
    graph = h.reference_tree(None, "/", "/a.html", pages["/a.html"], cache_of(pages))
    check("a cycle of three keeps its closing comparison",
          graph == ("/a.html", [(("/b.html", [(("/c.html", [(("/a.html", []), "!=")]), "!=")]), "!=")]), failures)
    runner = FakeRunner(set())
    try:
        ok, _ = h.run_reftest(runner, None, "/", "/a.html", pages["/a.html"], cache_of(pages), (800, 600))
        check("a cycle of three passes when every pair differs", ok, failures)
    except Stop:
        failures.append("a cycle of three never ends")

    # A chain A == B, B == C: every link is compared, and the test passes only if each holds.
    pages = {"/a.html": [("/b.html", "==")], "/b.html": [("/c.html", "==")], "/c.html": []}
    graph = h.reference_tree(None, "/", "/a.html", pages["/a.html"], cache_of(pages))
    check("a chain keeps every link", graph == ("/a.html", [(("/b.html", [(("/c.html", []), "==")]), "==")]), failures)
    runner = FakeRunner({frozenset(("/a.html", "/b.html")), frozenset(("/b.html", "/c.html"))})
    ok, _ = h.run_reftest(runner, None, "/", "/a.html", pages["/a.html"], cache_of(pages), (800, 600))
    check("a chain passes when each link matches", ok and runner.made == [("/a.html", "/b.html"), ("/b.html", "/c.html")],
          failures)
    runner = FakeRunner({frozenset(("/a.html", "/b.html"))})
    ok, _ = h.run_reftest(runner, None, "/", "/a.html", pages["/a.html"], cache_of(pages), (800, 600))
    check("a chain fails when a later link does not match", not ok, failures)

    # A page reached again by a new comparison is a node again: A == B, A == C, C == B.
    pages = {"/a.html": [("/b.html", "=="), ("/c.html", "==")], "/b.html": [], "/c.html": [("/b.html", "==")]}
    graph = h.reference_tree(None, "/", "/a.html", pages["/a.html"], cache_of(pages))
    check("a page reached by a new comparison is a node again",
          graph == ("/a.html", [(("/b.html", []), "=="), (("/c.html", [(("/b.html", []), "==")]), "==")]), failures)

    for f in failures:
        sys.stderr.write("FAIL: %s\n" % f)
    print("the reftest walk holds" if not failures else "%d checks fail" % len(failures))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
