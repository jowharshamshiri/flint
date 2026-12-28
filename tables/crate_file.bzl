"""A source file of a crate, for the checks that read it. Bazel sees a crate that rack builds (docs/rack.md) only through its targets."""

def _crate_file_impl(ctx):
    found = [file for file in ctx.files.crate if file.path.endswith("/src/" + ctx.attr.path)]
    if len(found) != 1:
        fail("%s has %d files src/%s, not one" % (ctx.attr.crate.label, len(found), ctx.attr.path))
    copy = ctx.actions.declare_file(ctx.label.name)
    ctx.actions.symlink(output = copy, target_file = found[0])
    return [DefaultInfo(files = depset([copy]), runfiles = ctx.runfiles([copy]))]

crate_file = rule(
    doc = "NAME is the file src/PATH of the crate whose files `crate` has: the target CRATE_files that each crate's rule makes.",
    implementation = _crate_file_impl,
    attrs = {
        "crate": attr.label(mandatory = True),
        "path": attr.string(mandatory = True),
    },
)
