"""The release's archives (docs/specification.md §13): package.py writes them from what the build made."""

load("//bazel:native.bzl", "NativeInfo")
load("//bazel:release.bzl", "RELEASE")
load("//runtime:package.bzl", "runtime_files")

# deps.lock's libraries that the native programs have in them: package.py takes their licences out of these files, and the relink
# archive has the sources of the two that are under the LGPL.
_LIBRARIES = [
    "brotli",
    "curl",
    "freetype",
    "fribidi",
    "glibc",
    "harfbuzz",
    "lcms2",
    "libjpeg-turbo",
    "libpng",
    "nghttp2",
    "openssl",
    "woff2",
    "zlib",
]

def _impl(ctx):
    outs = [ctx.outputs.archive, ctx.outputs.manifest, ctx.outputs.relink]

    # Each file of the runtime archive: its path there, and where it is.
    files = []
    for f in ctx.files.runtime:
        inside = f.short_path.split("/" + ctx.attr.runtime_name + "/", 1)
        if len(inside) != 2:
            fail("{} is no file of the runtime {}".format(f.short_path, ctx.attr.runtime_name))
        files.append([inside[1], f.path])
    for target, folder in ctx.attr.files.items():
        for f in target.files.to_list():
            files.append([(folder + "/" if folder else "") + f.basename, f.path])

    # What each native program is linked from, for the relink archive.
    programs = []
    linked = []
    for target, path in ctx.attr.programs.items():
        native = target[NativeInfo]
        linked += [native.objects, native.link] + ([native.libraries] if native.libraries else [])
        programs.append(struct(
            path = path,
            objects = native.objects.path,
            libraries = native.libraries.path if native.libraries else None,
            link = native.link.path,
        ))
    locked = {}
    for target, name in ctx.attr.locked.items():
        locked[name] = target.files.to_list()[0].path

    plan = ctx.actions.declare_file(ctx.label.name + ".plan.json")
    ctx.actions.write(plan, json.encode_indent(struct(
        release = ctx.attr.release,
        files = files,
        programs = programs,
        locked = locked,
        lock = ctx.file.lock.path,
        build = ctx.file.build.path,
        status = ctx.info_file.path,
        relink_readme = ctx.file.relink_readme.path,
        relink_script = ctx.file.relink_script.path,
        outs = [f.path for f in outs],
    )))
    ctx.actions.run(
        outputs = outs,
        inputs = depset(
            [plan, ctx.file._script, ctx.file.lock, ctx.file.build, ctx.info_file, ctx.file.relink_readme, ctx.file.relink_script] +
            ctx.files.runtime + linked + ctx.files.files + ctx.files.locked,
            transitive = [ctx.attr._python[DefaultInfo].files, ctx.attr._python[DefaultInfo].default_runfiles.files],
        ),
        executable = ctx.files._python[0],
        arguments = ["-I", "-B", ctx.file._script.path, plan.path],
        env = {"LC_ALL": "C", "TZ": "UTC"},
        mnemonic = "Package",
        progress_message = "Writing the archives of flint " + ctx.attr.release,
    )
    return [DefaultInfo(files = depset(outs))]

_flint_package = rule(
    implementation = _impl,
    doc = "The runtime archive with its manifest, SBOM and notices, and the archive that its native programs can be linked again from.",
    attrs = {
        "archive": attr.output(mandatory = True),
        "manifest": attr.output(mandatory = True),
        "relink": attr.output(mandatory = True, doc = "The relink archive."),
        "release": attr.string(mandatory = True),
        "runtime": attr.label_list(allow_files = True, mandatory = True, doc = "The files of a flint_runtime (runtime_files)."),
        "runtime_name": attr.string(mandatory = True, doc = "The flint_runtime's name, the folder that its files are in."),
        "files": attr.label_keyed_string_dict(allow_files = True, doc = "Files, and the archive's folder that each goes to."),
        "programs": attr.label_keyed_string_dict(providers = [NativeInfo], doc = "The native programs, by their paths in the archive."),
        "locked": attr.label_keyed_string_dict(allow_files = True, doc = "deps.lock's files whose licences or sources are carried, by their names there."),
        "lock": attr.label(allow_single_file = True, mandatory = True),
        "build": attr.label(allow_single_file = True, mandatory = True, doc = "The build's number."),
        "relink_readme": attr.label(allow_single_file = True, mandatory = True),
        "relink_script": attr.label(allow_single_file = True, mandatory = True),
        "_python": attr.label(default = "@python//:python"),
        "_script": attr.label(default = "//package:package.py", allow_single_file = True),
    },
)

def flint_package(name, runtime, **kwargs):
    """The release's archives of the `flint_runtime` labelled RUNTIME, as NAME/<file>.

    They hold the commit that they are built from, which scripts/package.sh gives the build, so a build of them by itself fails.
    """
    _flint_package(
        name = name,
        archive = "{}/flint-{}-linux-x86_64.tar.zst".format(name, RELEASE),
        manifest = "{}/flint-{}-linux-x86_64.manifest.json".format(name, RELEASE),
        relink = "{}/flint-{}-relink-linux-x86_64.tar.zst".format(name, RELEASE),
        release = RELEASE,
        runtime = runtime_files(runtime),
        runtime_name = runtime.split(":")[1],
        files = {
            "//:LICENSE": "",
            "//:THIRD-PARTY-NOTICES.md": "",
            "//crates/flint/docs:api-reference.md": "docs",
            "//crates/flint/docs:embedding.md": "docs",
            "//crates/flint/docs:getting-started.md": "docs",
            "//crates/flint/docs:operator-guide.md": "docs",
            "//crates/flint/docs:supported-profile.md": "docs",
            "//examples": "examples",
            "//licenses:texts": "licenses",
            "//package:README.md": "",
            "//schemas:ipc-v1.json": "schemas",
            "//schemas:snapshot-v1.json": "schemas",
            "//schemas:view-v1.json": "schemas",
            "//schemas:wire-v1.json": "schemas",
        },
        programs = {
            "//crates/flint/native/codec": "flint_codec",
            "//crates/flint/native/launcher": "flint",
            "//crates/flint/native/network": "flint_network",
        },
        locked = {"@%s//file:downloaded" % library: library for library in _LIBRARIES},
        lock = "//:deps.lock",
        build = "//:version.txt",
        relink_readme = "//package:relink.md",
        relink_script = "//package:relink.sh",
        **kwargs
    )
