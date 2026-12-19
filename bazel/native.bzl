"""Building the network helper: its locked libraries into one prefix, then the helper against them."""

def _libraries_impl(ctx):
    prefix = ctx.actions.declare_directory(ctx.label.name)
    archives = [ctx.file.zlib, ctx.file.openssl, ctx.file.nghttp2, ctx.file.curl]
    ctx.actions.run(
        outputs = [prefix],
        inputs = archives,
        executable = ctx.executable._build,
        arguments = [prefix.path] + [archive.path for archive in archives],
        mnemonic = "NativeLibraries",
        use_default_shell_env = True,
        progress_message = "Building zlib, OpenSSL, nghttp2 and curl for %{label}",
    )
    return [DefaultInfo(files = depset([prefix]))]

native_libraries = rule(
    implementation = _libraries_impl,
    doc = "zlib, OpenSSL, nghttp2 and libcurl from deps.lock's archives, built static into one prefix.",
    attrs = {
        "zlib": attr.label(allow_single_file = True, mandatory = True),
        "openssl": attr.label(allow_single_file = True, mandatory = True),
        "nghttp2": attr.label(allow_single_file = True, mandatory = True),
        "curl": attr.label(allow_single_file = True, mandatory = True),
        "_build": attr.label(default = "//native/network:build_libraries.sh", executable = True, cfg = "exec", allow_single_file = True),
    },
)

def _helper_impl(ctx):
    out = ctx.actions.declare_file(ctx.label.name)
    prefix = ctx.file.libraries
    sources = [f for f in ctx.files.srcs if f.extension == "c"]
    command = " ".join([
        "gcc -std=c11 -Wall -Wextra -Werror -O2 -fstack-protector-strong -D_FORTIFY_SOURCE=2 -static",
        "-DCURL_STATICLIB -I{prefix}/include -I{here}".format(prefix = prefix.path, here = ctx.label.package),
        " ".join([s.path for s in sources]),
        "{prefix}/lib/libcurl.a {prefix}/lib/libnghttp2.a {prefix}/lib/libssl.a {prefix}/lib/libcrypto.a".format(prefix = prefix.path),
        "{prefix}/lib/libz.a -lpthread -ldl -o {out}".format(prefix = prefix.path, out = out.path),
    ])
    ctx.actions.run_shell(
        outputs = [out],
        inputs = ctx.files.srcs + [prefix],
        command = command,
        mnemonic = "NetworkHelper",
        use_default_shell_env = True,
        progress_message = "Linking %{label}",
    )
    return [DefaultInfo(files = depset([out]), executable = out)]

network_helper = rule(
    implementation = _helper_impl,
    doc = "The network helper, statically linked against native_libraries.",
    executable = True,
    attrs = {
        "srcs": attr.label_list(allow_files = [".c", ".h"], mandatory = True),
        "libraries": attr.label(allow_single_file = True, mandatory = True),
    },
)
