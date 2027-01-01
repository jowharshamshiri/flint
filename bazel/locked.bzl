"""Repositories of deps.lock's entries, for the builds and tests that use them.

Each comes from the repository cache by the SHA-256 that deps.lock records (bazel/downloads.cfg lets nothing be
downloaded), so a repository here is exactly the file that scripts/bootstrap.sh acquired and checked.
"""

load("@bazel_tools//tools/build_defs/repo:http.bzl", "http_archive", "http_file")

def _entry(lock, name):
    for entry in lock["entries"]:
        if entry["name"] == name:
            return entry
    fail("deps.lock has no entry named " + name)

def _members_impl(rctx):
    # The snapshot is a tar of the commit's tree; only the members named are kept.
    rctx.download(url = rctx.attr.url, sha256 = rctx.attr.sha256, output = "snapshot.tar")
    if rctx.attr.listing:
        listed = rctx.execute(["sh", "-c", "tar -tf snapshot.tar | grep -v '/$' > \"$0\"", rctx.attr.listing])
        if listed.return_code != 0:
            fail("could not list the snapshot of {}: {}".format(rctx.attr.url, listed.stderr))
    result = rctx.execute(["tar", "-xf", "snapshot.tar"] + rctx.attr.members)
    rctx.delete("snapshot.tar")
    if result.return_code != 0:
        fail("could not extract {} from the snapshot of {}: {}".format(rctx.attr.members, rctx.attr.url, result.stderr))
    rctx.file("BUILD.bazel", rctx.attr.build_file_content or (
        'exports_files(glob(["**"]), visibility = ["//visibility:public"])\n' +
        'filegroup(name = "files", srcs = glob(["**"]), visibility = ["//visibility:public"])\n'
    ))

# Members of a Git snapshot of deps.lock.
snapshot_members = repository_rule(
    implementation = _members_impl,
    attrs = {
        "url": attr.string(mandatory = True),
        "sha256": attr.string(mandatory = True),
        "members": attr.string_list(mandatory = True),
        # A file to write the path of every file of the snapshot to, kept or not, a line each.
        "listing": attr.string(),
        # The BUILD file of the repository; by default every member is exported and grouped as :files.
        "build_file_content": attr.string(),
    },
)

_TEST262_BUILD = """
# Test262 (deps.lock: test262): its features list, its harness and its tests. A script finds the folder that holds
# them as the folder of test262/features.txt.
filegroup(
    name = "test262",
    srcs = ["test262/features.txt"] + glob(["test262/harness/**", "test262/test/**"]),
    visibility = ["//visibility:public"],
)

exports_files(["test262/features.txt"], visibility = ["//visibility:public"])
"""

_PYTHON_BUILD = """
# CPython for test fixtures and drivers (deps.lock: python). Its own tests and tools are left out.
filegroup(
    name = "python",
    srcs = ["bin/python3"],
    data = glob(["lib/**"], exclude = ["lib/python3*/test/**", "lib/python3*/idlelib/**", "lib/python3*/tkinter/**", "lib/python3*/turtledemo/**", "**/* *"]),
    visibility = ["//visibility:public"],
)
"""

_C_TOOLCHAIN_BUILD = """
# The C toolchain that every native program is built with (deps.lock: c-toolchain), run by crates/flint/native/build.sh. Its
# debugger, the Python that the debugger embeds, and its documentation are left out.
filegroup(
    name = "toolchain",
    srcs = glob(
        ["**"],
        exclude = [
            "bin/*gdb*",
            "lib/python3*/**",
            "lib/libpython*",
            "share/**",
            "**/* *",
        ],
    ),
    visibility = ["//visibility:public"],
)

# The compiler driver, by which bazel/native.bzl finds the toolchain's folder, and the disassembler that tests/fuzz reads a program with.
exports_files(["bin/x86_64-buildroot-linux-gnu-gcc", "bin/x86_64-buildroot-linux-gnu-objdump"], visibility = ["//visibility:public"])
"""

_FONT_BUILD = """
# A bundled font family (deps.lock): its unhinted TrueType faces and its license, which tests/resources compares resources/fonts with.
exports_files(glob(["*/unhinted/ttf/*.ttf"]) + ["OFL.txt"], visibility = ["//visibility:public"])
"""

