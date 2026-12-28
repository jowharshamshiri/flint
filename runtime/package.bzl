"""The layout that flint's launcher runs from: `flint`, its programs in `libexec/` and its data in `resources/`."""

# The bundled fonts (deps.lock's noto-sans, noto-serif and noto-sans-mono): the unhinted TrueType faces, in
# resources/fonts/, where libexec/flint-codec reads them by these names; and each family's license beside them.
_FAMILIES = [
    ("noto-sans", "NotoSans", ["Regular", "Bold", "Italic", "BoldItalic"]),
    ("noto-serif", "NotoSerif", ["Regular", "Bold", "Italic", "BoldItalic"]),
    ("noto-sans-mono", "NotoSansMono", ["Regular", "Bold"]),
]

# (label, name in resources/fonts/) of each bundled file.
_FONT_FILES = [
    ("@%s//:%s/unhinted/ttf/%s-%s.ttf" % (repo, family, family, style), "%s-%s.ttf" % (family, style))
    for repo, family, styles in _FAMILIES
    for style in styles
] + [("@%s//:OFL.txt" % repo, "OFL-%s.txt" % family) for repo, family, _ in _FAMILIES]

def flint_runtime(name, supervisor = "@programs//:supervisor", worker = "@programs//:worker", network = "//native/network", codec = "//native/codec", **kwargs):
    """Assembles a runtime folder NAME/ of the launcher, a supervisor, a worker, the network helper, the codec helper,
    the packaged CA bundle and the bundled fonts.

    The supervisor and the worker are those that rack built, proved and optimised (bazel/programs.bzl). Tests give another worker, such as a test child, in place of the page worker.
    """
    fonts = [
        "install -m 644 $(location %s) $(location %s/resources/fonts/%s)" % (label, name, file)
        for label, file in _FONT_FILES
    ]
    native.genrule(
        name = name,
        srcs = ["//native/launcher", supervisor, worker, network, codec, "@ca-bundle//file:downloaded"] +
               [label for label, _ in _FONT_FILES],
        outs = runtime_files(name),
        cmd = " && ".join([
            "install -m 755 $(location //native/launcher) $(location %s/flint)" % name,
            "install -m 755 $(location %s) $(location %s/libexec/flint-supervisor)" % (supervisor, name),
            "install -m 755 $(location %s) $(location %s/libexec/flint-worker)" % (worker, name),
            "install -m 755 $(location %s) $(location %s/libexec/flint-network)" % (network, name),
            "install -m 755 $(location %s) $(location %s/libexec/flint-codec)" % (codec, name),
            "install -m 644 $(location @ca-bundle//file:downloaded) $(location %s/resources/ca-bundle.pem)" % name,
        ] + fonts),
        **kwargs
    )

def runtime_files(runtime):
    """The files of the runtime folder that the `flint_runtime` labelled RUNTIME assembles: data for a test."""
    return [
        runtime + "/flint",
        runtime + "/libexec/flint-supervisor",
        runtime + "/libexec/flint-worker",
        runtime + "/libexec/flint-network",
        runtime + "/libexec/flint-codec",
        runtime + "/resources/ca-bundle.pem",
    ] + [runtime + "/resources/fonts/" + file for _, file in _FONT_FILES]

def flint_fonts(name, **kwargs):
    """The bundled fonts and their licenses alone, as NAME/<file>: what libexec/flint-codec reads, for its tests."""
    native.genrule(
        name = name,
        srcs = [label for label, _ in _FONT_FILES],
        outs = font_files(name),
        cmd = " && ".join([
            "install -m 644 $(location %s) $(location %s/%s)" % (label, name, file)
            for label, file in _FONT_FILES
        ]),
        **kwargs
    )

def font_files(fonts):
    """The files of the `flint_fonts` labelled FONTS."""
    return [fonts + "/" + file for _, file in _FONT_FILES]
