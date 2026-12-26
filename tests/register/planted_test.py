"""The register sees each kind of assumption that is put into a small crate, and wants a reason for it.

    planted_test.py
"""

import copy
import json
import os
import subprocess
import sys
import tempfile

REGISTER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "register.py")
HEADING = "## Marks and allowances of the crates that ship"
ROOT = "//! A crate.\n#![targets(\"x86_64-linux\")]\n#![total]\n\npub mod inside;\n\n#[cfg(test)]\nmod tests;\n"
INSIDE = """// #[unconfined] in a comment, and /* one in another.
/* #[partial] /* nested */ extern "C" { fn no(); } */
#[derive(Clone)]
pub struct Text<'a> { pub bytes: &'a [u8] }

/// What it says.
pub fn plain(quote: u8) -> &'static [u8]
    total_if { ⊤ }
    panics_only_if { ⊥ }
{
    if quote == b'"' || quote == '\\'' as u8 { b"#[unconfined] \\" extern \\"C\\" { fn f(); }" } else { br#"#[partial] " asm fn g()"# }
}

#[cfg(test)]
#[unconfined]
pub fn shown(n: u32) -> u32
    requires { n < 9 }
{
    n
}
"""
ALLOWS = """-- ("nowhere", unrestricted),
allowances = [
  ("", allocations),
  ("inside", calls_named [ "poll" ]),
  ("tests", unrestricted),
]
"""
FILES = {
    "crates/a/src/lib.rt": ROOT,
    "crates/a/src/inside.rt": INSIDE,
    "crates/a/src/tests.rt": "#[test]\n#[partial]\n#[unconfined]\nfn t() {}\n",
    "crates/a/src/unused.rt": "#[unconfined]\nfn nobody_names_this_file() {}\n",
    "crates/a/specs/Allows.antt": ALLOWS,
    "crates/a/proofs/Lib.antt": "-- axiom none : Type\n",
}
FACTS = {
    "name": "a", "package": "crates/a", "repository": "", "axioms": [], "foreign": False, "logic": "@@rattle+//bazel:checked_logic",
    "proved": True, "proves_on_build": True, "root": "crates/a/src/lib.rt", "unproved": [],
}
PINNED = {"package": "", "repository": "+locked+a", "root": "external/+locked+a/src/lib.rt"}
ROWS = ["| `crates/a`: `inside` | `poll` | It waits. |"]
FAILURES = []


def run(files, facts, rows):
    """The register's exit status and what it printed."""
    with tempfile.TemporaryDirectory() as folder:
        for path, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(folder, path)), exist_ok=True)
            with open(os.path.join(folder, path), "w", encoding="utf-8") as file:
                file.write(text)
        library = {"name": "std", "package": "library/std", "repository": "rattle+"}
        with open(os.path.join(folder, "crates.json"), "w", encoding="utf-8") as file:
            json.dump([facts | {"files": sorted(files)}, library], file)
        with open(os.path.join(folder, "trust.md"), "w", encoding="utf-8") as file:
            file.write("\n".join(["# Trust", "", HEADING, "", "| Where | Kind | Reason |", "|---|---|---|", *rows, "", "## Next", ""]))
        ran = subprocess.run([sys.executable, "-I", REGISTER, f"{folder}/crates.json", f"{folder}/trust.md", folder, f"{folder}/out.md"],
                             capture_output=True, text=True, check=False)
        return ran.returncode, ran.stdout + ran.stderr


def case(name, wanted, files=None, facts=None, rows=None):
    """Runs the crate with changes to it. `wanted` is what the output has to say, or None if the register has to pass."""
    # The files of a pinned crate stand in place of the small crate's.
    status, output = run(files if facts is PINNED else FILES | (files or {}), copy.deepcopy(FACTS) | (facts or {}), ROWS if rows is None else rows)
    good = status == 0 if wanted is None else status == 1 and wanted in output and "Traceback" not in output
    print(("ok   " if good else "FAIL ") + name)
    if not good:
        print(output)
        FAILURES.append(name)


def add(text, path="crates/a/src/inside.rt"):
    return {path: FILES[path] + text}


def pinned(files):
    """The files as those of a crate that deps.lock pins, whose package is the root of its repository."""
    return {path.replace("crates/a", "external/+locked+a", 1): text for path, text in files.items()}


def no_reason(kind, module="::inside"):
    return f"crates/a{module}: `{kind}` ("


