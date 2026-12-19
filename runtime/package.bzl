"""The layout that flint's launcher runs from: `flint`, with its programs in `libexec/` beside it."""

def flint_runtime(name, supervisor = "//crates/supervisor", worker = "//crates/worker", **kwargs):
    """Assembles a runtime folder NAME/ of the launcher, a supervisor and a worker.

    Tests give another worker, such as a test child, in place of the page worker.
    """
    native.genrule(
        name = name,
        srcs = ["//native/launcher", supervisor, worker],
        outs = [
            name + "/flint",
            name + "/libexec/flint-supervisor",
            name + "/libexec/flint-worker",
        ],
        cmd = " && ".join([
            "install -m 755 $(location //native/launcher) $(location %s/flint)" % name,
            "install -m 755 $(location %s) $(location %s/libexec/flint-supervisor)" % (supervisor, name),
            "install -m 755 $(location %s) $(location %s/libexec/flint-worker)" % (worker, name),
        ]),
        **kwargs
    )

def runtime_files(runtime):
    """The files of the runtime folder that the `flint_runtime` labelled RUNTIME assembles: data for a test."""
    return [runtime + "/flint", runtime + "/libexec/flint-supervisor", runtime + "/libexec/flint-worker"]
