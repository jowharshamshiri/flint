"""Building flint's native programs with the pinned C toolchain (deps.lock: c-toolchain) and nothing of the host's.

Every native program is compiled and linked statically by the toolchain's GCC against its own glibc and Linux
headers, and then checked by bazel/check_native.sh, which refuses a program that holds code of any other compiler or
C library, or that is dynamically linked. No action runs a compiler of the host: its PATH names only the host's
tools that configure scripts need (make, sed, perl) and patch, and every compiler, assembler, linker and archiver comes from
the toolchain by its target-prefixed name. Anything that records a time records 1970-01-01 (SOURCE_DATE_EPOCH), so
that one commit builds the same bytes on every host.
"""

# The prefix of the toolchain's programs: the target that autoconf, zlib and OpenSSL are told to build for.
TARGET = "x86_64-buildroot-linux-gnu"

# The environment of every native action.
_ENV = {
    "PATH": "/usr/bin:/bin",
    "LC_ALL": "C",
    "TZ": "UTC",
    "SOURCE_DATE_EPOCH": "0",
}

_TOOLCHAIN_ATTRS = {
    "_toolchain": attr.label(default = "@c-toolchain//:toolchain"),
    "_gcc": attr.label(default = "@c-toolchain//:bin/x86_64-buildroot-linux-gnu-gcc", allow_single_file = True),
    "_native": attr.label(default = "//bazel:native.sh", executable = True, cfg = "exec", allow_single_file = True),
}

def _libraries_impl(ctx):
    prefix = ctx.actions.declare_directory(ctx.label.name)
    inputs = ctx.files.inputs
    ctx.actions.run(
        outputs = [prefix],
        inputs = depset(inputs + [ctx.file.script], transitive = [ctx.attr._toolchain.files]),
        executable = ctx.executable._native,
        arguments = ["libraries", ctx.file._gcc.dirname, TARGET, ctx.file.script.path, prefix.path] +
                    [f.path for f in inputs],
        env = _ENV,
        mnemonic = "NativeLibraries",
        progress_message = "Building the libraries of %{label}",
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
        "archives": "the archives of the prefix's lib folder that it is linked with, in order",
        "linkopts": "the flags after them",
    },
)

def _binary_impl(ctx):
    out = ctx.actions.declare_file(ctx.label.name)
    inputs = list(ctx.files.srcs)
    includes = []
    archives = []
    if ctx.file.libraries:
        prefix = ctx.file.libraries.path
        inputs.append(ctx.file.libraries)
        includes = ["-I{}/include".format(prefix)] + ["-I{}/include/{}".format(prefix, d) for d in ctx.attr.includes]
        archives = ["{}/lib/{}".format(prefix, archive) for archive in ctx.attr.archives]
    elif ctx.attr.archives or ctx.attr.includes:
        fail("archives or includes are named, but no libraries prefix holds them")
    sources = [f.path for f in ctx.files.srcs if f.extension == "c"]
    objects = ctx.actions.declare_directory(ctx.label.name + ".objects")
    ctx.actions.run(
        outputs = [objects],
        inputs = depset(inputs, transitive = [ctx.attr._toolchain.files]),
        executable = ctx.executable._native,
        arguments = ["objects", ctx.file._gcc.dirname, TARGET, objects.path] + ctx.attr.copts + includes + ["--"] + sources,
        env = _ENV,
        mnemonic = "NativeObjects",
        progress_message = "Compiling %{label} with the pinned C toolchain",
    )
    ctx.actions.run(
        outputs = [out],
        inputs = depset([objects] + ([ctx.file.libraries] if ctx.file.libraries else []), transitive = [ctx.attr._toolchain.files]),
        executable = ctx.executable._native,
        arguments = ["binary", ctx.file._gcc.dirname, TARGET, out.path, objects.path] + archives + ctx.attr.linkopts,
        env = _ENV,
        mnemonic = "NativeBinary",
        progress_message = "Linking %{label} with the pinned C toolchain",
    )
    return [
        DefaultInfo(files = depset([out]), executable = out),
        NativeInfo(objects = objects, libraries = ctx.file.libraries, archives = ctx.attr.archives, linkopts = ctx.attr.linkopts),
    ]

native_binary = rule(
    implementation = _binary_impl,
    doc = "A native program, compiled and linked statically by the pinned toolchain, and checked to hold nothing else.",
    executable = True,
    attrs = dict(_TOOLCHAIN_ATTRS, **{
        "srcs": attr.label_list(allow_files = [".c", ".h"], mandatory = True),
        "copts": attr.string_list(doc = "Flags for compiling; -static is always given."),
        "linkopts": attr.string_list(doc = "Flags for linking, after the sources and archives."),
        "libraries": attr.label(allow_single_file = True, doc = "A native_libraries prefix, whose include folder is searched."),
        "archives": attr.string_list(doc = "The archives of the libraries prefix's lib folder to link, in order."),
        "includes": attr.string_list(doc = "Folders of the libraries prefix's include folder to search as well."),
    }),
)