_POLYGLOT_BUILD = """
load("@rattle//bazel:rules.bzl", "rattle_binary")

# The program that writes the can polyglot's files of languages (deps.lock: polyglot-source), for tables/intl. It stops at anything in CLDR
# that it does not expect, and is of no build of flint's.
rattle_binary(
    name = "make",
    srcs = glob(["polyglot-source/conformance/make/src/**"]),
    root = "polyglot-source/conformance/make/src/main.rt",
    o3 = True,
    proved = False,
    visibility = ["//visibility:public"],
    deps = [
        "@polyglot//:polyglot",
        "@rattle//library/std",
    ],
)
"""

_COLLATE_BUILD = """
load("@rattle//bazel:rules.bzl", "rattle_binary")

# The program that writes the can collate's files of orders (deps.lock: collate-source), for tables/intl. It stops at anything in CLDR
# that it does not expect, and is of no build of flint's.
rattle_binary(
    name = "make",
    srcs = glob(["collate-source/conformance/make/src/**"]),
    root = "collate-source/conformance/make/src/main.rt",
    o3 = True,
    proved = False,
    visibility = ["//visibility:public"],
    deps = [
        "@rattle//library/std",
        "@unicoil//:unicoil",
    ],
)
"""

def _locked_impl(mctx):
    lock = json.decode(mctx.read(Label("//:deps.lock")))

    python = _entry(lock, "python")
    http_archive(
        name = "python",
        urls = [python["url"]],
        sha256 = python["sha256"],
        strip_prefix = "python",
        build_file_content = _PYTHON_BUILD,
    )

    c_toolchain = _entry(lock, "c-toolchain")
    http_archive(
        name = "c-toolchain",
        urls = [c_toolchain["url"]],
        sha256 = c_toolchain["sha256"],
        strip_prefix = c_toolchain["version"],
        build_file_content = _C_TOOLCHAIN_BUILD,
    )

    wpt = _entry(lock, "wpt")
    snapshot_members(
        name = "wpt",
        url = wpt["url"],
        sha256 = wpt["sha256"],
        # What //tests/profiles/wpt:snapshot_files_test holds the members to.
        listing = "wpt.files",
        members = [
            "wpt/url/resources/urltestdata.json",
            "wpt/url/resources/setters_tests.json",
            "wpt/url/resources/toascii.json",
            "wpt/url/resources/IdnaTestV2.json",
            "wpt/url/resources/IdnaTestV2-removed.json",
            # HTML parsing and DOM core (tests/profiles/wpt/html-dom.json), and the part of WPT's own tools that says
            # which of their files are tests.
            "wpt/dom",
            "wpt/domparsing",
            "wpt/custom-elements",
            "wpt/shadow-dom",
            "wpt/html/syntax",
            "wpt/html/webappapis/dynamic-markup-insertion",
            "wpt/html/dom/elements/global-attributes",
            # CSS parsing, selectors and cascade (tests/profiles/wpt/css.json), and the helpers whose calls the css
            # crate's data runner checks.
            "wpt/css/css-cascade",
            "wpt/css/css-conditional",
            "wpt/css/css-shadow",
            "wpt/css/css-syntax",
            "wpt/css/css-variables",
            "wpt/css/cssom",
            "wpt/css/cssom-view/MediaQueryList-addListener-handleEvent.html",
            "wpt/css/cssom-view/MediaQueryList-addListener-removeListener.html",
            "wpt/css/cssom-view/MediaQueryList-change-event-matches-value.html",
            "wpt/css/cssom-view/MediaQueryList-extends-EventTarget-interop.html",
            "wpt/css/cssom-view/MediaQueryList-extends-EventTarget.html",
            "wpt/css/cssom-view/MediaQueryListEvent.html",
            "wpt/css/cssom-view/matchMedia-display-none-iframe.html",
            "wpt/css/cssom-view/matchMedia.html",
            "wpt/css/cssom-view/resources/matchMedia.js",
            "wpt/css/mediaqueries",
            "wpt/css/selectors",
            # Layout and rendering (tests/profiles/wpt/layout-paint.json).
            "wpt/css/CSS2",
            "wpt/css/css-align",
            "wpt/css/css-animations",
            "wpt/css/css-backgrounds",
            "wpt/css/css-box",
            "wpt/css/css-color",
            "wpt/css/css-display",
            "wpt/css/css-flexbox",
            "wpt/css/css-fonts",
            "wpt/css/css-grid",
            "wpt/css/css-images",
            "wpt/css/css-inline",
            "wpt/css/css-masking",
            "wpt/css/css-overflow",
            "wpt/css/css-position",
            "wpt/css/css-sizing",
            "wpt/css/css-tables",
            "wpt/css/css-text",
            "wpt/css/css-text-decor",
            "wpt/css/css-transforms",
            "wpt/css/css-transitions",
            "wpt/css/css-ui",
            "wpt/css/css-values",
            "wpt/css/css-writing-modes",
            "wpt/html/canvas/element",
            "wpt/svg/painting",
            "wpt/svg/path",
            "wpt/svg/shapes",
            # The event loop, Web APIs, scripts and security (tests/profiles/wpt/webapi.json).
            "wpt/console",
            "wpt/content-security-policy",
            "wpt/cookies",
            "wpt/cors",
            "wpt/ecmascript",
            "wpt/encoding",
            "wpt/fetch",
            "wpt/FileAPI",
            "wpt/hr-time",
            "wpt/html/browsers/history",
            "wpt/html/browsers/origin",
            "wpt/html/browsers/sandboxing",
            "wpt/html/infrastructure/safe-passing-of-structured-data",
            "wpt/html/semantics/document-metadata",
            "wpt/html/semantics/embedded-content/the-iframe-element",
            "wpt/html/semantics/embedded-content/the-img-element",
            "wpt/html/semantics/scripting-1",
            "wpt/html/user-activation",
            "wpt/html/webappapis/animation-frames",
            "wpt/html/webappapis/atob",
            "wpt/html/webappapis/microtask-queuing",
            "wpt/html/webappapis/scripting",
            "wpt/html/webappapis/structured-clone",
            "wpt/html/webappapis/the-windoworworkerglobalscope-mixin",
            "wpt/html/webappapis/timers",
            "wpt/import-maps",
            "wpt/intersection-observer",
            "wpt/mimesniff",
            "wpt/mixed-content",
            "wpt/navigation-timing",
            "wpt/performance-timeline",
            "wpt/resize-observer",
            "wpt/subresource-integrity",
            "wpt/url",
            "wpt/user-timing",
            "wpt/webmessaging",
            "wpt/WebCryptoAPI/getRandomValues.any.js",
            "wpt/WebCryptoAPI/randomUUID.https.any.js",
            "wpt/webstorage",
            "wpt/xhr",
            # Forms, focus and input events (tests/profiles/wpt/forms.json).
            "wpt/focus",
            "wpt/html/interaction/focus",
            "wpt/html/semantics/forms",
            "wpt/input-events",
            "wpt/pointerevents",
            "wpt/uievents",
            # WPT's own test server, which tests/webapi runs them against (test configuration only): its pages'
            # shared scripts and handlers, its certificates, and the packages it vendors that it imports; and the
            # Web IDL of the interfaces, which crates/webapi's binding tables are generated from.
            "wpt/common",
            "wpt/interfaces",
            "wpt/resources",
            "wpt/tools/certs",
            # The helper scripts and pictures in other folders that those pages load.
            "wpt/density-size-correction/resources/exif-resolution-valid-lores.jpg",
            "wpt/html/anonymous-iframe/resources/common.js",
            "wpt/html/browsers/browsing-the-web/remote-context-helper/resources",
            "wpt/html/canvas/resources",
            "wpt/html/cross-origin-embedder-policy/credentialless/resources/common.js",
            "wpt/html/dom/new-harness.js",
            "wpt/html/dom/original-harness.js",
            "wpt/html/dom/reflection.js",
            "wpt/html/infrastructure/urls/terminology-0/resources/echo-referrer-text.py",
            "wpt/html/resources",
            "wpt/html/semantics/embedded-content/resources/common.js",
            "wpt/preload/resources",
            "wpt/reporting/resources",
            "wpt/service-workers/service-worker/resources/empty-worker.js",
            "wpt/service-workers/service-worker/resources/fetch-access-control.py",
            "wpt/service-workers/service-worker/resources/test-helpers.sub.js",
            "wpt/css/css-scroll-snap/support/common.js",
            "wpt/wai-aria/scripts/aria-utils.js",
            "wpt/web-animations/resources/timing-utils.js",
            "wpt/web-animations/testcommon.js",
            "wpt/tools/localpaths.py",
            "wpt/tools/serve",
            "wpt/tools/third_party/h2/src",
            "wpt/tools/third_party/hpack/src",
            "wpt/tools/third_party/hyperframe/src",
            "wpt/tools/third_party/pywebsocket3",
            "wpt/tools/wptserve",
            # What the server's own handlers import and serve.
            "wpt/cookiestore/resources/cookie_helper.py",
            "wpt/media/1x1-green.png",
            "wpt/media/sine440.mp3",
            "wpt/tools/wpt/__init__.py",
            "wpt/tools/wpt/utils.py",
            # The support files and style sheets their pages load (/fonts/ahem.css among them).
            "wpt/css/support",
            "wpt/fonts/ahem.css",
            # The reference pages outside those folders that their reftests, and css.json's, are compared with.
            "wpt/css/filter-effects/reference",
            "wpt/css/reference",
            "wpt/quirks/reference",
            "wpt/svg/embedded/reference",
            "wpt/svg/linking/reftests",
            "wpt/svg/pservers/reftests",
            "wpt/svg/struct/reftests",
            "wpt/tools/__init__.py",
            "wpt/tools/gitignore",
            "wpt/tools/manifest",
            "wpt/tools/metadata",
            "wpt/tools/third_party/atomicwrites",
            "wpt/tools/third_party/html5lib",
            "wpt/tools/third_party/six",
            "wpt/tools/third_party/webencodings",
            # The codec helper's inputs (tests/codec): images, fonts and WOFF2 files, besides the JPEGs of
            # css-backgrounds and css-images above.
            "wpt/images",
            "wpt/fonts",
            "wpt/css/WOFF2/support",
            "wpt/tools/wave/www/webfonts/fa-solid-900.woff2",
        ],
    )

    csswg = _entry(lock, "csswg-drafts")
    snapshot_members(
        name = "csswg-drafts",
        url = csswg["url"],
        sha256 = csswg["sha256"],
        members = [
            # CSS Text 3's Appendix G, the small Kana mappings, which tables/layout/casing.py turns into
            # crates/layout/src/casing.rt.
            "csswg-drafts/css-text-3/Overview.bs",
        ],
    )

    mathml = _entry(lock, "mathml-core")
    snapshot_members(
        name = "mathml-core",
        url = mathml["url"],
        sha256 = mathml["sha256"],
        members = [
            # MathML Core's italic mappings (Appendix C.1), text-transform: math-auto's table, which
            # tables/layout/casing.py turns into crates/layout/src/casing.rt.
            "mathml-core/tables/mathvariants-italic.html",
        ],
    )

    html = _entry(lock, "whatwg-html")
    snapshot_members(
        name = "whatwg-html",
        url = html["url"],
        sha256 = html["sha256"],
        members = [
            # The source of the HTML Standard, whose Rendering section's CSS tables/css/ua.py turns into
            # crates/css/src/ua.rt.
            "whatwg-html/source",
        ],
    )

    # The bundled fonts (§5), each family's release archive: what resources/fonts has copies of.
    for name in ["noto-sans", "noto-serif", "noto-sans-mono", "noto-sans-arabic", "noto-naskh-arabic", "noto-sans-hebrew", "noto-serif-hebrew"]:
        entry = _entry(lock, name)
        http_archive(name = name, urls = [entry["url"]], sha256 = entry["sha256"], build_file_content = _FONT_BUILD)

    test262 = _entry(lock, "test262")
    snapshot_members(
        name = "test262",
        url = test262["url"],
        sha256 = test262["sha256"],
        members = ["test262/features.txt", "test262/harness", "test262/test"],
        build_file_content = _TEST262_BUILD,
    )

    polyglot = _entry(lock, "polyglot-source")
    snapshot_members(
        name = "polyglot-source",
        url = polyglot["url"],
        sha256 = polyglot["sha256"],
        members = ["polyglot-source/conformance/make/src"],
        build_file_content = _POLYGLOT_BUILD,
    )

    collate = _entry(lock, "collate-source")
    snapshot_members(
        name = "collate-source",
        url = collate["url"],
        sha256 = collate["sha256"],
        members = ["collate-source/conformance/make/src"],
        build_file_content = _COLLATE_BUILD,
    )

    # Single data files, each as @NAME//file:downloaded.
    for name in [
        "unicode-data",
        "unicode-east-asian-width",
        "unicode-emoji-data",
        "public-suffix-list",
        "tzdata",
        "tzcode",
        "cldr-common",
        "cldr-json",
        "ca-bundle",
        "zlib",
        "openssl",
        "nghttp2",
        "curl",
        "libpng",
        "libjpeg-turbo",
        "lcms2",
        "freetype",
        "harfbuzz",
        "fribidi",
        "brotli",
        "woff2",
        "glibc",
    ]:
        entry = _entry(lock, name)
        http_file(name = name, urls = [entry["url"]], sha256 = entry["sha256"], downloaded_file_path = "downloaded")

    return mctx.extension_metadata(reproducible = True)

locked = module_extension(implementation = _locked_impl)
