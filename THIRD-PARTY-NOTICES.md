# Third-party notices

Some files of this repository are ported, generated or copied from other projects' code and data. Each keeps its
source's licence, whatever licence the rest of Flint has. This document lists every source, its licence and the files
that come from it; `licenses/` has the licence texts, as the sources publish them. A copy or a package of these files,
or of programs built from them, has to carry this document and `licenses/`.

The second part, [Downloaded inputs](#downloaded-inputs), names what a build downloads and this repository does not
hold.

## the Unicode Character Database

- Licence: Unicode-3.0, [licenses/unicode.txt](licenses/unicode.txt)
- Copyright: © 1991-2026 Unicode, Inc.
- Source: Unicode 18.0.0, <https://www.unicode.org/Public/>
- Changes: the properties that Flint uses, as tables of its own form.
- Files:
  - `crates/js/string/src/tests.rt`: cases of NormalizationTest.txt
  - `crates/layout/src/casing.rt`: no-break characters, widths and Greek letters

## Unicode CLDR

- Licence: Unicode-3.0, [licenses/unicode.txt](licenses/unicode.txt)
- Copyright: © 2001-2026 Unicode, Inc.
- Source: CLDR 49.0.0, <https://github.com/unicode-org/cldr-json/releases/tag/49.0.0>
- Changes: the regions, first calendars, texts, patterns, rules and orders of the languages that Flint has, in a file of its own form, beside the time zones of
  IANA's Time Zone Database, which is in the public domain.
- Files:
  - `crates/flint/resources/intl.dat`: the locales and the languages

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
  - `crates/webapi/src/encodings.rt`: encoding/resources/encodings.js
  - `crates/webapi/src/importmap_tests.rt`: import-maps/data-driven/resources
  - `crates/webapi/src/interfaces.rt`: interfaces/*.idl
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
  - `crates/js/math/src/tests.rt`: cases of built-ins/Math
  - `crates/js/string/src/tests.rt`: cases of built-ins/String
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
  - `crates/webapi/src/encodings.rt`: the Encoding Standard's labels
  - `crates/webapi/src/interfaces.rt`: Web IDL of the standards above

## the W3C specifications

- Licence: W3C-Software-2023, the W3C Software and Document License, [licenses/w3c-software.txt](licenses/w3c-software.txt)
- Copyright: © 2026 World Wide Web Consortium
- Source: CSS Text 3, <https://github.com/w3c/csswg-drafts/tree/fbcb8f4a4c3f7dbd37fece6253854d61ec59d34a>;
  MathML Core, <https://github.com/w3c/mathml-core/tree/5acfeced07cbf28aab6d81588c5ca832ccd8bd1f>; and the
  specifications that the head of `crates/webapi/src/interfaces.rt` names
- Changes: tables of Flint's own form.
- Files:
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
  - `crates/flint/native/network/patches/curl-content-length.patch`: lib/request.h, lib/request.c, lib/http.c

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

## Noto

- Licence: OFL-1.1, [crates/flint/resources/fonts/OFL-NotoSans.txt](crates/flint/resources/fonts/OFL-NotoSans.txt), and the same text beside it for each family
- Copyright: © 2022 The Noto Project Authors
- Source: Noto Sans 2.015, Noto Serif 2.015 and Noto Sans Mono 2.015, <https://github.com/notofonts/latin-greek-cyrillic>
- Unchanged copies:
  - `crates/flint/resources/fonts/NotoSans-Regular.ttf`
  - `crates/flint/resources/fonts/NotoSans-Bold.ttf`
  - `crates/flint/resources/fonts/NotoSans-Italic.ttf`
  - `crates/flint/resources/fonts/NotoSans-BoldItalic.ttf`
  - `crates/flint/resources/fonts/NotoSerif-Regular.ttf`
  - `crates/flint/resources/fonts/NotoSerif-Bold.ttf`
  - `crates/flint/resources/fonts/NotoSerif-Italic.ttf`
  - `crates/flint/resources/fonts/NotoSerif-BoldItalic.ttf`
  - `crates/flint/resources/fonts/NotoSansMono-Regular.ttf`
  - `crates/flint/resources/fonts/NotoSansMono-Bold.ttf`
  - `crates/flint/resources/fonts/OFL-NotoSans.txt`: the licence
  - `crates/flint/resources/fonts/OFL-NotoSerif.txt`: the licence
  - `crates/flint/resources/fonts/OFL-NotoSansMono.txt`: the licence

## Noto for Arabic

- Licence: OFL-1.1, [crates/flint/resources/fonts/OFL-NotoSansArabic.txt](crates/flint/resources/fonts/OFL-NotoSansArabic.txt), and the same text beside it for each family
- Copyright: © 2022 The Noto Project Authors
- Source: Noto Sans Arabic 2.013 and Noto Naskh Arabic 2.021, <https://github.com/notofonts/arabic>
- Unchanged copies:
  - `crates/flint/resources/fonts/NotoSansArabic-Regular.ttf`
  - `crates/flint/resources/fonts/NotoSansArabic-Bold.ttf`
  - `crates/flint/resources/fonts/NotoNaskhArabic-Regular.ttf`
  - `crates/flint/resources/fonts/NotoNaskhArabic-Bold.ttf`
  - `crates/flint/resources/fonts/OFL-NotoSansArabic.txt`: the licence
  - `crates/flint/resources/fonts/OFL-NotoNaskhArabic.txt`: the licence

## Noto for Hebrew

- Licence: OFL-1.1, [crates/flint/resources/fonts/OFL-NotoSansHebrew.txt](crates/flint/resources/fonts/OFL-NotoSansHebrew.txt), and the same text beside it for each family
- Copyright: © 2022 and 2024 The Noto Project Authors
- Source: Noto Sans Hebrew 3.001 and Noto Serif Hebrew 2.004, <https://github.com/notofonts/hebrew>
- Unchanged copies:
  - `crates/flint/resources/fonts/NotoSansHebrew-Regular.ttf`
  - `crates/flint/resources/fonts/NotoSansHebrew-Bold.ttf`
  - `crates/flint/resources/fonts/NotoSerifHebrew-Regular.ttf`
  - `crates/flint/resources/fonts/NotoSerifHebrew-Bold.ttf`
  - `crates/flint/resources/fonts/OFL-NotoSansHebrew.txt`: the licence
  - `crates/flint/resources/fonts/OFL-NotoSerifHebrew.txt`: the licence

## Mozilla's CA certificates

- Licence: MPL-2.0, [licenses/public-suffix-list.txt](licenses/public-suffix-list.txt)
- Copyright: the contributors to Mozilla's Network Security Services
- Source: cacert-2026-12-03.pem, Mozilla's root certificates as curl extracts them, <https://curl.se/docs/caextract.html>
- Unchanged copies:
  - `crates/flint/resources/ca-bundle.pem`

The bundle stays under the Mozilla Public License 2.0, and is its own source form.

## brotli

- Licence: MIT, [licenses/brotli.txt](licenses/brotli.txt)
- Copyright: Copyright (c) 2009, 2010, 2013-2016 by the Brotli Authors.
- Source: brotli 1.2.1, <https://github.com/google/brotli/tree/db24a98aed38a16de78cc05ca15cdd8dc2a0d92d>
- Unchanged copies:
  - `crates/flint/native/sources/brotli.tar`: the files of that commit, as a tar

## woff2

- Licence: MIT, [licenses/woff2.txt](licenses/woff2.txt)
- Copyright: Copyright (c) 2013-2017 by the WOFF2 Authors.
- Source: woff2 1.0.3, <https://github.com/google/woff2/tree/4edca8e204ce91eb79a0d4064a3801c075bb971e>
- Unchanged copies:
  - `crates/flint/native/sources/woff2.tar`: the files of that commit, as a tar

## Downloaded inputs

A build of Flint downloads the inputs below, each from the address and at the version that `deps.lock` records, or
from the registry of cans at the version that `rack.lock` does. This repository holds none of them but `brotli`, `woff2`, and the files of the fonts and of
`ca-bundle` that are listed above, which a test compares with the downloads. A package that carries one, or a program that has one built in,
has to carry its licence too: the libraries are linked into Flint's native programs, `c-toolchain`'s glibc and GCC runtime with them, and
the fonts and `ca-bundle` are files of the runtime. The rest build or test Flint, or are what the tables above are made from.

`deps.lock`'s entries of origin `toolchain`, which are what Rattle's own build takes, are not repeated here; each
records its licence there.

Little CMS (`lcms2`) is compiled with GCC's `-fwrapv`, its source unchanged: it relies on sums of signed integers that wrap, which
C leaves undefined (docs/trust-register.md).

The JavaScript engine has the can `mathcan` built in, whose product by a power of two is made from musl's `scalbn`
(© 2005-2020 Rich Felker, et al.), under the MIT licence: [licenses/musl.txt](licenses/musl.txt).

The JavaScript engine has the can `diamondback` built in, whose table of characters is made from the Unicode Character Database
(© 1991-2026 Unicode, Inc.), under the Unicode License V3: [licenses/unicode.txt](licenses/unicode.txt).

The HTML parser is the can `hatch`, which follows the algorithms of the HTML Standard and has its tables of elements, attributes and doctypes
(© WHATWG (Apple, Google, Mozilla, Microsoft)), under the BSD 3-Clause licence: [licenses/whatwg.txt](licenses/whatwg.txt).

The JavaScript engine has the can `strike` built in, whose tables are made from the Unicode Character Database 17.0.0
(© 1991-2026 Unicode, Inc.), under the Unicode License V3: [licenses/unicode.txt](licenses/unicode.txt).

The HTML parser has the can `ampersnake` built in, whose table of named character references is made from the HTML Standard
(© WHATWG (Apple, Google, Mozilla, Microsoft)), under the BSD 3-Clause licence: [licenses/whatwg.txt](licenses/whatwg.txt).

The Web APIs have the can `canister` built in, which follows the Fetch Standard's processor of data: URLs and the URL Standard
(© WHATWG (Apple, Google, Mozilla, Microsoft)), under the BSD 3-Clause licence: [licenses/whatwg.txt](licenses/whatwg.txt).

The Web APIs have the can `mimic` built in, which follows the MIME Sniffing Standard and has its list of JavaScript MIME types
(© WHATWG (Apple, Google, Mozilla, Microsoft)), under the BSD 3-Clause licence: [licenses/whatwg.txt](licenses/whatwg.txt).

The network's messages and the Web APIs have the can `copperhead` built in, which follows algorithms of the Fetch Standard
(© WHATWG (Apple, Google, Mozilla, Microsoft)), under the BSD 3-Clause licence: [licenses/whatwg.txt](licenses/whatwg.txt).

JavaScript's strings, the can `forktongue` and layout have the can `unicoil` built in, whose tables are made from the Unicode Character
Database 18.0.0 (© 1991-2026 Unicode, Inc.), under the Unicode licence: [licenses/unicode.txt](licenses/unicode.txt).

Layout and line breaking have the can `kink` built in, whose tables are made from the Unicode Character Database 18.0.0 (© 1991-2026 Unicode, Inc.),
under the Unicode licence: [licenses/unicode.txt](licenses/unicode.txt).

JavaScript's dates have the can `almanac` built in. Its table of the months of the calendar of Umm al-Qura is made from the file i18n/islamcal.cpp of
[ICU 78.3](https://github.com/unicode-org/icu/releases/tag/release-78.3) (© 2016 and later: Unicode, Inc. and others; Copyright (C) 2003-2015, International
Business Machines Corporation and others. All Rights Reserved.), under the Unicode licence and, for what was in ICU before 2016, the ICU licence:
[licenses/icu.txt](licenses/icu.txt) has both.

CSS and painting have the can `coral` built in. It includes material copied from or derived from
[CSS Color Module Level 4](https://www.w3.org/TR/2026/CRD-css-color-4-20261217/) (Copyright © 2026 World Wide Web Consortium), the matrices of
its color spaces and its named colors, under the W3C Software and Document License: [licenses/w3c-software.txt](licenses/w3c-software.txt).

URLs have the can `forktongue` built in, whose table is made from Unicode's IDNA Mapping Table 18.0.0 (© 1991-2026 Unicode, Inc.), under
the Unicode licence: [licenses/unicode.txt](licenses/unicode.txt).

URLs, forms and origins have the can `slither` built in, which follows the URL Standard and has its percent-encode sets
(© WHATWG (Apple, Google, Mozilla, Microsoft)), under the BSD 3-Clause licence: [licenses/whatwg.txt](licenses/whatwg.txt).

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
| `mathcan` | can | Apache-2.0, with a part made from musl (MIT) |
| `almanac` | can | Apache-2.0, with a table made from ICU's source (Unicode-3.0 AND ICU) |
| `shed` | can | Apache-2.0 |
| `ampersnake` | can | Apache-2.0 |
| `jaws` | can | Apache-2.0 |
| `mimic` | can | Apache-2.0 |
| `larder` | can | Apache-2.0 |
| `copperhead` | can | Apache-2.0 |
| `nest` | can | Apache-2.0 |
| `basilisk` | can | Apache-2.0 |
| `tinseal` | can | Apache-2.0 |
| `squiggle` | can | Apache-2.0 |
| `scrawl` | can | Apache-2.0 |
| `unicoil` | can | Apache-2.0, with tables made from Unicode's data files (Unicode-3.0) |
| `kink` | can | Apache-2.0, with tables made from Unicode's data files (Unicode-3.0) |
| `slither` | can | Apache-2.0 |
| `forktongue` | can | Apache-2.0, with a table made from Unicode's data file (Unicode-3.0) |
| `muzzle` | can | Apache-2.0 |
| `diamondback` | can | Apache-2.0, with a table made from the Unicode Character Database (Unicode-3.0) |
| `vertebra` | can | Apache-2.0 |
| `canister` | can | Apache-2.0 |
| `crumbs` | can | Apache-2.0 |
| `coral` | can | Apache-2.0, with matrices and names of colors from CSS Color 4 (W3C-Software-2023) |
| `snip` | can | Apache-2.0 |
| `hatch` | can | Apache-2.0 |
| `strike` | can | Apache-2.0, with tables made from Unicode's data files (Unicode-3.0) and tests made from Test262 (BSD-3-Clause) |
| `forage` | can | Apache-2.0 |
| `fetch` | can | Apache-2.0 |
| `collate` | can | Apache-2.0 |
| `polyglot` | can | Apache-2.0 |
| `sundial` | can | Apache-2.0 |
| `noto-sans` | data | OFL-1.1 |
| `noto-serif` | data | OFL-1.1 |
| `noto-sans-mono` | data | OFL-1.1 |
| `noto-sans-arabic` | data | OFL-1.1 |
| `noto-naskh-arabic` | data | OFL-1.1 |
| `noto-sans-hebrew` | data | OFL-1.1 |
| `noto-serif-hebrew` | data | OFL-1.1 |
| `ca-bundle` | data | MPL-2.0 |
| `public-suffix-list` | data | MPL-2.0 |
| `tzdata` | data | Public domain |
| `tzcode` | tool | Public domain, and BSD-3-Clause for date.c, newstrftime.3 and strftime.c, which are not used |
| `cldr-common` | data | Unicode-3.0 |
| `cldr-json` | data | Unicode-3.0 |
| `collate-source` | test-suite | Apache-2.0 |
| `polyglot-source` | test-suite | Apache-2.0 |
| `w3c-xml-stylesheet` | data | W3C Document License |
| `unicode-data` | data | Unicode-3.0 |
| `unicode-east-asian-width` | data | Unicode-3.0 |
| `unicode-emoji-data` | data | Unicode-3.0 |
| `ecma262-2026` | standard | Ecma text copyright policy (alternative copyright notice); source under Ecma's MIT-style software policy |
| `whatwg-html` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-dom` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-url` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-fetch` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-encoding` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-mimesniff` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-xhr` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-console` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-compat` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `whatwg-webidl` | standard | CC-BY-4.0, and BSD-3-Clause for portions incorporated into source code |
| `w3c-webappsec-csp` | standard | W3C Software and Document License |
| `w3c-webappsec-subresource-integrity` | standard | W3C Document License |
| `w3c-webappsec-mixed-content` | standard | W3C Software and Document License |
| `w3c-webappsec-secure-contexts` | standard | W3C Software and Document License |
| `w3c-fileapi` | standard | W3C Software and Document License |
| `w3c-hr-time` | standard | W3C Software and Document License |
| `w3c-intersection-observer` | standard | W3C Software and Document License |
| `w3c-navigation-timing` | standard | W3C Software and Document License |
| `w3c-performance-timeline` | standard | W3C Software and Document License |
| `w3c-resource-timing` | standard | W3C Software and Document License |
| `w3c-user-timing` | standard | W3C Software and Document License |
| `w3c-webcrypto` | standard | W3C Document License |
| `csswg-drafts` | standard | W3C Software and Document License |
| `mathml-core` | standard | W3C Software and Document License |
| `test262` | test-suite | BSD-3-Clause |
| `wpt` | test-suite | BSD-3-Clause |
