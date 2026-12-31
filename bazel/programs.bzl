"""The programs that rack builds, each as @programs//:NAME (docs/rack.md): the supervisor and the worker, for flint's runtime, and the
compatibility probes, for their tests.

scripts/programs.sh has rack build and prove them, and puts them in .flint/programs with the digest of the sources that they are of. This
repository refuses them once a source has changed, so that no runtime or test has a program that is not of its checkout.
"""

def _programs_impl(rctx):
    root = rctx.workspace_root
    folder = root.get_child(".flint").get_child("programs")
    rctx.watch(root.get_child("rack.lock"))
    for line in rctx.read(root.get_child("rack-workspace.toml")).splitlines():
        if line.startswith('    "'):
            rctx.watch_tree(root.get_child(*line.strip(' ",').split("/")))
    rctx.watch(folder.get_child("sources"))
    if not folder.get_child("sources").exists:
        fail("rack has not built flint's programs for this checkout: run scripts/programs.sh")
    now = rctx.execute([root.get_child("scripts").get_child("programs.sh"), "--sources"])
    if now.return_code != 0:
        fail("scripts/programs.sh --sources: " + now.stderr)
    if rctx.read(folder.get_child("sources")) != now.stdout:
        fail("the crates have changed since rack built flint's programs: run scripts/programs.sh")
    programs = sorted([file.basename for file in folder.readdir() if file.basename != "sources"])
    for name in programs:
        # A copy, so that a build that has read it is not changed below it.
        rctx.watch(folder.get_child(name))
        done = rctx.execute(["cp", folder.get_child(name), name])
        if done.return_code != 0:
            fail("cannot copy .flint/programs/{}: {}".format(name, done.stderr))
    rctx.file("BUILD.bazel", 'exports_files({}, visibility = ["//visibility:public"])\n'.format(json.encode(programs)))

rack_programs = repository_rule(
    implementation = _programs_impl,
    doc = "The programs of .flint/programs.",
    local = True,
)

def _program_crate_impl(rctx):
    folder = rctx.path(str(rctx.workspace_root) + "/" + rctx.attr.folder)
    rctx.watch_tree(folder)
    for entry in folder.readdir():
        inside = entry.basename if entry.basename in ["specs", "proofs", "lemmas"] else "src/" + entry.basename
        rctx.symlink(entry, inside)
    rctx.file("BUILD.bazel", """load("@rattle//bazel:rules.bzl", "rattle_binary")

rattle_binary(
    name = "{}",
    deps = [
        "@rattle//library/std",
{}    ],
    const_eval = True,
    o3 = True,
)
""".format(rctx.name.rpartition("+")[2], "".join(['        "@{0}//:{0}",\n'.format(name) for name in rctx.attr.deps])))

program_crate = repository_rule(
    implementation = _program_crate_impl,
    doc = "A program of a package's src/bin/ as a crate of its own, @NAME//:NAME, laid out as rack does to build it.",
    local = True,
    attrs = {
        "deps": attr.string_list(mandatory = True, doc = "The crates that its sources name, each a repository @CRATE of flint's module."),
        "folder": attr.string(mandatory = True, doc = "Its folder, from flint's root."),
    },
)
