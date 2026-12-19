"""The layout that flint's launcher runs from: `flint`, its programs in `libexec/` and its data in `resources/`."""

def flint_runtime(name, supervisor = "//crates/supervisor", worker = "//crates/worker", network = "//native/network", **kwargs):
    """Assembles a runtime folder NAME/ of the launcher, a supervisor, a worker, the network helper and the
    packaged CA bundle.

    Tests give another worker, such as a test child, in place of the page worker.
    """
    native.genrule(
        name = name,
        srcs = ["//native/launcher", supervisor, worker, network, "@ca-bundle//file:downloaded"],
        outs = runtime_files(name),
        cmd = " && ".join([
            "install -m 755 $(location //native/launcher) $(location %s/flint)" % name,
            "install -m 755 $(location %s) $(location %s/libexec/flint-supervisor)" % (supervisor, name),
            "install -m 755 $(location %s) $(location %s/libexec/flint-worker)" % (worker, name),
            "install -m 755 $(location %s) $(location %s/libexec/flint-network)" % (network, name),
            "install -m 644 $(location @ca-bundle//file:downloaded) $(location %s/resources/ca-bundle.pem)" % name,
        ]),
        **kwargs
    )

def runtime_files(runtime):
    """The files of the runtime folder that the `flint_runtime` labelled RUNTIME assembles: data for a test."""
    return [
        runtime + "/flint",
        runtime + "/libexec/flint-supervisor",
        runtime + "/libexec/flint-worker",
        runtime + "/libexec/flint-network",
        runtime + "/resources/ca-bundle.pem",
    ]