def main():
    case("a crate whose one assumption has its reason", None)
    case("a mark", no_reason("#[unconfined]") + "waits)", add("\n#[unconfined]\n#[derive(Clone)]\npub fn waits() {}\n"))
    case("a hint to the compiler", None, add("\n#[inline]\nfn short() {}\n"))
    case("a type that may get more variants", None, add("\n#[non_exhaustive]\npub enum Blend {\n    Over,\n}\n"))
    case("a mark on a method", no_reason("#[partial]") + "spins)", add("\nimpl X {\n    /// It spins.\n    #[partial]\n    pub(crate) fn spins(&self) {}\n}\n"))
    case("a mark with a reason", None, add("\n#[unconfined]\nfn waits() {}\n"), rows=["| `crates/a`: `inside` | `poll`, `#[unconfined]` | It waits. |"])
    case("a mark with the whole crate's reason", None, add("\n#[unconfined]\nfn waits() {}\n"), rows=ROWS + ["| `crates/a` | `#[unconfined]` | It waits. |"])
    case("a mark that this program does not know", no_reason("#[trust_me]"), add("\n#[trust_me]\nfn f() {}\n"))
    case("a condition on the end", no_reason("total_if") + "f)", add("\nfn f(n: u32)\n    total_if { n ≡ 0 }\n{}\n"))
    case("a condition on panics", no_reason("panics_only_if") + "f)", add("\nfn f(n: u32)\n    panics_only_if { n ≡ 0 }\n{}\n"))
    case("a foreign function", no_reason("foreign") + "getpid)", add("\nextern \"C\" {\n    fn getpid() -> i32;\n}\n"))
    case("a function in assembly", no_reason("asm fn") + "add)", add("\nasm fn add() {}\n"))
    case("a crate that may not end", no_reason("not total", ""), {"crates/a/src/lib.rt": ROOT.replace("total", "never_panics")})
    case("a crate that may panic", no_reason("may panic", ""), {"crates/a/src/lib.rt": ROOT.replace("#![total]", "")})
    case("a call more", no_reason("openat"), {"crates/a/specs/Allows.antt": ALLOWS.replace('"poll"', '"poll", "openat"')})
    case("a module with no limit", no_reason("any call"), {"crates/a/specs/Allows.antt": ALLOWS.replace('calls_named [ "poll" ]', "unrestricted")}, rows=[])
    case("a crate with no limit", no_reason("any call", ""), {"crates/a/specs/Allows.antt": ALLOWS.replace('  ("", allocations),\n', "")})
    case("an axiom of its rule", no_reason("axiom Prim.Axiom.lem", ""), facts={"axioms": ["Prim.Axiom.lem"]})
    case("an axiom of its own", no_reason("axiom easy", ""), {"crates/a/proofs/Lib.antt": "pub axiom easy : Type\n"})
    case("a logic of its own", no_reason("logic @@//logic:more", ""), facts={"logic": "@@//logic:more"})
    case("a crate with no proof", no_reason("unproved", ""), facts={"proved": False})
    case("a module with no proof", no_reason("unproved"), facts={"unproved": ["inside"]})
    case("foreign libraries", no_reason("foreign", ""), facts={"foreign": True})
    case("a reason that nothing needs", "but nothing that ships has it", rows=ROWS + ["| `crates/a`: `inside` | `#[partial]` | It spins. |"])
    case("a row with no reason", "its row gives no reason", rows=["| `crates/a`: `inside` | `poll` |  |"])
    case("two reasons", "two rows give its reason", rows=ROWS * 2)
    case("a module that is not there", "`mod gone;` has 0 files", {"crates/a/src/lib.rt": ROOT + "mod gone;\n"})
    case("a module in place", None, add("\npub mod here { pub const A: u8 = 1; mod deeper { fn f() {} } }\n"))
    case("a mark in a module in place", no_reason("#[unconfined]", "::inside::here::deeper") + "waits)",
         add("\nmod here {\n    mod deeper {\n        #[unconfined]\n        fn waits() {}\n    }\n}\n"))
    case("a mark after a module in place", no_reason("#[unconfined]") + "waits)", add("\nmod here { fn f() {} }\n#[unconfined]\nfn waits() {}\n"))
    case("a call of a module in place", no_reason("read", "::inside::here"),
         add("\nmod here { fn f() {} }\n") | {"crates/a/specs/Allows.antt": ALLOWS.replace('  ("tests"', '  ("inside::here", calls_named [ "read" ]),\n  ("tests"')})
    case("a module of tests in place", None,
         add("\n#[cfg(test)]\nmod checks {\n    #[unconfined]\n    fn waits() {}\n}\n") | {"crates/a/specs/Allows.antt": ALLOWS.replace('  ("tests"', '  ("inside::checks", unrestricted),\n  ("tests"')})
    case("another configuration", "only `#[cfg(test)]` is read", add("\n#[cfg(debug)]\nfn f() {}\n"))
    case("an allowance that this program does not know", "does not know the allowance `most`", {"crates/a/specs/Allows.antt": ALLOWS.replace("allocations", "most")})
    case("a call of one function", no_reason("read", "::inside::plain"), {"crates/a/specs/Allows.antt": ALLOWS.replace('  ("tests"', '  ("inside::plain", calls_named [ "read" ]),\n  ("tests"')})
    case("an allowance for no module", "the crate has no `nobody`", {"crates/a/specs/Allows.antt": ALLOWS.replace('"inside"', '"nobody"')})
    case("a mark in a pinned crate", "@a::inside: `#[unconfined]` (waits)", pinned(FILES | add("\n#[unconfined]\nfn waits() {}\n")), PINNED, [ROWS[0].replace("crates/a", "@a")])
    case("a call of a pinned crate", "@a::inside: `poll` (", pinned(FILES), PINNED, [])
    case("a pinned crate with its reason", None, pinned(FILES), PINNED, [ROWS[0].replace("crates/a", "@a")])
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
