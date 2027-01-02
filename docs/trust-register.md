# Proof and trust register

What flint's proofs cover, and what they trust without proof (docs/specification.md §5, §12 S05, §17 "Proof and
trust report"). Each entry names where the trust lies and how it is checked instead. A release may add no entry that
this register does not hold.

## What "proved" means

A crate or program that flint's documents call proved is one whose build ends only once AnTT has checked a proof of these
claims about its code, as the compiler has it before it writes machine code:

- Safety: no undefined behaviour. Every index and every contract that a caller has to meet (`requires`) is shown to
  hold.
- No panic: no function marked `#![total]` or `#![never_panics]`, by itself or by its crate, panics. An arithmetic
  overflow, a failed `unwrap` or an index out of bounds would be a panic.
- An end: a function of a `#![total]` crate also returns, but for those marked `#[partial]`, or `#[unconfined]` for the
  calls they wait on. `crates/flint/src/bin/flint_supervisor` and `crates/flint/src/bin/flint_worker` serve until they are told to stop, and are `#![never_panics]` alone.
- Limited system calls: a crate makes no system call but those that its `specs/Allows.antt` allows. That is the
  allocator's alone for each library, `crates/automation` among them, but for `crates/webapi`, the `pipe` module of `crates/wire` and
  the `helper` module of `crates/font`. The two programs, `crates/flint/src/bin/flint_supervisor` and `crates/flint/src/bin/flint_worker`, name theirs, and the `main` of each is
  limited to them, for the whole program with every crate below it (each below). A limit names calls, and not what they are given.
- Its contracts: whatever a function's `ensures` states holds when it returns.

Nearly every `ensures` in flint bounds a result: a number's range, an index within its list, a length kept. Four
crates state what some of their functions compute:

| Crate | What its contracts state |
|---|---|
| `@flint_wire` (`crates/wire`) | `src/frame.rt`: a frame's 4-byte header is its length in big-endian order, and reading one gives that length, or nothing for 0 or over 16 MiB |
| `@flint_automation` (`crates/automation`) | `src/state.rt`: which methods each state of a session accepts (§7). `src/responses.rt`: what is added to the responses that are kept is counted only where all of them stay within 64 MiB |
| `@js_string` (`crates/js/string`) | `src/utf16.rt`: `is_well_formed` and `to_well_formed` give what `specs/Lib.antt` defines from ECMA-262 §6.1.4.2 and §22.1.3.32 |
| `@flint_font` | `src/linebreak.rt`: there is one line-break opportunity for each character, and none before the first |

So a proved crate is not shown to follow the standard that it implements. That a URL parses as the URL Standard says,
that a style sheet cascades or that a script computes the right value rests on tests: each crate's `#[test]` functions, and the
conformance cases of docs/conformance.md. The proofs rest in turn on what the rest of this register lists.

## The toolchain

