"""Crates and programs for the fuzz targets, copied from the product's and its tests' sources.

A plain copy of a program is that program without its proof, for a run beside the checked one. A checked copy is built to find faults, in
the dialect whose operators check themselves.

An unproved build of plain Rattle checks nothing when it runs: an index past the end reads whatever is there. In the Rust
dialect (toolchain/rattle/rattle/tests/dialect/README.md) a bad index, an overflow, a division by zero and a shift out of
range each end the program at once, and say in which file and line. A checked crate is a copy of a crate's sources with that dialect named
in its root, and without the bound `Drop` in an impl's header, which every type meets there and which the dialect therefore refuses. Nothing
else is changed.
"""

load("@rattle//bazel:rules.bzl", "rattle_binary", "rattle_library")

# A task's fuel in the copies of the flint_js crate: a loop without an end, which much of what a fuzz target makes is, then ends in two seconds and
# not in forty. An input that takes longer has got away from the fuel.
JS_LINES = {"agent.rt": "pub const FUEL: u64 = 10_000_000; => pub const FUEL: u64 = 400_000;"}

# A hundredth of that fuel, for a program that tells a task that is long from one that has got away from the fuel (fuzz.py, `is_long`).
JS_LESS_LINES = {"agent.rt": "pub const FUEL: u64 = 10_000_000; => pub const FUEL: u64 = 4_000;"}

# The same fuel, for an engine that collects before each op. A cell that native code holds and no root reaches is gone then at the first op of
# any script that this code calls, where the product loses it only if a collection happens to fall there.
JS_COLLECTS_LINES = JS_LESS_LINES | {"heap.rt": "        self.bytes >= self.threshold =>        true || self.bytes >= self.threshold"}

_NO_DROP = "/^ *impl</{s/ [+] Drop\\b//g;s/: Drop [+] /: /g;s/: Drop([,>])/\\1/g}"

def _sources_impl(ctx):
    prefix = ctx.label.name.removesuffix("_sources") + "_copy/"
    copies = [ctx.outputs.root]
    roots = 0
    for file in ctx.files.srcs:
        _, found, path = file.short_path.partition("/src/")
        if not found:
            continue
        line = ctx.attr.lines.get(path)
        old, _, new = (line or "").partition(" => ")
        if path == ctx.attr.root_name:
            roots += 1
            ctx.actions.run_shell(
                inputs = [file],
                outputs = [ctx.outputs.root],
                # The dialect goes right after the line of the targets, which each of flint's roots has once.
                command = """set -eu
[ "$(grep -c '^#!\\[targets(' "$1")" = 1 ] || { echo "$1 has no one line of #![targets(..)]" >&2; exit 1; }
[ -z "$4" ] || [ "$(grep -cFx "$4" "$1")" = 1 ] || { echo "$1 has no one line $4" >&2; exit 1; }
awk -v old="$4" -v new="$5" 'old != "" && $0 == old { print new; next } { print }' "$1" |
  if [ "$3" = 1 ]; then sed -E '/^#!\\[targets\\(/a #![dialect(Rust)]' | sed -E '%s'; else cat; fi > "$2"
""" % _NO_DROP,
                arguments = [file.path, ctx.outputs.root.path, "1" if ctx.attr.checked else "0", old, new],
                mnemonic = "CheckedRoot",
            )
        else:
            copy = ctx.actions.declare_file(prefix + "src/" + path)
            copies.append(copy)
            if ctx.attr.checked or line:
                ctx.actions.run_shell(
                    inputs = [file],
                    outputs = [copy],
                    command = """set -eu
[ -z "$3" ] || [ "$(grep -cFx "$3" "$1")" = 1 ] || { echo "$1 has no one line $3" >&2; exit 1; }
awk -v old="$3" -v new="$4" 'old != "" && $0 == old { print new; next } { print }' "$1" | sed -E '%s' > "$2"
""" % (_NO_DROP if ctx.attr.checked else ""),
                    arguments = [file.path, copy.path, old, new],
                    mnemonic = "CheckedSource",
                )
            else:
                ctx.actions.symlink(output = copy, target_file = file)
    for path in ctx.attr.lines:
        if not [file for file in ctx.files.srcs if file.short_path.endswith("/src/" + path)]:
            fail("srcs have no src/%s" % path)
    if roots != 1:
        fail("%d files of srcs are src/%s, not one" % (roots, ctx.attr.root_name))
    return [DefaultInfo(files = depset(copies))]

_sources = rule(
    implementation = _sources_impl,
    attrs = {
        "checked": attr.bool(mandatory = True),
        "lines": attr.string_dict(doc = "A line of a file, `OLD => NEW`, that is another in the copy."),
        "root": attr.output(mandatory = True),
        "root_name": attr.string(mandatory = True),
        "srcs": attr.label_list(allow_files = True, mandatory = True),
    },
)

def _copy(name, crate, root_name, checked = True, lines = {}):
    root = "%s_copy/src/%s" % (name, root_name)
    _sources(name = name + "_sources", srcs = [crate + "_files"], root = root, root_name = root_name, checked = checked, lines = lines, testonly = True)
    return {"root": root, "srcs": [name + "_sources"], "specs": [], "proofs": [], "proved": False, "testonly": True}

def checked_library(name, crate, deps = [], checked = True, lines = {}, **kwargs):
    """The library NAME, a checked copy of `crate`, over `deps`, the checked copies of those below it. Without `checked` it is a plain one."""
    rattle_library(name = name, deps = deps + ["@rattle//library/std"], **(_copy(name, crate, "lib.rt", checked, lines) | kwargs))

def checked_binary(name, crate, deps = [], **kwargs):
    """The program NAME, a checked copy of `crate`, over `deps`, the checked copies of those below it."""
    rattle_binary(name = name, deps = deps + ["@rattle//library/std"], **(_copy(name, crate, "main.rt") | kwargs))

def plain_binary(name, crate, deps, lines = {}, **kwargs):
    """The program NAME, a copy of `crate` as it is but for its proof and for `lines`, over the crates `deps`."""
    rattle_binary(name = name, deps = deps + ["@rattle//library/std"], **(_copy(name, crate, "main.rt", checked = False, lines = lines) | kwargs))

def plain_js(name, lines):
    """The library NAME, the flint_js crate with `lines` in place of its own and without its proof, over the crates that it is over."""
    checked_library(
        name = name,
        checked = False,
        crate = "@flint_js//:flint_js",
        lines = lines,
        deps = [
            "@collate//:collate",
            "@diamondback//:diamondback",
            "@js_bigint//:js_bigint",
            "@flint_js_bytecode//:flint_js_bytecode",
            "@flint_js_compiler//:flint_js_compiler",
            "@js_date//:js_date",
            "@js_intl//:js_intl",
            "@js_math//:js_math",
            "@js_number//:js_number",
            "@js_string//:js_string",
            "@mathcan//:mathcan",
            "@polyglot//:polyglot",
            "@strike//:strike",
            "@sundial//:sundial",
        ],
        test_deps = ["@seeded_random//:seeded_random"],
    )
