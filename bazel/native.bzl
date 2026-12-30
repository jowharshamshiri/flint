"""Building flint's native programs with the pinned C toolchain (deps.lock: c-toolchain) and nothing of the host's.

crates/flint/native/build.sh builds them, for these rules as for a shell (docs/native.md), and has every flag of flint's own programs. Every native
program is compiled and linked statically by the toolchain's GCC against its own glibc and Linux headers, and then checked: a program that
holds code of any other compiler or C library, or that is dynamically linked, is refused. No action runs a compiler of the host: its PATH
names only the host's tools that configure scripts need (make, sed, perl) and patch, and every compiler, assembler, linker and archiver
comes from the toolchain by its target-prefixed name.
"""

_TOOLCHAIN_ATTRS = {
    "_toolchain": attr.label(default = "@c-toolchain//:toolchain"),
    "_gcc": attr.label(default = "@c-toolchain//:bin/x86_64-buildroot-linux-gnu-gcc", allow_single_file = True),
    "_build": attr.label(default = "//crates/flint/native:build.sh", executable = True, cfg = "exec", allow_single_file = True),
}

def _run(ctx, action, arguments, inputs, outputs, mnemonic, message):
    ctx.actions.run(
        outputs = outputs,
        inputs = depset(inputs, transitive = [ctx.attr._toolchain.files]),
        executable = ctx.executable._build,
        arguments = [action, ctx.file._gcc.dirname.removesuffix("/bin")] + arguments,
        env = {"PATH": "/usr/bin:/bin"},
        mnemonic = mnemonic,
        progress_message = message,
    )

def _libraries_impl(ctx):
    prefix = ctx.actions.declare_directory(ctx.label.name)
    inputs = ctx.files.inputs
    _run(
        ctx,
        "libraries",
        [prefix.path, ctx.file.script.path] + [f.path for f in inputs],
        inputs + [ctx.file.script],
        [prefix],
        "NativeLibraries",
        "Building the libraries of %{label}",
    )
    return [DefaultInfo(files = depset([prefix]))]

native_libraries = rule(
    implementation = _libraries_impl,
    doc = "Libraries from deps.lock's archives, built static into one prefix by a script with the pinned toolchain.",
    attrs = dict(_TOOLCHAIN_ATTRS, **{
        "script": attr.label(
            allow_single_file = [".sh"],
            mandatory = True,
            doc = "The build script: SCRIPT TARGET PREFIX INPUT..., run with the toolchain first in PATH.",
        ),
        "inputs": attr.label_list(
            allow_files = True,
            mandatory = True,
            doc = "The script's inputs after the prefix, in order: deps.lock's archives, and any source of its own.",
        ),
    }),
)

NativeInfo = provider(
    doc = "What a native program is linked from, which the release ships so that it can be linked again.",
    fields = {
        "objects": "the folder of its objects",
        "libraries": "its native_libraries prefix, or None",
        "link": "the file that says what it is linked from, one a line: objects/FILE, lib/ARCHIVE of the prefix, or a flag",
    },
)

def _program_impl(ctx):
    out = ctx.actions.declare_file(ctx.label.name)
    objects = ctx.actions.declare_directory(ctx.label.name + ".objects")
    link = ctx.actions.declare_file(ctx.label.name + ".link")
    libraries = ctx.file.libraries
    _run(
        ctx,
        "program",
        [out.path, ctx.attr.program, libraries.path if libraries else "", objects.path, link.path] +
        [f.path for f in ctx.files.added_srcs] + ctx.attr.added_linkopts,
        ctx.files.srcs + ctx.files.added_srcs + ([libraries] if libraries else []),
        [out, objects, link],
        "NativeProgram",
        "Building %{label} with the pinned C toolchain",
    )
    return [
        DefaultInfo(files = depset([out]), executable = out),
        NativeInfo(objects = objects, libraries = libraries, link = link),
    ]

native_program = rule(
    implementation = _program_impl,
    doc = "A program that crates/flint/native/build.sh describes, or a test's variant of it.",
    executable = True,
    attrs = dict(_TOOLCHAIN_ATTRS, **{
        "program": attr.string(mandatory = True, doc = "Its name in crates/flint/native/build.sh, which says how it is built."),
        "srcs": attr.label_list(allow_files = [".c", ".h"], mandatory = True, doc = "The files that crates/flint/native/build.sh compiles for it, and their headers."),
        "libraries": attr.label(allow_single_file = True, doc = "Its native_libraries."),
        "added_srcs": attr.label_list(allow_files = [".c"], doc = "Sources that a test's variant has besides."),
        "added_linkopts": attr.string_list(doc = "Flags that a test's variant is linked with besides."),
    }),
)

def _binary_impl(ctx):
    out = ctx.actions.declare_file(ctx.label.name)
    _run(
        ctx,
        "other",
        [out.path] + ctx.attr.copts + ["--"] + [f.path for f in ctx.files.srcs if f.extension == "c"] + ["--"] + ctx.attr.linkopts,
        ctx.files.srcs,
        [out],
        "NativeBinary",
        "Building %{label} with the pinned C toolchain",
    )
    return [DefaultInfo(files = depset([out]), executable = out)]

native_binary = rule(
    implementation = _binary_impl,
    doc = "A test's native program, with flags of its own, compiled and linked statically by the pinned toolchain, and checked to hold nothing else.",
    executable = True,
    attrs = dict(_TOOLCHAIN_ATTRS, **{
        "srcs": attr.label_list(allow_files = [".c", ".h"], mandatory = True),
        "copts": attr.string_list(doc = "Flags for compiling."),
        "linkopts": attr.string_list(doc = "Flags for linking, after the objects; -static is always given."),
    }),
)