| Trusted | Where | Checked by |
|---|---|---|
| Rattle and AnTT at the pinned commit | `toolchain/rattle`, the submodule of github.com/rattlerack/rattle at `deps.lock`'s `rattle` commit (upstream anthropics/rattle 3237c149 and the fork's commits on branch `rattlerack`, among them `PromptCallsReturn`, below) | `scripts/bootstrap.sh` refuses a checkout whose submodule, `MODULE.bazel` and `deps.lock` disagree, or whose submodule has uncommitted changes |
| Upstream's own trusted base and known holes | `toolchain/rattle/rattle/docs/THREAT_MODEL.md` ("What is trusted", "Known holes") and `toolchain/rattle/antt/README.md` ("Trusted base") | Read with each change of the pinned commit (§12 S05) |
| That Linux answers some calls at once | The fork's logic (`toolchain/rattle/rattle/logic/guarantees/src/Guarantee.antt`, `answers_at_once` and `prompt_calls_return`; `logic/triples/src/Outside.antt`, `ReturnsPromptCalls`; `logic/triples/src/Memory.antt`, `PromptCallsReturn`): these calls never hang, which every total claim assumes as it assumes that a report returns: `clock_gettime` of the real clock (0) or the monotonic one (1); `getrandom` with `GRND_NONBLOCK`; `poll` with a timeout of at least 0 and below 2 ^ 31 milliseconds; and `preadv2` or `pwritev2` with `RWF_NOWAIT`. It is what lets total code read a clock (`std::os::linux::read_clock`, `Instant::checked_now`, `SystemTime::checked_now`), and so the JavaScript engine's Date read its host's clock at each call (F06); ask for random bytes (`std::os::linux::read_random`, `std::random::fill_ready`); wait with a deadline (`std::os::linux::wait_ready`); and read or write a descriptor without waiting (`std::io::read_ready`, `std::io::write_ready`) | It is a fact about Linux, not a proof: the two clocks are answered from the vDSO or the kernel's timekeeping (clock_gettime(2)); `GRND_NONBLOCK` makes `getrandom` answer `EAGAIN` rather than wait for the pool (getrandom(2)); `poll` returns when its timeout runs out (poll(2)); and `RWF_NOWAIT` makes a read or write answer `EAGAIN` where it would wait, and `EOPNOTSUPP` where the file can't promise not to (preadv2(2)). It does not hold for `poll` on a file that a FUSE file system serves: that waits for the file system's program, whatever the timeout, even 0 (Linux 6.8 and 6.18), while `preadv2` and `pwritev2` with `RWF_NOWAIT` do not. Flint's total code polls through `crates/wire`'s `pipe` alone, and the worker, which runs it, gives it only pipes and FIFOs that the launcher makes; the supervisor also polls its standard input, which is the application's, but no end is claimed of it. The fork proves the fact for every executable's model of the outside (`Linking/Executable.antt`, `returns_prompt_calls`); its `tests/programs/clocks` reads both clocks from `#![total]` code, and `tests/programs/at_once` makes each call from `#![total]` code and checks the `EAGAIN` of an empty and of a full pipe, a timed-out `poll` and the `EOPNOTSUPP` of a timer |
| `flint_webapi`'s clock reads, random bytes and waits for the network | `crates/webapi/src/window.rt`: the page's `Window` is the engine's host, and its `now`, `elapsed` and `page` read the real and the monotonic clock (`SystemTime::checked_now`, `Instant::checked_now`), for Date, timers, animation frames and performance.now (F06, F07). A function that is given that host may call its methods, so those of the modules below that take it are `#[unconfined]` ("Marks and allowances of the crates that ship"), and `local`, which takes no host, makes and drops the state that those modules keep for a document; their claim is a limit, that their only system calls beyond the allocator's are `clock_gettime`, `getrandom` (for crypto and the UUIDs of blob URLs, `std::random::fill_ready`, which never waits), and `poll`, `preadv2` and `pwritev2`, which `crates/wire/src/pipe.rt` makes for `line`, for the page's exchanges with the network and a script that waits for one (a synchronous XMLHttpRequest): each `poll` has a finite timeout, by the exchange's deadline (`std::os::linux::wait_ready`), and each read and write has `RWF_NOWAIT` (`std::io::read_ready`, `std::io::write_ready`). `line` and `flint_wire`'s `pipe` may make those three and `clock_gettime`, and no other. `languages` has `pipe` read the packaged file of languages (F20), which the worker gives it open, when a script first needs a part: with `RWF_NOWAIT` too, and by a deadline of 10 seconds. Between two reads it pauses for a millisecond by a `poll` whose one entry has no descriptor, so it never polls the file; from a file that Linux does not read so, as on a tmpfs, the worker reads all before the page has a script. `pipe` uses the two descriptors that the page's host gives it, which the limit does not say: a limit names calls, not descriptors, and every other module of the crate is limited to allocations (`crates/webapi/specs/Allows.antt`), as the crates it calls are (`css`, `dom`, `html`, `layout`, `paint`, `policy`, `session`, `transport` and the rest of `wire`, each in its `specs/Allows.antt`, and the engine's), but for `flint_font`'s `helper`, by which the page is laid out and drawn and whose calls are under "The codec helper". That the reads return is the entry above on what Linux answers at once. Script reads the monotonic clock only as `relative_time` coarsens it, to 100 microseconds, and the real clock as Date's milliseconds and `performance.timeOrigin` | The crate's build proves the limits and that each function ends |
| The compiler executable | `toolchain/rattle/rattle/build/rattle`, which statically links AnTT and musl and has no theorem of its own. It is the fork's release of the pinned commit (`deps.lock`'s `rattle-compiler`, whose `commit` is the `rattle` entry's): the fork's GitHub workflow runs that commit's own `rattle/bootstrap.sh`, unmodified, from source and with a given compiler, that of the fork's release `rattle-20cce0d9f729-linux-x86_64`, which was made so with that of `rattle-4c4fc398e1ef`, which the same script made from source with none | `bootstrap.sh` itself fails unless the release's stages 4 and 5 match byte for byte, and they did for all three: `rattle-fe75f810cd32-linux-x86_64` (run 52744672399 of the fork's `bootstrap.yml`, job `from`: its `logs-from` artifact, `from/output.log.gz`, ends with "Stages 4 and 5 are equal" and the compiler's SHA-256 8579e547…; the job `same-programs` found that it and the given compiler write the same bytes for all 283 test programs at each of five levels), `rattle-20cce0d9f729-linux-x86_64` (run 52109780358 of the fork's `bootstrap.yml`, job `from`: its `logs-from` artifact, `from/output.log.gz`, ends with "Stages 4 and 5 are equal" and the compiler's SHA-256 735093c7…; the job `same-programs` found that it and the given compiler write the same bytes for all 283 test programs at each of five levels) and `rattle-4c4fc398e1ef` (run 50853784830: `./bootstrap.sh`, exit 0; its `logs` artifact, `bootstrap/output.log.gz` l.1614 "Stages 4 and 5 are equal", l.1615 the compiler's SHA-256 f501b519…); `scripts/bootstrap.sh` takes the compiler only with `deps.lock`'s SHA-256 and the pinned commit, and fails on either mismatch; each probe's verdict is rechecked with AnTT alone and its proved MIR compiled by the bootstrap backend, whose executable then passes the probe's test (`scripts/recheck.sh`, docs/probes.md) |
| AnTT's Rust implementation and the Rust toolchain that builds it | antt's `rust-toolchain.toml` (nightly-2026-08-15), installed by QuickRust in compat mode for Cargo, and by rules_rust from SHA-256-pinned archives for Bazel | `deps.lock` records each archive's SHA-256; `scripts/bootstrap.sh` checks the installed `rustc` and `cargo` versions |
| The C toolchain of the native programs: GCC 15.3.0, binutils 2.45.1, glibc 2.44 and Linux 5.10.269's headers | `deps.lock`'s `c-toolchain` (Bootlin's stable Buildroot toolchain x86-64--glibc--stable-2026.08-1), Bazel's `@c-toolchain`; `crates/flint/native/build.sh`, which flint's Bazel runs too (`bazel/native.bzl`), builds the launcher, the probe launcher, the network and codec helpers and their libraries, and the test children with it alone, statically linked against its glibc. For `rack install`, the package's `crates/flint/build.rt`, which is not proved, has the same script build the launcher and the two helpers | Its archive's SHA-256. Every native program's build ends with `crates/flint/native/build.sh check`, which refuses a program whose `.comment` holds the record of any compiler but the pinned GCC (an object of the host's compiler or C library) or that is dynamically linked; `tests/build:native_test` shows each refusal. Nothing a native program holds depends on the host that builds it: one commit builds the same bytes on every host |
| rack, which builds and proves flint's crates, the supervisor and the worker that ship, and the compatibility probes | The rack that is installed, 0.439 or newer (`scripts/lib.sh`), and its Rattle toolchain, which `rack.lock` names by its SHA-256 and which is made of the pinned commit. rack proves the crates, takes the result of a proof that it or its registry checked before if all that the proof reads is the same, and compiles the programs with every optimisation (`o3`) | `rack verify` checks every proof from scratch and takes no result but those of the toolchain's own library. `scripts/programs.sh` gives flint's Bazel the programs, and `bazel/programs.bzl` refuses them if a crate's source or `rack.lock` has changed since (`tests/deps/programs_test.sh`). `scripts/recheck.sh` has `rack verify` prove a program again and checks those proofs with AnTT alone; what it runs is the bootstrap backend's executable, not the optimised one that ships |
| The rattle cans, Rattle libraries of repositories of their own | The cans of `rack.lock` | rack proves them as it does flint's crates, or takes the results of their proofs that its registry checked and publishes; `rack verify` proves them all here. Each is an archive that rack checked against the signed catalog of its registry, and `scripts/lib.sh`, for flint's Bazel, against `rack.lock`'s SHA-256 before it unpacks it (`tests/deps/rack_cans_test.sh`) |
| Every other input of the build | `deps.lock` | Each file is checked by its SHA-256 as it is acquired, and every Bazel build runs with downloads blocked (`bazel/downloads.cfg`) and reads the checkout's own repository cache, which has the files of its `deps.lock` alone; `tests/deps/unrecorded_test.sh` shows the refusal, and `tests/deps/snapshots_test.sh` that of a Git snapshot that is not what its entry says |
| XML 1.0 (Fifth Edition) and Namespaces in XML 1.0, as the can `vertebra` reads them for SVG pictures and the XML documents of frames | `rack.lock`'s `vertebra`. Its proofs say that its functions end, stay in bounds and do nothing but allocate, so they read no file and no address; not that it accepts what the standard does | vertebra's own `conformance/`, which its repository runs, not flint's build, runs the 2,002 cases of the W3C's XML Conformance Test Suite for the Fifth Edition; flint's are the tests of `crates/html` (`rack test`), and the tests of `crates/webapi` (`rack test`) for pictures and frames |
| The HTML Standard's parser and serialization, as the can `hatch` has them for documents, document.write and the markup that script sets | `rack.lock`'s `hatch`. Its proofs say that its functions end, stay in bounds and do nothing but allocate; not that the tree is the one the standard describes | hatch's own `conformance/`, which its repository runs, not flint's build, runs html5lib-tests' tokenizer cases and WPT's tree and serialization cases; flint's are `//tests/html5lib:html5lib_test`, the tests of `crates/html` (`rack test`), and WPT's page cases (docs/conformance.md) |
| The DOM Standard's node tree, its events, mutation observers and traversal, as the can `nest` has them | `rack.lock`'s `nest`. Its proofs say that its functions end, stay in bounds and do nothing but allocate, not that the tree does what the standard says, nor that its links agree | nest's own tests, which its repository runs, not flint's build, among them T08's invariants of the tree after each of many random changes; the registry has them pass before it serves a version, and says so in the version's proof report ([interfaces.md](interfaces.md#the-document-tree)). flint's are the tests of `crates/html` and `crates/webapi` (`rack test`), and WPT's page cases (docs/conformance.md) |
| CSS Syntax Level 3, as the can `snip` reads it for style sheets, `style` attributes, selectors and values | `rack.lock`'s `snip`. Its proofs say that its functions end, stay in bounds and do nothing but allocate, not that its tokens, rules and declarations are the standard's | snip's own `conformance/`, which its repository runs, not flint's build, runs css-parsing-tests and three lists of web-platform-tests; flint's are the tests of `crates/css` (`rack test`) and WPT's cases of `css/css-syntax/` and of parsing |
| SVG 2's syntax of path data, `points`, `viewBox`, `preserveAspectRatio` and lengths, and of the `transform` attribute, as the can `squiggle` reads them | `rack.lock`'s `squiggle`. Its proofs say that its functions end, stay in bounds and do nothing but allocate, not that their values are the standard's | squiggle's own `conformance/`, which its repository runs, not flint's build, reads 905 attributes of WPT's and resvg's cases; flint's are the tests of `crates/paint` (`rack test`), the tests of `crates/layout` (`rack test`) and the pages of `tests/goldens/svg` |
| Selectors Level 4, as the can `forage` reads, weighs, writes and matches them in the document tree | `rack.lock`'s `forage`. Its proofs say that its functions end, stay in bounds and do nothing but allocate, not that what it finds is what the standard says | forage's own `conformance/`, which its repository runs, not flint's build, runs web-platform-tests' `dom/nodes/selectors.js` and cases of css/selectors; flint's are the tests of `crates/css` (`rack test`), the tests of `crates/webapi` (`rack test`), and WPT's cases of css/selectors and dom/nodes |
| URLs, hosts, percent-encoding, forms and origins, as the can `slither` has them, and international domain names at Unicode 18.0.0, as the can `forktongue` has them | `rack.lock`'s `slither` and `forktongue`. Their proofs say that their functions end, stay in bounds and only allocate, not that their answers are the standards' | Each can's own `conformance/`, which its repository runs, not flint's build: web-platform-tests' cases for URLs, and Unicode's mapping table and IdnaTestV2.txt; flint's are `//tests/url:url_test` and WPT's cases of these operations |
| Content Security Policy Level 3, as the can `muzzle` reads policies and asks them | `rack.lock`'s `muzzle`. Its proofs say that its functions end, stay in bounds and do nothing but allocate, not that its answers are the standard's | muzzle's own `conformance/`, which its repository runs, not flint's build, asks 559 questions made from web-platform-tests' pages and compares 400,000 random ones with a second matcher; flint's are the tests of `crates/webapi` (`rack test`) and WPT's cases of content-security-policy |
| Unicode 18.0.0's properties of characters, normalization and case mappings, as the can `unicoil` has them: those of JavaScript's strings, of domain names, of `text-transform` and of the direction and script of text | `rack.lock`'s `unicoil`. Its proofs say that its functions end and stay in bounds, not that their answers are Unicode's | unicoil's own `conformance/`, which its repository runs, not flint's build, compares each answer with Unicode's files for every character; flint's are the tests of `crates/js/string` (`rack test`), `//tests/url:url_test`, and Test262's and WPT's cases of these operations |
| The pixels of paths, strokes, dashes, gradients and scaled images, as the can `scrawl` draws them | `rack.lock`'s `scrawl`. Its proofs say that its functions end, stay in bounds, so that nothing is written outside of a picture, and do nothing but allocate, not that the pixels are right | scrawl's own `conformance/`, which its repository runs, not flint's build, compares 20,280 pixels with areas that another program works out in fractions, 608 with WPT's canvas cases and 43 pictures with tiny-skia's; flint's are the tests of `crates/paint` (`rack test`), `//tests/goldens:golden_test` and WPT's paint cases (docs/conformance.md) |
| CSS Color 4's color spaces, gamut mapping, mixing, named colors and text of colors, as the can `coral` has them | `rack.lock`'s `coral`. Its proofs say that its functions end and stay in bounds, not that their colors are right | coral's own `conformance/`, which its repository runs, not flint's build, compares conversions, gamut mapping and mixing with the Python package coloraide; flint's are the tests of `crates/css` (`rack test`), the tests of `crates/paint` (`rack test`), and WPT's cases of css-color, of gradients and of animated colors |
| The HTML Standard's Rendering CSS, as `crates/css/src/ua.rt` | `deps.lock`'s `whatwg-html` snapshot, turned into Rattle constants by `tables/css/ua.py`, which also splits it by the sentence that introduces each block | `//tables/css:ua_sheet_test` regenerates the file from the locked snapshot and compares |
| The regular expressions of ECMA-262 2026 with Annex B, at Unicode 17.0.0, as the can `strike` has them | `rack.lock`'s `strike`. Its proofs say that its functions end, stay in bounds and do nothing but allocate, and that a search never raises the count of steps, not that its matches are the standard's. JavaScript's regular expressions, and its identifiers, whose table the can `diamondback` has, are on UCD 17.0.0 while its strings and the rest of flint are on 18.0.0: the pinned Test262's generated tests, which compare whole sets of characters, are built from 17.0.0, no Test262 commit up to the lock date is built from 18.0.0, and §14 neither changes their expected sets nor excludes them; the one generated case that asks strings instead is out of the profile ([conformance.md](conformance.md#a-case-of-an-earlier-unicode)). So a letter that is new in 18.0.0 changes case in a string, and no `\p{…}` matches it | strike's own `conformance/`, which its repository runs, not flint's build, compares its tables with Unicode's files for every character, and runs Test262's patterns, its lists of characters and strings, and the matches that its other files make, as V8 answers them; flint's are the tests of `crates/js` and `crates/js/compiler` (`rack test`) and Test262's cases of regular expressions |
| Where text may be cut at Unicode 18.0.0, as the can `kink` has it: the extended grapheme clusters of layout, the words of `text-transform: capitalize` and the line breaks of UAX #14 | `rack.lock`'s `kink`. Its proofs say that its functions end and stay in bounds, not that their answers are Unicode's | kink's own `conformance/`, which its repository runs, not flint's build, compares its tables with Unicode's files for every character and runs every case of GraphemeBreakTest.txt, WordBreakTest.txt and LineBreakTest.txt; flint's are `//tests/linebreak:linebreak_test`, for CSS's rules, the tests of `crates/layout` (`rack test`), and WPT's css-text cases |
| Unicode 18.0.0's width and no-break decompositions, East_Asian_Width and Emoji, its Greek letters' parts, the space-discarding blocks of CSS Text 3's draft Appendix F, CSS Text 3's small Kana mappings, and MathML Core's italic mappings (Appendix C.1, the table of `text-transform: math-auto`; MathML Core is frozen in `deps.lock` for this table only), as the tables of `crates/layout/src/casing.rt` | `deps.lock`'s `unicode-data`, `unicode-east-asian-width` and `unicode-emoji-data`, the `csswg-drafts` snapshot's CSS Text 3 Appendix G and the `mathml-core` snapshot's `tables/mathvariants-italic.html`, turned into Rattle constants by `tables/layout/casing.py` | `//tables/layout:casing_tables_test` regenerates the tables from the locked files and compares; the tests of `crates/layout` (`rack test`)'s text-transform tests and WPT's css-text/text-transform cases run against the result |
| Python, for tests only | `deps.lock`'s `python` entry (CPython from python-build-standalone), Bazel's `@python`; it runs the fixtures, drivers and table generator, and nothing of it enters flint | Its archive's SHA-256; no test uses the host's Python |

## Marks and allowances of the crates that ship

Where a crate that ships claims less than "What "proved" means" says, or takes something without proof, a row here gives the
reason. `tests/register` reads the crates' rules, sources and specs, and writes each such place with its reason:

```sh
scripts/bazel build //tests/register    # bazel-bin/tests/register/register.md
```

`//tests/register:register_test` fails on one that no row is for, and on a row that nothing needs any more. The crates that
ship are those that `//runtime:flint` is made of, with the cans that `rack.lock` pins. What only tests have
(`#[cfg(test)]`) is left out. A row names a crate, as `@NAME`, and its modules after a colon, or the
whole crate with none; then the kinds, as the register writes them:

- a mark, such as `#[unconfined]` or `#[partial]`; `total_if` or `panics_only_if`, for a function that ends, or does not panic, on a condition;
- the name of a system call that the module may make beside the allocator's, or `any call` where `specs/Allows.antt` sets no limit;
- `not total` and `may panic`, for a crate without those claims;
- `foreign`, `asm fn`, `axiom NAME`, `logic NAME` and `unproved`. No crate of flint's has one.

The crates of Rattle's library are the toolchain's (above). Some of its modules are listed as unproved in their rules, and a program that needs one
gets no verdict, so what ships rests on none.

| Where | Kind | Reason |
|---|---|---|
| `@flint_wire`: `pipe` | `#[unconfined]`, `clock_gettime`, `poll`, `preadv2`, `pwritev2` | It is where a process waits for another: it reads and writes a pipe without waiting, and polls it by a deadline, so each call returns (the entry on what Linux answers at once) |
| `@flint_wire`: `pipe::now_ms` | `clock_gettime` | It says the time that a deadline is held against |
| `@flint_wire`: `pipe::pause` | `poll` | It waits for a millisecond, by a poll of no descriptor |
| `@flint_wire`: `pipe::answers_at_once` | `preadv2` | It tries whether Linux reads a file without waiting |
| `@flint_wire`: `pipe::read_part` | `clock_gettime`, `poll`, `preadv2` | It reads a part of a file without waiting, and tries again until a deadline while Linux brings it |
| `@flint_font`: `helper` | `#[unconfined]`, `clock_gettime`, `poll`, `preadv2`, `pwritev2` | It asks the codec helper over `flint_wire`'s `pipe`, with a deadline for each job ("The codec helper") |
| `@flint_webapi`: `line` | `#[unconfined]`, `clock_gettime`, `poll`, `preadv2`, `pwritev2` | It is the page's side of the lines to the helpers, over `flint_wire`'s `pipe` ("`flint_webapi`'s clock reads") |
| `@flint_webapi`: `abort`, `activation`, `broadcast`, `canvas`, `clipboard`, `clone`, `collections`, `console`, `controls`, `crossing`, `cssom`, `custom`, `details`, `dialogs`, `dom_parser`, `events`, `exception`, `file_reader`, `files`, `float`, `forms`, `frames`, `geometry`, `hand`, `held`, `history`, `html_api`, `hyperlink`, `input`, `inspect`, `internals`, `intersections`, `languages`, `live`, `loading`, `markup`, `matrix`, `messages`, `modules`, `net`, `node_api`, `nodes`, `observers`, `page`, `pages`, `performance`, `queries`, `realm`, `reflect`, `refresh`, `rendered`, `resizes`, `resources`, `sandbox`, `scripting`, `shadow`, `sources`, `storage`, `tables`, `things`, `traversal`, `view`, `violations`, `window`, `xhr_api` | `#[unconfined]` | Its functions take the page's `Window`, the engine's host, whose methods read the clocks, ask for random bytes and wait for the network by a deadline; `refresh` has the clock say when it is due, and starts a navigation as `history` does; `dialogs` waits through `line`, by a deadline too, for what the page's user says ("`flint_webapi`'s clock reads") |
| `@flint_webapi`: `abort`, `activation`, `broadcast`, `canvas`, `clipboard`, `clone`, `collections`, `console`, `controls`, `crossing`, `cssom`, `custom`, `details`, `dialogs`, `dom_parser`, `events`, `exception`, `file_reader`, `files`, `float`, `forms`, `frames`, `geometry`, `hand`, `held`, `history`, `html_api`, `hyperlink`, `input`, `inspect`, `internals`, `intersections`, `live`, `loading`, `local`, `markup`, `matrix`, `messages`, `modules`, `net`, `node_api`, `nodes`, `observers`, `page`, `pages`, `performance`, `queries`, `realm`, `reflect`, `refresh`, `rendered`, `resizes`, `resources`, `sandbox`, `scripting`, `shadow`, `sources`, `storage`, `tables`, `things`, `traversal`, `view`, `violations`, `window`, `xhr_api` | `clock_gettime`, `getrandom`, `poll`, `preadv2`, `pwritev2` | The calls of the `Window` that its functions take, or whose state it keeps, and no other ("`flint_webapi`'s clock reads") |
| `@flint_webapi`: `languages::bring` | `clock_gettime`, `getrandom`, `poll`, `preadv2`, `pwritev2` | The calls of the `Window` that it takes; it reads a record of the packaged file of languages and time zones, by a deadline (`flint_wire`'s `pipe::read_part`) |
| `@flint_js` | `total_if` | A script's run calls its host, so it ends if the host's methods do. A total caller has to prove that of its host, as `flint_webapi` does of `Window`, so nothing is assumed. The engine itself is confined: `crates/js` and each crate below it is `#![total]` and limited to allocations (`specs/Allows.antt`), so it does no IO but through its host |
| `@jaws`: `error` | `#[partial]` | It writes an error as text to a formatter, whose end is the caller's to know. A total function can't call it, so no claim that flint's crates end rests on it |
| `@almanac`: `date`, `date_time`, `error`, `moment`, `time` | `#[partial]` | They write a date, a time or an error as text to a formatter, as `@jaws` does |
| `@mathcan`: `error`, `integer` | `#[partial]` | They write an integer or an error as text to a formatter, as `@jaws` does |
| `@mimic`: `error` | `#[partial]` | It writes an error as text to a formatter, as `@jaws` does |
| `@nest`: `name`, `node`, `observe` | `#[partial]` | They write an error as text to a formatter, as `@jaws` does |
| `@basilisk` | `#[partial]` | It writes an error as text to a formatter, as `@jaws` does |
| `@tinseal`: `check`, `hash`, `read` | `#[partial]` | They write a hash, the hashes of an attribute or an error as text to a formatter, as `@jaws` does |
| `@diamondback`: `error` | `#[partial]` | It writes an error as text to a formatter, as `@jaws` does |
| `@flint_supervisor` | `not total` | It serves until it is told to stop |
| `@flint_worker` | `not total` | It serves until its input ends |
| `@flint_supervisor` | `#[unconfined]` | It is a program that does IO: it reads the operator's lines, answers them, and waits for its children. Its calls are the rows below, and `main` is limited to them all |
| `@flint_supervisor`: `os::now_ms`, `os::now_s`, `os::remaining` | `clock_gettime` | The clocks: deadlines, and the dates of cookies and stored responses |
| `@flint_supervisor`: `os::poll_one`, `os::poll_two`, `os::poll_all` | `poll` | They wait for a channel, or for the operator, by a deadline |
| `@flint_supervisor`: `os::write_all`, `os::line`, `cli::fail` | `clock_gettime`, `poll`, `write` | They write to the operator or to the launcher, and wait for room until a deadline |
| `@flint_supervisor`: `os::write_some` | `write` | It writes to a child what there is room for |
| `@flint_supervisor`: `os::read` | `read` | It reads what the operator or a child wrote |
| `@flint_supervisor`: `os::close` | `close` | It closes a descriptor that `open_read` or `open_fifo` opened, or the packaged file of languages and time zones |
| `@flint_supervisor`: `os::open_read`, `os::open_fifo` | `openat` | They open a file for reading, and a channel in the launcher's private folder |
| `@flint_supervisor`: `os::read_file`, `os::read_packaged_ca` | `close`, `openat`, `read` | They read the configuration and the certificate authorities |
| `@flint_supervisor`: `os::read_intl` | `read` | It reads the packaged file of languages and time zones, which the launcher gives it open |
| `@flint_supervisor`: `os::read_packaged_intl` | `close`, `read` | It reads that file's index, by which a configuration's `timeZone` and `locale` are checked, and closes the file |
| `@flint_supervisor`: `os::session_id` | `getrandom` | It makes the session's id |
| `@flint_supervisor`: `events::impl-Events::flush` | `poll`, `write` | It writes the events that the program asked for, as far as there is room |
| `@flint_supervisor`: `events::impl-Events::finish` | `clock_gettime`, `poll`, `write` | It writes the rest of an event's line that was begun, and waits for room until a deadline |
| `@flint_supervisor`: `view::impl-View::flush`, `view::impl-Out::flush` | `write` | They write the page's pictures and words to the host that shows it, as far as there is room |
| `@flint_supervisor`: `view::impl-View::hear` | `read` | It reads what that host says, its user's input among it |
| `@flint_supervisor`: `view::impl-View::take`, `view::impl-Shown::take` | `read` | They read the pictures that each page's worker made for the host |
| `@flint_supervisor`: `broker`, `child`, `hub` | `clock_gettime`, `close`, `openat`, `poll`, `read`, `write` | They open, use and close the channels to the launcher, the worker and the helpers |
| `@flint_supervisor`: `serve` | `clock_gettime`, `close`, `getrandom`, `openat`, `poll`, `read`, `write` | It serves a session, with the calls of `os` and `hub` |
| `@flint_supervisor`: `self_test` | `clock_gettime`, `close`, `openat`, `poll`, `prctl_get_dumpable`, `prctl_get_no_new_privs`, `read`, `socket`, `write` | `flint --self-test` tries what its sandbox has to refuse, and asks a worker of the same |
| `@flint_supervisor`: `cli::run` | `clock_gettime`, `close`, `getrandom`, `openat`, `poll`, `prctl_get_dumpable`, `prctl_get_no_new_privs`, `prctl_set_dumpable`, `read`, `socket`, `write` | It sees to it that the process leaves no core dump ("The launcher boundary"), then runs `serve` or `self_test`, as the arguments say |
| `@flint_worker` | `#[unconfined]` | It is a program that does IO: it reads the supervisor's frames and answers them. Its calls are the rows below and those that `main` makes itself (`read`, `flint_wire`'s `pipe`'s `poll` and `clock_gettime`, and `prctl_set_dumpable`, by which it leaves no core dump: "The launcher boundary"), and `main` is limited to them all |
| `@flint_worker`: `write_all`, `reply`, `send`, `send_writes` | `write` | They answer the supervisor on standard output |
| `@flint_worker`: `send_writes` | `clock_gettime`, `getrandom`, `poll`, `preadv2`, `pwritev2` | The calls of the page's `Window`: it has the page tell the session what it wrote to its storage and cookies, on the page's line and by a deadline |
| `@flint_worker`: `screen::impl-Screen::flush` | `write` | It writes the page's pictures to the pipe that they have of their own |
| `@flint_worker`: `self_test` | `clock_gettime`, `getpid`, `getppid`, `getuid`, `openat`, `poll`, `prctl_get_dumpable`, `prctl_get_no_new_privs`, `preadv2`, `read`, `socket` | It tries what its sandbox has to refuse, reads the packaged file of languages and time zones, and says who it is |
| `@flint_worker`: `intl` | `clock_gettime`, `poll`, `preadv2`, `read` | It reads the index of that file, and the parts that a page needs at places that the index names, by a deadline. On a tmpfs, where Linux does not read without waiting, it reads the file from its start to its end |
| `@flint_worker`: `command`, `page`, `screen` | `clock_gettime`, `getrandom`, `poll`, `preadv2`, `pwritev2` | The calls of the page's `Window` ("`flint_webapi`'s clock reads") |
| `@flint_worker`: `command::answer`, `command::open`, `page::agent_of`, `page::impl-Page::open` | `clock_gettime`, `getrandom`, `poll`, `preadv2`, `pwritev2`, `read` | The calls of the page's `Window`, and those by which `intl` reads the packaged file as a page opens |

## What the proof model leaves out

Rattle's proofs are about one process that runs one program. Its model of Linux leaves these system calls out, so
no proved Rattle program makes them, and `std` has no wrapper for them
(`toolchain/rattle/rattle/logic/linux/calls/src/Calls.antt`, `left_out`, lines 531–596;
`toolchain/rattle/rattle/docs/GUIDE.md` line 278: the library "can't start a process"):

| Calls | Line | Upstream's reason |
|---|---|---|
| `fork`, `vfork`, `execve`, `execveat` | 552 | "The theorem is about one process that runs one program." |
| `wait4`, `waitid` | 554 | "A program starts no child." |
| `clone3`, `futex_waitv`, `set_tid_address`, `set_robust_list`, `get_robust_list`, `rseq`, `arch_prctl` | 547 | "The runtime owns each thread's state." |
| `kill`, `tkill`, `tgkill`, `rt_sigqueueinfo`, `rt_tgsigqueueinfo`, `pidfd_send_signal`, `vhangup`, `setpgid`, `mq_notify` | 556 | "These can send the process a signal, or put it where a terminal will." |
| `setuid`, `setgid`, `setreuid`, `setregid`, `setresuid`, `setresgid`, `setfsuid`, `setfsgid`, `setgroups` | 576 | "A security module may kill the process for any of these." |
| `seccomp` | 585 | "A filter could refuse a call that the program needs." |
| `mount`, `umount2`, `pivot_root`, `open_tree`, `open_tree_attr`, `move_mount`, `mount_setattr`, `fsopen`, `fspick`, `fsconfig`, `fsmount` | 587 | "These could take away the executable's file system." |
| `unshare`, `setns` | 591 | "These change what the process's threads share, and whether it can start more." |

## The launcher boundary

Starting and isolating processes is therefore the native launcher's (`crates/flint/native/launcher`, §4, §5 "narrow launcher
adapter", §6 "bounded OS adapter", §3 D08). It is minimal C, outside the proofs, and it is the `flint` executable
itself: it starts the proved supervisor (`flint_supervisor`) with the operator's arguments and streams, and
starts and ends each isolated page worker (`flint_worker`) when the supervisor asks over a framed control
pipe (`schemas/ipc-v1.json`, "Launcher control"). It parses no argument and no configuration, and it reads only
exact canonical control frames. No Rattle program calls into it, so no proved build takes a foreign contract as an
axiom.

Rattle can neither receive a descriptor nor start a process, so the launcher connects a worker through two FIFOs in
its private folder: a tmpfs mounted with `fsmount` in the launcher's own user and mount namespaces and never
attached to a path, which the supervisor reaches only through descriptor 5. Once the supervisor has opened them,
the launcher closes its own ends and removes their names. Until then it holds a writer of the child's input FIFO, so a
child that reads before its supervisor has attached waits, rather than finding no writer and the end of its input
(`tests/lifecycle:late_attach_test`).

The supervisor and the worker link no C library: they are static position-independent Rattle executables whose
entry is Rattle's own start-up (`toolchain/rattle/rattle/compiler/backend/runtime/src/launch.rt`), which makes
`sysinfo`, `getrlimit`, `rt_sigprocmask` and `rt_sigaction` before `main`, each allowed by every child's filter
(measured outside the sandbox with gdb's `catch syscall`). Every child's filter also allows `restart_syscall`, which
no program of flint's calls: the kernel makes it for a process that was stopped in the middle of a wait (`SIGSTOP`,
or a host that is suspended) and goes on, and a filter that did not name it would end the process then. It only
goes on with the call that the stop interrupted, which the filter allowed, and does nothing in a process without
one (`tests/lifecycle/lifecycle_test.sh`, `stopped`). The one sandboxed child with a C library is the network
helper, whose glibc start-up is under "The network helper" below, and the codec helper, whose start-up is the
same (under "The codec helper").

| Trusted | Checked by |
|---|---|
| The launcher gives the supervisor `no_new_privs`, resource limits, only descriptors 0 to 27, with `--view` 28 and 29 too (docs/interfaces.md, "Processes"), an empty environment and a seccomp filter that refuses the network, process creation and execution, signals to other processes, namespace, mount and filter changes, executable memory and opening a file for writing outside its private folder | Tested, not proved: `flint --self-test` confirms the refusals from inside the supervisor (`supervisor.*` checks; `tests/lifecycle/sandbox_test.sh`) |
| The launcher gives each worker new user, PID, network, mount, IPC, UTS and cgroup namespaces, an empty read-only root, `no_new_privs`, resource limits, only its two FIFOs, `/dev/null`, the four pipes of its lines to the helpers, with `--view` the one of its pictures, and the packaged file of languages and time zones, for reading, in an opening that it shares with no other (docs/interfaces.md), an empty environment, and a seccomp filter that also refuses every open | Tested, not proved: `flint --self-test` confirms each from inside the proved worker (`worker.*` checks), and `tests/lifecycle/sandbox_test.sh` runs a child in the worker's place that tries a socket, a desktop's sockets, a descriptor that it was not given, the process that started it, a process, execution, the host's files and executable memory, all refused, with `--view` too, where the host's two streams are the supervisor's alone |
| What a page's process may tell the host is checked by the supervisor: a picture's form and size against the page's, a word against those that there are; whose page it is, and who has it, the supervisor says itself (docs/specification.md §12 S07) | That the supervisor does not fail on any frame is proved; that it passes on no other is tested: `tests/page:forged_test` has a worker that forges pictures, generations, an origin and a holder, and the fuzz target `view` holds the reading of each frame to a model of its schema |
| The library `flint_view` (`crates/flint/view`) is C that an application builds into itself. It runs in no process of flint's, and nothing of flint relies on it: the supervisor checks what it sends as it does any host's | Tested, not proved: `tests/embedding`, with the address and undefined-behaviour sanitizers, on whole, cut and damaged streams and with flint itself |
| The worker and each helper have a process identity of their own (§12 S01) by their user namespace, not by a user of their own. The launcher has no privileges and asks for none (§13), and without any Linux lets it map its own user alone: another would need `CAP_SETUID` in the host's namespace, or a set-user-ID program such as `newuidmap`. So to the host each child is the operator's user, and each is the only user of a new namespace, has no privilege outside of it, and is kept from the operator's files and processes, and from the other children, by the namespaces, the empty roots and the filters of the rows above and below, not by its user's number | Tested, not proved: `flint --self-test` confirms the user and PID namespaces of each (`worker.userNamespace`, `network.userNamespace`, `codec.userNamespace`, and each `pidNamespace` and `parentHidden`) |
| The launcher lends the lines of a worker to no other until it has ended that worker, and empties them before; no two workers have the same | Tested, not proved: `tests/lifecycle:lines_test` has four workers that give back what they read, and ends one with words on its lines; `tests/lifecycle:launcher_test` has the supervisor refuse a set that there is not |
| The launcher fails closed: if a mechanism is missing it starts nothing and exits 3 | `tests/lifecycle/sandbox_test.sh` runs `flint --self-test` with namespaces, and then seccomp, denied (`tests/children/deny.c`) |
| The launcher starts nothing and exits 3 on a host without AVX2 or with a kernel before 6.8, and says which | `tests/lifecycle/sandbox_test.sh` runs `flint --self-test` as on such hosts (`tests/children/lacking.c`: CPUID answered without AVX2's bit, uname with another release) |
| The launcher gives each program 16 MiB of stack whatever the caller's limit is, and starts nothing and exits 3, saying so, where the caller's hard limit is lower | `tests/lifecycle/sandbox_test.sh` runs `flint --self-test` with a soft and with a hard limit of 4 MiB; `tests/page/limits_test.py` lays out the deepest page with a soft one |
| The launcher gives a worker 3 GiB of address space, so that what it fills by growing is over the session's budget before it is refused more, and each other program 1 GiB | `launcher.c` compares the budget with the space as it is compiled; `tests/page/memory_test.py` (`spaces`) reads the limit of each process |
| No process that has held a page's data leaves a core dump. The supervisor, the worker, the network helper and the codec helper each make themselves undumpable (`prctl(PR_SET_DUMPABLE, 0)`) as the first thing that they do, before they read anything; an `execve` makes a process dumpable again, so the launcher cannot do it for them. It does it for itself too, before it starts any, since it empties the lines of an ended worker. The worker and the helpers start as copies of it and set the flag back, since Linux gives the files of an undumpable process under `/proc` to the host's root, and each has to write its own user and group maps there. So a child can leave a dump only until its `execve` and its program's first step. It holds nothing of a page then: the launcher wipes what it emptied from the lines, and the program has read nothing yet. Its filters let `prctl` do only that and ask for `no_new_privs` and the flag, so no child can undo it. No limit of core dumps would do: Linux ignores one of 0 where `kernel.core_pattern` names a program or a socket, and one of 1 where it names a socket (Linux 6.16 and later). It looks at the flag before all three (`fs/coredump.c` of 6.16 and 7.0, read) | Tested, not proved: `flint --self-test` has each of the four ask for its flag (`undumpable`); `tests/page/ends_test.py` (`no_dumps`) has each fault after a page, and ends the launcher by SIGSEGV, and sees no dump; `tests/lifecycle/sandbox_test.sh` has a child in the worker's place try to undo it. That `prctl` is called with 0 is Rattle's own contract for `prctl_set_dumpable` |
| The launcher ends every child: on SIGTERM, on the supervisor's end or its broken control frame, and (through `PR_SET_PDEATHSIG`) when it is killed itself | `tests/lifecycle/lifecycle_test.sh` and `frames_test.sh` |
| The kernel enforces namespaces, seccomp and `no_new_privs` as documented | The kernel of §2 D02, and the independent review of §12 S06 |

## Foreign libraries

libcurl, OpenSSL, nghttp2, zlib, libpng, libjpeg-turbo, Little CMS, FreeType, HarfBuzz, FriBidi, woff2 and brotli (`deps.lock`)
run only inside the network and codec helpers, outside the proofs and isolated from the supervisor (§3 D08). Their
outputs are untrusted input to the supervisor and worker (§4, §12).

### The network helper

`crates/flint/native/network` (`flint_network`) is C over libcurl, OpenSSL, nghttp2 and zlib, built static from
`deps.lock`'s archives with its flags (`crates/flint/native/network/build_libraries.sh`; curl without proxy, cookie, netrc, HSTS,
alt-svc, DNS-over-HTTPS or trust-store support). It holds no policy decision: it does what the supervisor's frames
ask (`schemas/ipc-v1.json`: `trust`, `resolve`, `fetch`, `cancel`) and nothing else. Every decision is the proved
supervisor side's: which URLs (the allowlist, `crates/policy/src/allow.rt`), which addresses (S02,
`crates/policy/src/address.rt` and `crates/transport/src/route.rt`), which headers and cookies
(`crates/session/src/cookie.rt`, and the can crumbs), which redirects (`crates/flint/src/bin/flint_supervisor/broker.rt`), and the limits. Review of the
adapter: it parses only the supervisor's frames, follows no redirect, resolves for curl nothing
(each fetch names its addresses through `CURLOPT_RESOLVE`), reads no environment, and enforces only the limits and
deadline the fetch gives it.

flint changes one thing in curl (`crates/flint/native/network/patches/curl-content-length.patch`, recorded beside curl in `deps.lock`): how it
reads `Content-Length`. It follows the Fetch Standard's "extract a length", which compares values as text and takes one that
is not all digits as no length. The body then runs to the connection's close, and the connection is not used again. curl
itself fails such a response inside its header parser, which no option changes. `build_libraries.sh` stops if the patch does
not apply as it is written. At each update of curl, check that the patch is still needed and still says what Fetch says.
The network input that the patch parses is a response's header line, of a length that curl limits, copied once.

A response over HTTP whose head the connection's close ends after a whole line, without the empty one, has those lines and no body, as
browsers take it; over TLS it is refused, since what is missing may be a policy or a part of a cookie. One whose head
ends inside a line, or in a lone CR, is refused: curl drops such a line without a word, and the helper hears of it from curl's debug
callback.

curl decodes no body (`CURLOPT_HTTP_CONTENT_DECODING` is off). The helper asks for gzip alone and undoes it itself with
zlib, and deflate too, which some servers send unasked, within the fetch's `maxBodyBytes`, which counts decoded bytes. A
body in any other coding, or in more than one, is given as it came, as Fetch's "handle content codings" says of a coding
that is not supported. One that does not decode, or that ends before its coding does, fails after its head.

No request is replayed but in one case (F02, N09): a safe one (GET, HEAD or OPTIONS) that went over a reused
connection, and that the connection failed before any byte of its own response was given on, goes once more, over a
fresh connection. So the server gets it twice at most, whether curl repeats it or the helper. A request with any other
method, PUT and DELETE among them, never goes over a reused connection and is sent once (§4). curl itself drops an idle connection on which bytes wait to
be read instead of reusing it; the repeated request is for those that arrive after it was chosen, such as the body that a
server wrongly sends with a 304. Tested: `helper_test`'s `/stray` and `/drop` cases.

A TLS connection's close ends a response as RFC 9112 §9.8 ("TLS Connection Closure") says:

> When encountering an incomplete close, a client SHOULD treat as completed all requests for which it has received
> either
>
> 1. as much data as specified in the Content-Length header field or
> 2. the terminal zero-length chunk (when Transfer-Encoding of chunked is used).
>
> A response that has neither chunked transfer coding nor Content-Length is complete only if a valid closure alert
> has been received. Treating an incomplete message as complete could expose implementations to attack.

So after an unclean close (no closure alert) the helper takes a response whole once its whole Content-Length or its
terminal chunk has arrived, and a body delimited by the close only from a clean close; an unclean close before the
end is NETWORK_ERROR. Tested: `tests/network:helper_test`'s `closing/` cases, against fixture routes that close
cleanly and uncleanly.

The helper links the pinned toolchain's static glibc 2.44 (`deps.lock`'s `c-toolchain`, `crates/flint/native/build.sh`), so
the system calls its start-up makes are that glibc's, the same on every host that builds it. Before `main` it makes
`brk`, `arch_prctl`, `set_tid_address`, `set_robust_list`, `rseq`, `getrandom` (twice), `prlimit64`, `readlinkat`
and `mprotect` (`PROT_READ`, for RELRO). Then `main`'s `curl_global_init` makes `futex`, `brk`, `getpid` and
`getrandom`, and its `curl_multi_init` makes two `eventfd2` (curl's wake-up) and one `socket(AF_INET6, SOCK_DGRAM)`
that it closes at once, curl's test for IPv6 (measured outside the sandbox with gdb's `catch syscall`). The filter
allows each of them but `readlinkat`, `mprotect` only without `PROT_EXEC` and `socket` only of the Internet
families. The `readlinkat` is `_dl_non_dynamic_init` asking `_dl_get_origin` for the program's
folder (`$ORIGIN`) by reading the link `/proc/self/exe`. The filter refuses it with EPERM (`refused` in
`crates/flint/native/launcher/launcher.c`), and `readlink`, its older form, too, as it refuses both to every child, rather than
allowing them: glibc takes the refusal as "origin unknown" and goes on, the helper never needs the answer (it loads
nothing by `$ORIGIN`), and a refusal tells the helper nothing about the host's files. Killing the process instead,
as the filter does for a call it does not name, would end the helper before `main`. `flint --self-test` asks for
both calls itself and checks EPERM (`network.readlinkRefused`, `network.readlinkatRefused`).

| Trusted | Checked by |
|---|---|
| libcurl and OpenSSL verify a server's chain against the trust roots the supervisor gives, and its host name, for every HTTPS connection, with TLS 1.2 or later | Tested: `tests/network:helper_test` and `tests/navigation:transport_test` see an untrusted chain and a certificate for another host refused with TLS_ERROR, and nothing sent over them |
| libcurl connects only to the addresses a fetch names, follows no redirect and uses no proxy | Tested: `helper_test` (an address that is not the fixture's reaches nothing; a 302 is returned, not followed), `tests/navigation:safety_test` (proxy variables in flint's environment are not used) |
| libcurl and zlib decode chunked and gzip bodies and stop at the fetch's body limit | Tested: `helper_test` compares decoded bodies byte for byte and sees a body over its limit end in RESOURCE_LIMIT |
| The launcher gives the network helper new user, PID, mount, IPC, UTS and cgroup namespaces (the host's network, by design), a read-only root of only the host's resolver files (`/etc/hosts`, `resolv.conf`, `nsswitch.conf`, `host.conf`, `gai.conf`), `no_new_privs`, resource limits, only its FIFOs and `/dev/null`, an empty environment, and a seccomp filter that allows Internet sockets but no bind, listen, accept, execution, process creation or reading a link | Tested, not proved: `flint --self-test` confirms each from inside the helper (`network.*` checks: pid and user namespaces, no_new_privs, `/etc/passwd` absent, exec, bind, `readlink` and `readlinkat` refused) |
| The resolver of the pinned glibc 2.44, statically linked, which reads only those files, and resolves hosts through glibc's own `files` and `dns` sources alone (`__nss_configure_lookup`), so that it loads no shared NSS module, whatever `nsswitch.conf` names | The helper's root holds nothing else; `tests/network:helper_test`, outside the sandbox on a host whose `nsswitch.conf` names `mdns4_minimal`, resolves a missing host to an error rather than ending in glibc's assertion |

### The codec helper

`crates/flint/native/codec` (`flint_codec`) is C over libpng, libjpeg-turbo, Little CMS, FreeType, HarfBuzz, FriBidi, woff2's decoder,
brotli's decoder and zlib, built static from `deps.lock`'s archives with its flags (`crates/flint/native/codec/build_libraries.sh`;
woff2's decoder through `crates/flint/native/codec/woff2_decode.cc`, its C interface). It decodes and encodes images, loads fonts,
reports their metrics and coverage, shapes runs, rasterizes glyphs and resolves bidi embedding levels, each when a
`renderJob` frame asks (`schemas/ipc-v1.json`), and decides nothing: which font a text uses, where lines break and how
a line's runs are ordered are layout's, in Rattle. Its client, `crates/font`, is a proved build that assumes nothing
beyond this register: whatever the helper answers, the client does not panic, and whether it answers or not, the client goes on:
`Helper` gives each job a deadline (30 s, `PATIENCE_MS` of `crates/font/src/helper.rt`), over `flint_wire`'s `pipe`, whose reads and writes
do not wait and whose `poll`s end by the deadline (the entry on what Linux answers at once), and takes at most 65,536 chunks of one
answer. So its methods, those of `flint_layout::text::Fonts` among them, are `#![total]` like the rest of the crate, and may make no system
call but `clock_gettime`, `poll`, `preadv2`, `pwritev2` and the allocator's (`crates/font/specs/Allows.antt`). Layout and paint, which
call them through that trait, make no call of their own but the allocator's (each crate's `specs/Allows.antt`), and over `Helper` they
are proved to end as well as not to panic. Review of the adapter: it parses only the
supervisor's frames, reads no environment, reads only the bundled fonts (`resources/fonts`, deps.lock's Noto
releases) and the bytes that jobs carry, and checks each input's size before it decodes it: at most 16 MiB of bytes
and of decoded pixels or font (§11), 64 loaded fonts and 64 MiB of them, sizes up to 4096 px, glyph coverage up to
4 MiB, runs up to 65536 code points, and lines of text whose directions are asked for up to 262144.

The helper links the pinned toolchain's static glibc 2.44, and its start-up before `main` makes the same calls as
the network helper's: `brk`, `arch_prctl`, `set_tid_address`, `set_robust_list`, `rseq`, `getrandom` (twice),
`prlimit64`, `readlinkat` (refused with EPERM, which glibc takes as "origin unknown") and `mprotect` (`PROT_READ`).
`main`'s `FT_Init_FreeType` makes none, and serving jobs makes only `read`, `write`, `openat` (a bundled font, for
reading), `fstat`, `close`, `brk`, `mmap`, `mremap` and `munmap` (measured outside the sandbox with gdb's `catch
syscall` for the start-up and strace for `tests/codec:helper_test`'s jobs). Each is one of the common calls of the
filter, which allows it nothing else. Little CMS stamps a creation time on each profile it builds for a conversion,
through glibc's `gmtime_r`, whose first call looks for the time zone: `openat` of `/etc/localtime`, which the
helper's root does not hold, so it fails with ENOENT and the time zone is UTC (measured with strace and that file
absent). Little CMS is built without pthreads, and makes no other call.

Little CMS is built with `-fwrapv`, alone of the libraries. Its interpolation of 16-bit samples adds products of signed integers
whose sum can overflow, and takes the value that wraps: its sources mark those functions so for Clang's sanitizer
(`CMS_NO_SANITIZE` in `lcms2_internal.h`). C leaves such a sum undefined, so that GCC may compile it to anything; the
flag defines it as the sources expect. The value is a colour, never an index.

The helper has 1 GiB of address space (`crates/flint/native/launcher`). A picture, a glyph's coverage or a WOFF2 file that finds no room in it is
answered with `RESOURCE_LIMIT`. Lack of memory still ends the helper, with status 4, in these: the small records that
FreeType, libpng's encoder and the helper itself start from, a job's list of code points, a paragraph's bidi levels, the
bytes of a bundled font, a PNG being encoded (at most 32 MiB) and the text of a job or a reply (a frame's 16 MiB). Each is
bounded far below 1 GiB, but nothing proves that their sum with 64 MiB of loaded fonts and what the libraries hold stays
below it. A helper that ends takes its page with it, and no other.

| Trusted | Checked by |
|---|---|
| libpng and libjpeg-turbo decode PNG and JPEG images to exact pixels, and refuse what they cannot decode | Tested: `tests/codec:helper_test` compares every pixel of WPT's PNG images with its own PNG decoder's, checks JPEG sizes against the files' frame headers, and sees undecodable, truncated and mislabelled images refused with UNSUPPORTED |
| The helper refuses an image whose header promises more than 16 MiB of pixels before it decodes any | Tested: `helper_test` decodes a 2048×2048 PNG header and refuses 2049×2048 with RESOURCE_LIMIT |
| Little CMS converts a tagged image to sRGB with the relative colorimetric intent (CSS Color 4 §4.2): from its ICC profile (PNG iCCP, JPEG APP2), its PNG cICP code points, or its gAMA and cHRM, in PNG 3's order of precedence; an image with no tag, an sRGB tag, or an invalid or unsupported one is sRGB unchanged | Tested: `helper_test` sees a red-green swapping ICC profile swap a PNG's and a JPEG's channels, cICP's Display P3 and linear-light code points and a gAMA of 1 with P3's chromaticities give the sRGB values CSS Color 4's conversions compute, an sRGB chunk win over a gAMA, and an invalid profile leave pixels unchanged |
| libpng encodes premultiplied pixels to a PNG of the same pixels | Tested: `helper_test` reads the PNG back with its own decoder |
| FreeType, HarfBuzz and woff2 load TrueType, OpenType and WOFF2 fonts and refuse what is not one; HarfBuzz's metrics, advances and glyph order, and FreeType's coverage, are those the font's design gives | Tested: `helper_test` checks Ahem's metrics, advances and coverage against its design (each glyph a square of 1 em, 0.8 em above the baseline), a WOFF2 font's coverage, refused WOFF2 headers, and the bundled fonts' coverage and monospace advances |
| FriBidi resolves a paragraph's embedding levels as UAX #9 says | Tested: `helper_test` checks the levels of mixed Latin, Hebrew and digit paragraphs of each base direction |
| The launcher gives the codec helper new user, PID, network, mount, IPC, UTS and cgroup namespaces, a read-only root of only the bundled fonts (`resources/fonts` bound read-only at `/fonts`), `no_new_privs`, resource limits, only its FIFOs and `/dev/null`, an empty environment, and a seccomp filter that allows opening for reading only and refuses sockets, execution, process creation and reading a link | Tested, not proved: `flint --self-test` confirms each from inside the helper (`codec.*` checks: pid and user namespaces, no_new_privs, `/etc/passwd` absent, opening a font for writing, a socket and exec refused, all 10 bundled fonts readable; `tests/lifecycle/sandbox_test.sh`) |

## The probe launcher

The isolated-child probe (`tests/probes/isolated_child`) is started by `crates/flint/native/probe_launcher`, minimal C
outside the proofs that runs one proved Rattle program as an isolated child: it creates new user, PID, network,
mount, IPC, UTS and cgroup namespaces, sets `no_new_privs`, the resource limits and a seccomp filter, closes every
descriptor but 0, 1 and 2, and executes the program. Its filter allows the calls that Rattle's runtime and `std` make
for the probes, among them `sysinfo` and `getrlimit`, which Rattle's model reserves for the runtime (`left_out`,
above); it answers the network and process calls with EPERM and kills the process for any other.

| Trusted | Checked by |
|---|---|
| The probe launcher creates the namespaces, `no_new_privs` and the seccomp filter before it executes the child | Tested, not proved: the isolated-child probe reports, from inside the proved child, process id 1, user id 0, `no_new_privs` set and `socket` refused (`tests/probes/check.sh`) |
| It fails closed: if a mechanism is missing it runs nothing and exits 3 | Read in its source (`failed`), not yet tested |
