"""The layout that flint's launcher runs from: `flint`, its programs beside it, and its data in `resources/`."""

load("//resources:files.bzl", "RELEASED")

def flint_runtime(name, supervisor = "@programs//:supervisor", worker = "@programs//:worker", network = "//native/network", codec = "//native/codec", **kwargs):
    """Assembles a runtime folder NAME/ of the launcher, a supervisor, a worker, the network helper, the codec helper,
    and the files of resources/: the CA bundle and the bundled fonts.

    The supervisor and the worker are those that rack built, proved and optimised (bazel/programs.bzl). Tests give another worker, such as a test child, in place of the page worker.
    """
    programs = {
        "flint": "//native/launcher",
        "flint-supervisor": supervisor,
        "flint-worker": worker,
        "flint-network": network,
        "flint-codec": codec,
    }
    data = {"resources/" + file: "//resources:" + file for file in RELEASED}
    native.genrule(
        name = name,
        srcs = programs.values() + data.values(),
        outs = runtime_files(name),
        cmd = " && ".join([
            "install -m %s $(location %s) $(location %s/%s)" % (mode, label, name, file)
            for mode, files in [("755", programs), ("644", data)]
            for file, label in files.items()
        ]),
        **kwargs
    )

def runtime_files(runtime):
    """The files of the runtime folder that the `flint_runtime` labelled RUNTIME assembles: data for a test."""
    return [runtime + "/" + file for file in [
        "flint",
        "flint-supervisor",
        "flint-worker",
        "flint-network",
        "flint-codec",
    ] + ["resources/" + file for file in RELEASED]]
