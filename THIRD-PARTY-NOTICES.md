# Third-party notices

Some files of this repository are ported, generated or copied from other projects' code and data. Each keeps its
source's licence, whatever licence the rest of Flint has. This document lists every source, its licence and the files
that come from it; `licenses/` has the licence texts, as the sources publish them. A copy or a package of these files,
or of programs built from them, has to carry this document and `licenses/`.

The second part, [Downloaded inputs](#downloaded-inputs), names what a build downloads and this repository does not
hold.

## fdlibm

- Licence: SunPro, [licenses/fdlibm.txt](licenses/fdlibm.txt)
- Copyright: © 1993, 2004 Sun Microsystems, Inc.
- Source: fdlibm 5.3 as FreeBSD's msun keeps it, <https://github.com/freebsd/freebsd-src/tree/72e6735705eb71e66c3d8a87533ff42c732485d8/lib/msun/src>
- Changes: rewritten in Rattle; large angles are reduced on integers, and ECMA-262's special values come first.
- Files:
  - `crates/js/math/src/exponential.rt`: e_exp.c, s_expm1.c
  - `crates/js/math/src/hyperbolic.rt`: e_sinh.c, e_cosh.c, s_tanh.c, s_asinh.c, e_acosh.c, e_atanh.c
  - `crates/js/math/src/inverse.rt`: e_asin.c, e_acos.c, s_atan.c, e_atan2.c
  - `crates/js/math/src/logarithm.rt`: e_log.c, s_log1p.c, e_log2.c, e_log10.c, k_log.h
  - `crates/js/math/src/power.rt`: e_pow.c, s_cbrt.c
  - `crates/js/math/src/reduction.rt`: e_rem_pio2.c, k_rem_pio2.c
  - `crates/js/math/src/trigonometric.rt`: s_sin.c, s_cos.c, s_tan.c, k_sin.c, k_cos.c, k_tan.c

## musl

- Licence: MIT, [licenses/musl.txt](licenses/musl.txt)
- Copyright: © 2005-2020 Rich Felker, et al.
- Source: scalbn.c of musl, <https://musl.libc.org/>, which FreeBSD's msun has as s_scalbn.c
- Changes: rewritten in Rattle.
- Files:
  - `crates/js/math/src/exponential.rt`: the product by a power of two

## the Unicode Character Database

- Licence: Unicode-3.0, [licenses/unicode.txt](licenses/unicode.txt)
- Copyright: © 1991-2026 Unicode, Inc.
- Source: Unicode 17.0.0 and 18.0.0, <https://www.unicode.org/Public/>
- Changes: the properties that Flint uses, as tables of its own form.
- Files:
  - `crates/font/src/unicode.rt`: line breaking properties
  - `crates/js/regexp/src/tables.rt`: case folding and the properties of regular expressions
  - `crates/js/string/src/tables.rt`: case mapping and normalization
  - `crates/js/string/src/tests.rt`: cases of NormalizationTest.txt
  - `crates/js/unicode/src/tables.rt`: identifiers
  - `crates/layout/src/casing.rt`: case mapping, scripts and segmentation
  - `crates/layout/src/grapheme_cases.rt`: GraphemeBreakTest.txt
  - `crates/policy/src/unicode.rt`: domain names (UTS #46)

## the Public Suffix List

- Licence: MPL-2.0, [licenses/public-suffix-list.txt](licenses/public-suffix-list.txt)
- Copyright: the contributors to the Public Suffix List
- Source: public_suffix_list.dat, <https://github.com/publicsuffix/list/tree/12c041cdee5e0c1f58bbb79e9b5bb8866d556023>
- Changes: the rules alone, sorted and in chunks.
- Files, which stay under the Mozilla Public License 2.0:
  - `crates/session/src/suffixes.rt`: the list's rules

The source form of what a program built from this file has of the list is this file, in this repository.

## web-platform-tests

- Licence: BSD-3-Clause, [licenses/web-platform-tests.txt](licenses/web-platform-tests.txt)
- Copyright: © web-platform-tests contributors
- Source: <https://github.com/web-platform-tests/wpt/tree/6b199f22bf686136202e5c769181b37d5eff4fea>
- Changes: data and test cases, as Rattle tables and tests; lists of the suite's cases and subtests.
- Files:
  - `crates/css/src/space_tests.rt`: colors of css/css-color
  - `crates/html/src/entities.rt`: html/syntax/parsing/named-character-references-data.js
  - `crates/webapi/src/encodings.rt`: encoding/resources/encodings.js
  - `crates/webapi/src/importmap_tests.rt`: import-maps/data-driven/resources
  - `crates/webapi/src/interfaces.rt`: interfaces/*.idl
  - `crates/webapi/src/mime_tests.rt`: mimesniff/mime-types/resources
  - `crates/webapi/src/urlencoded_tests.rt`: url/urlencoded-parser.any.js
  - `tests/profiles/wpt/css.json`: the cases of CSS parsing, selectors and cascade
  - `tests/profiles/wpt/forms.json`: the cases of forms, focus and input events
  - `tests/profiles/wpt/html-dom.json`: the cases of HTML parsing and DOM
  - `tests/profiles/wpt/layout-paint.json`: the cases of layout and rendering
  - `tests/profiles/wpt/webapi.json`: the cases of the Web APIs

## Test262

- Licence: BSD-3-Clause, [licenses/test262.txt](licenses/test262.txt)
- Copyright: © 2012 Ecma International, and the authors that the licence text's end lists
- Source: <https://github.com/tc39/test262/tree/2d7b22ad527737bf5017469aacffb5fa7ba19c60>
- Changes: some cases, as Rattle tests; a list of the suite's cases.
- Files:
  - `crates/js/date/src/tests.rt`: cases of built-ins/Date
  - `crates/js/math/src/tests.rt`: harness/byteConversionValues.js and cases of built-ins/Math
  - `crates/js/regexp/src/tests.rt`: cases of built-ins/RegExp
  - `crates/js/string/src/tests.rt`: cases of built-ins/String
  - `crates/js/unicode/src/tests.rt`: code points of language/identifiers
  - `tests/profiles/test262/manifest.tsv`: the suite's cases

## the WHATWG standards

- Licence: BSD-3-Clause, [licenses/whatwg.txt](licenses/whatwg.txt). The standards are under CC-BY-4.0, and their portions
  incorporated into source code, as here, under the BSD 3-Clause License.
- Copyright: © WHATWG (Apple, Google, Mozilla, Microsoft)
- Source: the HTML Standard, <https://github.com/whatwg/html/tree/da2035843288f2058aadf19d7b9bba80e7bc2502>, and the standards whose tables and Web IDL
  web-platform-tests keeps: Console, DOM, Encoding, Fetch, HTML, URL, Web IDL and XMLHttpRequest,
  <https://spec.whatwg.org/>
- Changes: tables of Flint's own form, with what Flint does not implement left out.
- Files:
  - `crates/css/src/ua.rt`: the style sheets of the HTML Standard's "Rendering" section
  - `crates/html/src/entities.rt`: the HTML Standard's named character references
  - `crates/webapi/src/encodings.rt`: the Encoding Standard's labels
  - `crates/webapi/src/interfaces.rt`: Web IDL of the standards above

## the W3C specifications

- Licence: W3C-Software-2023, the W3C Software and Document License, [licenses/w3c-software.txt](licenses/w3c-software.txt)
- Copyright: © 2026 World Wide Web Consortium
- Source: CSS Color 4 and CSS Text 3, <https://github.com/w3c/csswg-drafts/tree/fbcb8f4a4c3f7dbd37fece6253854d61ec59d34a>;
  MathML Core, <https://github.com/w3c/mathml-core/tree/5acfeced07cbf28aab6d81588c5ca832ccd8bd1f>; and the
  specifications that the head of `crates/webapi/src/interfaces.rt` names
- Changes: tables of Flint's own form; the sample code's matrices, with arithmetic of Flint's own.
- Files:
  - `crates/css/src/colors.rt`: CSS Color 4's named colors
  - `crates/css/src/space.rt`: the matrices of CSS Color 4's sample code
  - `crates/layout/src/casing.rt`: CSS Text 3's Appendices F and G, MathML Core's Appendix C.1
  - `crates/webapi/src/interfaces.rt`: Web IDL

## SVG 2

- Licence: W3C-Document-2023, the W3C Document License, [licenses/w3c-document.txt](licenses/w3c-document.txt), which allows
  derivative works in software
- Copyright: "Copyright © 2023 W3C®. This software or document includes material copied from or derived from Scalable
  Vector Graphics (SVG) 2, <https://www.w3.org/TR/SVG2/>."
- Source: Scalable Vector Graphics (SVG) 2, <https://www.w3.org/TR/SVG2/>, a W3C Candidate Recommendation
- Changes: the rules that bear on rendering, and rules of Flint's own.
- Files:
  - `crates/css/src/ua_svg.rt`: the user agent style sheet

## curl

- Licence: curl, [licenses/curl.txt](licenses/curl.txt)
- Copyright: © 1996-2026 Daniel Stenberg, <daniel@haxx.se>, and many contributors
- Source: curl 8.24.0, <https://curl.se/>
- Changes: a patch to curl, which quotes the code that it changes.
- Files:
  - `native/network/patches/curl-content-length.patch`: lib/request.h, lib/request.c, lib/http.c

## Rattle

- Licence: Apache-2.0, [licenses/rattle.txt](licenses/rattle.txt), with the notice [licenses/rattle-notice.txt](licenses/rattle-notice.txt)
- Copyright: © 2026 Anthropic PBC
- Source: `skills/` of <https://github.com/rattlerack/rattle>
- Unchanged copies:
  - `.claude/skills/antt/SKILL.md`
  - `.claude/skills/rattle/SKILL.md`
  - `.claude/skills/rattle/references/errors.md`
  - `.claude/skills/rattle/references/large.md`
  - `.claude/skills/rattle/references/lemmas.md`

## Downloaded inputs

A build of Flint downloads the inputs below, each from the address and at the version that `deps.lock` records. This
repository holds none of them. A package that carries one, or a program that has one built in, has to carry its
licence too: the libraries are linked into Flint's native programs, `c-toolchain`'s glibc and GCC runtime with them, and
the fonts and `ca-bundle` are files of the runtime. The rest build or test Flint, or are what the tables above are made from.

`deps.lock`'s entries of origin `toolchain`, which are what Rattle's own build takes, are not repeated here; each
records its licence there.

Little CMS (`lcms2`) is compiled with GCC's `-fwrapv`, its source unchanged: it relies on sums of signed integers that wrap, which
C leaves undefined (docs/trust-register.md).

| Input | Kind | Licence |
|---|---|---|
| `rattle` | toolchain | Apache-2.0 (and the notices of rattle/NOTICE, antt/NOTICE.md, x86-model) |
| `rattle-compiler` | tool | Apache-2.0, linking musl (MIT) and LLVM's libunwind and compiler-rt (Apache-2.0 WITH LLVM-exception); the release's THIRD-PARTY-NOTICES.txt |
| `bazelisk` | tool | Apache-2.0 |
| `bazel` | tool | Apache-2.0 |
| `git` | tool | GPL-2.0-only |
| `c-toolchain` | tool | GPL-3.0-or-later WITH GCC-exception-3.1 (GCC and its runtime libraries), GPL-3.0-or-later (binutils), LGPL-2.1-or-later (glibc), GPL-2.0-only WITH Linux-syscall-note (Linux headers) |
| `python` | tool | PSF-2.0 AND OpenSSL AND Zlib AND MIT AND BSD-3-Clause |
| `zlib` | library | Zlib |
| `openssl` | library | Apache-2.0 |
| `nghttp2` | library | MIT |
| `curl` | library | curl |
| `libpng` | library | libpng-2.0 |
| `libjpeg-turbo` | library | IJG AND BSD-3-Clause AND Zlib |
| `lcms2` | library | MIT |
| `freetype` | library | FTL |
| `harfbuzz` | library | MIT-Modern-Variant |
| `fribidi` | library | LGPL-2.1-or-later |
| `brotli` | library | MIT |
| `woff2` | library | MIT |
| `glibc` | library | LGPL-2.1-or-later |
| `shed` | can | Apache-2.0 |
| `noto-sans` | data | OFL-1.1 |
| `noto-serif` | data | OFL-1.1 |
| `noto-sans-mono` | data | OFL-1.1 |
| `ca-bundle` | data | MPL-2.0 |
| `public-suffix-list` | data | MPL-2.0 |
| `w3c-xml-stylesheet` | data | W3C Document License |
| `unicode-idna-mapping` | data | Unicode-3.0 |
| `unicode-data` | data | Unicode-3.0 |
| `unicode-special-casing` | data | Unicode-3.0 |
| `unicode-prop-list` | data | Unicode-3.0 |
| `unicode-scripts` | data | Unicode-3.0 |
| `unicode-grapheme-break` | data | Unicode-3.0 |
| `unicode-derived-core-properties` | data | Unicode-3.0 |
| `unicode-script-extensions` | data | Unicode-3.0 |
| `unicode-property-value-aliases` | data | Unicode-3.0 |
| `unicode-grapheme-break-test` | data | Unicode-3.0 |
| `unicode-word-break` | data | Unicode-3.0 |
| `unicode-normalization-properties` | data | Unicode-3.0 |
| `unicode-bidi-class` | data | Unicode-3.0 |
| `unicode-joining-type` | data | Unicode-3.0 |
| `unicode17-data` | data | Unicode-3.0 |
| `unicode17-derived-core-properties` | data | Unicode-3.0 |
| `unicode17-prop-list` | data | Unicode-3.0 |
| `unicode17-scripts` | data | Unicode-3.0 |
| `unicode17-script-extensions` | data | Unicode-3.0 |
| `unicode17-property-value-aliases` | data | Unicode-3.0 |
| `unicode17-case-folding` | data | Unicode-3.0 |
| `unicode17-special-casing` | data | Unicode-3.0 |
| `unicode17-normalization-properties` | data | Unicode-3.0 |
| `unicode17-binary-properties` | data | Unicode-3.0 |
| `unicode17-emoji-data` | data | Unicode-3.0 |
| `unicode17-emoji-sequences` | data | Unicode-3.0 |
| `unicode17-emoji-zwj-sequences` | data | Unicode-3.0 |
| `unicode-line-break` | data | Unicode-3.0 |
| `unicode-east-asian-width` | data | Unicode-3.0 |
| `unicode-emoji-data` | data | Unicode-3.0 |
| `unicode-line-break-test` | data | Unicode-3.0 |
| `ecma262-2026` | standard | Ecma text copyright policy (alternative copyright notice); source under Ecma's MIT-style software policy |
| `whatwg-html` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-dom` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-url` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-fetch` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-encoding` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-mimesniff` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-xhr` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-console` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-webidl` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `w3c-webappsec-csp` | standard | W3C Software and Document License |
| `w3c-webappsec-subresource-integrity` | standard | W3C Document License |
| `w3c-webappsec-mixed-content` | standard | W3C Software and Document License |
| `w3c-webappsec-secure-contexts` | standard | W3C Software and Document License |
| `w3c-fileapi` | standard | W3C Software and Document License |
| `w3c-hr-time` | standard | W3C Software and Document License |
| `w3c-webcrypto` | standard | W3C Document License |
| `csswg-drafts` | standard | W3C Software and Document License |
| `mathml-core` | standard | W3C Software and Document License |
| `test262` | test-suite | BSD-3-Clause |
| `wpt` | test-suite | BSD-3-Clause |
