"""The layout that flint's launcher runs from: `flint`, its programs beside it, and its data in `resources/`."""

load("//crates/flint/resources:files.bzl", "FILES")

def flint_runtime(name, supervisor = "@programs//:flint_supervisor", worker = "@programs//:flint_worker", network = "//crates/flint/native/network", codec = "//crates/flint/native/codec", **kwargs):
    """Assembles a runtime folder NAME/ of the launcher, a supervisor, a worker, the network helper, the codec helper,
    and the files of resources/: the CA bundle, the bundled fonts, and the languages and time zones.

    The supervisor and the worker are those that rack built, proved and optimised (bazel/programs.bzl). Tests give another worker, such as a test child, in place of the page worker.
    """
    programs = {
        "flint": "//crates/flint/native/launcher",
        "flint_supervisor": supervisor,
        "flint_worker": worker,
        "flint_network": network,
        "flint_codec": codec,
    }
    data = {"resources/" + file: "//crates/flint/resources:" + file for file in FILES}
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
        "flint_supervisor",
        "flint_worker",
        "flint_network",
        "flint_codec",
    ] + ["resources/" + file for file in FILES]]
