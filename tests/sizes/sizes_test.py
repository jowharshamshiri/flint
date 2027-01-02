"""The check of sizes.py, against two small crates, of which one has the other's functions come back to it."""
import contextlib
import io
import pathlib
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import sizes  # noqa: E402

ENGINE = """pub mod agent;
"""
AGENT = """pub trait Host { fn call(agent: &mut Agent<Self>); }
pub struct Agent<H> { host: H }
impl<H: Host> Agent<H> {
    pub fn run(&mut self, budget: u32) { H::call(self) }
}
"""
LIB = """#![total]
mod page;
mod depth;
#[cfg(test)]
mod one_tests;
#[cfg(test)]
mod two_tests;
"""
PAGE = """use flint_engine::agent::{Agent, Host};
impl Host for Window {
    fn call(agent: &mut Agent<Window>) { outer(agent, [0; 2], 3) }
}
fn outer(agent: &mut Agent<Window>, pair: [u32; 2], budget: u32) -> [u32; 2] { inner(agent, budget); pair }
fn inner(agent: &mut Agent<Window>, budget: u32) { agent.run(budget - 1) }
"""
DEPTH = """fn down(depth: u32) { if depth > 0 { down(depth - 1) } }
/// A text is no call: above().
fn above() -> &'static str { down(7); "above()" } // above()
"""
SIZES = """abbrev pub page-impl-Host-for-Window-call-size : page-impl-Host-for-Window-call-size-type
page-impl-Host-for-Window-call-size agent = 9
abbrev pub page-outer-size : page-outer-size-type
page-outer-size agent _ budget = budget * 1000 + 1
abbrev pub page-inner-size : page-inner-size-type
page-inner-size agent budget = budget * 1000 + 0
abbrev pub depth-down-size : depth-down-size-type
depth-down-size depth = depth
"""
ALLOWS = """allowances = [
  ("", allocations),
  ("page", calls_named [ "poll" ]),
  ("one_tests", unrestricted),
  ("two_tests", unrestricted),
]
"""


def found(**changed):
    """What sizes.py says of the crate with these of its texts changed, each by what stands for what."""
    texts = {"lib": LIB, "page": PAGE, "depth": DEPTH, "sizes": SIZES, "allows": ALLOWS, "program": "fn main() {}\n"}
    for name, (old, new) in changed.items():
        assert texts[name].count(old) == 1, (name, old)
        texts[name] = texts[name].replace(old, new)
    with tempfile.TemporaryDirectory() as place:
        crates = pathlib.Path(place) / "crates"
        files = {
            "engine/rack.toml": 'name = "flint_engine"\n', "engine/src/lib.rt": ENGINE, "engine/src/agent.rt": AGENT,
            "web/rack.toml": 'name = "flint_web"\n', "web/src/lib.rt": texts["lib"], "web/src/page.rt": texts["page"],
            "web/src/depth.rt": texts["depth"], "web/src/one_tests.rt": "", "web/src/two_tests.rt": "", "web/src/three_tests.rt": "",
            "web/src/bin/tool/main.rt": texts["program"], "web/src/bin/tool/specs/Allows.antt": '  ("", allocations),\n',
            "web/proofs/Invariants.antt": texts["sizes"], "web/specs/Allows.antt": texts["allows"],
        }
        for name, text in files.items():
            path = crates / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        sys.argv = ["sizes.py", str(crates / "web")]
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            try:
                sizes.main()
            except SystemExit as end:
                assert bool(end.code) == bool(said.getvalue()), "it fails if it says anything, and only then"
        return said.getvalue().splitlines()


def main():
    cases = [
        ("a crate that lacks nothing", {}, []),
        ("a function without a size", {"sizes": ("page-inner-size agent budget = budget * 1000 + 0\n", "")},
         ["web: page-inner: is recursive and has no size; by its calls, budget * 1000 + 0"]),
        ("one that calls itself", {"sizes": ("depth-down-size depth = depth\n", "")}, ["web: depth-down: is recursive and has no size; by its calls, 0"]),
        ("a function with a contract", {"depth": ("fn down(depth: u32) {", "fn down(depth: u32)\n    requires { depth < 9 }\n    ensures result { true }\n    total_if { true }\n{"), "sizes": ("depth-down-size depth = depth\n", "")},
         ["web: depth-down: is recursive and has no size; by its calls, 0"]),
        ("a closure", {"page": ("{ agent.run(budget - 1) }", "{ each(|n| agent.run(n)) }")},
         ["web: page-inner-closure-1: is recursive and has no size; by its calls, budget * 1000 + 0"]),
        ("a function that calls a generic one", {"page": ("inner(agent, budget); pair }", "uses(agent); pair }\nfn uses(agent: &mut Agent<Window>) { shared(agent) }\nfn shared<H: Host>(agent: &mut Agent<H>) {}")},
         ["web: page-uses: is recursive and has no size; by its calls, 0"]),
        ("a function that has the name of a module", {"page": ("inner(agent, budget); pair }", "depth(agent); pair }\nuse crate::depth;\nfn depth(agent: &mut Agent<Window>) { inner(agent, 1) }")},
         ["web: page-depth: is recursive and has no size; by its calls, 0"]),
        ("one that has the name of a variable", {"page": ("inner(agent, budget); pair }", "let own = own(agent); pair }\nfn own(agent: &mut Agent<Window>) { agent.run(1) }")},
         ["web: page-own: is recursive and has no size; by its calls, 0"]),
        ("and a closure that has the name of a function", {"page": ("inner(agent, budget); pair }", "let own = || 1; own(); inner(agent, budget); pair }\nfn own() -> u32 { let mut a = 0; down(a) }\nuse crate::depth::down;")}, []),
        ("another parameter", {"page": ("fn inner(agent: &mut Agent<Window>,", "fn inner(agent: &mut Agent<Window>, more: bool,")},
         ["web: page-inner: its size has 2 arguments, which are not those of its parameters: agent, more, budget"]),
        ("a function that is gone", {"depth": ("down(depth: u32) { if depth > 0 { down(depth - 1) } }", "other() {}")},
         ["web: depth-down: has a size, and is no function of the crate"]),
        ("a size that has to rise", {"sizes": ("budget * 1000 + 0", "budget * 1000 + 4")},
         ["web: page-outer: its size adds 1, and has to add 5, since it calls page-inner"]),
        ("a smaller budget, with which it need not", {"sizes": ("budget * 1000 + 0", "budget * 1000 + 4"), "page": ("inner(agent, budget);", "inner(agent, budget - 1);")}, []),
        ("a program that has to end", {"program": ("fn main() {}", "#![total]\nfn main() { again(2) }\nfn again(n: u32) { if n > 0 { again(n - 1) } }")},
         ["tool: again: is recursive and has no size; by its calls, 0"]),
        ("one that need not", {"program": ("fn main() {}", "#![never_panics]\nfn main() { again(2) }\nfn again(n: u32) { if n > 0 { again(n - 1) } }")}, []),
        ("a module of tests", {"lib": ("mod two_tests;\n", "mod two_tests;\n#[cfg(test)]\nmod three_tests;\n")}, ["web: three_tests: has no line in specs/Allows.antt"]),
    ]
    for name, changed, wanted in cases:
        said = found(**changed)
        assert said == wanted, f"{name}: {said}"
    print(f"{len(cases)} cases")


if __name__ == "__main__":
    main()
