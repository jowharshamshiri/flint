"""The crates of a program or a runtime, as their rules have them, for the register of what their proofs assume."""

_Crates = provider(
    doc = "The crates at or below a target.",
    fields = {
        "facts": "A depset of a line of JSON for each crate, after those of the crates below it.",
        "files": "A depset of the sources and specs of this repository's crates.",
    },
)

def _crate_facts(target, ctx):
    """What the crate's rule says of it. Attributes that a kind of rule does not have are left out."""
    rule = ctx.rule.attr
    label = target.label
    facts = {
        "name": label.name,
        "package": label.package,
        "repository": label.repo_name,
    }
    if label.repo_name:
        return facts, []
    files = ctx.rule.files.srcs + ctx.rule.files.specs + ctx.rule.files.proofs
    facts |= {
        "axioms": rule.axioms,
        "files": [file.path for file in files],
        "foreign": bool(getattr(rule, "shims", None)),
        "logic": str(rule.logic.label),
        "proved": rule.proved,
        "proves_on_build": getattr(rule, "proves_on_build", True),
        "root": ctx.rule.file.root.path,
        "unproved": rule.unproved,
    }
    return facts, files

def _crates_impl(target, ctx):
    below = []
    for name in ["srcs", "deps", "crate"]:
        value = getattr(ctx.rule.attr, name, None)
        for dep in value if type(value) == "list" else [value]:
            if type(dep) == "Target" and _Crates in dep:
                below.append(dep[_Crates])
    facts, files = [], []
    if hasattr(ctx.rule.attr, "root") and hasattr(ctx.rule.attr, "proofs"):
        own, files = _crate_facts(target, ctx)
        facts = [json.encode(own)]
    elif hasattr(ctx.rule.attr, "crate"):
        # A program that links foreign code, whose crate is another target.
        facts = [json.encode({
            "axioms": getattr(ctx.rule.attr, "axioms", []),
            "links_foreign_code": True,
            "name": target.label.name,
            "package": target.label.package,
            "repository": target.label.repo_name,
        })]
    return [_Crates(
        facts = depset(facts, transitive = [it.facts for it in below], order = "postorder"),
        files = depset(files, transitive = [it.files for it in below]),
    )]

_crates = aspect(
    implementation = _crates_impl,
    attr_aspects = ["srcs", "deps", "crate"],
)

def _shipped_crates_impl(ctx):
    found = [it[_Crates] for it in ctx.attr.of]
    facts = depset(transitive = [it.facts for it in found], order = "postorder").to_list()
    files = depset(transitive = [it.files for it in found])
    output = ctx.actions.declare_file(ctx.label.name + ".json")
    ctx.actions.write(output, "[\n" + ",\n".join(facts) + "\n]\n")
    return [DefaultInfo(files = depset([output]), runfiles = ctx.runfiles([output], transitive_files = files)), OutputGroupInfo(sources = files)]

shipped_crates = rule(
    doc = "NAME.json has each crate that the targets of `of` are made of, without those that only tests use, in the order that they are linked. It builds and proves none of them.",
    implementation = _shipped_crates_impl,
    attrs = {
        # A crate's proofs are validations of whatever depends on it, but for its tools: with cfg = "exec" none runs for a list of crates.
        "of": attr.label_list(mandatory = True, aspects = [_crates], cfg = "exec"),
    },
)
