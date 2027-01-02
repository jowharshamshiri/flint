# Conformance profiles

The frozen case manifests of §14: which cases of a suite are in Flint's profile, why each other case is not, and
where each included case runs. Each manifest is generated from deps.lock's snapshot of its suite by a script and a
rules file under `tests/profiles/`; a test fails if the committed manifest is not what they give.

## Internationalization (F20)

What of F20 is there today: a session's `timeZone`, which is the local time of Date, and its `locale`, which `navigator.language`, `navigator.languages` and the
`Accept-Language` of every request name (`tests/page/locality_test.py`); `Intl` with `getCanonicalLocales`, `supportedValuesOf`, `NumberFormat`, `DateTimeFormat`,
`PluralRules`, `ListFormat`, `RelativeTimeFormat`, `Locale`, `Segmenter`, `Collator` and `DisplayNames`; and `toLocaleString`, `toLocaleDateString`, `toLocaleTimeString`, `localeCompare`, `toLocaleUpperCase` and `toLocaleLowerCase` by them. Texts are those of Unicode CLDR 49. Where they differ from those of browsers, which have ICU,
the can polyglot's `conformance/README.md` says why.

What is not:

- **DurationFormat.** A script that uses it without a test for it throws a TypeError.
- **Three kinds of order:** `zhuyin` and `unihan`, by which Chinese characters stand by their sound in Zhuyin and by their radicals, and `searchjl`, which finds Korean by first consonants. A Collator that is asked for one has the
  language's own, `resolvedOptions()` says so, and Locale's `getCollations` does not name them.
- **Greek capitals without accents:** `toLocaleUpperCase('el')` keeps them, as Unicode's default conversion does, where browsers drop them. Only the letters of Turkish, Azeri and Lithuanian have capitals of their own.
- **Calendars with other rules:** `chinese`, `dangi`, `hebrew`, `indian`, `coptic`, `ethiopic`, `ethioaa`, and the Islamic ones by sighting, `islamic` and `islamic-rgsa`. A format that is asked for one has the locale's own, and
  `resolvedOptions()` says so. Of those that are there, `japanese` counts by the emperors since 23 October 1868 and before by the Gregorian eras, as CLDR 49 has it, and the Islamic ones name the years before the Hijra as such.
- **Dates by `iso8601`** are as ISO 8601 writes them if they are whole and of numbers, `2027-01-01`, and else as the language writes those of the Gregorian calendar, where browsers write `2027 January 1` in most languages.
- **The names of time zones.** `Date.prototype.toString` and `toTimeString` name a zone as the Time Zone Database does, `GMT+0200 (CEST)`, where browsers
  write its name in the page's language. UTC is `Coordinated Universal Time`. ECMA-262 2026 §21.4.4.41.3 leaves the name to the implementation.

## WPT manifests

| File | What it holds |
|---|---|
| `tests/profiles/wpt/generate.py` | Makes a manifest from the WPT snapshot (6b199f22) and a rules file |
| `tests/profiles/wpt/NAME.rules.json` | A profile's folders in scope, its gates, its named exclusions, each with the contract text it maps to, and the rules that apply them |
| `tests/profiles/wpt/NAME.json` | The manifest: every case in scope, included or excluded |

| Manifest | Profile | Test that it is what the rules give |
|---|---|---|
| `html-dom.json` | HTML parsing and DOM core (F03, F04) | `//tests/profiles/wpt:html_dom_manifest_test` |
| `css.json` | CSS parsing, selectors and cascade (F09) | `//tests/profiles/wpt:css_manifest_test` |
| `layout-paint.json` | Layout and rendering (F10, F11) | `//tests/profiles/wpt:layout_paint_manifest_test` |
| `webapi.json` | The event loop, Web APIs, scripts and security (F06, F07, F08, F14) | `//tests/profiles/wpt:webapi_manifest_test` |
| `forms.json` | Forms, focus and input events (F12) | `//tests/profiles/wpt:forms_manifest_test` |

WPT's own manifest code (`tools/manifest/sourcefile.py` of the snapshot) decides which files are tests, their type
(testharness, reftest, crashtest, print-reftest, manual, visual) and their ids, variants included, so a case id is
the id WPT's runner reports.

### A case

| Field | Meaning |
|---|---|
| `id` | WPT's test id: path and variant |
| `type` | WPT's test type |
| `status` | `included` or `excluded` |
| `exclusion` | For an excluded case, the named exclusion of the first rule that matches it (see Rules) |
| `partial` | For an included case, the exclusions whose `content` pattern its source matches. Its subtests that use those features are out of profile: they are reported apart and never counted as passes. Every other subtest must pass. A reftest or crashtest, which has no subtests, is excluded by the first such exclusion instead, unless it is one of the rules file's `script_apis` (an absent script API a page merely touches, such as reading `offsetTop` to flush layout, does not decide it). |
| `set_aside` | For an included case, the subtests that its exclusions take out whatever they say: for each exclusion, their `names`, or the pattern (`subtests`) their names match. They are reported apart and never counted. `ends_in` is the uncaught error in which the page ends for the exclusion's sake, after its `required` subtests. |
| `required` | For a page of WPT's security-features tool some of whose scenarios are set aside, the subtests of the others: each must have run. |
| `run` | For an included case, the gate that runs it: the first of the rules file's `gates` that takes it |
| `subtests` | For a page that a data runner checks, its subtests by name, as WPT's harness names them |

### A case's pages

A case's pages are its own page and, for a reftest, every reference WPT's runner compares it with, followed through
the references' own references. A reference runs in Flint as the test does (§14), so what a page needs, any of a
case's pages may need.

### Rules

A rule names an exclusion and gives one or more patterns; it matches a case when each pattern it gives matches.

| Pattern | Matches |
|---|---|
| `id` | The case's id |
| `type` | The case's type |
| `reference` | The URL of one of the case's references |
| `source` | The text of one of the case's pages |
| `linked` | A rule, its selector and block, of a style sheet of the snapshot that one of the case's pages links and that can apply there: the page has every class, id and element one of the rule's selectors names |

A rule with `declares` matches a case one of whose pages declares, in a style attribute, a `<style>` element or a
style sheet of the snapshot it links, a CSS property that `tests/profiles/wpt/css-properties.json` does not list:
the flint_css crate's longhands, shorthands and aliases, which `//tests/profiles/wpt:css_properties_test` checks against
`crates/css/src/props.rt` and `shorthand.rt`. Declarations in the blocks of `@font-face`, `@page` and the other
at-rules that hold descriptors do not count. The rule's `in_profile` properties are ones a profile feature names
that the flint_css crate does not support yet; they do not exclude. Its `about_only` properties, and vendor-prefixed ones,
exclude a case only when it is about them (its id or a help link of one of its pages names them): such
declarations often only switch something off, and are ignored harmlessly.

A rule with `values` matches a case one of whose pages' declarations uses a value outside the flint_css crate: a
function its `functions` list names (`calc-size()`), a dimension whose unit is in its `units` list (CSS Values'
units) but not among the units `css-properties.json` lists, or a keyword that its `keywords` lists for the
declared property but that `css-properties.json` does not list among the keywords the flint_css crate's grammar parses
for it. `css_properties_test` checks those lists against
`crates/css/src/values.rt` (units) and against the grammars of `display` (`props.rt`), the grid track lists and
`justify-self` and `align-self` (`grammar.rt`) and the `grid-template` and `grid` shorthands (`shorthand.rt`).
Strings and `url()` arguments do not count. The rule's exclusion says which kind of value it is: CSS Grid 2 and
3's track and display keywords are `values-outside-profile`, and anchor positioning's `anchor-center` is
`properties-outside-profile`.

A rule with `loads` matches a case that WPT's security-features tool made, when what each of its scenarios runs matches
the pattern: the entries of the tool's helper (`common/security-features/resources/common.sub.js`) for the kind of
subresource and for each context it is loaded from, the helper's functions they call, and the script the test server
answers with, unless the scenario expects the request to be blocked, as that script then never runs. When only some
scenarios match, the case stays in: their subtests are in its `set_aside`, and the others' in `required`.

A rule with `declared_encoding` matches a case whose own page declares an encoding other than UTF-8: by its byte order
mark, else its Content-Type header, else its first `meta` that gives one.

A rule with `needs` and `id` matches the cases, read one by one, whose every subtest needs what the profile leaves out,
or whose set-up stops at it. `needs` is the code they run to need it, and generation fails if one of them does not run it.

A rules file that says `follow_scripts` (webapi.rules.json) has its gates and `content` patterns read what a page runs
instead of its own text alone: its text, what the snapshot's scripts that it loads run at their top level, and those of
their functions and values that these name, and theirs in turn. A helper's function, or a method of its classes, that opens a frame counts for
the pages that reach it, not for every page that loads the helper.

The rules file's `set_aside` names subtests of included cases that an exclusion takes out, by what they ask for (a label
or a charset in their name, or the names themselves), never by how they come out. Beside `required`, `ends_in` gives the uncaught error
that the exclusion costs the page, exactly as testharness.js reports it.

A rule with `superseded` matches the one case it names: a case that asserts behaviour a standard frozen in
`deps.lock` has replaced, so that no implementation of the frozen standard passes it. The rule names the frozen
section the case contradicts (`contradicts`) and the snapshot's case that asserts what that section says
(`asserted_by`); generation fails if either case is not in the snapshot. A case that is only hard to pass is never
excluded this way.

A rule with `unmatchable` matches the one reftest it names, whose linked reference (`linked_reference`) cannot
match it in any engine: what the reference draws lies where nothing of the case can render. The rule says where
each renders (`case_renders`, `reference_renders`) and gives both files' SHA-256 (`case_sha256`,
`reference_sha256`); generation fails if either file differs or the case no longer links that reference. A case
that only fails is never excluded this way.

A rule with `contradicts_frozen` matches the one case it names: a case whose expectation the normative text of a
standard frozen in `deps.lock` contradicts, where no case of the snapshot asserts the frozen behaviour (else
`superseded` applies). The rule names the sections and quotes them (`sections`, `quote`), and gives what the case
expects against what the standard gives (`expected`, `standard_gives`) and the case's SHA-256 (`case_sha256`);
generation fails if the case's file differs. A case that only fails is never excluded this way.

A rule with `open_issue` matches the one case it names: a case whose expectation rests on behaviour that a standard
frozen in `deps.lock` leaves open with an issue, and that no other frozen text gives. The rule names the sections and
quotes the issue with the normative text around it (`sections`, `quote`), says what the case relies on
(`relies_on`) and gives the case's SHA-256 (`case_sha256`); generation fails if the case's file differs. A case that
only fails is never excluded this way.

A rule with `default_font_metrics` matches the one case it names: a case that passes only with a default font
whose metrics differ from those of the bundled face Flint uses for its family. The rule names that face (`face`),
the metric layout uses and what the standards make of it (`uses`), and the metric the case assumes (`assumes`);
generation fails if the case is not in the snapshot. A case is named only once Flint's rendering of it has been
shown to be what the standards give for the bundled face's metrics.

A rule with `linguistic_analysis` matches the one case it names: a case whose expectation needs a language's
phrase analysis, which a standard frozen in `deps.lock` makes a should with a required fallback that Flint takes.
The rule names and quotes the section (`sections`, `quote`) and says what the case needs (`needs`); generation
fails if the case is not in the snapshot. Flint freezes no phrase model, and takes `word-break` from
CSS Text 3, which does not have `auto-phrase`: a declaration of it falls away and leaves `normal`, which is how CSS Text 4 has a user
agent that detects no phrase boundaries render it.

A rule with `bundled_font_coverage` matches the one case it names: a case that needs glyphs of a script none of the
bundled Noto faces covers, and whose layout rests on their metrics. The rule names the script
(`script`) and the metric the case assumes (`assumes`), and gives the case's SHA-256 (`case_sha256`); generation
fails if the case's file differs. A case is named only once its rendering shows .notdef glyphs deciding it, and
`tests/profiles/wpt/font_coverage.py` names the code points that neither the bundled faces nor the TrueType,
OpenType or WOFF fonts its pages load map; or, with `--generic`, those that a generic family's bundled faces do not
map, for a case that assumes that generic covers its text.

A rule with `ua_defined` matches the one case it names: a case that rests on behaviour a standard frozen in
`deps.lock` leaves to the user agent, and expects a choice Flint does not make. The rule names and quotes the section
(`sections`, `quote`), says what the case relies on (`relies_on`) and gives the case's SHA-256 (`case_sha256`).

A rule with `outside_profile` matches the one case it names: a case that needs a feature outside the profile which no
declaration of it names, such as ruby given by its elements. The rule says what the case needs (`needs`) and gives
the case's SHA-256 (`case_sha256`).

### Gates

A rules file lists its gates in order; a case runs at the first that takes it, and the last takes every case left.

| Gate rule | Takes |
|---|---|
| runner `html5lib` | The html5lib tree-construction wrapper pages that need no script (`html5lib_url.html` with any `.dat` file but `scripted_*.dat`). Every html5lib wrapper page, whatever its status, lists its subtests as `resources/test.js` names them. |
| runner `css-helpers` | A testharness page whose only scripts are WPT's harness, `css/support/parsing-testcommon.js` or `computed-testcommon.js`, and literal calls of their test functions (`test_valid_selector`, `test_invalid_selector`, `test_valid_forgiving_selector`, `test_valid_value`, `test_invalid_value`, `test_valid_rule`, `test_invalid_rule`, `test_computed_value`) with string or string-array arguments, and no event handler attributes. It lists one subtest per call, named as the helper names its test; a subtest whose arguments match a `subtests` pattern names that exclusion and is out of profile. |
| `types`, `without`, `without_pattern`, `with`, `id` | A case of one of the types, none of whose pages contains any of the `without` texts or matches any of the `without_pattern` patterns, one of whose pages matches one of the `with` patterns (when the gate gives them), whose id matches the `id` pattern. A gate with `with` patterns routes the cases that use a feature to the area that owns it, ahead of the gate that takes them by folder. |
| none | Every case left |

`counts` gives the totals: cases, included and excluded, the cases each gate runs (`run_GATE`), and for a data
runner's gate its subtests (`subtests_GATE`; `subtests_out_of_profile_GATE` for those a `subtests` pattern puts out
of profile). `excluded_by` gives the number of cases each exclusion removes.

### Regenerating

A change to the rules, or to the snapshot in deps.lock, is followed by:

```sh
python3 -I tests/profiles/wpt/generate.py WPT tests/profiles/wpt/NAME.rules.json tests/profiles/wpt/NAME.json
```

where `python3` is deps.lock's Python (`@python`) and `WPT` the root of the snapshot. §14 allows removing a case
from the profile only to correct an inclusion that was objectively wrong, never because the case fails.

The build keeps only some of the snapshot's files (`bazel/locked.bzl`). `//tests/profiles/wpt:snapshot_files_test` holds that they are
enough: every file of WPT that an included case's page names, or a script, style sheet or page that it names in turn, is there. A page
whose helper is missing runs without it, and may still pass.

### The page gate

The cases that run at `page`, of the five manifests html-dom.json, css.json, webapi.json, layout-paint.json and forms.json, are `//tests/page:wpt_test`: each is a
page that `flint run` navigates to in a session of its own, on WPT's own test server. testharness.js reports to its window, which
`evaluate` reads; what testdriver.js asks for, a click, keys, and the actions of a mouse, a wheel and a keyboard, is done with the commands `click` and
`input`, and a touch or a pen is refused; pictures are those of `screenshot`. The runtime is Flint's in all but two places. Flint allows `http` for literal loopback
addresses alone and no name that resolves to one, and WPT's server is `http://web-platform.test` on loopback: the gate's supervisor
(`crates/flint/src/bin/flint_supervisor/wpt.rt`) takes `http` origins with names, and its network helper (`tests/page/wpt_names.c`) finds WPT's names,
and nothing else, on loopback.

An included case that Flint does not pass yet for its time limit alone is open: `tests/profiles/wpt/open.json` names it with the reason, and it
stays in the manifest. Each run of the gate tells of the open cases by name. It accepts that such a case is not done when its time ends, with no
subtest that failed before; any other failure of it fails the gate, and so does an entry that names no included case of the gate. An open case that
passes does not fail the gate, since the limit depends on the machine: the gate says that its entry can go. A release has none open, and
`scripts/build.sh --release` says which there are. None is open.

## WPT: HTML parsing and DOM core

Scope: `custom-elements/`, `dom/`, `domparsing/`, `html/syntax/`, `html/webappapis/dynamic-markup-insertion/`, `shadow-dom/` and the `dataset` tests of
`html/dom/elements/global-attributes/` (F03, F04).

### Where a case runs

- `html-tree`: the html5lib tree-construction cases of `html/syntax/parsing/html5lib_url.html`, every `.dat` file except
  `scripted_*.dat`. Their expected trees need no script to run, so the flint_html crate's data runner
  (`//tests/html5lib:html5lib_test`) parses each one with the scripting flag on and compares the tree with the one
  the case expects, serialized as `resources/test.js` serializes it.
- `page`: every other included case, and the `scripted_*.dat` cases. They need WPT's testharness.js in a page
  that Flint loads, with the JavaScript VM, the DOM bindings and the page worker.

### Exclusions

| Name | Contract | Cases it removes |
|---|---|---|
| `tentative` | §3 D09: conformance scope is fixed at contract baseline | Cases WPT marks tentative: behaviour the frozen standards do not specify |
| `workers` | §2 Excluded: service/shared/dedicated workers | Worker variants |
| `xml-documents` | §2: supported documents are UTF-8 HTML | XHTML, SVG and XML documents; the XML parser and serializer |
| `encodings` | F03: encoding UTF-8 only | Decoding, sniffing or inheriting other encodings |
| `document-open` | F03: document.write for active synchronous parser scripts only | `document.open`, and writes into a document with no active parser, including the `html5lib_write` wrappers |
| `cross-origin-documents` | §2 Excluded; F14: no cross-origin frame embedding | Documents of another origin. `declarative-shadow-dom-opt-in.html` is out with them: one of its 119 subtests waits for a message of a frame whose sandbox gives it an origin of its own, until the time of the page is up, which takes the page with it. Of the others 114 hold, and four write into a document with no active parser |
| `window-open` | F07: APIs outside profile absent | Cases that open another window, by `window.open` or a link or form with `target=_blank`, and need more of it than flint has; the page gate runs the others, which are `hosted`, with a host that shows their windows ([below](#cases-that-open-a-window)) |
| `range` | F04, F07: APIs outside profile absent | Range, StaticRange, Selection |
| `shadow-dom` | the same | `::part()` with `part` and `exportparts`, `:host-context()`, `:has-slotted` |
| `custom-elements` | the same | Scoped registries and the ARIA members of ElementInternals |
| `members-outside-profile` | F04, F07: APIs outside profile absent | The reactions to members that the profile leaves out: attributes that reflect a number, the URL of an `embed`, ARIA, `contentEditable`, `draggable`, `popover`, `outerText`, `-webkit-filter`, and of a document `anchors`, `all`, `embeds` and `plugins`; `show()` of a dialog, `list` of an input, `form` of an `object`, `appendHTMLUnsafe`, `prependHTMLUnsafe` and `CSS.highlights`; and the groups of `details` that a `name` makes |
| `file-reading` | F07: Blob and FileReader | One subtest that makes a `File` |
| `user-agent-widgets` | F12: the profile is finite | `ElementInternals-reportValidity-bubble.html`, which compares pictures of the message at a control that is not valid: Flint draws it for a user who sees the page live, and in no screenshot |
| `xpath-xslt` | the same | XPath and XSLT |
| `domparser-xmlserializer` | the same | XMLSerializer |
| `sanitizer` | the same | The Sanitizer API and the safe HTML methods that sanitize |
| `streams` | the same | `streamHTML` and its kin, which return a WritableStream |
| `trusted-types` | F04, F07, F08 | Trusted Types |
| `input-events-outside-profile` | F12: keyboard/pointer/mouse/wheel/clipboard/input/change/submit events | Touch, composition, drag and device events, the `mousewheel` of old, and `setPointerCapture` |
| `layout-outside-profile` | F07, F10 | CSS scroll snapping, VisualViewport |
| `contradicts-frozen-standard` | §3 D09: standards frozen in deps.lock specify behaviour | Cases, each named by a `contradicts_frozen` rule, and subtests whose expectation a frozen standard's normative text contradicts: below |
| `either-outcome` | §14: correcting objectively erroneous inclusion | `Node-appendChild-script-and-default-style-meta-from-fragment.html`: an alternate style sheet blocks no script, so the standard does not say whether it has loaded when the case looks. `Document-parseHTMLUnsafe-url.html`, `-url-base.html`, `-url-pushstate.html` and `-url-base-pushstate.html`: a frame's `onload` calls what a script further down the page makes, and the standard does not say which of the two loads first |
| `over-budget` | §11: 10 million steps a task; DOM depth 256; 100,000 live DOM nodes; JS heap 128 MiB | The six `NodeList-static-length-getter-tampered` cases: 50 calls of 50,000 rounds in one task, over up to 51 entries. `many-slots-crash.html` and `build-deep-detached-shadow-then-append-text.html`, which nest hosts without end or 999 deep: the page ends with RESOURCE_LIMIT, as `ElementInternals-target-element-is-held-strongly.html` does, whose 100,000 hosts with their roots are twice the live nodes that a page may have. `declarative/gethtml.html`: its 6,908 subtests hold, in some four seconds, but testharness.js has not written them down when the time of the page is up. `template-owner-document.html`, which has 114 frames open at once: a window of a frame takes about 1.4 MiB of the heap, so 85 empty ones fit into its 128 MiB, and more with `limits.heapMiB` |
| `web-animations` | the same | `Element.animate` and `getAnimations`, also as WPT's helper for scrolling uses them |
| `image-maps` | §9: the profile is finite, and names no image map | `moveBefore-image-map.html` |
| `pointer-events-extended` | F07: APIs outside profile absent | By subtest: coalesced and predicted events, and `pointerrawupdate` |
| `printing` | §2 Excluded: printing | Print reftests |
| `recorded-choice` | §3 D09 | `wheel-event-related-target.html`, which expects a wheel event to name the element under the pointer as its related target, as Pointer Events say. DOM's "dispatch" ends an event at the host where its related target is its target too: no `wheel` in a shadow tree would leave that, and a page could not hear or cancel it. Flint has null there, as browsers do |
| `navigation-api` | F07: APIs outside profile absent | `window.navigation` |
| `resource-timing` | F06: performance.now with its marks, measures, navigation entry and observers | The entries of resources |
| `pseudo-elements-in-script` | F07: APIs outside profile absent | `Event.pseudoTarget`, a CSSPseudoElement |
| `top-layer` | F07, F12: APIs outside profile absent | Modal dialogs, popovers, fullscreen |
| `editing` | F12: inputs, textarea, select | Elements that are `contenteditable` |
| `forms-outside-profile` | F12's list of input types | An input of the type `date`, and a subtest about `output` |
| `values-outside-profile`, by subtest: `-webkit-right` | F10; CSS Text 3 #text-align-property | `/css/css-align/blocks/justify-self-text-align-2.html` sets aside its block of `justify-self: normal`, which `text-align: -webkit-right` is to move: no frozen standard has the value, so the declaration is invalid |
| `values-outside-profile`, by subtest: ruby | F10 | `/css/css-align/blocks/align-content-block-display-coverage.html` sets aside `display: ruby-text`, a value that Flint does not have |
| `values-outside-profile`, by subtest: `fit-content()` | F10: calc/min/max/clamp | `/css/css-tables/fixed-layout-2.html` sets aside its table of `width: fit-content(0)`, a function of CSS Sizing 4 |
| `range`, by id | F07: APIs outside profile absent | Four cases of `css-text/` that read what is shown by `getSelection().toString()` or `document.createRange()` alone: `/css/css-text/text-transform/math/text-transform-math-auto-003.html`, `text-transform-full-size-kana-009.html`, `text-transform-upperlower-107.html` and `/css/css-text/white-space/trailing-space-before-block-in-inline-001.html` |
| `forms-outside-profile`, by id | F12's list of controls; F07 | `/css/css-sizing/fieldset-intrinsic-size-percent.html`, whose every subtest sizes a `fieldset` around a picture that it awaits by `HTMLImageElement.decode()`; `/css/css-sizing/range-percent-intrinsic-size-1.html` and `range-percent-intrinsic-size-2a.html`, an `input` of the type `range` |
| `embedded-objects` | F14's frames | `/css/css-sizing/aspect-ratio/replaced-element-019.html`: a picture in an `embed` element |
| `values-outside-profile`, units of a canvas's font | F10: px/em/rem/vw/vh units | `/html/canvas/element/2d.text-root-font-relative-units.html` sets aside its subtests of `rex`, `rch`, `rcap` and `ric` |
| `properties-outside-profile`, element() | F11: backgrounds with images/linear gradients | `/css/css-images/idlharness.html` sets aside its subtest of `CSS.elementSources`, the map that CSS Images 4's `element()` reads |
| `properties-outside-profile`, `font-variant` | F10, F11 | The ligatures, numeric, East Asian, alternates and position values of `font-variant`, whose longhands the table of properties leaves out: `font-variant-serialization.html` and `font-shorthand-variant.html` of `css-fonts/parsing/` leave, and `font-variant-valid.html` sets aside its 39 subtests of them |
| `properties-outside-profile` and `contradicts-frozen-standard`, by subtest | F10, F11; CSS Fonts 4, #font-face-src-parsing: "If there are no supported entries [...] a parse error" | `/css/css-fonts/parsing/font-face-src-tech.html` sets aside 6 subtests of `tech()` with color fonts or palettes, which are outside the profile, and one of `variations-avarv2`, which the frozen grammar does not have |
| `at-rules-outside-profile`, `properties-outside-profile` and `contradicts-frozen-standard`, by subtest | F09's at-rules; F10, F11; CSS Fonts 4, #om-fontface | `/css/css-fonts/idlharness.html` sets aside 51 subtests: 35 of the rules `@font-feature-values` and `@font-palette-values` and their interfaces; 6 of `font-variation-settings`, `font-named-instance` and `font-language-override` as descriptors, which the table of properties below leaves out; and 10 of `font-size` and the four super- and subscript overrides, which the frozen CSSFontFaceDescriptors does not have |
| `at-rules-outside-profile`, by subtest | F09's at-rules; F07: APIs outside profile absent | Four cases of `attr()`, of which a part rests on a registered custom property: `/css/css-values/attr-all-types.html` and `attr-css-wide-keywords.html` set aside five subtests that expect the initial value of an `@property` rule, and `attr-security.html` and `attr-cycle.html` end where they call `CSS.registerProperty()` (`ends_in`), after the subtests that they require. What the first asks after that, `style_test`'s part `routes` asks of Flint |
| `values-outside-profile`, by subtest | F10, F11 | Keywords of later levels, or that the frozen level itself leaves out, set aside in 15 cases: `x-start` to `y-end` in `background-position-x` and `-y`; `border-area` in `background`; `spelling-error` and `grammar-error` in `text-decoration-line`; `keep-hangul`, `manual` and `auto-phrase` in `word-break` (CSS Text 4); two keywords at once in `object-fit`; `run-in`, `ruby`, `math` and `grid-lanes` in `display`; and the values of CSS Inline 3 in `vertical-align`: `first` and `last`, more baselines, and a baseline beside a shift |
| `properties-outside-profile`, by subtest | F10: 2D transforms; F11: no 3D filters/compositing requirement | In ten cases of `css-transforms/` the subtests of 3D are set aside: a `rotate` about an axis, a third value of `scale` or `translate` that leaves the plane, `rotateX()`, `rotateY()`, `scale3d()`, `matrix3d()`, `translateZ()` and `perspective()`, and the properties of 3D |
| interfaces, by id | F07: APIs outside profile absent; §2 Excluded: accessibility platform bridges | Five cases that a script's call puts out: `canvas-outside-profile` (`getContextAttributes`), `typed-om` (`computedStyleMap`), `resource-timing` (`performance.getEntriesByType`), `range` (`createRange`) and `test-harness-actions` (an element's computed role) |
| `svg-outside-profile`, by id | F11: SVG basic shapes, path, fill and stroke; F07: APIs outside profile absent | 31 cases of `svg/path/`, each of whose subtests asks one of SVG's path interfaces: `getTotalLength`, `getPointAtLength`, `getPathData`, `setPathData` or `getPathSegmentAtLength` |
| `svg-outside-profile`, markers | F11: SVG basic shapes, path, fill and stroke; F07 | `/svg/painting/scripted/SVGMarkerElement-orientType-synchronization.html`, whose every subtest asks a marker element through `SVGMarkerElement` |
| `svg-outside-profile`, by script | F11: SVG basic shapes, path, fill and stroke; F07 | `/svg/painting/scripted/marker-element-added.html`, whose script makes a `marker` element, and `/css/css-transforms/css-transforms-transformlist.html`, whose script reads `SVGGraphicsElement.transform.baseVal` |
| `svg-outside-profile`, in a URL | F11: SVG basic shapes in an SVG file that an `img` shows; F09 | `/html/canvas/element/manual/drawing-images-to-the-canvas/drawimage_svg_image_view_fragment.html`: its pictures take their part from `svgView()` in the URL's fragment, or a color from link parameters, and all of them give a `fill` as `env()`, which F09 does not name |
| `javascript-urls` | F14: no javascript: top-level navigation | A link of the page to a `javascript:` URL |
| `embedded-objects` | F14's frames | The obsolete `frame` element, which shows no document |
| `media-elements` | §2 Excluded: audio/video playback | `audio`, `video` and `track` |
| `svg-outside-profile` | F11: SVG basic shapes | `relList` of the `a` element of SVG and of MathML |
| `selectors-outside-profile` | F09's list of selectors | `:lang()`, `:invalid`, `::first-line`, `::first-letter` |
| `at-rules-outside-profile` | F09's list of features | @container |
| `properties-outside-profile` | F10, F11 | `content-visibility`; `reading-flow` and `reading-order`, 27 cases of `shadow-dom/focus-navigation/` |
| `test-harness-actions` | §2 Excluded: accessibility platform bridges | A case or a subtest that asks its driver for an element's computed role |

The cases and subtests that `contradicts-frozen-standard` takes out:

| Case | Frozen text | What the case expects | What the standard gives |
|---|---|---|---|
| `/dom/events/Event-dispatch-throwing-multiple-globals.html` and `/custom-elements/upgrading/upgrade-custom-element-error-event.html` | DOM, "inner invoke": "If listenerGlobal is a Window object, then set listenerGlobal's current event to currentEvent" | `window.event` to be the event still, after an `await`, when its listeners have returned | undefined |
| `/dom/nodes/Document-insertion-mutated-in-unload.https.html`, `ParentNode-replaceChildren-mutated-in-unload.https.html` and `crashtests/multiple-append-mutated-in-unload.https.html` beside it | HTML, "The iframe element": the removing steps "destroy a child navigable", and "This happens without any unload events firing (the element's content document is destroyed, not unloaded)" | the `unload` event of an iframe's document as script removes the iframe | no event |
| `/dom/nodes/insertion-removing-steps/script-does-not-run-on-child-removal.window.html` | HTML, "The script element": the children changed steps "Run the script HTML element post-connection steps", whatever changed; DOM, "remove", runs them | a script that has not run yet not to run when a child of it is removed | it runs |
| `/dom/events/Event-dispatch-single-activation-behavior.html`, 8 subtests | HTML, "Form submission algorithm": `submit` is fired with bubbles true, and `reset` too | only the inner form of two that submit, or two that reset, to hear the event | it bubbles to the form around |
| `/dom/nodes/ParentNode-querySelector-escapes.html`, 2 subtests | CSS Syntax 3, "non-ASCII ident code point", names the code points: U+00A0 and U+2003 are not among them | `#` and one of the two to be a selector | it is none |
| `/dom/nodes/ParentNode-querySelector-All.html`, `:empty` | Selectors 4, "The :empty pseudo-class": an element with white space alone is empty | such an element not to match | it matches |
| `/dom/nodes/moveBefore/relevant-mutations.html`, 1 subtest | HTML, "The img element", the moving steps: "If movedNode is subtreeRoot and oldAncestor is a picture element, then count this as a relevant mutation for movedNode" | an `img` that `moveBefore()` takes from the `body` into a `picture` to load again | nothing: the element that it left is no `picture`. Flint passed this before an `img` kept its two requests |
| `/dom/nodes/moveBefore/select-option-optgroup.html`, 1 subtest | HTML, "The select element", the selectedness setting algorithm keeps the last selected option | the first of two that are selected to stay so | the last does |
| `/dom/nodes/processing-instruction-attributes.html`, 96 subtests | DOM, `setAttribute`: "If name is not a valid attribute local name, then throw an InvalidCharacterError". It asks nothing of the value | an error for a value with a control character, and for names such as `$`, `-` or `0` | those are valid names, and any value is taken |
| that case's two of U+0000, and three of `/html/syntax/parsing/processing-instruction-parsing.html` | HTML, "Processing instruction data state": "Anything else: Append the current input character to the current processing instruction token's data" | U+FFFD in the place of U+0000 | U+0000 |
| `/dom/events/relatedTarget.window.html`, 3 subtests | DOM, "dispatch": the targets are set and cleared only "If target is not relatedTarget or target is event's relatedTarget", and cleared where one of them "is a node whose root is a shadow root" | the event to have its target, or to have lost its related one, after a dispatch to the host of its related target; and a click to have lost both before the checkbox hears `input`, though the host is in no shadow tree | the event is left as it was; a related target that is a host outside stays |
| `/shadow-dom/MouseEvent-prototype-offsetX-offsetY.html`, 2 subtests | CSSOM View, `offsetX`: "relative to the origin of the padding edge of the target node" | the distance from the block around a target that is inline | that from the target's own edge |
| `/shadow-dom/imperative-slot-api-cross-shadow-root.html`, 1 subtest | DOM, "find slottables": none of another host's children; "signal a slot change" where what is assigned differs | `slotchange` at a slot that was given the child of another host | nothing was assigned to it, and it hears nothing |

## WPT: CSS parsing, selectors and cascade

Scope: `css/css-cascade/`, `css/css-conditional/`, `css/css-syntax/`, `css/css-variables/`, `css/cssom/`,
`css/css-shadow/`, the cases of `matchMedia` and MediaQueryList of `css/cssom-view/`, `css/mediaqueries/` and `css/selectors/` (F09: the syntax, selectors, the cascade and its layers, custom
properties, @import, @media, @supports, CSSOM style and getComputedStyle).

### Where a case runs

- `css-values`: the pages that are only literal calls of WPT's CSS parsing and computed-value helpers. The flint_css crate's
  data runner (`//tests/wpt_css:wpt_css_test`) makes each call's subtest and checks it as the helper checks it:
  a selector through querySelector, insertRule, selectorText, deleteRule and `CSS.supports(selector(...))`; a value
  through a declaration block's setter and `getPropertyValue`; a rule through insertRule and `cssText`; a computed
  value through `getComputedStyle` on the page's `#target`. Each check includes the helper's round trip.
- `text`, `layout`, `paint`: the reftests and crashtests that `flow` would take but whose pages use a
  feature another area owns, as for layout-paint.json below (web fonts; flex and grid; images, canvas, SVG,
  rounded corners, shadows, gradients, CSS animations and transitions).
- `flow`: the other reftests and crashtests none of whose pages has a script, an iframe, a plugin or a form
  control. Their pixels are compared with their references', which needs the display list, the raster core and
  block and inline layout.
- `page`: every other included case. They need WPT's testharness.js, a script, an iframe, a plugin or a form
  control in a page that Flint loads, with the JavaScript VM, the bindings, the controls and the page
  worker.

### Exclusions

| Name | Contract | Cases it removes |
|---|---|---|
| `tentative` | §3 D09: conformance scope is fixed at contract baseline | Cases WPT marks tentative |
| `not-automated` | §14: suite-native harnesses | Manual and visual tests, which WPT's runner does not run |
| `xml-documents` | §2: supported documents are UTF-8 HTML | XHTML, SVG and XML documents, cases compared with one, and the old `css3-modsel` XML tests |
| `encodings` | F03: encoding UTF-8 only | Pages and style sheets in other encodings (`css-syntax/charset/`) |
| `printing` | §2 Excluded: printing | Print reftests, @page and its descriptors |
| `image-formats` | §2: "PNG and JPEG resources, SVG files shown by `img` or as a mask within F11's shapes [...] are rendered" | SVG files shown as an image of CSS: 4 cases, each with a background beside its `img`, which Flint does not draw |
| `svg-outside-profile` | §9 F11: SVG basic shapes, path, fill and stroke in HTML | Cases whose pages use SVG beyond F11: text, tspan, textPath, marker, foreignObject, filter or filter primitive (`fe…`) elements inside an svg element |
| `vertical-writing` | §2: vertical writing excluded | Vertical and orthogonal writing modes |
| `shadow-dom` | F04, F07, F09: APIs outside profile absent | `::part()` with `part` and `exportparts`, `:host-context()`, `:has-slotted` |
| `custom-elements` | the same | Scoped registries |
| `selectors-outside-profile` | F09's list of selectors | Pseudo-classes and pseudo-elements that F09 does not name |
| `media-features-outside-profile` | F09: @media width/height/orientation/prefers-color-scheme | Other media features, in `@media` and `matchMedia` |
| `at-rules-outside-profile` | F09's list of features | @container, @scope, @property, @counter-style, @font-feature-values, @custom-media, @starting-style, @view-transition, @position-try, @function |
| `css-nesting` | F09's list of features | CSS Nesting: nested style rules, `&`, nested declarations, and conditional or layer rules inside a style rule |
| `properties-outside-profile` | F09, F10, F11: unsupported declarations follow fallback | Properties no F10 or F11 feature uses (filters, multi-column, ruby, 3D, text emphasis and the like), and `css-conditional/at-supports-font-tech-001`, which takes `font-tech(color-COLRv0)` as supported: color fonts are outside the profile, so the helper renders no COLR glyphs and the condition is rightly false |
| `values-outside-profile` | F10: px/em/rem/vw/vh units, calc/min/max/clamp | Values the flint_css crate does not parse: `calc-size()` and units it does not hold (cap, ic, rcap, ric, rex, rch, the small, large, dynamic and logical viewport units, container query units, frequencies) |
| `typed-om` | F07, F09: APIs outside profile absent | The CSS Typed OM |
| `web-animations` | F07: APIs outside profile absent | The Web Animations API |
| `cssom-view` | the same | CSSOM View: caretPositionFromPoint, element geometry |
| `top-layer` | F07, F12: APIs outside profile absent | Modal dialogs, popovers, fullscreen |
| `media-elements` | §2 Excluded: audio/video playback | Audio and video |
| `workers` | §2 Excluded: service/shared/dedicated workers | Workers |
| `cross-origin-documents` | §2 Excluded; F14 | Documents and style sheets of another origin |
| `superseded-by-standards` | §3 D09: standards frozen in deps.lock specify behaviour | Cases a frozen standard contradicts, each named by a `superseded` rule; css.json has none |
| `reference-cannot-match` | §14: suite-native harnesses, expected outputs unmodified | Reftests whose linked reference cannot match them, each named by an `unmatchable` rule; css.json has none |
| `contradicts-frozen-standard` | §3 D09: standards frozen in deps.lock specify behaviour | Cases, each named by a `contradicts_frozen` rule, and subtests whose expectation a frozen standard's normative text contradicts: below |
| `default-font-metrics` | §2, §5: bundled sans/serif/monospace fonts | `css-variables/vars-font-shorthand-001`, which passes only with a default serif whose 16px space is a whole pixel (Times New Roman's 0.25 em): Noto Serif's 0.2598 em space puts its inline-blocks at fractional x, where each snapped background shows a column of red beside the antialiased edge of the glyph covering it; and one subtest of `variable-presentation-attribute`, which expects the default font to be called Times New Roman |
| `document-open` | F03: document.write for active synchronous parser scripts only | Writes into a document that no parser reads |
| `font-loading` | the same | `document.fonts` |
| `layout-outside-profile` | F10 | A `meta` element of the name `viewport` |
| `over-budget` | §11: 100,000 CSS rules; DOM depth 256 | `css-cascade/tons-of-declarations-crash`, which makes 131,072 rules, and two cases of `css-shadow/` that nest 200 hosts, each two levels deep; the page ends with RESOURCE_LIMIT |
| `resource-timing` | F06 | One subtest of `cssom/CSSStyleSheet-constructable.html` that looks for the entry of a style sheet |

The cases and subtests that `contradicts-frozen-standard` takes out:

| Case | Frozen text | What the case expects | What the standard gives |
|---|---|---|---|
| `/css/cssom/HTMLLinkElement-load-event.html` | HTML, "Fetching and processing a resource from a link element", which goes in parallel; Fetch, "scheme fetch", for a `data:` URL too | the sheet of a link that a script writes in `document.styleSheets` as soon as `document.write` returns | the sheet comes in a task of its own, after that script |
| `/css/cssom/getComputedStyle-realm.html` | CSSOM: "[NewObject] CSSStyleProperties getComputedStyle(...)" | `CSSStyleDeclaration.prototype` as the prototype of a computed style | `CSSStyleProperties.prototype` |
| `/css/css-syntax/non-ascii-codepoints.html`, the error in which it ends | ECMA-262: `[a, b][c, d]`, with no semicolon between, reads a property | no error of its own script. Its 15 subtests pass | a TypeError |
| `/css/cssom/css-style-attr-decl-block.html`, 1 subtest | CSS Values 4, "style resource base URL": the "relevant settings object's API base URL" | a style attribute's `url()` to keep the base URL it was set under | the new base URL |
| `/css/cssom/cssstyledeclaration-csstext.html`, 1 subtest | CSSOM, "serialize a CSS declaration block": a declaration between counts if it has "a different mapping logic"; CSS Logical 1 has two, flow-relative and physical | `margin-block` between two of `margin-inline` to keep them apart | both are flow-relative |
| `/css/cssom/getComputedStyle-insets-sticky.html`, 72 subtests | CSS Positioned Layout 3: "For sticky positioned boxes, the inset is instead relative to the relevant scrollport's size" | percentages of the containing block | percentages of the scrollport |
| `/css/cssom-view/MediaQueryList-addListener-handleEvent.html`, 2 subtests | Web IDL, "call a user object's operation": the realm is the callback object's, and what is thrown for one without the operation is of it | a TypeError of the frame whose list fires the event | one of the page that made the listener |
| `/css/selectors/parsing/parse-is-where.html`, `:is(,,,)` and `:where(,,,)` | Selectors 4, forgiving selector lists: "Remove all failure items from selector list" | the commas serialized | nothing is left between the brackets |
| `/css/css-variables/variable-reference-name-substitution-attr-taint.html`, 1 subtest | CSS Images 4, "Serialization": "omitting components when possible without changing the meaning"; 1x is the default | `1dppx` in an `image-set()` | none |
| `/css/css-variables/variable-presentation-attribute.html`, `fill`, `stroke`, `stop-color` and `pointer-events` | CSS Color 4 serializes a color that is computed as `rgb()`; SVG 2: `stroke` is `none` and `stop-color` black at first, `pointer-events` is `auto` | `black`, nothing, nothing and `visiblePainted` | `rgb(0, 0, 0)`, `none`, `rgb(0, 0, 0)` and `auto` |
| `/css/selectors/scope-selector.html`, 2 subtests | Selectors 4, "virtual scoping root": "`df.querySelectorAll(":scope > .foo")` matches all the .foo elements that are "top-level" in the document fragment" | `:scope > div` to find nothing below a shadow root or a fragment | it finds what is right below |

The profile's selectors are those F09 names: type, class, id, attribute, the combinators, `:is`, `:not`, `:where`,
`:has`, the tree-structural pseudo-classes of Selectors 4 §14 (`:root`, `:empty`, `:first-child`, `:nth-child` with
`of S` and the rest), `:hover`, `:focus`, `:disabled` and `:checked`, with `:scope`, which F04's `querySelector` and
`closest` scope by. Its at-rules are `@import`, `@layer`, `@media`, `@supports` and `@namespace`, with `@font-face`
for §2's WOFF2 fonts and `@keyframes` for §9's CSS animations. CSS Cascade 5 (with `revert-rule`) is the cascade;
`@scope`, from CSS Cascade 6, is not in it.

## WPT: layout and rendering

Scope: the folders of WPT's CSS tests for F10's layout and F11's rendering, and SVG and Canvas 2D in HTML:
`css/CSS2/`, `css/css-align/`, `css/css-animations/` and `css/css-transitions/` (§9's animations and transitions),
`css/css-backgrounds/`, `css/css-box/`, `css/css-color/`, `css/css-display/`,
`css/css-flexbox/`, `css/css-fonts/`, `css/css-grid/`, `css/css-images/`, `css/css-inline/`, `css/css-masking/`
(masks), `css/css-overflow/`, `css/css-position/`, `css/css-sizing/`, `css/css-tables/`,
`css/css-text/`, `css/css-text-decor/`, `css/css-transforms/`, the `box-sizing` cases of `css/css-ui/`,
`css/css-values/`, `css/css-writing-modes/` (its horizontal cases: direction and bidi), `html/canvas/element/`,
`svg/painting/`, `svg/path/` and `svg/shapes/`.

Flint's scrollbars are overlay scrollbars, which CSS Overflow 3 lets a user agent choose: a scroll container keeps
no scrollbar gutter, so scrollbars take no layout space, and captures draw none.

### Where a case runs

Rendering has four areas, and a case runs at the area its folder belongs to, unless its
pages use a feature another area owns. Each takes the reftests and crashtests none of whose pages has a script, an
event handler attribute (`on…=` in a tag), an iframe, a plugin or a form control: a reftest's pixels are compared with its references', both rendered by Flint,
and a crashtest passes when its page loads and renders without failing.

Ahead of `flow`, three gates with `with` patterns route a case of a flow folder whose pages use a feature
another area owns: web fonts (an `@font-face` rule, or a font sheet of `/fonts/` other than Ahem's) to
`text`; a flex or grid container to `layout`; images, canvas, SVG, rounded corners, shadows, gradients,
CSS animations and transitions to `paint`.
Twenty-two more, each by its id, go to the area whose feature decides them, since their own layout or paint is exact:

| Case | Gate | Feature it needs |
|---|---|---|
| `/css/CSS2/borders/border-conflict-style-107.html` | `paint` | Border joins: two sides of one colour meeting at a corner join without a seam |
| `/css/CSS2/normal-flow/intrinsic-size-with-negative-margins.html` | `paint` | Border joins, as above |
| `/css/CSS2/stacking-context/root-element-creates-stacking-context.html` | `paint` | Border joins, as above |
| `/css/CSS2/lists/list-style-image-007.html` | `paint` | List marker images: one that does not load leaves the `list-style-type` marker |
| `/css/css-inline/empty-span-size-002.html` | `paint` | Outline painting: an outline edge at a fractional position snaps to device pixels as border edges do |
| `/css/CSS2/positioning/auto-position-rtl-child-viewport-scrollbar.html` | `layout` | Overflow and scrolling: the viewport's classic scrollbars narrow the containing block |
| `/css/css-sizing/stretch/positioned-non-replaced-1.html` | `layout` | Stretch sizing: an absolutely positioned box's `width` and `height: stretch` |
| `/css/css-text/white-space/white-space-intrinsic-size-024.html` | `layout` | Replaced elements: an `img` with no `src`, which represents nothing, has a natural size of 0×0 |
| `/css/css-text/white-space/white-space-intrinsic-size-025.html` | `layout` | The same |
| `/css/css-text/white-space/eol-spaces-bidi-004.html` | `paint` | Backgrounds: linear-gradient layers with sizes and positions draw its green cover and its reference |
| `/css/css-text/line-breaking/line-breaking-030.html` | `paint` | Images: an `img` loaded and drawn covers the case's red |
| `/css/css-text/line-breaking/line-breaking-031.html` | `paint` | The same |
| `/css/css-text/line-breaking/line-breaking-032.html` | `paint` | The same |
| `/css/css-text/line-breaking/line-breaking-replaced-002.html` | `paint` | The same |
| `/css/css-text/line-breaking/line-breaking-replaced-003.html` | `paint` | The same |
| `/css/CSS2/visudet/line-height-201.html` | `paint` | Images: a background image paints the green over its red |
| `/css/css-sizing/stretch/positioned-replaced-1.html`, `-2.html`, `-3.html` | `layout` | Stretch sizing: an absolutely positioned canvas's `width` and `height: stretch` |
| `/css/css-sizing/abspos-stretch-indefinite-cb.html` | `layout` | Stretch sizing: `height: stretch` against an absolutely positioned containing block of indefinite height falls back to the content size |
| `/css/css-backgrounds/background-attachment-fixed-inside-transform-1.html` | `layout` | Transforms: a fixed background inside a rotated box is fixed to it and drawn through its transform |
| `/css/css-backgrounds/background-rounded-image-clip-002.html` | `layout` | Transforms: a rounded image background drawn inside a scaled box |

`flow` then holds only the cases its own features decide. The flex and grid gate, ahead of the `text` and
`paint` gates, covers the text and paint folders too: a case of `css-text`, `css-text-decor`, `css-fonts`,
`css-writing-modes`, `css-backgrounds`, `css-images`, `css-color` or `svg` whose pages lay out a flex or grid
container runs at `layout`, which lands on a tree that has its layout and the text and paint features.

| Gate | Folders | What it needs |
|---|---|---|
| `text` | `css-fonts`, `css-text`, `css-text-decor`, `css-writing-modes` | The codec and font helper, fonts, shaping, bidi, line breaking and text decoration |
| `flow` | `CSS2`, `css-box`, `css-display`, `css-inline`, `css-sizing`, `css-tables`, `css-values`, `css-ui` | The display list and raster core; block and inline flow, floats, tables, sizing, values and the box model |
| `layout` | `css-flexbox`, `css-grid`, `css-position`, `css-overflow`, `css-transforms`, `css-align`, `css-masking/clip` | Flex, grid, positioning, overflow and scrolling, 2D transforms, alignment and clipping |
| `paint` | `css-backgrounds`, `css-images`, `css-color`, `css-masking`, `svg` | Backgrounds, borders, shadows, gradients, images, masks, color and opacity, and SVG in HTML |
| `page` | any | Every other included case: a page with a script, testharness.js, an iframe, a plugin or a form control, which needs the JavaScript VM, the bindings, the controls and the page worker. Every Canvas 2D case is one: a canvas is drawn by script. |

css.json's reftests and crashtests with no script run at `flow`, routed the same way: they check the cascade
with block boxes and text.

### Exclusions

The exclusions are css.json's, with the same contract text and the same `content` rules (selectors, media features, at-rules, nesting and the other features outside F09), applied to these folders.

| Name | Contract | Cases it removes |
|---|---|---|
| `tentative` | §3 D09: conformance scope is fixed at contract baseline | Cases WPT marks tentative |
| `not-automated` | §14: suite-native harnesses | Manual and visual tests, which WPT's runner does not run |
| `xml-documents` | §2: supported documents are UTF-8 HTML | XHTML, SVG and XML documents, and cases compared with one: most of `CSS2/`, which is XHTML, and the cases whose reference is `css/reference/ref-filled-green-100px-square.xht` or another XHTML page |
| `printing` | §2 Excluded: printing | Print reftests, @page and its descriptors |
| `image-formats` | §2: "PNG and JPEG resources, SVG files shown by `img` or as a mask within F11's shapes [...] are rendered" | GIF, WebP, AVIF, BMP and ICO images, and SVG files shown another way than by an `img` or a mask: as another image of CSS, such as a background or a border image, on the case's page or its reference's, or by `object`, `embed` or `iframe`. `css-sizing/svg-intrinsic-size-zero-img-and-object.html` is out whole: its subtests run in turn, and each `img` waits for the load event of an `object` that shows an SVG file; `tests/page/images_test.py` has the seven sizes that it wants of an `img`. The cases of `mask-composite` and `mask-mode` in `css-masking/` are among them: their references draw what they want with such backgrounds, and Flint's own goldens have both properties. A case that shows an SVG file by an `img` or a mask alone is in the profile (the rule passes over the declarations of `mask` and `mask-image`, its `apart`), and so is one that draws such an `img` on a canvas |
| `svg-outside-profile` | §9 F11: SVG basic shapes, path, fill and stroke in HTML | Cases whose pages use SVG beyond F11: text, tspan, textPath, marker, foreignObject, image, use, symbol, filter or filter primitive (`fe…`) elements inside an svg element |
| `svg-outside-profile`, masks | F11: masks of an element's box by images and gradients; no `<mask>` element | Cases that refer to a `<mask>` element, of the page or of a file (a `source` rule); four that mask an SVG element's own shape, `css-masking/mask-image/mask-clip-2.html`, `mask-clip-4.html`, `mask-origin-3.html` and `mask-position-8.html`; and `css-masking/idlharness.html`, whose interfaces are `SVGMaskElement` and `SVGClipPathElement` |
| `properties-outside-profile`, in `css-masking/` | F11 | Seven cases of the `clip` and `clip-rule` properties by script, and by subtest the other properties in `inheritance.sub.html`, and `mask-border`'s longhands in `parsing/mask-shorthand.html` and `mask-valid.sub.html` |
| `recorded-choice` | §3 D09: standards frozen in deps.lock specify behaviour | Cases that expect a behaviour a frozen standard leaves to the user agent, where Flint chose another (below) |
| `non-standard-metadata` | §3 D09: standards frozen in deps.lock specify behaviour | Cases that expect an image's layout metadata read from where no standard puts it (below) |
| `platform-fonts` | §2, §5: bundled sans/serif/monospace fonts | Cases that name a platform's installed fonts by family in quotes (`'ui-serif'`, `'ui-monospace'`, Apple's `AppleSystemUI` names), and one that needs the faces of WPT's CSSTest families installed (`font-weight-matching-installed-fonts`): with only the bundled Noto fonts and a page's own, such a name falls back to the default font, as CSS Fonts 4 says, so their results depend on a platform Flint is not (css-fonts' standard-font-family cases) |
| `platform-fonts`, by id | §2, §5: bundled sans/serif/monospace fonts | `/css/css-sizing/form-control-in-inline-content-intrinsic-size-001.html`, whose script measures text in Ahem as the page is parsed, before the page's own Ahem can have come, and so takes an installed one. With Ahem loaded its nine controls are as wide as it expects |
| `platform-fonts`, by subtest | The same | `/css/CSS2/visudet/inline-block-baseline-with-block-in-inline-001.html` sets aside the subtest that measures text in Ahem as the page is parsed, before the page's own can have come. With Ahem loaded it finds the 20px that it expects |
| `default-font-metrics` | §2, §5: bundled sans/serif/monospace fonts | Cases that pass only with a default font whose metrics differ from the bundled face's, each named by a `default_font_metrics` rule (below) |
| `vertical-writing` | §2: vertical writing excluded | Vertical and orthogonal writing modes, text-orientation and text-combine-upright |
| `shadow-dom` | F04, F07, F09: APIs outside profile absent | `::part()` with `part` and `exportparts`, `:host-context()`, `:has-slotted` |
| `properties-outside-profile` | F10, F11: no 3D filters/compositing requirement; unsupported declarations follow fallback | 3D transforms and perspective (with a three-value `scale` or `translate` and a `rotate` about an axis), filters, blend modes and isolation, `mask-border`, `mask-type`, `clip` and clip-path (the `clip-path` attribute of an SVG element too, a `source` rule), multi-column, ruby, scroll snapping and scroll-driven animation, anchor positioning, containment, view transitions, text emphasis and stroke, the Compatibility Standard's `-webkit-text-fill-color`, initial-letter, line-clamp, zoom, color fonts and font palettes; and any case that declares a property the flint_css crate does not support (a `declares` rule), F11's SVG fill and stroke properties excepted; and a case whose pages set font-variant-ligatures to a value other than none (a `source` rule), on which its result rests, as font-feature-resolution-001 and -002's precedence does; and text-spacing-trim-end-span-001, which rests on text-spacing-trim's initial value trimming a fullwidth closing bracket at a line's end, where Flint applies no text-spacing-trim behaviour; and anchor positioning's `anchor-center` value of `justify-self` and `align-self` (a `values` rule) |
| `values-outside-profile` | F10: px/em/rem/vw/vh units, calc/min/max/clamp; grid as explicit/implicit tracks, auto placement, minmax/fr | `calc-size()`, units the flint_css crate does not hold, and CSS Grid 2 and 3's layout keywords that F10's grid does not name and the flint_css crate does not parse: `subgrid` and `masonry` tracks and `display: grid-lanes`; and the `display` keyword `math`, which only MathML Core defines (frozen CSS Display 3's `<display-inside>` is flow, flow-root, table, flex, grid or ruby): `/css/css-display/display-math-on-non-mathml-elements.html`, `display-math-on-pseudo-elements-001.html` and `-002.html` (a `values` rule) |
| `top-layer` | F07, F12: APIs outside profile absent | Modal dialogs, popovers, fullscreen |
| `media-elements` | §2 Excluded: audio/video playback | Audio and video |
| `cross-origin-documents` | §2 Excluded; F14 | Documents of another origin |
| `superseded-by-standards` | §3 D09: standards frozen in deps.lock specify behaviour | Cases a frozen standard contradicts, each named by a `superseded` rule (below) |
| `reference-cannot-match` | §14: suite-native harnesses, expected outputs unmodified | Reftests whose linked reference cannot match them in any engine, each named by an `unmatchable` rule (below) |
| `contradicts-frozen-standard` | §3 D09: standards frozen in deps.lock specify behaviour | Cases whose expectation a frozen standard's normative text contradicts, each named by a `contradicts_frozen` rule (below) |
| `open-issue-in-frozen-standard` | §3 D09: standards frozen in deps.lock specify behaviour | Cases whose expectation rests on behaviour a frozen standard leaves open with an issue, each named by an `open_issue` rule (below) |
| `linguistic-analysis` | §3 D09: standards frozen in deps.lock specify behaviour | Cases that need a language's phrase analysis, which CSS Text 4 makes a should with `normal` as the required fallback, each named by a `linguistic_analysis` rule (below) |
| `bundled-font-coverage` | §2, §5: bundled sans/serif/monospace fonts, the bundled Noto faces, which have the letters of Latin, Greek, Cyrillic, Arabic and Hebrew | Cases that need glyphs of a script the bundled faces do not cover, whose layout rests on those glyphs' metrics: Flint draws .notdef, whose advance is not the script's. Each is named by a `bundled_font_coverage` rule with the script and the metric it assumes |
| `ua-defined` | §3 D09: standards frozen in deps.lock specify behaviour | Cases that rest on behaviour a frozen standard leaves to the user agent and expect a choice Flint does not make, each named by a `ua_defined` rule quoting the section. In ten other cases the subtests that expect the components of a legacy sRGB color rounded to integers are set aside by name: CSS Color 4 (#sRGB-precision) does not define the precision, and Flint keeps the fraction, so `hsl(120, 100%, 25%)` is `rgb(0, 127.5, 0)` |
| `canvas-outside-profile` | F11: basic Canvas 2D (rect/path/fill/stroke/text/image, save/restore, transform, imageData) | 499 cases of `html/canvas/element/` that need a member which that list does not have, each named by its id with the member (`needs`): gradients, patterns, shadows, compositing modes, filters and layers, `ImageBitmap` and `OffscreenCanvas`, `Path2D`, stroked text, `toDataURL` and `toBlob`, color spaces and types other than sRGB in bytes, image smoothing, `roundRect`, `reset` and context loss, text's spacing, kerning and language, focus rings, `drawElementImage`, and colors of the CSS Typed OM. In 11 other cases the subtests that need one are set aside |
| `canvas-outside-profile`, by its reference | F11: basic Canvas 2D | `/css/css-backgrounds/bg-color-with-gradient.html`, whose reference is drawn by `createLinearGradient()` |
| `animations-outside-profile` | §9: CSS animations and transitions accept time-based 2D transform, opacity and color interpolation | 159 cases, each named by its id, that animate another property (a custom one too), if only to have an event to count, or that add an animated value to the one under it (`animation-composition`), whatever the property. A transition of any other property changes it at once, whatever the time, also under `transition: all`, which pages meet every day: so 39 cases stay for what they ask by `test_no_interpolation` with the methods CSS Transitions and CSS Transitions with transition: all, of properties that the flint_css crate supports. Their other subtests are set aside by what they ask for: Web Animations, CSS Animations of the property, `transition-behavior: allow-discrete`, interpolation, and properties outside the profile |
| `values-outside-profile`, by script | F10: calc/min/max/clamp | Eleven more cases that give `calc-size()` or `interpolate-size` to script alone, where the `values` rule does not look, each named by its id, and three that give `fit-content()` and `stretch()` as sizes, functions of CSS Sizing 4 that F10's sizes do not name, and three that give `subgrid` tracks (CSS Grid 2), which F10's grid does not name: `css-grid/subgrid/grid-template-valid.html`, `-computed-nogrid.html` and `-computed-invalid-subgrid.html`. In five others the subtests that name `calc-size()` are set aside. In five of `css-values/viewport-units-*.html` those of the units beside vw, vh, vmin and vmax are, and in `css-values/calc-dimension-serialization-order.html` those of every unit that the flint_css crate does not hold |
| `values-outside-profile`, by function | F10: calc/min/max/clamp | 22 cases whose every subtest gives another math function: `sin()` and its kin, `exp()`, `log()`, `pow()`, `sqrt()`, `hypot()`, `round()`, `mod()`, `rem()`, `sign()`, `abs()`, `progress()` and `random()`. In 13 others the subtests that name one are set aside. Flint has `sign()` and `abs()`, with the limits that `interfaces.md` gives; the profile is no wider for it |
| `functions-outside-profile` | F09: custom properties/var | 25 cases of functions of CSS Values 5 that put a value into a declaration and that F09 does not name: `if()`, `inherit()`, `ident()`, `random-item()`, `sibling-index()` and `sibling-count()`. Flint has the last two, and the cases of them that it passes stay |
| `values-outside-profile`, modifiers of `url()` | F10; CSS Values 4 has the place for a modifier and none that is one | Three cases of `cross-origin()`, `integrity()` and `referrer-policy()` (CSS Values 5) in `css-values/urls/`; two more set the subtests of them aside |
| `values-outside-profile`, by color function | F11: solid fills, opacity | Six cases of `alpha()`, `color-layers()` and `contrast-color()`, which CSS Color 5 adds and the profile does not name |
| `values-outside-profile` and `functions-outside-profile`, in a relative color | F10: calc/min/max/clamp; F09: custom properties/var | `/css/css-color/parsing/color-computed-relative-color.html` sets aside 13 subtests of `sin()`, `asin()` and `pow()`, and one of `sibling-index()` |
| `css-nesting`, by id | F09's list of features | Three cases whose nested rules the `content` pattern does not see: `css-flexbox/align-self-baseline-with-flex-wrap.html`, `css-values/attr-revert-rule.html` and `css-display/display-contents-pseudo-click-target.html` |
| `selectors-outside-profile`, by id | F09's list of selectors | Two cases of `::first-line` and `::first-letter` that a script measures: `css-grid/grid-model/grid-item-accepts-first-line-001.html` and `-first-letter-001.html` |
| selectors and at-rules, by id | F09's lists | 9 cases that only a script gives one: `selectors-outside-profile` (`::first-letter`, `::first-line`, `::column`) and `at-rules-outside-profile` (`@container`, `@font-feature-values`, `@property`) |
| `at-rules-outside-profile`, `selectors-outside-profile` and `properties-outside-profile` of animations, by id | F09's lists; F10, F11 | In `css-animations/` and `css-transitions/`, 9 cases of `@starting-style`, one of `@container`, one of an event of `::marker`, and 8 of `animation-range`, which scroll-driven animation adds |
| `at-rules-outside-profile`, `cross-origin-documents` and `selectors-outside-profile`, by what a script or a style needs | F07: APIs outside profile absent; F14; F09's selectors | `css-animations/animation-important-001.html` calls `CSS.registerProperty()` before its first subtest; `css-transitions/transition-in-iframe-001.html` speaks by `postMessage` to a frame whose `sandbox` makes its origin opaque; `css-animations/animation-important-002.html` shows `:visited` |
| subtests of animation properties | F07; F10, F11; F09's functions; CSS Easing 1 | Set aside: the `animation` attribute of an event (`getAnimations`), `animation-timeline`, `animation-range-start` and `-end` in the shorthand, the selectors `entry` and `exit` of keyframes, `sibling-index()`, and the easing function `linear()`, which only CSS Easing 2 has |
| `vertical-writing`, by script | §2: vertical writing excluded | Two cases whose script gives every container a vertical or sideways writing mode: `css-flexbox/negative-overflow-003.html` and `-004-no-padding.html`. Of `-002` the 48 vertical containers are set aside |
| `vertical-writing`, by subtest | §2: vertical writing excluded | `/css/css-overflow/scrollable-overflow-transform-unreachable-region.html` sets aside its subtests of `writing-mode: vertical-lr` and `vertical-rl` |
| `forms-outside-profile` | F12: button, input, textarea, select/option | Two cases whose baseline is that of a legend drawn in its fieldset's border: `css-flexbox/alignment/flex-align-baseline-fieldset-001.html` and `css-grid/alignment/grid-align-baseline-fieldset-001.html`. F12 names no fieldset |
| `forms-outside-profile`, by subtest | F12's list of input types | `/css/css-color/system-color-consistency.html` sets aside the two subtests that compare ButtonFace with the background of an input of the type `color` |
| `workers` | §2 Excluded: service, shared and dedicated workers | The two pages that run in a dedicated worker (`.any.worker.html`), both of `html/canvas/element/manual/` |
| `web-animations` | F07: APIs outside profile absent | 127 cases, and the subtests by its name of others, that call `Element.animate` or `getAnimations`, or read `document.timeline`, themselves or by a helper, each named by its id with what it calls. The CSS animations and transitions of §9 are in the profile; most of these cases show one, and only wait for it through this API |
| `font-loading` | F07: APIs outside profile absent | 306 cases that wait for `document.fonts` or make a `FontFace` (CSS Font Loading), each named by its id: most only wait so before they measure a grid or text. The pages of 16 of them, `css-grid/abspos/positioned-grid-descendants-001` to `-016`, do not name it: their script `support/positioned-grid-descendants.js` waits for it before the first subtest. In one other case the subtests that make a `FontFace` are set aside |

The cases a frozen standard contradicts:

| Case | Frozen section it contradicts | The case that asserts the frozen behaviour |
|---|---|---|
| `/css/CSS2/cascade/inherit-computed-001.html` | CSS Color 4 §15.5 and §6.4: `currentcolor` computes to itself and inherits as a keyword; the case expects CSS 2.1's inheritance of the parent's resolved color | `/css/css-color/currentcolor-002.html` |

The reftests whose linked reference cannot match them, with what each renders (y from the page's top in the
800×600 viewport; the errata cases' tables start at 53.79):

| Case | Linked reference | The case renders | The reference renders |
|---|---|---|---|
| `/css/css-align/content-distribution/baseline/grid-baseline-align-001.html` | `grid-baseline-align-001-ref.html` | its own absolutely positioned copy of the result, whose fourth box (`top: 24px; bottom: 0`, no height) is 72px tall | copies whose fourth boxes are 30px tall: only the reference gives `.ref4` `height: 10px`, so its `bottom` is ignored |
| `/css/css-grid/alignment/grid-baseline-align-001.html` | `references/grid-baseline-align-001-ref.html` | its own absolutely positioned copy of the result, whose fourth box (`top: 24px; bottom: 0`, no height) is 72px tall | copies whose fourth boxes are 30px tall: only the reference gives `.ref4` `height: 10px`, so its `bottom` is ignored |
| `/css/CSS2/css21-errata/s-11-1-1b-002.html` | `s-11-1-1b-002-ref.html` | the black square at y 53.79–73.79, clipped by the table box | the black square at y 97.79–117.79: only the reference gives its table `margin-top:60px` |
| `/css/CSS2/css21-errata/s-11-1-1b-003.html` | `s-11-1-1b-001-ref.html` | nothing below y 58.79: a 5px table box, the div at y 38.79–58.79 | the black square at y 63.79–83.79, below a caption with a 10px bottom margin that the case does not have |
| `/css/CSS2/css21-errata/s-11-1-1b-004.html` | `s-11-1-1b-001-ref.html` | the same as 003, with `overflow:scroll` | the same as for 003 |
| `/css/css-tables/baseline-empty-cell-001.html` | `baseline-empty-cell-ref.html` | the empty second cell 3px wide | the second cell 7.15px wide: its `&nbsp;` keeps 4.15px of min-content, as CSS Tables 3's outer min-content width of a cell, max(min-width, min-content width), is not narrowed by its `max-width:0` |
| `/css/css-text/letter-spacing/letter-spacing-202.html` | `reference/letter-spacing-202-ref.html` | a float 60px wide: letter-spacing 1em puts 1em between the two x of its second line, a plain xx | the same float without letter-spacing, 40px wide: only a rendering that ignores letter-spacing gives it |

The cases a frozen standard's normative text contradicts:

| Case | Frozen text | The case expects | The standard gives |
|---|---|---|---|
| `/css/css-masking/mask-image/mask-clip-8.html` | CSS Masking 1 #the-mask-origin: "For elements with associated CSS layout box, the values fill-box, stroke-box and view-box compute to the initial value of mask-origin" | the mask of a box with `mask-origin: fill-box` laid out in its content box | in its border box: the initial value is `border-box` |
| `/css/css-tables/table-cell-width-0-excess-width-distribution.html` | CSS Tables 3 #gridmax: GRIDMAX "is the sum of the max-content width of all the columns plus cell spacing or borders"; #used-width-of-table: an auto table's used width "is the greater of min(GRIDMAX, the table's containing block width), the used min-width of the table" | the table filling its 656px container, enlarged by a `width: 1%` column holding 82px | 612.79px, GRIDMAX, which percentages do not enter |
| `/css/css-values/calc-width-table-fixed-1.html` | CSS Tables 3 #width-distribution-in-fixed-mode: "Columns whose size is computed as a sum of a percentage and a pixel length must be sized as if they counted as two columns, one with the pixel value, the other with the percentage value" | the fixed-mode cells of width `calc(50% + 1px)` and `calc(2 * 10% + 0.5 * 500px)` sized as `width: auto`, 394px beside the 104px cell | 251.35px and 246.64px, and 380.93px and 117.06px: a percentage column and a length column each, the excess width going in proportion to the length columns' widths |
| `/css/css-tables/fixed-layout-calc-width-001.html` | The same text; the `<wpt>` block of #distributing-width-to-columns lists this case, while #width-distribution-in-fixed-mode's text gives the two-column rule | the `<col>` of width `calc(20% + 80px)` in the 200px fixed-mode table sized as `width: auto`, its cells 100px and 100px | 120px and 80px: a 20% column and an 80px column, the auto column taking the 80px left |
| `/css/css-tables/fixed-table-layout-collapsed-border-rtl-001.html` | CSS Tables 3 #width-distribution-in-fixed-mode: "Cells ignore their border and padding size if their width is a percentage ('box-sizing' is ignored)" | the `width: 50%` cell of the 100px fixed-mode table 75px wide, its 50% with its two 12.5px collapsed half-borders, leaving the auto columns 12.5px each | 50px, 25px and 25px: the 50% column takes 50px whatever its borders, and the auto columns share the rest |
| `/css/css-tables/collapsed-border-large-rowgroup-001.html` | CSS Tables 3 #dimensioning-the-row-column-grid--step1 applies the HTML table formatting algorithm, whose processing of rows raises yheight to ycurrent+rowspan and whose ending of a row group adds rows up to yheight; #dimensioning-the-row-column-grid--step2 merges a track only if "both the said track and the previous one are spanned by the exact same set of cells"; #missing-cells-fixup fills only "table-row" boxes | its tbody's one row, B's `rowspan=2` clamped to it, so the table's 8px cyan bottom border wins under A | a second row with no row box that only B spans, so A's 4px black bottom border lies between the rows, black at x 8–31, y 40–47 where the reference is cyan |
| `/css/css-tables/table-cell-overflow-auto.html` | CSS Tables 3 #outer-min-content: "The outer min-content width of a table-cell is max('min-width', min-content width) adjusted by the cell intrinsic offsets"; CSS Sizing 4 #propdef-min-intrinsic-sizing: its initial value `legacy` handles a box's min-content contribution "as normal", a scroll container's too | as its reference draws, the first `overflow-x: auto` cell with `max-width: 100px` 100px wide inside its 100px bordered div, scrolling its 120px pink child behind a horizontal scrollbar | the cell 120px wide, its child's min-content, at x 11–131 over the div's right border and past it, with nothing to scroll and no scrollbar |
| `/css/css-align/abspos/align-self-static-position-003.html` | CSS Positioned Layout 3 #static-position-rectangle: the rectangle comes from "the formatting context the box would have participated in if it were position: static", and for a block-level box is "a zero-thickness rectangle spanning between the inline-axis sides of the box's static-position containing block and positioned at its block-start static position" | each `display: block` abspos inside an inline aligned as an inline-level box, in a zero-width rectangle at the start of the second line box: `justify-self: end` at x −50 and `center` at x −25, `align-self: end` at y 0 and `center` at y 12.5 | a block-level box's rectangle across the container's 100px, zero-thick at the first line's bottom: `end` at x 50 and `center` at x 25; with Noto Serif's 1.069 em ascent that line is 26.6px, not 25px, a font metric that lowers every static block-start position by 1.6px |
| `/css/css-align/abspos/align-self-static-position-007.html` | The same | each `display: block` abspos inside an inline aligned as an inline-level box in a zero-width rectangle: `justify-self: self-end`, and `self-start` on a right-to-left box, at x −50 | a block-level box's rectangle across the container's 100px: both at x 50 |
| `/css/css-position/sticky/position-sticky-scrollIntoView.html` | CSS Positioned Layout 3 #stickypos-scroll: for any operation targeting the scroll position of a sticky box it "must be considered to be at its offsetted position" | `scrollIntoView()` to go to where the heading would be if it were not sticky | a scroll from where the heading is seen, no farther than puts it at the top edge |
| `/css/css-position/sticky/position-sticky-overflow-padding.html`, its last subtest | CSS Positioned Layout 3 #stickypos-insets: the insets are "from the respective edges of the scrollport"; CSS Overflow 3 #scrolling: the scrollport "coincides with its padding box" | a box with `top: 0` to stick below the 20px of padding of its scroll container, at 320px | the scrollport's own edge: 300px, as far as that container scrolls |
| `/css/css-values/attr-cycle.html`, three subtests: `attr(data-foo type(*))` where data-foo is `attr(data-bar type(*))` and data-bar `attr(data-foo)`; `attr(data-foo type(*), abc)` where data-foo is `attr(data-foo`, not closed; and the same where data-foo is `attr(data-bar type(*), fallback)` and data-bar `attr(data-foo) attr(data-bar)` | CSS Values 5, "replace an attr() function", step 5: for a null syntax "return a CSS string whose value is attr value. Note: No parsing or modification of any kind is performed on the value." Only step 6 substitutes with the attribute as its context | an attr() without a type to be on a cycle, which makes the value invalid | the attributes' text as strings |
| `/css/css-text/parsing/text-align-last-computed.html`, the subtest of `match-parent` | CSS Text 3, #propdef-text-align-last: "keyword as specified, except for match-parent which computes as defined above", which is "either left or right", or the parent's own value | the computed value to be `match-parent` | `auto`, the parent's |
| `/css/css-values/getComputedStyle-calc-mixed-units-002.html`, 2 subtests | CSSOM 1, serializing a `<number>`: "rounding the value if necessary to not produce more than 6 decimals" | `calc(4em + 2.6458333cm)` to be `164px`, and `calc(5em + 26.458333mm)` `180px` | `163.999999px` and `179.999999px`. Flint, which reads a number to six decimals too, gives `163.999987px` for the first |
| `/css/css-color/parsing/color-valid-relative-color.html`, 543 subtests, and `color-valid-relative-color-opaque-alpha.html` beside it, 8 | CSS Color 5, #serial-origin-color: the origin's components "as specified (numbers serializing as numbers, percentages serializing as percentages [...]) with no clamping applied"; #serial-relative-color: "numbers and percentages serializing as numbers", the alpha "clamped" | an older form: an origin `rgb()` or `hsl()` as `rgba(51, 102, 153, 0.8)`, a percentage of a channel as one, an alpha of 5 as it is | `rgb(20% 40% 60% / 80%)`, a channel as a number, an alpha of 1 |
| `/css/css-fonts/variations/at-font-face-font-matching.html`, the subtest of `oblique 0deg` before `italic` | CSS Fonts 4, #font-style-matching, for `normal`: italic values are checked in step 2, and "If no match is found, oblique values less than 0deg are checked in descending order" is step 3; `oblique 0deg` computes to `normal` | a face of `oblique -40deg -30deg` to come before an italic one | the italic face |
| `/css/css-flexbox/parsing/flex-shorthand.html`, 4 subtests: the `flex-basis` of `1`, `2`, `2 3` and `2 2` | CSS Flexbox 1, #flex-property, flex-basis: "When omitted from the 'flex' shorthand, its specified value is 0" (its change list strikes the % out) | `0%` | `0px` |
| `/css/css-flexbox/getcomputedstyle/flexbox_computedstyle_flex-shorthand-number.html` | The same | `flex: 1` to compute to a `flex-basis` of `0%` | `0px` |
| `/css/css-flexbox/flex-direction-column-overlap-001.html` | The same | an item of `flex: 1` in a column of no definite height as tall as its line, 18px, which a basis of 0% is there | 0: the basis is a length, and `min-height: 0` lets the item be that small. With `flex: 1 1 0%` Flint gives 18px |
| `/css/css-align/parsing/align-items-valid.html`, `-computed`, `justify-items-valid.html`, `-computed`, `place-items-valid.html`, `-computed` and `place-items-shorthand.html`, their 22 subtests of `safe normal` and `unsafe normal` | CSS Box Alignment 3, #propdef-align-items: "normal \| stretch \| <baseline-position> \| <overflow-position>? <self-position>", and justify-items likewise | the two to be values | they are none: `safe` and `unsafe` stand before a self-position. In `align-self` and `justify-self` they may stand before `normal`, and Flint takes them there |
| `/css/css-box/parsing/margin-computed.html`, 5 subtests, whose `margin-right` is not `auto` | CSS 2 §10.3.3: "If the 'direction' property of the containing block has the value 'ltr', the specified value of 'margin-right' is ignored and the value is calculated so as to make the equality true"; CSSOM, #resolved-values: the resolved value of `margin-right` "is the used value"; CSS Box Alignment 3, justify-self, keeps CSS 2's rules for `normal` | the computed `margin-right`. The case itself calls this unclear (csswg-drafts issue 2328) | the used one: 190px for `10px`, on a box 0px wide in a block of 200px |
| `/css/css-grid/grid-definition/grid-support-grid-template-areas-001.html` and `grid-inline-support-grid-template-areas-001.html` beside it, 1 subtest each | CSS Grid 1, #grid-template-areas-property: a named cell token is "A sequence of ident code points", and any other characters are "a trash token"; CSS Syntax 3, #non-ascii-ident-code-point, names them: U+00A9 and U+00B6 are not among them | `©copy_right` and `line¶` to name areas | the declaration is invalid |
| `/css/css-flexbox/parsing/flex-basis-computed.html`, the subtest of `calc(10% + 0px)` | CSS Values 4, #calc-simplification: "Zero-valued terms cannot be simply removed from a Sum" | `10%` | `calc(10% + 0px)` |
| `/css/css-align/baseline-rules/synthesized-baseline-table-cell-001.html` | CSS Tables 3 #table-cell-baseline: with no line box or table-row "the baseline is the bottom of content edge of the cell box"; CSS Box Alignment 3: "table cells synthesize from their content edges" | an empty cell with 50px of top and 100px of bottom padding to have its baseline at 150px, under its padding | its content edge, 50px |
| `/css/css-flexbox/multiline-shrink-to-fit.html` | CSS Flexbox 2 #intrinsic-cross-sizes: a multi-line column's "max-content cross size is the sum of the flex line cross sizes resulting from sizing the flex container under a cross-axis max-content constraint" | the floated `column wrap` container of height 30px, whose items make two 100px lines, 100px wide, its second line overflowing it | 200px, its two lines side by side, which its shrink-to-fit width takes with 784px of room |
| `/css/css-flexbox/flex-container-max-content-001.html` | CSS Flexbox 1 #intrinsic-item-contributions: a contribution "is capped by the item's flex base size if the item is not growable, floored by the item's flex base size if the item is not shrinkable, and then further clamped by the item's min/max main size", and it is "the larger of its outer max-content size and outer preferred size"; #min-size-auto: an item's automatic minimum is its content-based minimum size, its min-content size capped by its preferred size | in sub-tests 13 to 15, whose items cannot grow and have a 0.2ch or 0.2em basis, each item at its 2px basis (a 12px border box) in a 22px container; in column sub-test 11, the column 24px tall, its item at its preferred 4px | items of at least their 10px Ahem min-content capped by their preferred size, 20px, 14px and 20px border boxes in 30px, 24px and 30px containers; in sub-test 11 a 30px column, the item's 10px of content outweighing its 4px height |
| `/css/css-flexbox/flex-container-min-content-001.html` | CSS Flexbox 1 #intrinsic-item-contributions: a contribution "is capped by the item's flex base size if the item is not growable, floored by the item's flex base size if the item is not shrinkable, and then further clamped by the item's min/max main size", and it is "the larger of its outer min-content size and outer preferred size"; #min-size-auto: an item's automatic minimum is its content-based minimum size, its min-content size capped by its preferred size | in sub-tests 13 to 15, whose items cannot grow and have a 0.2ch or 0.2em basis, each item at its 2px basis (a 12px border box) in a 22px container; in column sub-test 11, the column 24px tall, its item at its preferred 4px | items of at least their 10px Ahem min-content capped by their preferred size, 20px, 14px and 20px border boxes in 30px, 24px and 30px containers; in sub-test 11 a 30px column, the item's 10px of content outweighing its 4px height |
| `/css/css-images/normalization-linear-degenerate.html` | CSS Images 3 §3.4.2 (CSS Images 4 §3.5 is silent on it): a repeating gradient whose first and last stops lie at one position "must render the gradient as a solid-color image equal to that average color", the stops spaced evenly | repeating-linear-gradient(orange 50%, blue 50%), solid blue, rgb(0, 0, 255), the last stop | the average of orange and blue, rgb(128, 83, 128) |
| `/css/css-images/normalization-radial-degenerate.html` | CSS Images 3 §3.4.2 (CSS Images 4 §3.5 is silent on it): a repeating gradient whose first and last stops lie at one position "must render the gradient as a solid-color image equal to that average color", the stops spaced evenly | repeating-radial-gradient(orange 50%, blue 50%), solid blue, rgb(0, 0, 255), the last stop | the average of orange and blue, rgb(128, 83, 128) |
| `/css/css-images/normalization-conic-degenerate.html` | CSS Images 3 §3.4.2 (CSS Images 4 §3.5 is silent on it): a repeating gradient whose first and last stops lie at one position "must render the gradient as a solid-color image equal to that average color", the stops spaced evenly | repeating-conic-gradient(orange 50%, blue 50%), solid blue, rgb(0, 0, 255), the last stop | the average of orange and blue, rgb(128, 83, 128) |
| `/css/css-images/normalization-radial-4.html` | CSS Images 3 §3.4.2 (CSS Images 4 §3.5 is silent on it): a repeating gradient whose first and last stops lie at one position "must render the gradient as a solid-color image equal to that average color", the stops spaced evenly | repeating-radial-gradient(50px, red 1000%, blue 1000%), solid blue, rgb(0, 0, 255), the last stop | the average of red and blue, rgb(128, 0, 128) |
| `/css/css-backgrounds/box-shadow-radius-001.html` | CSS Backgrounds 3 §6.1.1 (CSS Borders 4 the same): an inner shadow's radii are "decreased [...] by [...] subtracting the spread distance (and flooring at zero)", and only "for outer shadows" is the radius then adjusted; the 1 + (r − 1)³ rule for inner shadows survives only in the change log (Issue 1900), replaced by the outset-adjusted radius (Issue 7103) | a 2px corner with a −16px inset spread rounding at 5.28px, by the old rule | an 18px corner, 2px + 16px |
| `/css/css-images/css-image-fallbacks-and-annotations005.html` | CSS Images 4 #image-notation: "The image() function represents a solid-color image of the specified color with no natural dimensions" | `image(rgba(0,0,255,0.5))` over a green image drawn plain green, as the reference's `background-color: green` | the green tinted by the half-transparent blue that covers it, rgb(0, 64, 128) |
| `/css/css-backgrounds/background-origin/origin-padding-box_with_radius.html` | CSS Backgrounds 3 §5.3 #corner-clipping: effects that clip painting to the border, padding or content edge "must clip to their respective curves. For example, backgrounds clip to the curve specified by 'background-clip'" | the background image's corner drawn outside the 60px curved border edge, as the reference's unclipped `img` draws it | the image clipped to the curved border edge |
| `/css/css-tables/percent-height-replaced-in-percent-cell-002.html` | CSS Tables 3 #row-layout: in the first pass "cell heights are considered auto" and replaced descendants whose height depends on percentages of the cell's "are considered to have an auto height"; #table-cell-content-relayout then resolves percentages "against their parent cell used height" | a 200×200 canvas of `max-height: 100%` in a `height: 100px` cell drawn 100×100 | the row 200px tall, the canvas 200×200 |
| `/css/css-tables/percent-height-replaced-in-percent-cell-003.html` | CSS Tables 3 #table-cell-content-relayout: percentages resolve "against their parent cell used height" (anonymous blocks ignored, CSS 2 §9.2.1.1) | a canvas of `height: 200%` in a `height: 50px` cell of a 100px row drawn 100×100 | 200×200, 200% of 100px |
| `/css/css-tables/percent-height-replaced-in-percent-cell-004.html` | The same | The same, the canvas a block in a span | 200×200 |
| `/css/css-flexbox/intrinsic-size/row-compat-001.html`, a subtest | CSS Tables 3 #gridmax: the maximum "is the sum of the max-content width of all the columns plus cell spacing or borders" | an empty table of `width: 100%` in fixed mode to have a large max-content width, as its flex container is to be 100px wide by it | nothing: the table has no column |
| `/css/css-position/sticky/position-sticky-block-in-sticky-inline.html` | CSSOM View 1 #dom-element-getclientrects: "Replace each anonymous block box with its child box(es)" | the rectangle of a sticky inline box to be where the anonymous block that splits it is, 50px down | that of the sticky block in it, 60px down, as `block-in-inline-client-rects-001.html` asks |
| `/css/css-transforms/transform-box/svgbox-stroke-box-002.html` | SVG 2 (w3c/svgwg d34127e2c13bd29b46735ec152617db995210cd6), painting.bs, "Computing the shape of the stroke": "For each pair <start, end> in positions" its own line joins are added, "While index < last", and the dash positions of a subpath start with "the pair <0, dashlength>" | the corner where a rectangle's outline starts to have a join, as a dash ends there and another starts there | no join there: the two dashes are two pairs |
| `/css/css-transforms/transform-box/svgbox-stroke-box-003.html`, `-004` and `-005` | CSS Transforms 1 #transform-box: `stroke-box` "Uses the stroke bounding box as reference box"; SVG 2 (the same commit), coords.bs, "Bounding boxes": "the tightest rectangle in coordinate system space that contains the stroke shape of the element", and painting.bs, for `non-scaling-stroke`: "Stroke outline is calculated in the host coordinate space. The resulting outline is transformed back to the user coordinate system" | the fill box in place of the stroke box where the stroke does not scale | the stroke box, with the stroke as wide as it is in the user space: 40 units, at a scale of 0.5 |
| `/css/css-overflow/scrollable-overflow-with-flex-item-margin-inline-end.html` and `scrollable-overflow-with-grid-item-margin-inline-end.html` beside it, three subtests each | CSSOM View 1, "scrolling area": the right edge is the furthest of the element's right padding edge and "the right margin edge of all of the element's descendants' boxes"; CSS Overflow 3 #scrollable: the area has "the margin areas of grid item and flex item boxes" | `scrollWidth` to leave out the margin of an item where the overflow is `visible` or `clip` | the margin counts, whatever the overflow |
| `/css/css-text-decor/text-decoration-thickness-length-rounding-002.html` | CSS Text Decoration 4 #text-decoration-thickness-property: "The UA should round the actual value to the nearest integer device pixel, and ensure it is at least one device pixel" | `text-decoration-thickness: 2.7px` to be drawn 2px thick | 3px, as `tests/goldens/text/decorations.html` has 3.6px at 4 |
| `/css/css-text/text-align/text-align-last-justify-block-in-inline.html` | CSS Text 3 #justify-limits: "If the inline contents of a line cannot be stretched to the full width of the line box, then they must be aligned as specified by the text-align-last property. (If text-align-last is justify, then they must be aligned as for text-align: center.)" | the lines `XXX` and `XX`, which cannot be stretched, at their start | those lines centered, as `text-align-last-empty-inline.html` beside it, which the section lists, expects |
| `/css/css-tables/html-to-css-mapping-2.html`, 12 subtests | HTML, "Tables" in its Rendering section: `table[rules=groups i]`, `table[frame=box i]`, their cells and their like have `border-color: black`; `table[rules=groups i] > tbody > tr > td` has `border-style: none`, after the rules of the `border` attribute; and that attribute alone gives a table its border's width | gray borders (7), an inset border of 1px on the sides of a cell under `rules=groups` (4 of a style or a width), and 1px for `border=0 frame=box` (1) | black, none, and 0px |
| `/css/css-tables/height-distribution/computing-row-measure-0.html`, two subtests, and `/css/css-tables/width-distribution/computing-column-measure-1.html`, one | CSS Tables 3 #row-layout: "heights being defined on row groups are being ignored by this algorithm" | the height of a row group to size its rows | the rows by their own heights and their cells' |
| `/css/css-tables/height-distribution/computing-row-measure-1.html`, a subtest, and `/css/css-tables/width-distribution/colspan-fixed-column-min-content.html`, four | CSS Tables 3 #computing-column-measures: what a spanning cell adds to a column goes by "the ratio of the max-content width based on cells of span up to N-1 of the column to the baseline max-content width" | what it lacks to go to the column without a width | each column its share by that ratio |
| `/css/css-tables/width-distribution/td-max-width-auto-layout.html` and `td-min-width-auto-layout.html` beside it, a subtest each | CSS Tables 3 #computing-cell-measures, of a cell in a constrained column: "max('min-width', 'width', min-content width, min('max-width', 'width'))" | a cell's `max-width` to cut its `width` | the width, which is among the terms of the maximum |
| `/css/css-tables/column-track-merging.html`, two subtests, of a cell of `colspan=10` | CSS Tables 3 #dimensioning-the-row-column-grid--step2: "Reduce the span of the cells that spanned the deleted track by one" | the column that ten were merged into to stay without a width | the cell spans that column alone, and gives it its width |
| `/css/css-animations/parsing/animation-shorthand.html`, two subtests | CSS Animations 1 #animation-duration: "Value: <time [0s,∞]>#", "Initial: 0s" | a shorthand without a time to set `animation-duration` to `auto`, which is of level 2 | `0s`, which `css-animations/inheritance.html` and `parsing/animation-computed.html` expect too |
| `/css/css-sizing/svg-intrinsic-size-004.html`, a subtest, and `svg-intrinsic-size-009.html`, two | CSS Sizing 3 #intrinsic-sizes, of a replaced element with an aspect ratio alone where the available space is indefinite: "use an inline size matching the corresponding dimension of the initial containing block" | an `svg` with a `viewBox` alone in a block of `width: max-content` 0px wide | 800px, the viewport's |
| `/html/canvas/element/drawing-images-to-the-canvas/2d.drawImage.incomplete.emptysrc.html`, `2d.drawImage.incomplete.reload.html` and `2d.drawImage.incomplete.removedsrc.html` | HTML, "Updating the image data": "Queue a microtask to perform the rest of this algorithm, allowing the task that invoked this algorithm to continue"; "check the usability of the image argument": "If image is not fully decodable, then return bad", and an `img` is that while its "current request's state is completely available" | `drawImage()` to draw nothing of a loaded `img` in the script that empties its `src`, gives it another or removes it | the picture that it showed: only the microtask breaks the current request, or makes a pending one. Flint passed the three before an `img` kept its two requests |
| `/html/canvas/element/fill-and-stroke-styles/2d.fillStyle.colorObject.html`, `2d.fillStyle.colorObject.transparency.html`, and the two of `strokeStyle` beside them | HTML, CanvasFillStrokeStyles: `attribute (DOMString or CanvasGradient or CanvasPattern) fillStyle` | `{r: 1, g: 0, b: 0}` to be a color | the text `[object Object]`, which is no color and is ignored |
| `/css/css-sizing/svg-intrinsic-size-006.html` | CSS Sizing 3 #intrinsic-sizes: a replaced element with a ratio and no natural size, with indefinite available space and no length min size, takes "an inline size matching the corresponding dimension of the initial containing block" as its max-content size | `width: max-content` containers of such svgs 0px wide, or 300px for 10% widths | 800px wide containers |
| `/css/css-tables/collapsed-border-background-inset.html` | CSS Tables 3 #drawing-cell-backgrounds: cells "also render the backgrounds of the table-track and table-track-group boxes in which they belong", a row occupying "the largest possible area a single cell could occupy in the row/column grid"; #drawing-table-backgrounds-and-borders: the table's border lies outside that grid | green on a row's cells rendered differently from green on the row (a mismatch reference) | the same pixels, x 33 to 766 and y 8 to 56 |
| `/css/css-text/text-transform/text-transform-upperlower-016.html` | CSS Text 3 #text-transform-mapping: "The UA must use the full case mappings for Unicode characters, including any conditional casing rules" | uppercase's simple mappings of the Greek letters with ypogegrammeni: U+1F80 to U+1F88, U+1F88 kept | SpecialCasing.txt's full mappings: U+1F80 and U+1F88 to U+1F08 U+0399, a capital and a capital iota |
| `/css/css-text/text-transform/text-transform-capitalize-007.html` | CSS Text 3 #valdef-text-transform-capitalize: "Puts the first typographic letter unit of each word, if lowercase, in titlecase" | the uppercase digraphs that start words titlecased: DŽ (U+01C4) to Dž, and likewise LJ, NJ and DZ | those words unchanged: U+01C4, U+01C7, U+01CA and U+01F1 are uppercase (Lu), not lowercase |
| `/css/css-text/text-transform/text-transform-multiple-001.html` | CSS Text 3 #text-transform-order: "full-width only transforms spaces (U+0020) to U+3000 IDEOGRAPHIC SPACE within preserved white space" | under `white-space: normal`, its full-width lines' collapsible spaces as U+3000 | those spaces U+0020: `normal` collapses them, so they are not preserved white space |
| `/css/css-text/word-break/word-break-keep-all-001.html` | CSS Text 3 #valdef-word-break-keep-all: keep-all suppresses "implicit soft wrap opportunities between typographic letter units (or other typographic character units belonging to the NU, AL, AI, or ID Unicode line breaking classes)", letters being "the Letter or Number general categories"; "Otherwise this option is equivalent to normal" | no break before the fullwidth （ nor after ） inside 「往復切符（普通席）は、 | normal's opportunities beside the brackets, OP and CP punctuation of no class keep-all names |
| `/css/css-text/word-break/word-break-keep-all-002.html` | The same | no break before ( nor after ) inside 표(일반석)는 | the same |
| `/css/css-text/letter-spacing/letter-spacing-nesting-001.html` | CSS Text 3 #letter-spacing-property: "Letter-spacing is applied to each typographic character unit by inserting half of the additional spacing on each side; except it is not applied at the beginning or end of a line." | spacing only between the span's two letters, 1ch: the last letter under 5 | half of 1ch on each side of each of the span's letters, 2ch: under 6 |
| `/css/css-text/letter-spacing/letter-spacing-nesting-002.html` | The same | no spacing for a span of one letter: the last letter under 3 | half of 1ch on each side of it, 1ch: under 4 |
| `/css/css-text/tab-size/tab-size-integer-004.html` | The same | the X after the tab, in a span with letter-spacing 5px, where the reference's X stands with none: no spacing before it | half of 5px before the X, which does not start the line: 2.5px right of the reference's |
| `/css/css-text/text-align/text-align-match-parent-05.html` | CSS Text 3 #valdef-text-align-match-parent, #text-align-last-property, #text-align-all-property | the last line right-aligned as the rtl parent's start, through text-align-last: match-parent | match-parent computes to the parent's auto, so the last line follows text-align-all: left |
| `/css/css-fonts/separators.html` | CSS Text 3 #unicode-forced-breaks | V U+2028 O and V U+2029 O on one line, each separator drawn as a space | U+2028 and U+2029 are BK, forced line breaks: V and O on two lines |
| `/css/css-text/line-breaking/line-breaking-022.html` | HTML #numeric-character-reference-end-state | a forced break after &#x0085;, as NEL | HTML's table turns &#x0085; into U+2026, so no NL reaches CSS: 5, the ellipsis and 6 on one line |
| `/css/css-text/word-break/word-break-break-all-023.html` | LineBreakTest-18.0.0 (PR ÷ PR, ID ÷ PR); CSS Text 3 #word-break-property | no break between the backslashes (PR) of XX XX\\\\\\ with break-all | Unicode 18 breaks between two PR and after ID before PR: the last backslash on the second line |
| `/css/css-text/white-space/pre-float-001.html` | CSS Text 3 §4.1.3 Phase II; CSS 2 §9.5 | white-space: pre lines wider than the room beside a float stay beside it | pre's trailing spaces take width and a pre line cannot wrap: a line that does not fit beside the float moves below it |
| `/css/css-text/white-space/white-space-pre-wrap-justify-004.html` | UAX #14 LB13 (LineBreakTest-18.0.0: SP × EX) | its reference breaks between ", " and "!" | no break before "!" after a space: the reference keeps "!" on its second line |
| `/css/css-text/letter-spacing/letter-spacing-bidi-001.html` | The same | no spacing for the span's two letters, which reordering separates: the last letter under 4 | half of 1ch on each side of each after reordering, that at the line's end aside: 1.5ch |
| `/css/css-text/letter-spacing/letter-spacing-203.html` | The same | spacing between two characters from their closest mutual ancestor: 1em between two spans of letter-spacing 0 in a p of 1em | each letter's own halves: none between the spans' letters |
| `/css/css-text/letter-spacing/letter-spacing-206.html` | The same | 203's model again, also under nowrap and in min- and max-content sizes | each letter's own halves, in the line and the intrinsic sizes |
| `/css/css-text/letter-spacing/letter-spacing-205.html` | The same | two empty bordered spans between A and D flush after A, all the spacing after them | A's half, the spans, D's half: the spans after A's half |
| `/css/css-text/letter-spacing/letter-spacing-trim-end-010.html` | The same | 10px between a space and the zero-size span of letter-spacing 0 after it | the space's 5px half and the span letter's 0: 5px |
| `/css/css-text/letter-spacing/letter-spacing-cursive-002.html` | The same, and #cursive-tracking: a UA that cannot elongate a cursive script "must not apply spacing between any pair of that script's typographic letter units at all (effectively treating each word as a single typographic letter unit for the purpose of letter-spacing)" | 1em extra at the space between two Arabic words | each word and the space units of 1em: 1em on each side of the space, 2em |
| `/css/css-text/letter-spacing/letter-spacing-bidi-002.html` | The same | no spacing at the boundary of a bidi-split span: its assert, spacing "comes from their common ancestor" | the span's first letter's own half on its left |
| `/css/css-grid/grid-definition/grid-template-columns-fit-content-001.html` | CSS Grid 1 and 2 §11.5.1: "Distribute space to non-affected tracks: If extra space remains at this point, and the item spans both affected tracks and non-affected tracks, distribute space as for the previous step, but into the non-affected tracks instead." CSS Grid 1's `<wpt>` block lists the case only under change-2017-fit-content-auto-min (issue 4549), which predates the step | two of its 32 grids sized without that step: `fit-content(40px) max-content` as 0px and 95px, `min-content max-content fit-content(30px)` as 0px, 90px and 0px | 40px and 55px, and 0px, 60px and 30px: the max-content contribution's space goes first into the non-affected `fit-content()` track, up to its argument |
| `/css/css-flexbox/fixed-table-layout-with-percentage-width-in-flex-item.html` | CSS Tables 3 #max-content-width-of-a-table: "The max-content width of a table is the width required to fit all of its columns max-content widths and its undistributable spaces." | each empty fixed-layout table with `width: 100%` fills its flex item, which shares the 300px container with the others, as if the table's max-content width were infinite | each table's max-content width is its 2px of borders, so each flex item is 2px wide: Tables 3 gives a percentage-width table no infinite max-content width |
| `/css/css-overflow/text-overflow-006.html` | CSS 2 §9.5: "If a shortened line box is too small to contain any content, then the line box is shifted downward (and its width recomputed) until either some content fits or there are no more floats present." | "PASS…" on the first line, beside the right float of four preserved spaces: the line keeps its place in the 42.89px the float leaves of the 74.07px box, and the ellipsis is placed at that line box's edge | under `white-space: pre`, "PASS FAIL" (70.2px) is one unbreakable piece that does not fit in the 42.89px beside the 31.18px float, so the line shifts down below it, where the whole 74.07px holds it: "PASS FAIL" on the second line, whole, with no ellipsis |

In each of the CSS Text cases among these, the section's `<wpt>` block indexes the case, and the section's normative
text governs.

The cases whose expectation rests on behaviour a frozen standard leaves open:

| Case | Frozen text | The case relies on |
|---|---|---|
| `/css/css-tables/visibility-collapse-colspan-003.html` | CSS Tables 3: "ISSUE(478): We need a resolution on what visibility:collapse does."; CSS 2 §17.5.5: the suppression of a collapsed row or column "does not otherwise affect the layout of the table", and §17.5.2.2's automatic table layout is not required | the extra min-content of a `colspan=3` cell, longer than in its reference, going wholly to the collapsed column, so that the visible columns stay as in the reference |

A case whose standing against the frozen text its gate settles by measuring Flint's rendering, before any rule names
it:

| Case | Gate | What is to settle |
|---|---|---|
| `/css/css-tables/auto-layout-calc-width-001.html` | `page` | It expects a `<col>` of width `calc(20% + 80px)` in a 200px auto-mode table sized as `width: auto` (cells 100px and 100px); CSS Tables 3 counts no percentage-plus-length width as auto, and makes such a column constrained (#computing-column-measures) |

The cases that need a language's phrase analysis, each `word-break: auto-phrase` in Japanese text (`lang=ja`), under
CSS Text 4 #valdef-word-break-auto-phrase: "If the content language of the element is unknown, or if the user agent
does not know how to detect phrase boundaries for that particular language, this value must behave as normal.
Otherwise, the user agent should detect phrase boundaries and suppress soft wrap opportunities within each phrase."

| Case | What it needs |
|---|---|
| `/css/css-text/word-break/auto-phrase/word-break-auto-phrase-001.html` | Japanese phrase boundaries |
| `/css/css-text/word-break/auto-phrase/word-break-auto-phrase-003.html` | Japanese phrase boundaries |
| `/css/css-text/word-break/auto-phrase/word-break-auto-phrase-004.html` | Japanese phrase boundaries |
| `/css/css-text/word-break/auto-phrase/word-break-auto-phrase-005.html` | Japanese phrase boundaries |
| `/css/css-text/word-break/auto-phrase/word-break-auto-phrase-intrinsic-001.html` | Japanese phrase boundaries |
| `/css/css-text/word-break/auto-phrase/word-break-auto-phrase-overflow-001.html` | Japanese phrase boundaries |
| `/css/css-text/word-break/auto-phrase/word-break-auto-phrase-wbr-nobr-001.html` | Japanese phrase boundaries |
| `/css/css-text/word-break/auto-phrase/word-break-auto-phrase-wbr-nobr-002.html` | Japanese phrase boundaries |

The cases that expect a behaviour Flint chose otherwise, where a frozen standard leaves the choice to the user agent:

| Case | The standard | The choice | The case expects | Flint gives |
|---|---|---|---|---|
| `/css/css-color/currentcolor-004.html` | Selectors 4 #link: user agents "must preserve user privacy in their implementation of :visited", one suggested way being to "have :visited never match" | `:visited` never matches (2026-12-20) | a visited link colored by `a:visited` | the link unvisited |
| `/css/css-color/color-mix-currentcolor-visited.html` | The same | The same | a visited link's `color-mix()` taking `currentcolor` from `a:visited` | the link unvisited |
| `/css/css-backgrounds/background-image-gradient-currentcolor-visited.html` | The same | The same | a visited link's gradient to take `currentcolor` from `a:visited` | the link unvisited |
| `/css/css-color/oklch-l-almost-1.html` | CSS Color 4 #css-gamut-mapping: of the three algorithms, implementations "must use their chosen algorithm wherever CSS mandates that gamut mapping be performed" | Binary Search Gamut Mapping with Local MINDE (2026-12-21) | `oklch(99.9999% 0.2 45)` drawn white, as `oklch(1 0.2 45)` is | rgb(255, 251, 242): only a lightness of 100% or more maps to white |
| `/css/css-color/oklab-l-almost-1.html` | The same: white is for a lightness "greater than or equal to 100%" (#pseudo-binsearch) | The same | `oklab(99.9999% 0.15 0.15)` drawn white, as `oklab(1 0.15 0.15)` is | rgb(255, 251, 242) |
| `/css/css-color/xyz-d50-004.html` | The same | The same | `color(xyz-d50 0 1 0)` drawn as its sRGB coordinates rounded to six digits are | rgb(116, 255, 188) against rgb(115, 255, 188) |
| `/css/css-color/color-mix-non-srgb-001.html` | The same | The same | `lch(50.28 87.41 87.62)`, which is past sRGB, drawn with its channels clipped: rgb(145, 116, 0) | rgb(143, 117, 0) |
| `/html/canvas/element/manual/wide-gamut-canvas/canvas-display-p3-drawImage.https.html`, the 4 subtests of its SVG picture | The same | The same | `color(display-p3 1 0 0)`, which is past sRGB, drawn with its channels clipped: rgb(255, 0, 0) | rgb(255, 11, 12) |
| `/css/css-images/image-light-dark.html` | CSS Color Adjustment 1: a box's used color scheme is the UA default when none of its listed schemes is supported | The light scheme only (2026-12-21) | `light-dark()`'s second image in the boxes of `color-scheme: dark` | its first image in every box |
| `/css/css-images/color-stop-light-dark-currentcolor-invalidation.html` | The same | The same | `light-dark(pink, currentColor)` in a gradient under `color-scheme: dark` to be its second color | its first, pink |
| `/html/canvas/element/fill-and-stroke-styles/2d.fillStyle.lightdark.colorscheme.html` | The same | The same | `light-dark()` on a canvas under `color-scheme: dark` to be its second color | its first |
| `/css/css-color/light-dark-currentcolor-in-color.html` | The same | The same | `light-dark(red, currentColor)` under `color-scheme: dark` to be its second color | its first, red |
| `/css/css-color/light-dark-image.html`, 21 subtests; `light-dark-basic.html` beside it, whole; `color-mix-variadic-computed-integration.html` and `color-mix-variadic-invalidation.html` beside it, one each; `system-color-support.html`, 12 | The same | The same | the second image or color of `light-dark()`, and other system colors, under `color-scheme: dark` | those of the light scheme |

The case that expects metadata no standard places:

| Case | The standards | The case expects | The standards give |
|---|---|---|---|
| `/css/css-images/image-orientation/image-orientation-exif-png.html` | CSS Images 3 #url-metadata: orientation is metadata the image format carries, before the image data; PNG's standard carrier is the eXIf chunk. `support/F-exif-early.png` has none: its EXIF is hex in a zTXt "Raw profile type exif" chunk, ImageMagick's convention | the image turned by that chunk's orientation | the image upright |

The cases that assume a default font's metrics other than the bundled face's:

| Case | Bundled face | Metric layout uses | Metric the case assumes |
|---|---|---|---|
| `/css/css-text/tab-size/tab-size-inheritance-001.html` | Noto Sans Mono Regular, the generic monospace | Ascent 1.069 em, descent 0.293 em, no line gap: at 20px CSS 2 §10.8.1 puts the 20px inline-block that sits on the baseline 1.38px below the line's top | A monospace ascent under 1 em (DejaVu Sans Mono's 0.928 em), which puts the inline-block at the line's top |
| `/css/css-text/white-space/eol-spaces-bidi-003.html` | Noto Naskh Arabic Regular, the initial serif's for Arabic | A ب of advance 0.772 em: at 20px it is 15.44px wide, so what is left of it lies between pixels; there the page's space is a background, whose edges are at whole pixels, and the reference's an X of Ahem in blue, whose edges are antialiased (40 pixels differ, all in its two end columns) | A ب whose width is a whole number of pixels, as in a font that draws it as Ahem does a letter it lacks, 1 em wide |
| `/css/css-text/white-space/white-space-pre-wrap-trailing-spaces-021.html` | Noto Sans Mono Regular, the generic monospace | ascent 1.069 em and descent 0.293 em: at 32px a span's content area (43.57px) is taller than line-height 1.25 (40px), and its background rises 1.79px into the box's top border | a monospace under 1.25 em tall, such as DejaVu Sans Mono (1.164 em) |
| `/css/CSS2/visudet/line-height-205.html` | Noto Serif Regular, the generic serif | ascent 1.069 em: the strut of the div of two spans reaches 2.13px above Revalia's ascent at 100px, so its line is taller than the div whose fonts fall back | a serif whose ascent stays within the two faces', such as Times New Roman (0.891 em) |
| `/css/css-text/text-transform/text-transform-upperlower-006.html` | Noto Sans Regular, the generic sans-serif (the case's webfont DoulosSIL-R.woff is absent from the snapshot) | Its ccmp draws the lowercased U+0130, i and U+0307, as the dotless i (glyph 1768) and a combining dot centred on its advance (glyph 2663 at x −165 of 330, 1/64 px at 20px): about half a pixel left of the plain i's (glyph 76) own dot | A face whose combining dot over the dotless i lands where its i draws its dot |
| `/css/css-text/white-space/trailing-other-space-separators-001.html` | Noto Serif Regular, the initial serif | Ascent 1.0693 em and descent 0.2930 em: the span's content area, its first available font's ascent plus descent (CSS 2 §10.6.1 leaves it to the UA), is taller than its 1em line | A content area no taller than the 1em line |
| `/css/css-text/white-space/trailing-other-space-separators-003.html` | Noto Serif Regular, the initial serif | Ascent 1.0693 em and descent 0.2930 em: the span's content area, its first available font's ascent plus descent (CSS 2 §10.6.1 leaves it to the UA), is taller than its 1em line | A content area no taller than the 1em line |
| `/css/css-text/white-space/trailing-other-space-separators-004.html` | Noto Serif Regular, the initial serif | Ascent 1.0693 em and descent 0.2930 em: the span's content area, its first available font's ascent plus descent (CSS 2 §10.6.1 leaves it to the UA), is taller than its 1em line | A content area no taller than the 1em line |
| `/css/css-text/tab-size/tab-size-spacing-001.html` | Noto Serif Regular, the initial serif | A '0' of 0.559 em: at 16px the red guard's `8ch` is 71.55px, which puts it 177.6px to 193.6px, past the green square the tab places at 166.4px to 186.4px | A serif '0' of 0.47 em to 0.5 em (Times New Roman's 0.5 em), which hides the guard under the green square |
| `/css/css-backgrounds/background-clip/clip-text-multiline-linebreak.html` | Noto Serif Regular, the initial serif | A 'Y' of advance 0.625 em whose ink runs from −0.005 em to 0.628 em: at 100px the second line's top serifs cross the inline box's edges by 0.5px and 0.3px, where `background-clip: text` clips to the border box | Glyph ink within the inline box, so that the background clipped to the text covers what the reference's glyphs draw |
| `/css/css-backgrounds/background-clip/clip-text-multiline-background-image.html` | Noto Serif Regular, the initial serif | The same 'Y': at 100px the top serifs of the one that ends the first line and the one that starts the second cross the inline box's edges by 0.3px and 0.5px, 10 pixels at x 397 and x 7, where `background-clip: text` clips to the border box | The same |
| `/css/css-position/position-absolute-in-inline-005.html` | Noto Serif Regular, the initial serif | A space of 0.2598 em, 4.156px at 16px, between two inline-blocks: the second starts at x 182.156, where the reference's Ahem glyphs meet in antialiased seams (360 pixels, at most 39 apart in a channel) and the case's one box has none; the boxes sit where the reference's do | A 16px space of a whole pixel, such as Times New Roman's 0.25 em |
| `/css/CSS2/normal-flow/max-height-separates-margin-dynamic.html` and `min-height-separates-margin-dynamic.html` beside it | Noto Serif Regular, the initial serif | A green Y of ink from −0.005 em, −0.08px at 16px, on a green box at x 8: its serif covers a twentieth of the pixel at (7, 59), left of the box, which differs by 13 in a channel, and no other does | Glyph ink that starts within the glyph's advance |
| `/css/css-tables/visibility-collapse-rowspan-002.html` and `visibility-collapse-rowspan-002-border-separate.html` beside it, a subtest each | Noto Serif Regular, the initial serif | A normal line of 21.8px at 16px: three rows of 32.797px make a cell of 98.39px, whose `offsetHeight` is 98, where the sum of the three rows' is 99 (33.797px, 101 and 102 with separate borders) | A serif whose normal line at 16px is a whole number of pixels |

The cases that need a script the bundled fonts do not cover:

| Case | Script | Metric the case assumes |
|---|---|---|
| `/css/css-text/word-break/word-break-keep-all-005.html` | Han | 字 1em wide, so that 字字　字字 in a 4em box wraps into two lines of two |
| `/css/css-text/word-break/word-break-keep-all-006.html` | Han | The same, with 、 between the pairs |
| `/css/css-text/word-break/word-break-keep-all-007.html` | Han | The same as 005, under pre-wrap |
| `/css/css-text/word-break/word-break-keep-all-008.html` | Han | The same as 005, under break-spaces |
| `/css/css-text/word-break/word-break-break-all-007.html` | Myanmar | The line breaks in a 390px box at 36px where the reference has its `br`, by the widths of the script's glyphs |
| `/css/css-text/word-break/word-break-break-all-008.html` | Devanagari | The three words on one line of a 390px box at 36px, when the page's script measures them to make the box 5px narrower; in .notdef they are 407px wide |
| `/css/css-text/word-break/word-break-break-all-032.html` | Hangul (conjoining jamo) | The line breaks in a 390px box at 36px where the reference has its `br`, by the widths of the script's glyphs |
| `/css/css-text/word-break/word-break-normal-bo-000.html` | Tibetan | The line breaks in a 390px box at 36px where the reference has its `br`, by the widths of the script's glyphs |
| `/css/css-text/word-break/word-break-normal-hi-000.html` | Devanagari | The line breaks in a 390px box at 36px where the reference has its `br`, by the widths of the script's glyphs |
| `/css/css-text/word-break/word-break-normal-km-000.html` | Khmer | The line breaks in a 390px box at 36px where the reference has its `br`, by the widths of the script's glyphs |
| `/css/css-text/word-break/word-break-normal-lo-000.html` | Lao | The line breaks in a 390px box at 36px where the reference has its `br`, by the widths of the script's glyphs |
| `/css/css-text/word-break/word-break-normal-tdd-000.html` | Tai Le | The line breaks in a 390px box at 36px where the reference has its `br`, by the widths of the script's glyphs |
| `/css/css-text/word-break/word-break-normal-th-000.html` | Thai | The line breaks in a 390px box at 36px where the reference has its `br`, by the widths of the script's glyphs |
| `/html/canvas/element/text/2d.text.draw.align.center.complex-shaping.html` | Tamil | A glyph of வ whose ink ends at its advance: aligned right at x 200, its last pixel is within a tenth of its width of 200 |
| `/css/css-text/overflow-wrap/overflow-wrap-normal-keep-all-001.html` | Han: no bundled face maps U+6587 (font_coverage.py) | Ideographs 1em wide, which decide where keep-all and overflow-wrap wrap |
| `/css/css-text/word-break/word-break-keep-all-003.html` | Thai: no bundled face maps U+0E01, U+0E02, U+0E04, U+0E0A, U+0E14, U+0E15 and 18 more (font_coverage.py) | Thai glyphs of a Thai font, whose widths decide where the line wraps |
| `/html/canvas/element/text/2d.text.variationSelectors.html` | Symbols and emoji: no font of its page has U+2693, and no bundled face maps it | An anchor whose text form and emoji form, chosen by U+FE0E and U+FE0F, have two widths, as in the text and emoji fonts of a platform |
| `/css/css-fonts/font-variant-emoji-1.html` | Emoji: no bundled face maps U+263A (font_coverage.py) | A font with emoji presentation glyphs for U+263A, which the case compares |
| `/css/css-fonts/matching/font-unicode-PUA-primary-font.html` | Private Use Area: no bundled face maps U+E0AD, U+E0AE, U+E0AF, U+E0B0, U+E0B1, U+E0C0 and 3 more (font_coverage.py) | A primary font with glyphs for the private-use code points, which the case matches by them |
| `/css/css-fonts/size-adjust-unicode-range-system-fallback.html` | Hiragana: no bundled face maps U+3042 (font_coverage.py) | An installed font that has あ, which system fallback draws at the element's size: with none, its missing glyph comes from the primary font, the size-adjusted Ahem |
| `/css/css-text/i18n/css3-text-line-break-opclns-201.html` | Thai: no bundled face, nor the page's mplus-1p WOFF font, maps U+0E5B (font_coverage.py) | A Thai glyph for ๛ about 1em wide, so that the third 中 no longer fits and goes to the next line with it |
| `/css/css-fonts/system-ui-ur-vs-ar.html` | Arabic in Urdu's Nastaliq style: system-ui has Noto Sans Arabic for every language, whose four glyphs for the page's word are the same in Urdu as in Arabic | A system-ui face for Urdu other than that for Arabic, as where a platform has a Nastaliq font; with one for both, the page and the mismatched system-ui-ar.html render identically (0 pixels differ) |
| `/css/css-fonts/system-ui-ja.html` | Han: system-ui is the bundled Noto Sans, which maps none of U+76F4 (font_coverage.py --generic system-ui) | A system-ui face for the page's Han text, other than the page's own fallback (mplus at 50%); with none, the text falls to that fallback, as in the mismatched system-ui-ja-notref.html, and the two render identically (0 pixels differ) |
| `/css/css-fonts/system-ui-zh.html` | Han: system-ui is the bundled Noto Sans, which maps none of U+76F4 (font_coverage.py --generic system-ui) | A system-ui face for the page's Han text, other than the page's own fallback (mplus at 50%); with none, the text falls to that fallback, as in the mismatched system-ui-zh-notref.html, and the two render identically (0 pixels differ) |
| `/css/css-fonts/system-ui-ja-vs-zh.html` | Han: system-ui is the bundled Noto Sans, which maps none of U+76F4 (font_coverage.py --generic system-ui) | A system-ui face for the page's Han text, other than the page's own fallback (mplus at 50%); with none, the text falls to that fallback, as in the mismatched system-ui-zh.html, and the two render identically (0 pixels differ) |
| `/css/css-text/white-space/trailing-ideographic-space-001.html` | Hiragana: no bundled face maps U+3042 (font_coverage.py) | Glyphs 1em wide, so that the ideographic spaces after them reach or pass the line's end where the case wraps or hangs them |
| `/css/css-text/white-space/trailing-ideographic-space-002.html` | Hiragana: no bundled face maps U+3042 (font_coverage.py) | Glyphs 1em wide, so that the ideographic spaces after them reach or pass the line's end where the case wraps or hangs them |
| `/css/css-text/white-space/trailing-ideographic-space-004.html` | Hiragana: no bundled face maps U+3042 (font_coverage.py) | Glyphs 1em wide, so that the ideographic spaces after them reach or pass the line's end where the case wraps or hangs them |
| `/css/css-text/white-space/trailing-ideographic-space-005.html` | Hiragana: no bundled face maps U+3042 (font_coverage.py) | Glyphs 1em wide, so that the ideographic spaces after them reach or pass the line's end where the case wraps or hangs them |
| `/css/css-text/white-space/trailing-ideographic-space-010.html` | Hiragana: no bundled face maps U+3042 (font_coverage.py) | Glyphs 1em wide, so that the ideographic spaces after them reach or pass the line's end where the case wraps or hangs them |
| `/css/css-text/white-space/trailing-ideographic-space-026.html` | Hiragana: no bundled face maps U+3042 (font_coverage.py) | Glyphs 1em wide, so that the ideographic spaces after them reach or pass the line's end where the case wraps or hangs them |
| `/css/css-text/white-space/trailing-ideographic-space-027.html` | Hiragana: no bundled face maps U+3042 (font_coverage.py) | Glyphs 1em wide, so that the ideographic spaces after them reach or pass the line's end where the case wraps or hangs them |
| `/css/css-text/white-space/trailing-ideographic-space-028.html` | Hiragana: no bundled face maps U+3042 (font_coverage.py) | Glyphs 1em wide, so that the ideographic spaces after them reach or pass the line's end where the case wraps or hangs them |
| `/css/css-text/white-space/white-space-wrap-after-nowrap-001.html` | Han: no bundled face maps U+56FD (font_coverage.py) | Ideographs 1em wide, which decide where the line wraps after the nowrap span |
| `/css/css-text/word-break/word-break-break-all-020.html` | Hiragana and full-width punctuation: no bundled face maps U+3042, U+3044, U+FF08, U+FF09 (font_coverage.py) | Glyphs 1em wide, which decide where break-all wraps |
| `/css/css-text/word-break/word-break-manual-001.html` | Thai: no bundled face maps U+0E01, U+0E04, U+0E07, U+0E17, U+0E1E, U+0E21 and 9 more (font_coverage.py) | Thai glyphs of a Thai font, whose widths decide where the manual breaks wrap |
| `/css/css-text/writing-system/writing-system-segment-break-001.html` | Katakana: no bundled face maps U+30A2, U+30A4, U+30BF, U+30CC, U+31F0 (font_coverage.py) | Katakana glyphs 1em wide, which test and reference place differently only through their advances |

The cases that rest on behaviour a frozen standard leaves to the user agent:

| Case | Frozen text | The case relies on |
|---|---|---|
| `/css/css-text/letter-spacing/letter-spacing-bengali-yaphala-001.html` | CSS Text 3 #characters: the UA "must use the extended grapheme cluster [...] as the basis for its typographic character unit. However, the UA should tailor the definitions as required by typographic tradition [...] Note: The rules for such tailorings are out of scope for CSS." | A Bengali tailoring that joins the yaphala after a vowel letter to it: 3 and 4 spacing opportunities where Flint's untailored extended grapheme clusters give 4 and 5 |
| `/css/css-text/letter-spacing/letter-spacing-201.html` | CSS Text 3 #break-prioritization: "CSS does not define prioritization of soft wrap opportunities." | A break after a zero width space preferred to the later opportunity after the preserved space that follows it, though the line fits there; Flint breaks at the last opportunity that fits |
| `/css/css-text/line-breaking/segment-break-transformation-punctuation-001.html` | CSS Text 3 #line-break-transform: "The rules for this operation are UA-defined in this level." Flint takes the CSS Working Group's draft rules (docs/interfaces.md) | Removing a segment break in Japanese between Japanese text and a Latin word or ASCII punctuation (Mozilla bug 1935148), where Flint's rules, the CSS Working Group's draft, keep a space beside a character of East Asian Width Na |
| `/css/css-text/line-breaking/segment-break-transformation-punctuation-002.html` | CSS Text 3 #line-break-transform: "The rules for this operation are UA-defined in this level." Flint takes the CSS Working Group's draft rules (docs/interfaces.md) | Removing a segment break in Japanese between Latin letters and full-width punctuation such as U+FF5E and U+30FB (Mozilla bug 1941096), which the draft's rules keep as a space |
| `/css/css-text/line-breaking/segment-break-transformation-punctuation-003.html` | CSS Text 3 #line-break-transform: "The rules for this operation are UA-defined in this level." Flint takes the CSS Working Group's draft rules (docs/interfaces.md) | Removing a segment break in Japanese between an English word and Japanese text, beside an ideographic space and full-width punctuation (Mozilla bug 1950321), which the draft's rules keep as a space |
| `/css/css-text/line-breaking/segment-break-transformation-ignorable-1.html` | CSS Text 3 #line-break-transform: "The rules for this operation are UA-defined in this level." Flint takes the CSS Working Group's draft rules (docs/interfaces.md) | Looking past default-ignorable characters (variation selectors, a soft hyphen, U+200E) for the characters beside a segment break (Mozilla bug 1927458); the draft's rules take the characters immediately before and after it |
| `/css/css-text/line-breaking/segment-break-transformation-currency-001.html` | CSS Text 3 #line-break-transform: "The rules for this operation are UA-defined in this level." Flint takes the CSS Working Group's draft rules (docs/interfaces.md) | Keeping a space beside currency symbols in Japanese (Mozilla bug 1940947): the draft's rules remove the segment breaks beside € (a symbol of width A next to a wide character in Japanese) and ₩ (width H) |
| `/css/css-flexbox/content-height-with-scrollbars.html` | CSS Overflow 3 #scrollbar-gutter-property: "Whether classic scrollbars or overlay scrollbars are used [...] is UA defined. [...] In the case of overlay scrollbars, no scrollbar gutter is present." Flint's are overlay scrollbars (above) | A classic scrollbar 15px high, whose gutter leaves a wrapping 100px column too short for its two 50px items, so that the second starts a column beside the first |
| `/css/css-overflow/abspos-relayout-with-scrollable-descendant.html`, its first subtest | CSS Overflow 3 #scrollbar-gutter-property: whether classic scrollbars or overlay scrollbars are used "is UA defined" | "a horizontal scrollbar should consume block-axis space" | none: they are overlays |
| `/css/css-values/viewport-units-scrollbars-root-properties-001.html`, and `viewport-units-scrollbars-compute.html` beside it, whose other 30 subtests ask the same of units outside the profile | CSS Values 4 #viewport-variants: under `overflow: scroll` on the root the units "are reduced in accordance with the initial containing block"; CSS Overflow 3 #scrollbar-gutter-property: which scrollbars are used "is UA defined" | Units less a classic scrollbar's 15px. Flint's overlay scrollbars leave the initial containing block as it is, and so the units |
| `/css/css-values/viewport-units-scrollbars-auto-vhw-001.html` | The same | Classic scrollbars 15px wide along the viewport's right and bottom edges, covering the 4px borders at the end edges of a 100vw by 100vh body |
| `/css/css-position/sticky/position-sticky-table-pixel-rounding.html` | CSS Cascade 5 #actual: "a user agent may not be able to make use of the value in a given environment [...] and may therefore have to approximate the used width" | Text drawn from whole pixels: columns 83.338px and 83.2px wide (CSS Tables 3, 64.138px and 64px with their padding) start the text after them 0.14px apart, which Flint, drawing glyphs at their fraction of a pixel, shows |
| `/css/css-flexbox/alignment/flex-align-baseline-table-001.html` and `/css/css-grid/alignment/grid-align-baseline-table-001.html`, 2 subtests each | CSS 2 §10.7: "In CSS 2, the effect of 'min-height' and 'max-height' on tables, inline tables, table cells, table rows, and row groups is undefined." | rows 50px tall, as if their cells had no `min-height` | 55px: Flint follows the row layout of CSS Tables 3, where a cell's height is taken for `auto` and its "other properties are conserved" |
| `/css/css-flexbox/intrinsic-size/row-005.html`, 2 subtests, and `row-008.html` beside it, 9 | CSS Flexbox 1, #intrinsic-main-sizes: "an implementation is conformant to CSS Flexible Box Layout if it conforms to either the Ideal Algorithm or the Web-compatible Algorithm" | the sizes of the ideal algorithm | those of the web-compatible one, the sum of the items' contributions |

`/css/css-text/letter-spacing/letter-spacing-212.html` is outside the profile by an `outside_profile` rule: it checks
letter-spacing on `<ruby>` annotations, and ruby is outside it.

Where a standard leaves a value to the user agent, Flint takes the one browsers share, so that pages and cases
written against them hold:

| Choice | The standard that leaves it open | Flint's value |
|---|---|---|
| The absolute-size keywords for the generic family monospace alone | CSS Fonts 4 §2.5, "Absolute Size Keyword Mapping Table": the user agent may fine-tune the keywords' sizes for different fonts | medium is 13px, and xx-small to xxx-large 9, 10, 12, 13, 16, 20, 26 and 39px, as Firefox and Chrome size them; a size in em or a percentage of a size that comes from a keyword follows it, and a family list naming any other family keeps the 16px sizes |
| The color schemes Flint supports | CSS Color Adjustment 1 §2.1: a user agent supports the schemes it chooses; an element's used scheme is the first of its `color-scheme` that is supported, else light | light only, the scheme its media environment prefers: `light-dark()` is its first color whatever `color-scheme` asks |
| How wide a table of auto width is by its percentage columns | CSS 2 §17.5.2.2: a percentage "represents a constraint on the column's width, which a UA should try to satisfy"; CSS Tables 3, computing column measures: a column's intrinsic percentage width "could end up overriding its max-content width". Its GRIDMAX is "the sum of the max-content width of all the columns", and does not say what then becomes of the percentages | its max-content width is at least what each percentage column needs at its share, and what the other columns need in what is left, 1,000,000px at most; its containing block holds it as any table. Where the percentages leave the others nothing, which no width satisfies, it fills its containing block, and adds nothing to the size of a box, a flex line or a grid track that is sized by it |
| How deep boxes may nest | None of the frozen standards says; `docs/specification.md` §11 has every limit documented, and one that is passed reported | Layout goes 512 levels deep, and an SVG scene 256, as deep as a document. A page past either is `RESOURCE_LIMIT` and never shown in part; an SVG file past it is a picture that does not load. Painting goes 2,052 levels deep, more than any page that layout takes needs: two for each box around another, counting the inline boxes that a block was split out of. It has 256 clips and layers open at once, the canvas's own clip among them and two for a layer, whose layers hold 16,777,216 pixels: a picture past either is `RESOURCE_LIMIT` |

## WPT: the event loop, Web APIs, scripts and security

Scope: the whole WPT families of F06, F07, F08 and F14: `console/`, `content-security-policy/`, `cookies/`, `cors/`,
`ecmascript/` for what ECMA-262 and ECMA-402 leave to browsers (F05, F20),
`encoding/`, `fetch/`, `FileAPI/`, `hr-time/`, `html/browsers/history/`, `origin/` and `sandboxing/`, `html/user-activation/`, `safe-passing-of-structured-data/` of `html/infrastructure/`, `html/semantics/scripting-1/`,
`document-metadata/` and `embedded-content/the-img-element/` beside it, which test the elements that F03 names (script, style, link, image, meta, base), the cases of `embedded-content/the-iframe-element/` whose name begins with `sandbox` or
`iframe_sandbox`, the `animation-frames/`, `atob/`, `microtask-queuing/`, `scripting/`, `structured-clone/`, `the-windoworworkerglobalscope-mixin/` and
`timers/` folders of `html/webappapis/`, `import-maps/`, `intersection-observer/`, `mimesniff/`, `mixed-content/`, `navigation-timing/`, `performance-timeline/`,
`resize-observer/`, `subresource-integrity/`, `url/`, `user-timing/`, WebCryptoAPI's `getRandomValues` and `randomUUID` cases, `webmessaging/`, `webstorage/` and `xhr/`. The folder
`referrer-policy/` is not in scope. The Referrer Policy standard is in all the same, as part of Fetch (F07, F14): its eight policies,
the `Referrer-Policy` header of a document, of a module script or a style sheet for what it loads, and of a redirect, the
`referrer` meta element, the `referrerpolicy` attribute of `script`, `link` and `img`, and `referrerPolicy` of `fetch` and
`Request`. The cases of the folders above exercise it, and the flint_webapi crate's own tests what they do not reach. What navigations
say, by `a`, `area`, `form`, script and `rel=noreferrer`, is in `tests/page/referrer_test.py`.

6,947 cases: 2,478 included (1,722 at `webapi`, 756 at `page`), 4,469 excluded; 193 included cases are partial.

### Cases that open a window

The page gate shows the windows of a case that its list calls `hosted`, and moves the focus to the one that was opened last, as a desktop does. Its supervisor
opens one without a deed of the user's, which the cases do not have: in the product `opened_test` holds that there is none for script alone. What the
others need, by what each was seen to stop at:

- the document of the other window, of its own origin: it is in another process (docs/specification.md §8.4), and script gets a SecurityError. That is most
  of them, those among them that call a function of `opener`;
- a window that has the sandbox of the frame which opens it, or a frame of another origin in it;
- a `javascript:` URL, or the navigation API;
- a `blob:` URL: flint opens no window for one, and a link to it goes to the case's own page (`url-in-tags-revoke.window.html`, whose other subtests are
  tests of flint's own);
- testdriver.js within an opened window: the runner serves the session's own page.

### Properties that only a script names

`properties-outside-profile` leaves out a case whose style declares a property that the flint_css crate does not support. 154 cases give one to
script alone, where that rule does not look: each is named by its id, with the property. In 13 others the subtests that name one are set
aside. That a property is not supported is no reason by itself; the reason is that no feature of F09 to F11 is it:

| Property | Nearest feature | Why it is not that feature |
|---|---|---|
| `overflow-clip-margin` | F10 overflow | A property of its own in CSS Overflow 3, not part of the overflow shorthand: how far past its box overflow: clip lets content paint. F10 asks for clipping and scrolling, which work without it. |
| `overlay` | F10 positioned boxes | Whether an element is in the top layer (CSS Positioned Layout 4), which the profile leaves out. |
| `frame-sizing` | F10 sizes; F14 | A frame as large as its document (CSS Sizing 4), with `requestResize()`, by which that asks for it. F10 sizes a frame as any replaced element. |
| `white-space-collapse`, `text-wrap-mode`, `white-space-trim` | F10 text wrap | Parts of `white-space` in CSS Text 4 alone. The flint_css crate takes `white-space` from CSS Text 3, where it is one property, and which gives all the wrapping and collapsing that F10 needs. |
| `text-wrap`, `text-wrap-style` | F10 text wrap | How lines are balanced or evened (CSS Text 4), not whether text wraps, which white-space says. |
| `wrap-inside` | F10 text wrap | Whether a line may break inside a box (CSS Text 4), which `white-space` says for its text. |
| `text-group-align` | F10 inline formatting | The lines of a block aligned as one group (CSS Text 4). |
| `text-underline-position`, `text-underline-offset`, `text-decoration-skip-ink`, `text-decoration-skip-spaces`, `text-decoration-inset` | F11 text decoration | Each a property of its own in CSS Text Decoration 4, not set by the text-decoration shorthand, whose four parts (line, style, color, thickness) flint holds. They move or interrupt a line that is drawn without them. |
| `text-emphasis-color`, `text-emphasis-position`, `text-emphasis-style` | F11 text decoration | Emphasis marks, which the rules by name leave out. |
| `text-shadow` | F11 box shadow | F11 names the shadow of a box and no shadow of text. |
| `image-orientation` | F11 images | An image is drawn by its own orientation, which is the initial value from-image. The property only turns that off, or turns the image further; F11 names object-fit and object-position alone. |
| `image-rendering`, `image-resolution`, `object-view-box` | F11 images, object-fit and object-position | How an image is scaled, its density, and a part of it as the view: none is fit or position. |
| `font-size-adjust` | F11 shaped text | A property of its own, which the font shorthand only resets to its initial value. It fits the size of a fallback font to the first one; F11 names no choice of fonts beyond shaping and bidi. |
| `font-language-override`, `font-optical-sizing`, `font-palette`, `font-variation-settings`, `font-synthesis`, `font-synthesis-weight`, `font-synthesis-style`, `font-synthesis-small-caps`, `font-synthesis-position` | F11 shaped text | Settings of a font's own features or of made-up faces. The font shorthand resets some and sets none. |
| `font-variant-ligatures`, `font-variant-numeric`, `font-variant-east-asian`, `font-variant-position`, `font-variant-alternates`, `font-variant-emoji` | F11 shaped text | Parts of `font-variant`, which the flint_css crate has with `font-variant-caps` alone. F11 names shaped text and no choice of a font's features; `font-variant: none`, which turns the ligatures off, is one of them. |
| `font-display` | §2 WOFF2 fonts, @font-face | A descriptor of what shows while a font loads. |
| `alignment-baseline`, `baseline-shift`, `baseline-source`, `dominant-baseline` | F10 inline formatting | What CSS Inline 3 splits `vertical-align` into, and which baseline a box gives. The flint_css crate has `vertical-align` as CSS 2 does, as one property. |
| `text-box`, `text-box-trim`, `text-box-edge`, `margin-trim` | F10 inline formatting, margin collapse | Trimming a box's first and last lines or margins. F10 names collapse, which happens without them. |
| `hyphens`, `hyphenate-character`, `hyphenate-limit-chars`, `hyphenate-limit-lines` | F10 text wrap | Hyphenation, which F10 does not name; automatic hyphens need a language's dictionary. |
| `line-break`, `hanging-punctuation`, `text-justify`, `text-autospace`, `text-autospace-size`, `text-spacing`, `text-spacing-trim`, `text-fit`, `text-group-align`, `word-space-transform` | F10 text wrap | Typographic refinements of CSS Text 3, 4 and 5 beyond breaking and aligning lines, which white-space, word-break, overflow-wrap and text-align give. |
| `block-ellipsis`, `continue`, `max-lines` | F10 overflow | Parts of line-clamp, which the manifest leaves out by name. |
| `scrollbar-gutter`, `scroll-axis-lock`, `scroll-target-group` | F10 scroll | The room for a scrollbar, where flint's are overlays that take none; a lock of the axis for touch and wheel, which no command gives; and links that follow the scroll position. |
| `flex-line-count` | F10 flexbox | A property of a later level (balanced flex lines), not in the frozen CSS Flexbox 1. |
| `reading-flow`, `reading-order` | F10 flexbox, grid | The order of the focus and of speech, not of layout. |
| `backface-visibility`, `perspective`, `perspective-origin`, `transform-style` | F10 2D transforms | 3D, which F11 leaves out. |
| `d` | F11 SVG path | The path attribute as a CSS property (SVG 2). Flint draws the attribute. |
| `orphans`, `filter`, `offset-path`, `offset-rotate`, `shape-outside`, `initial-letters`, `initial-letters-wrap`, `initial-letters-align`, `initial-sizing` | none | Printing, filters, motion paths, float shapes and drop caps, which the rules by name leave out. |

### Where a case runs

- `page` first: a case whose pages embed or open another document (a frame, `object` or `embed`, `window.open`),
  submit a form, use a form control, or drive input through testdriver; and four cases of
  `html/semantics/scripting-1` in which one step is a click or the attributes of focus and input (`autofocus`, `inert`,
  `accesskey`, `tabindex`), one that makes FormData of a form, and six that show an SVG image, which the runner of `webapi` does not draw; and ten more that
  need a second document, a `select` element, a mouse event, scrolling or Canvas 2D. Frames, controls, forms, input, scrolling and what
  script draws are the page worker's.
- `webapi`: every other testharness case or crashtest. A reftest compares pictures, which the page worker's gate makes, so
  it is `page`'s. `tests/webapi` loads each page with the flint_webapi crate's
  bindings, scheduling and checks, from WPT's server through the real network helper under transport's and
  policy's rules.

The server is test configuration only (`tests/webapi/webapi_test.py`, `wptserve.py`): the snapshot's own wptserve,
run by deps.lock's Python with only the packages the snapshot vendors, serves the snapshot on loopback at ports the
driver picks (HTTP, HTTPS and HTTP/2, which the frozen manifest's `.h2.` cases load from as wptrunner loads them), under WPT's names (`web-platform.test`, `not-web-platform.test` and their subdomains) and WPT's test
certificate, whose authority is the helper's only trust root. The runner resolves those names to `127.0.0.1` and
refuses every other name, so a run sends no DNS query and reaches nothing off the machine. The server is changed in
one way: it ends each TLS connection with a closure alert (close_notify). It delimits bodies of unknown length by
closing the connection, and closes TLS without the alert, while RFC 9112 §9.8, which the network helper follows
(docs/trust-register.md, "The network helper"), says:
Its ports are outside the range that the system gives connections, and reserved on the machine while it runs, so runs may go on side
by side; a run whose server ends says so and ends too.

> When encountering an incomplete close, a client SHOULD treat as completed all requests for which it has received
> either
>
> 1. as much data as specified in the Content-Length header field or
> 2. the terminal zero-length chunk (when Transfer-Encoding of chunked is used).
>
> A response that has neither chunked transfer coding nor Content-Length is complete only if a valid closure alert
> has been received. Treating an incomplete message as complete could expose implementations to attack.

Every process the driver starts is
sealed from GitHub logins (the D-Bus session bus disabled, a `gh` with no login first on `PATH`, empty tokens, a
`gh` configuration folder of the run's own).

### Rulings

- CSP: `securitypolicyviolation` events are in the profile, as how CSP Level 3 enforcement reports to the
  document. Delivering reports over the network (`report-uri`, `report-to`, the Reporting API) is not.
- `upgrade-insecure-requests` is in the profile (F08, F14), as Upgrade Insecure Requests states it: a document whose enforced policy has it, by
  a header or a `meta` element, and the frames made in it, ask over HTTPS for what they name by an `http:` URL. That holds for subresources,
  for what a frame shows, for every form's submission, and for a navigation of the page to the host and port that it is of; and for each
  redirect on the way. Another navigation goes where it says. An upgraded URL is asked of the session's `allowOrigins` as any other, and what
  is not upgraded is mixed content as ever. Each navigation carries `Upgrade-Insecure-Requests: 1` (§3.2.1): flint keeps no list of HSTS hosts.
- Encodings: TextDecoder and TextEncoder are UTF-8 only (F03, "Encoding UTF-8 only"); any other label is a
  RangeError. A case whose own page declares another encoding is excluded, as is one whose every subtest needs one; where
  some subtests are UTF-8, the others are set aside.
  A document whose `meta` names another encoding within its first 1,024 bytes, where HTML has it be, is refused before any of it runs. One
  that comes later is refused where the parser meets it, and the scripts before it may have run.
- An enforced policy that names `sandbox`, `require-trusted-types-for` or `trusted-types` refuses the document: these
  directives change what may run and Flint does not implement them (F08). It does so from a header and from a `meta` element, in which
  `sandbox` counts for nothing (HTML §4.2.5.3), and in a frame, which shows an empty document in its
  place while the console says `UNSUPPORTED`.
- Dynamic markup insertion: `document.write`, `writeln`, `open` and `close` are in the profile, through the HTML
  parser's script-inserted input (the insertion point, and the parser pausing and resuming as the HTML Standard's
  "dynamic markup insertion" says). The frozen manifest runs the 35 cases that use them at `webapi`, and script ordering
  in `html/semantics/scripting-1` depends on them.

### Judging a case

A case passes as wptrunner reads a testharness result (`tests/webapi/gate.py`'s `judge`): the harness's status is OK,
and every subtest passes, but for a partial case's subtests that are out of profile. Those are reported by name, case
by case, in the gate's output, and are never counted as passes. A subtest is out of profile only when it does not
pass and its message is, exactly and as a whole, the engine's error for an absent name of one of that case's
exclusions (`absent` in webapi.rules.json):

- the bare message a step's exception leaves, or testharness's
  `promise_test: Unhandled rejection with value: object "<Error>: <message>"`, whose `<Error>` must fit the form;
- one of the forms `<name> is not defined` (a ReferenceError), `<expression> is not a function`,
  `<expression> is not a constructor` or `<expression> is undefined` (TypeErrors), an expression being identifiers
  joined by dots and its name the last of them;
- the name one of the exclusion's `names`, as a whole identifier, or, for a `constructors` entry, the whole
  expression with `is not a constructor` (`File is not a constructor`, for File's constructor, but not `File is not
  defined`).

Two things more come from the manifest. A subtest it sets aside is out of profile whether it passes or not. And a
subtest it requires must have run: on a page with such subtests an uncaught error in one of the forms above for an absent name of its exclusions, after
which testharness.js reports the harness as ERROR and goes on, does not fail the case, since the required subtests show
that it did go on. Nor does the one error that a set aside entry gives as `ends_in`. Nor does a timeout of the harness there, when each subtest that did not end is one the manifest sets aside.

A case passes only if one of its subtests is in the profile: one that checks nothing fails the gate, and the manifest leaves it out
under the exclusion that takes its subtests.

No absent name is anything the profile keeps (`//tests/webapi:gate_test` checks it against the bindings' model), so a
real failure of Flint's can never be one. A passing subtest always counts, and any other failure is a failure. The
engine's TypeErrors name the expression they reached once the bindings land; until they do, those forms match nothing
and such subtests count as failures. `//tests/webapi:gate_test` holds the named cases: an out-of-profile failure, a
real failure that mentions an excluded name in passing, a pass, and each form.

### The interfaces scripts see

F07's "APIs outside profile absent" is `tables/webapi/profile.json`, applied to the snapshot's own Web IDL
(`interfaces/*.idl`) and checked whole by `//tables/webapi:bindings_test`: what it leaves out does not exist for a
page's scripts. It keeps 206 interfaces:

- DOM: events (`EventTarget`, `Event`, `CustomEvent`), the node tree (`Node`, `Document`, `XMLDocument`,
  `DOMImplementation`, `DocumentType`, `DocumentFragment`, `Element`, `Attr`, `NamedNodeMap`, `CharacterData`,
  `Text`, `Comment`, `ProcessingInstruction`), its collections (`NodeList`, `HTMLCollection`, `DOMTokenList`),
  `MutationObserver` and `MutationRecord`, `NodeIterator`, `TreeWalker` and `NodeFilter`.
- HTML: `HTMLElement` and the simple element interfaces (`html`, `head`, `title`, `base`, `link`, `meta`, `style`,
  `body`, headings, `p`, `div`, `span`, `a`, `area`, `template`, `img`, `picture`, `source`, `iframe`, unknown elements, and `script`), those of
  tables (`HTMLTableElement`, its sections, rows, cells, caption and columns, with the members that find, make and delete them), those of the other
  elements but `audio`, `video`, `track`, `slot` and `marquee`, with attributes that reflect a string or a boolean alone, `DOMStringMap`, `Window`,
  `Location`, `History`, `Navigator`, `Screen`, `Storage`, and the events `ErrorEvent`, `PromiseRejectionEvent`,
  `PopStateEvent`, `HashChangeEvent`, `ToggleEvent`, `PageTransitionEvent`, `StorageEvent` and `SecurityPolicyViolationEvent`.
  `navigator.plugins` and `navigator.mimeTypes` are a `PluginArray` and a `MimeTypeArray` without entries, as the standard has them for a browser
  that shows no PDF, which `pdfViewerEnabled` says flint is. So no object is a `Plugin` or a `MimeType`, whose interfaces are there by name.
- Input: `UIEvent`, `FocusEvent`, `MouseEvent`, `PointerEvent` (without coalesced and predicted events and the angles),
  `WheelEvent`, `KeyboardEvent`, `InputEvent` (without `dataTransfer` and target ranges), `ClipboardEvent` with the texts of its `DataTransfer` (without its
  files and items), `SubmitEvent` and `FormDataEvent`.
- Forms (F12): `HTMLFormElement`, `HTMLInputElement`, `HTMLTextAreaElement`, `HTMLSelectElement`, `HTMLOptionElement`,
  `HTMLOptGroupElement`, `HTMLButtonElement`, `HTMLLabelElement`, `HTMLFieldSetElement`, `HTMLLegendElement`, `ValidityState`,
  `HTMLFormControlsCollection`, `HTMLOptionsCollection` and `RadioNodeList`, and the `Option` constructor. An `input` whose type F12 does not name (`date`,
  `range`, `color`, `file` and the like) is a text field, as the HTML Standard says of a type that is not implemented, but for
  `tel`, `url`, `image`, `reset` and `button`, which Flint has. `files` of one whose `type` attribute is `file` is an empty `FileList` all the same, and takes
  another; of every other it is null. No file can be chosen, so every list is empty.
- Geometry and scrolling (CSSOM View): `getBoundingClientRect`, `getClientRects`, the `client`, `offset` and `scroll` members,
  `scrollIntoView`, `scrollTo` and its like on elements and the window, `elementFromPoint`, `scrollingElement`, and `DOMRect`,
  `DOMRectReadOnly` and `DOMRectList`. F10's scrolling and §8.2's `scroll` show them, and cases of the `page` gate use them. A
  scroll is instant whatever its `behavior`.
- `matchMedia`, with `MediaQueryList` and `MediaQueryListEvent` (CSSOM View): the media features are F09's, `width`, `height`, `orientation` and
  `prefers-color-scheme`, which is light. A query of any other is unknown, so false, and its `media` is as it was written.
- `IntersectionObserver` and `IntersectionObserverEntry` (Intersection Observer): `root`, `rootMargin`, `thresholds`, `observe`, `unobserve`,
  `disconnect` and `takeRecords`, and an entry's `time`, `rootBounds`, `boundingClientRect`, `intersectionRect`, `isIntersecting`,
  `intersectionRatio` and `target`. Not covered, and absent: `scrollMargin`, `trackVisibility` and `delay` of an observer, and `isVisible` of an entry.
- Canvas 2D (F11): `HTMLCanvasElement` (`width`, `height`, `getContext` for `2d`), `CanvasRenderingContext2D`, `ImageData`,
  `TextMetrics`, and `DOMMatrix` with `DOMMatrixReadOnly`, which `getTransform` gives: its numbers (`a` to `f`, `m11` to `m44`), `is2D`,
  `isIdentity`, `toFloat32Array` and `toFloat64Array`, without a constructor, transform methods or a text form. A context has rectangles, paths, fill, stroke and clip, `isPointInPath` and `isPointInStroke` of its own path, colors, line styles and dashes, transforms, `globalAlpha`,
  `save` and `restore`, `fillText` and `measureText` with `font`, `textAlign`, `textBaseline` and `direction`, `drawImage` of an
  `img` or a `canvas`, and image data in sRGB bytes. Gradients, patterns, `Path2D`, shadows, filters, compositing modes, stroked
  text, `toDataURL` and `toBlob` are not in F11 and do not exist. A canvas has at most 8 388 608 pixels, and all of them 64 MiB: one
  past that has no bitmap, which the console says. Its context has its state and its path all the same. A point counts as on a path within 1/2048 of a pixel,
  and as in a stroke where what `stroke` would paint covers half of a small square around it: a quarter of the line's width, and at most 1/16 of a pixel.
- SVG and MathML: `SVGElement` and `MathMLElement` (`nonce`, `style` and the event handlers) and `SVGScriptElement` (`type`).
  An SVG `script` element runs as one of HTML does.
- CSSOM: the style sheets, their rules, `@font-face` rules and their descriptors among them, and the declarations of a rule, a `style`
  attribute and `getComputedStyle`.
- `Window` keeps its document, location, history, navigator and screen, the viewport sizes, the members that reach
  other windows (`top`, `parent`, `frames`, `length`, `frameElement`, and `opener`, which is null), timers, animation frames, `queueMicrotask`,
  `alert`, `confirm`, `prompt`, `fetch`, `atob`, `btoa`, `reportError`, `performance`, `crypto`, both storages and its event handlers.
- `AbortController` and `AbortSignal` (DOM, Fetch): `abort`, `timeout`, `any`, `aborted`, `reason`, `throwIfAborted` and `onabort`; the `signal` of `fetch`, of a
  `Request` and of `addEventListener`. A signal that is aborted ends the fetch and its connection, and rejects its promise or the reading of its body, one
  that came whole and was not read among them. The timers of `AbortSignal.timeout` count among the page's 256.
- Messages (HTML): `postMessage` of a window, to a page's own documents, `MessageChannel`, `MessagePort`, `BroadcastChannel` and `MessageEvent`, and `structuredClone`. An
  `ArrayBuffer` and a port may be transferred. A page and its frames share one heap, and a message is copied all the same.
- `window.open` (HTML), where a host shows opened pages (docs/specification.md §8.4). The other window is in another process, so its opener gets what any
  origin may use of it, of the same origin too: `w.document` is a SecurityError, and a page that opens an empty window and writes into it fails there. Its
  `location.href` can be read where it is of the reader's origin, and `length` is 0 and `opener` null whatever they are. A `javascript:` or `data:` URL
  opens nothing and sends no window anywhere, and the console says so. Ports cannot go to another page. `Cross-Origin-Opener-Policy`
  is read of the document that comes, in a secure context: that of a response which redirects to it is not.
- `navigator.userActivation` (HTML): a key but Escape and a mouse button count, for 5 seconds, in the document that they went to, in those around
  it, and in those in it that are of its origin.
- `FileReader` (File API) for a `Blob` or `File`: `readAsArrayBuffer`, `readAsText`, `readAsDataURL`, `readAsBinaryString`, `abort` and its events. A text in an
  encoding other than UTF-8, by the label given or the type's `charset`, ends in a NotReadableError, which the console explains.
- Custom elements (HTML): `customElements` with `define`, `get`, `getName`, `whenDefined` and `upgrade`, and the constructors of HTMLElement and of the
  interfaces that inherit from it. An element may be an autonomous one or, by `is`, a customized built-in one. Its callbacks run as the operation ends that
  they tell of, those of what a user did in a microtask, and `connectedMoveCallback` tells of `moveBefore`. `:defined` matches, in selectors and styles, each
  element but one that waits for its definition or whose constructor failed. The document's parser has the constructor of a defined name make
  the element, before it has attributes, children or a parent; `document.write` and its like throw meanwhile. What a fragment's markup has is upgraded as it comes into the document. Not covered, and absent: scoped registries (`new CustomElementRegistry`, `initialize`, `customElementRegistry`).
- ElementInternals (HTML): `attachInternals` gives an autonomous custom element its one, unless the definition's `disabledFeatures` name `internals`, with
  `shadowRoot`, a closed one too, and `states`, a CustomStateSet, which `:state()` asks of in selectors and styles. An element whose definition has `formAssociated` is its form's as a
  control is: `elements` of the form and of a `fieldset`, `label`, `:enabled` and `:disabled` count it, and its internals have `form`, `labels` and `setFormValue`, whose value
  is submitted. `setValidity` says what is wrong with it, and with what message and where: the form's checks, `validity`, `willValidate`, `validationMessage`, `checkValidity` and
  `reportValidity` go by that. Its definition's `formAssociatedCallback`, `formDisabledCallback` and `formResetCallback` tell it of its form, of whether it is disabled and of a reset.
  Flint keeps no state to give back to an element, so nothing calls `formStateRestoreCallback`. Not covered, and absent: the ARIA members.
- Shadow trees (DOM, HTML, CSS Shadow): `attachShadow`, of every option but `customElementRegistry`, and `shadowRoot`; of `ShadowRoot` `mode`, `delegatesFocus`, `serializable`, `slotAssignment`,
  `clonable`, `host`, `onslotchange`, `innerHTML`, `getHTML`, `setHTMLUnsafe`, `activeElement`, `styleSheets`, `adoptedStyleSheets`, `elementFromPoint` and `elementsFromPoint`, which browsers have there and the standard has of documents alone; `slot`, `assignedSlot`, and of `HTMLSlotElement` `name`,
  `assignedNodes`, `assignedElements` and `assign`. Events go through slots and roots, each listener sees the target and related target of its own tree, and `slotchange` comes after the
  mutation observers. A node that a slot was given by hand is the slot's as it comes to the host, which the DOM Standard puts off until the next assignment and browsers do not. Styles and
  boxes follow the flat tree; `:host`, `:host()` and `::slotted()` match, in `querySelector` and `matches` too. Within these two `:is()`, `:where()` and `:not()` take compounds alone, and only a pseudo-element may follow `::slotted()`, where Selectors 4 has `:is()` and `:where()` too.
  A style sheet in a shadow tree that has the same text as another one there, or is the same object, counts once among the 1,000 that may apply to shadow trees,
  and so do its rules. The Tab key goes through a host's tree and a slot's content where these are, each in its own order; a slot without a box is no stop itself.
  A host that delegates the focus gives it to what has it in its tree already, else to the first there with `autofocus`, else to the first that can have it, for
  `focus()` and for a press of the pointer. A `template` with `shadowrootmode` declares a root in a
  document's markup and in what `setHTMLUnsafe` and `parseHTMLUnsafe` read, with `shadowrootdelegatesfocus`, `shadowrootclonable`, `shadowrootserializable` and `shadowrootslotassignment`, which a template's IDL attributes reflect; in `innerHTML` and for
  `DOMParser` it is a template. Not covered: `::part()` and `exportparts`; `:host-context()` and `:has-slotted`; `@font-face` of a shadow tree's sheet, which gives no font.
- `DOMParser` (HTML): `parseFromString` for `text/html` and for the four types of XML. The document has no window, and its scripts do not run. A string that is no
  well-formed XML gives a document whose root is a `parsererror`. A CDATA section is a part of the text around it, and the markup of an XML document cannot be read
  back (`outerHTML`, XMLSerializer).
- `ResizeObserver` (Resize Observer), with `ResizeObserverEntry` and `ResizeObserverSize`: `observe` of the content box, the border box or the content box in
  pixels of the device, which are those of CSS; `unobserve` and `disconnect`. Every line is horizontal, so the inline size is the width. An element of an `svg`
  element is as large as the rectangle around what it shows.
- `performance` (High Resolution Time, Performance Timeline, User Timing, Navigation Timing): `now`, `timeOrigin`, `mark`, `measure`, `clearMarks`,
  `clearMeasures`, `getEntries`, `getEntriesByType`, `getEntriesByName`, `timing`, `navigation` and `toJSON`, and `PerformanceObserver` for the types of entry
  that Flint has: `mark`, `measure` and `navigation`. An observer of another type is told of nothing, which the console says. The time origin is when the
  document's response came to the page. The page is not told what was before it: the times of redirects, of the connection, of the request and of the document
  before are 0 in the navigation's entry, and so are the sizes of the response; its protocol is empty. In `performance.timing` the first of these are the time
  origin's. Not covered, and absent: entries of resources (`clearResourceTimings` and `setResourceTimingBufferSize` have none to act on), paints, long tasks, events and
  layout shifts, `navigationId`, and of a navigation's entry `deliveryType`, `serverTiming`, `notRestoredReasons` and the rest that Flint has nothing to say of.
- The rest: `console`, `Crypto` (without `subtle`), `URL`,
  `URLSearchParams`, `TextEncoder`, `TextDecoder`, `Blob`, `File`, `FormData`, `Headers`, `Request`, `Response`,
  `XMLHttpRequest` and its event targets, `ProgressEvent`, `DOMException` and `QuotaExceededError`.

An `iframe` shows a document of the page's own origin in a window of its own, whose realm is another of the page's agent: from an
address, `srcdoc`, a `javascript:` or `blob:` URL, or empty. The page and its frames have one event loop and one session history.
A document of another origin is blocked (F14), and so are those whose origin is opaque: a `data:` URL's, and one in a `sandbox`
without `allow-same-origin`, as the table below says. It is not fetched, or not shown where a redirect leads to it; the frame has
an empty document in its place, `contentDocument` is null, and the element's `load` event fires. Script sees of its window what
HTML §7.2.1 lets any origin see; the same holds for a frame that `document.domain` parts from the page. The same goes for a document that `frame-src`,
`frame-ancestors` or `X-Frame-Options` keeps out. A page has at most 256 frames, 16 deep. `object`, `embed` and `frame` show no document: an `object` without `data` shows its fallback content, the children in it.

A frame's document has what the `sandbox` attribute of each frame around it allows (HTML §7.1.5). The attribute is read as the frame sets
out, and a change of it counts for the next document. The console says what is refused.

| Word | What it allows | Without it |
|---|---|---|
| `allow-same-origin` | The page's origin | flint has no origin of its own to give. A document from an address is not shown, nor is an empty one or a `srcdoc` whose scripts would run. An empty one or a `srcdoc` whose scripts do not run is shown, and the page sees it as one of its own origin |
| `allow-scripts` | Scripts, `autofocus` and the refresh of a `meta` element | None of them |
| `allow-forms` | The submission of forms | None, by a button or by script |
| `allow-modals` | `alert`, `confirm` and `prompt`, and the question of `beforeunload` | They return as if dismissed, and nobody is asked |
| `allow-popups` with `allow-popups-to-escape-sandbox` | To open windows, by `window.open`, a link or a form | None is opened, `window.open` gives null, and a link or a form does nothing. With `allow-popups` alone the window would have the frame's sandbox, which flint cannot give another page: none is opened then either |
| `allow-top-navigation` | To send the page elsewhere: by its `location`, by a link or a form, or through the history | A `SecurityError` of `location`; the others do nothing |
| `allow-top-navigation-by-user-activation` | The same for five seconds after the user pressed a key or a button in the document, in one in it, or in one of its origin around it | The same |

A document in a sandbox sends the documents in it and around it elsewhere, but for the page's own, and none beside it. Of other
pages it sends and closes those that it opened, and finds none by its name. None in a sandbox sets
`document.domain`. `allow-downloads`, `allow-pointer-lock`, `allow-orientation-lock`, `allow-presentation`, `allow-storage-access-by-user-activation` and
`allow-top-navigation-to-custom-protocols` count for nothing: flint has none of what they allow.

A document that is shown without `allow-same-origin` still asks as the page's own where its user sends a document around it elsewhere, by a link or by a
form with `allow-forms`: the request has the page's origin in `Origin` and its `SameSite` cookies. By the standard its `Origin` is `null`, and it
comes from another site.

An `Integrity-Policy` header has the scripts and style sheets of a document refused that are asked for without integrity metadata
(Subresource Integrity §3.10); the reports that it and its report-only form ask for are not sent.

The hashes of integrity metadata are separated by any ASCII whitespace. By the letter of Subresource Integrity §3.3.3 only a space
separates them, and a hash that a line break or a tab follows is then not base64 and is left out: a resource that does not have that
hash would pass, or a weaker hash beside it would decide. The grammar of the `integrity` attribute has tabs, and the standard's own
example breaks the line after a hash.

`innerText` gives the text of an element that is rendered as it is (HTML §3.2.7): white space collapsed, hidden text left out, line
breaks where blocks, `br` and rows are, and tabs between cells. Text that `::first-line` or `::first-letter` changes is as it is without
them.

Left out, as outside F06–F08 and F14 or the frozen scope: Trusted Types (dropped from unions such as
`setTimeout`'s handler and `innerHTML`'s value), the Sanitizer API (`setHTMLUnsafe` throws a NotSupportedError for its `sanitizer`
option, so that markup a page wants sanitized is never set as it is), streams (`body`, `stream()`, `textStream()`), `SubtleCrypto`, ranges, XPath and XSLT, `print`, XML responses (`XMLHttpRequest.responseXML`, and `response` where `responseType` is
`document`, give the document of an HTML response and null for an XML one), File's constructor (the file-reading exclusion: FormData's entries are Files, but
scripts make none).

Image maps are left out too: no sentence of the specification names them. Scripts read and set the members that reflect their attributes, `useMap` and
`isMap` of `img` and `coords` and `shape` of `area`. A click on a picture with `usemap` is the picture's, wherever it is, and no `area` is followed by
it; a link around a picture with `ismap` is followed as it is, without the coordinates of the click.

### Exclusions

| Name | Contract | Cases it removes |
|---|---|---|
| `tentative` | §3 D09: conformance scope is fixed at contract baseline | Cases WPT marks tentative |
| `workers` | §2 Excluded: service/shared/dedicated workers | Worker globals, and pages that start a worker or a worklet, their own way or through the security-features helper |
| `xml-documents` | §2: supported documents are UTF-8 HTML | XML documents, and responses read as XML documents |
| `encodings` | F03: encoding UTF-8 only | Decoding, encoding or sniffing an encoding other than UTF-8 |
| `cross-origin-documents` | §2 Excluded; F14 | Embedding or opening a document of another origin (cross-origin fetches stay in, under F14) |
| `streams` | F07: Headers/Request/Response, Fetch | ReadableStream, WritableStream, TransformStream, and bodies read or sent as streams |
| `file-reading` | F07: Blob and FileReader | File's constructor, FileReaderSync |
| `web-crypto-subtle` | F07: crypto.getRandomValues and randomUUID | SubtleCrypto and CryptoKey |
| `csp-outside-profile` | F08's list of directives | Directives F08 does not name, and CSP reports over the network |
| `fetch-outside-profile` | F07, F14 | Fetch metadata, ORB/CORB/CORP, fetchLater, keepalive, priority, compression dictionaries, connection pooling, local network access, stale-while-revalidate, media Range requests, redirect-navigate |
| `transports-outside-profile` | F07: APIs outside profile absent | WebSocket, EventSource, WebTransport, sendBeacon |
| `media-elements` | §2 Excluded: audio/video playback | Audio and video |
| `web-assembly` | §2 Excluded | WebAssembly |
| `custom-elements` | F04, F07: APIs outside profile absent | Scoped registries and the ARIA members of ElementInternals; and one subtest that sees an element of the document's markup before its `nonce` is hidden |
| `domparser-xmlserializer` | F04, F07: APIs outside profile absent | XMLSerializer |
| `trusted-types` | F04, F07, F08: APIs outside profile absent | Trusted Types, and the CSP directives and keyword that turn them on |
| `shared-memory` | F05: out of profile, SharedArrayBuffer/Atomics | SharedArrayBuffer and Atomics |
| `document-open` | F03: document.write for active synchronous parser scripts only | Writing into a document that no parser reads |
| `window-open` | F07: APIs outside profile absent | Cases that open another window, by `window.open` or a link or form with `target=_blank`, and need more of it than flint has; the page gate runs the others, which are `hosted`, with a host that shows their windows ([below](#cases-that-open-a-window)) |
| `not-automated` | §14: suite-native harnesses | Manual and visual tests, which WPT's runner does not run |
| `javascript-urls` | F14: no file:// or javascript: top-level navigation | Navigating the page itself to a `javascript:` URL, by `location` or a link |
| `range` | F04, F07: APIs outside profile absent | Range and Selection (`document.createRange`) |
| `filesystem-urls` | F07: APIs outside profile absent | Scripts at a `filesystem:` URL, which no standard has |
| `resource-timing` | F06: performance.now with its marks, measures, navigation entry and observers; F07: APIs outside profile absent | Entries of resources and paints, `navigationId`, and what a navigation's entry would say of the time before its response came: redirects, the connection, the document before, the sizes of the response |
| `sanitizer` | F04, F07: APIs outside profile absent | The Sanitizer API, `setHTML` and the `sanitizer` option of the unsafe methods |
| `contradicts-the-standard` | §14: correcting objectively erroneous inclusion | Cases and subtests that expect what the frozen standard, or their own page, rules out: below |
| `content-codings` | F02: chunked/gzip responses | Bodies in br or zstd: one in a coding that is not supported is given as it came |
| `over-budget` | §11: JS heap 128 MiB, decoded resource 16 MiB each, 10 million steps a task | An array of ten million elements, a body of 27 MB once decoded, a test of 1.7 million assertions in one task, and `navigation-start-post-before-unload.html`, which waits three seconds in an empty loop: that takes 10 million steps in less. Flint's `frames_test` has what it is about, with a wait of 300 ms |
| `origin-interface` | F07: APIs outside profile absent | The Origin interface, and `originAgentCluster` of a window |
| `top-layer` | F07, F12 | Cases of `/html/user-activation/` that ask for the activation by `requestFullscreen()` |
| `web-animations` | F07: APIs outside profile absent | `Element.animate` and `DocumentTimeline` |
| `cross-origin-isolation` | F07: APIs outside profile absent | A page that asserts `self.crossOriginIsolated` |
| `image-bitmap` | F07: APIs outside profile absent | `createImageBitmap` and OffscreenCanvas: one case, and subtests of five more |
| `image-formats` | §5: libpng, libjpeg-turbo | Cases that wait for GIF images to load, and eight subtests of `update-the-source-set.html`, whose `source` names the type `image/gif`, or in one `image/x-icon`; two of `image-loading-lazy.html`, whose data: and blob: URLs hold GIF images |
| `vertical-writing` | §2: vertical writing excluded | Two subtests of `sizes/sizes-auto.html` with `writing-mode: vertical-rl` |
| `contradicts-frozen-standard` | §3 D09 | Three cases, and subtests of nine more, of `/html/semantics/`, whose expectation a frozen standard contradicts: below |
| `image-maps` | §9: the profile is finite, and names no image map | `usemap-casing.html` |
| `test-proxy` | §3 D09: WPT exercises the actual executable | One subtest that needs the proxy WPT's runner puts before its server |
| `either-outcome` | §14: the same | Subtests where the frozen standards permit what they expect and what Flint does: below |
| `ancestor-origins` | F07: APIs outside profile absent | `Location.ancestorOrigins` |
| `reporting` | F08's directives; F07: APIs outside profile absent | Cases that learn of a violation by a report, over the network or by ReportingObserver |
| `navigation-api` | F07: APIs outside profile absent | `window.navigation` |
| `font-loading` | the same | `document.fonts` |
| `embedded-objects` | F14's frames | A document in an `object` element |
| `forms-outside-profile` | F12's list of input types | An input of the type `image` |
| `dialogs-and-print` | §2 Excluded: printing | `print` |
| `url-credentials` | §12 S02: no URL userinfo | A fetch from a URL with a user name and a password |
| `selectors-outside-profile` | F09's list of selectors | Cases that ask `:lang()` alone what a `meta` element's Content-Language is |
| `printing` | §2 Excluded | Print reftests |
| `properties-outside-profile` | F10, F11: no feature uses it | `zoom`: five cases, and three subtests of a sixth; multiple columns: one case; 3D transforms: a subtest each of two cases of `/intersection-observer/` |
| `layout-observers` | F07: APIs outside profile absent; IntersectionObserver with its root, root margin and thresholds | Of IntersectionObserver, `scrollMargin`, `trackVisibility`, `delay` and `isVisible`: the cases of `v2/`, those of scroll margins, and seven subtests of `idlharness.window.html` |
| `recorded-choice` | §3 D09 | Five cases of `/intersection-observer/` that expect what the standards leave to the user agent, where Flint chose another: below. `scrollbars.html` of `/resize-observer/`, which expects scrollbars to take room: Flint draws none (CSS Overflow 3 leaves it to the user agent). `structured-cloning-error-stack.window.html`, which expects errors to have a `stack`: no frozen standard gives script one |
| `page-cache` | §4: Worker owns transient DOM/realm | `/performance-timeline/not-restored-reasons/`: documents kept whole to be shown again |
| `svg-outside-profile` | F11: SVG basic shapes | Three cases of `/intersection-observer/`: an `image` element within an `svg` element, and a shape's place in `vh`. Nine of `/mixed-content/gen/`, which follow a link within an `svg` element |
| `image-decode` | F04, F07: APIs outside profile absent | `HTMLImageElement.decode()` |
| `canvas-outside-profile` | F11's Canvas 2D | `toBlob` and `toDataURL` of a canvas |
| `open-fault` | §14: a fault, and no limit of the profile | `template-for-namespace-customized-builtin.html`. A `template` with `for` whose `is` names a defined customized built-in element is not to patch: HTML, "prepare content patching", returns false for one. Flint makes the element where the document's parser comes to it, and patches with it all the same. The case comes in when that is mended; its two other subtests write into a document with no active parser |

Of Resize Observer, Flint has one behaviour that the text does not give, as a frozen case and the browsers have it: `observe` of an element that the
observer has already, for the same box, changes nothing. The text observes it anew, so that the observer is told of it again; `notify.html` expects no error of
a loop where a callback does so.

Of Intersection Observer, Flint has two behaviours that the text does not give, as the frozen cases and the browsers have them:

- `isIntersecting` is false until the lowest threshold is reached. The text, "update intersection observations", step 11, has it true as soon as
  the rectangles meet or touch. `initial-observation-with-threshold.html` and `isIntersecting-threshold.html` expect the first: a page that asks
  for half of an element is not told that it is there at a tenth.
- A percentage of `rootMargin` at the top and bottom is of the root's height. The text has every percentage "relative to the width of the undilated
  rectangle"; `root-margin.html` expects the height.

`recorded-choice` leaves out these cases of `/intersection-observer/`:

| Case | What it expects | Flint |
|---|---|---|
| `svg-intersection-with-fractional-bounds.html` and `-2.html` | Rectangles of SVG shapes to a ten-thousandth of a pixel | Lengths of layout are 64ths of a CSS pixel (CSS Cascade 5 #actual: a user agent may approximate the used width), so 408.1 is 408.09375 |
| `inline-client-rect.html` | A space that is a whole number of pixels wide, as `offsetLeft` rounds it | The width that the font gives, 4.15625px |
| `text-target.html` | A `br` element with a rectangle | A line break makes no box, so it has none, and `getBoundingClientRect` of it is all zeros |
| `img-lazy-loading-not-blocked-by-img-outside-viewport.html` | An image to load whose PNG has wrong checksums, that of its data and that of its chunk | The file is refused, and `error` fires. `image-loading-lazy-in-viewport-dynamic.html` and its like hold what the case is about |

`either-outcome` leaves out the eleven cases of `/html/semantics/document-metadata/the-meta-element/` that ask for a dark color scheme by a
`meta` element: a user agent supports the schemes it chooses (CSS Color Adjustment 1 §2.1), and Flint's is light alone.

`either-outcome` sets aside a subtest of `/html/semantics/document-metadata/the-link-element/link-rel-attribute.html` too, "Removing stylesheet from link rel
attribute should remove the stylesheet for shadow DOM". It puts a `link` into a shadow tree and wants its sheet in effect in the same step, where HTML fetches
the sheet first. Flint does the same as its subtest for the document: the sheet counts once it has loaded, and no longer once `rel` stops naming it.

`contradicts-frozen-standard` takes out, of `/html/semantics/embedded-content/the-img-element/`:

- `remove-attribute-src.html`, which expects `currentSrc` to be empty as soon as the `src` attribute is removed. The HTML Standard empties it
  in a task: "Change the current request's current URL to the empty string."
- Two subtests of `relevant-mutations.html`, which expect a `source` put after an `img` or taken from there to change nothing. The insertion
  and the removing steps of `source` count for "each child of parent's children, if child is an img element".
- Four more of its subtests, which expect a `picture` that is inserted with its `img` to change nothing. The insertion steps run for each
  descendant that comes with it, and those of `img` say: "If insertedNode's parent is a picture element, then, count this as a relevant
  mutation for insertedNode."
- "async pending request test" of `img.complete.html`, which expects `complete` to be false as soon as a loaded image has another `src`.
  `complete` is true while "the img element's current request's state is completely available and its pending request is null", and the
  pending request is made after "Queue a microtask to perform the rest of this algorithm". Flint passed this subtest before it kept the two
  requests.
- `update-src-complete.html`, whole, whose one test expects the same of an image that has loaded. Flint passed it before it kept the two requests.
- "img with empty srcset" and "img with picture parent" of `null-image-source.html`, which expect no `error` event at an `img` without a source.
  "If selected is null", the steps fire one where the element "has a src attribute or it uses srcset or picture". Flint passed both before it
  told the element so.
- "Without srcset" of `empty-src-no-current-request.html`, which expects a lazy image with an empty `src` to have no `error` event until it
  is inserted. "If selected is null", the steps queue the task that fires `error` and return, before the one that holds a lazy fetch.
- Two subtests of `current-pixel-density/pixel-density-lifecycle.html`, which expect one request for an image whose `picture` is inserted a
  microtask after the image got its source. The insertion counts, as above. The current request has the same URL then, but is unavailable,
  and there is no pending request: the steps that ask for nothing more are for a pending request, or for a current one that "is partially
  available".

and of the rest of `/html/semantics/`:

- Three subtests in each of the four cases `the-img-element/sizes/parse-a-sizes-attribute-*.html`. `(min-width:calc(0))` is no condition on a
  length: CSS Values 4 says that expressions such as `calc(0)` "do not match <zero>; only literal <number-token>s do". `calc(0px / 0)` and
  `calc(-1px / 0)` are sizes: NaN "is censored into a zero value", and what is out of range is clamped to it, so each is 0.
- One subtest of `document-metadata/styling/LinkStyle.html`, which expects an alternate style sheet's `link` without a title to have no sheet.
  That "the title attribute must be specified on the link element, with a non-empty value" binds the author; the sheet is made, its
  alternate flag set.
- `document-metadata/the-style-element/no-browsing-context-import.html`, whose style element imports `/css/support/a-green.css` in a document
  of `createHTMLDocument`. The base URL of that is `about:blank`, against which no such URL parses. The flint_webapi crate's own test
  `a_style_element_of_a_document_without_a_window_loads_what_it_imports` has one import an absolute URL.
- `document-metadata/the-style-element/style-load-after-mutate.html`, which expects `load` at a style element whose `@import` names a file that
  the snapshot does not have. "If the attempts to obtain any of the style sheet's critical subresources failed for any reason (e.g., DNS error,
  HTTP 404 response, [...])", the event is `error`. Flint passed it before a sheet's load failed with what it imports.
- `document-metadata/the-base-element/base_multiple.html`, which expects a link with an empty `target` to open where a `base` element says.
  "If element has a target attribute, then set target to that attribute's value"; a `base` element counts otherwise.

`contradicts-the-standard` sets aside three subtests of
`/content-security-policy/style-src/inline-style-allowed-while-cloning-objects.sub.html`, whose policy is
`style-src 'self'`:

- Subtests 19 and 20, which the page leaves unnamed, expect the computed background of `ops`, and of its clone, to be that
  of `violetOps`. The policy blocks the `style` attribute that gives `ops` its background, and script gives `violetOps`
  the same one, which the policy allows. The page itself asserts that `ops.style.background` and the clone's are empty.
- "non-HTML namespace" expects `getAttribute("style")` of an `svg` element to be empty as its attribute is blocked. The HTML
  Standard says of a blocked attribute only that "the style rules defined in the attribute's value must not be applied to
  the element": the attribute keeps its text. What the subtest goes on to check, that a style which script sets on
  an `svg` element is its clone's too, the flint_webapi crate's own tests hold.

It sets aside ten subtests of `/html/semantics/scripting-1/the-script-element/text-module/ignore-content-type.any.html`,
whose Content-Type has a character past U+00FF. WPT's server cannot write such a header and answers 500, and a module
whose response is not ok does not load. Chrome, Firefox and Safari fail these subtests too.

It leaves out two cases of `/html/semantics/scripting-1/the-template-element/template-for/`, each of one subtest. The
`flint_webapi`'s own tests hold what the standard says there.

- `template-for-eof.html` expects a patch's markers to be gone when the file ends inside its template. The HTML Standard
  removes them at the template's end tag; its steps for an end-of-file token ("in template") close the template and leave
  them. Chrome removes them and passes this case: the entry says nothing of how browsers do.
- `template-for-move-cross-document.html` expects the node before `#after` to be the text "A". The page's own `script`
  element stands between them.

It sets aside six subtests of `template-for-shadowrootmode-not-attached.html` there, which expect a `template` with `shadowrootmode` and `for` to patch where it
declares no root. HTML, "in head", has such a one inserted as it is: "insert an element at the adjusted insertion location with template, insertionLocation, and
true, and return", before `for` is looked at.

It sets aside, where the pinned text says otherwise:

- `/fetch/api/redirect/redirect-origin.any.html`, two subtests that expect no `Origin` on a same-origin POST. Fetch's "append a
  request `Origin` header" gives every request that writes one.
- `/fetch/api/basic/scheme-blob.sub.any.html`, one that expects a Blob of the type "invalid" to have none. The File API drops a
  type only for characters outside U+0020 to U+007E.
- `/xhr/send-authentication-cors-setrequestheader-no-cred.htm`, one that expects a failed synchronous `send()` to return. XHR's
  request error steps throw.
- `/fetch/h1-parsing/lone-cr.window.html`, one that expects "Header: Value", CR LF and LF to be refused for a lone CR. There is
  none in it: each CR has its LF.
- `/cookies/origin-bound-cookies/port-bound-cookies.html`, left out: it expects cookies to be kept apart by port. RFC 6265 §8.5 says
  they are not. Chrome, Firefox and Safari fail it.
- `/content-security-policy/generic/only-valid-whitespaces-are-allowed.html`, two, and `/content-security-policy/parsing/invalid-bytes.html`, eight, that expect a
  directive with a control character in its value to be dropped. Content Security Policy's parsing drops what is not ASCII alone; the value is then a
  source that matches nothing.
- The two `consume-empty` cases of `/fetch/api/`, the subtest that expects an empty FormData's body to be empty text. The
  `multipart/form-data` encoding ends with its closing boundary.

- `/cookies/attributes/attributes-ctl.sub.html`, one that expects a cookie whose attribute is `Secure` and a tab to be set by a page of
  plain http. RFC 6265bis has white space around an attribute's name removed, and a Secure cookie refused there.
- `/html/semantics/scripting-1/the-script-element/module/dynamic-import/string-compilation-other-document.html`, four that expect
  `import()` in code that another window's `eval` or handler compiled to resolve in that window. HTML's HostLoadImportedModule takes the
  referencing script's settings object, which is the page's.
- `/html/semantics/scripting-1/the-template-element/template-for/template-for-multiple-cases.html`, those that cut the markup into pieces of
  a whole number of characters and lose the rest: the last characters, `</template>`'s among them, are never parsed, and only that end tag
  takes a patch's markers away. Its "Unclosed element in template content with only start" expects text that, by the case's own first
  scenario, the patch deletes.

It leaves out, each by a `contradicts_frozen` rule:

- `option.html` and `textarea.html` of `/fetch/security/dangling-markup/`: they expect a form not to be sent for a control whose markup does
  not end. HTML's form submission algorithm has no such step.
- `template-for-invokes-pagehide-with-end.html` and `-without-end.html` of `template-for/`: they expect `pagehide` as an iframe is removed. HTML:
  "This happens without any unload events firing (the element's content document is destroyed, not unloaded)".
- `/content-security-policy/img-src/revalidated_image_reports_once.html`: it expects one violation of a report-only policy for an image. Content Security
  Policy asks the policy of the request and again of its response, and has each answer reported.
- `/xhr/open-url-multi-window-4.htm`: it expects an `error` event of a request whose window went with its iframe. HTML, aborting a document,
  has the fetch canceled, "discarding any tasks queued for them".
- `/html/semantics/embedded-content/the-img-element/source-media-outside-doc.html`: it expects `currentSrc` to be the address that a changed media
  query chooses, `data:,b`, though that is no image. HTML, "Reacting to environment changes", has the new request pending until its image is there.

Flint goes beyond the pinned HTML Standard in one check. A script element whose module is in the module map already gets it from there,
with no fetch and so, by the standard's text, no check of the page's policy: a `modulepreload` link, whose request counts as "not
parser-inserted", would let a parser-inserted script past `strict-dynamic`. Flint checks such an element against the policy as if it
fetched, and counts a hash only if the module was checked against it. `script-src-strict_dynamic_modulepreload_parser_inserted_module.html`
and `script-src-strict_dynamic_modulepreload_integrity_mismatch.html` of `/content-security-policy/script-src/` expect this.

`either-outcome` leaves out `/xhr/abort-after-stop.window.html` too, which expects an `abort` event of a request that `window.stop()` ends. HTML has the
fetch canceled, "discarding any tasks queued" for it, and does not say what its request is told; Flint fires `error`.

`either-outcome` also leaves out `/fetch/http-cache/partial.any.html` and `post-patch.any.html`: RFC 9111 lets a cache store a
partial response (§3.3) or the content that answers a POST (§9.3.3 of RFC 9110) and asks none to. It leaves out
`history_pushstate_too_many_calls.optional.html` and `history_replacestate_too_many_calls.optional.html` too, which want a limit on how
often a page may call them: the HTML Standard allows one and asks for none; and `location_replace_session_history.html`, which waits for a page
kept for the history to show again: HTML leaves it to the user agent to keep one. Three subtests each of the two `_ordering` cases of that limit,
which tell what comes before it, go with it, and one of `/cookies/value/value.html`, a cookie with an LF inside, whose response the network helper
rejects, as RFC 9110 §5.5 allows. And it sets aside the three subtests of
`/fetch/h1-parsing/status-code.window.html` that take a status of one or two digits, which RFC 9112 §4 calls no status code.

`either-outcome` sets aside four subtests of the same `ignore-content-type.any.html`, whose Content-Type has a CR or an LF
inside. RFC 9110 §5.5 has a recipient "either reject the message or replace each of those characters with SP". Flint's
network helper rejects it; Chrome and Firefox load the module.

## WPT: forms, focus and input events

Scope: `html/semantics/forms/`, `html/interaction/focus/`, `focus/`, `input-events/`, `pointerevents/` and `uievents/` (F12).

1,480 cases: 574 included, all at `page`, and 906 excluded; 59 included cases are partial.

Controls that F12 does not list and Flint has all the same are in: `input` of the types `tel`, `url`, `reset` and `button`, `fieldset` and `legend`.

### Exclusions

| Name | Contract | What it removes | Cases |
|---|---|---|---|
| `not-automated` | §14: suite-native harnesses | Manual tests | 63 |
| `tentative` | §3 D09 | Cases that WPT marks tentative | 238 |
| `xml-documents` | §2: UTF-8 HTML | XHTML | 4 |
| `forms-outside-profile` | F12's lists of controls and input types; "excluding local file upload" | An `input` of the type `date`, `month`, `week`, `time`, `datetime-local`, `range`, `color`, `image` or `file`; `meter`, `progress`, `output` and `datalist`; the `switch` attribute. By subtest, the same types and elements where a case goes through all of them, and a `datalist` ancestor | 110 |
| `customizable-select` | F12: native select/option | `appearance: base-select`, `::picker()`, `::checkmark` and `selectedcontent` | 178 |
| `pickers` | F07: APIs outside profile absent | `showPicker()` | 14 |
| `input-events-outside-profile` | F12's list of events | Touch and pen, with `touch-action`, a second mouse; `textInput`, composition and drag events | 124 |
| `user-agent-widgets` | F12's lists of controls; HTML §15.5, which leaves them to the user agent | The buttons that step a number, the handle that resizes a list, and access keys, none of which Flint has | 5 |
| `pointer-capture` | F07: the same | `setPointerCapture`, `releasePointerCapture`, `hasPointerCapture` | 42 |
| `pointer-events-extended` | F07: the same | Coalesced and predicted events, `pointerrawupdate`, `altitudeAngle` and `azimuthAngle` | 18 |
| `pointer-lock` | F07: the same | `requestPointerLock` | 8 |
| `cross-origin-documents` | §2 Excluded; F14 | Frames and windows of another origin | 21 |
| `window-open` | F07: the same | Cases that lie in a window that they open, for which the gate has no host | 28 |
| `top-layer` | F07, F12 | Modal dialogs | 2 |
| `range` | F04, F07: the same | `getSelection`, ranges, `execCommand`, and what is pasted (§8.2: no clipboard) | 23 |
| `editing` | F12's list of controls | By subtest: elements that are `contenteditable` | 0 |
| `file-reading` | F07: Blob | Cases whose set-up makes a `File` | 4 |
| `selectors-outside-profile` | F09's list of selectors | `:invalid`, `:valid`, `:read-only`, `:open`; `:active` of what a key or a label presses, in two cases; two subtests of `form-requestsubmit.html` and two of `select-placeholder-label-option.html` too; `textarea::placeholder`, by which three cases color a hint. That a text area's hint keeps its lines, `tests/page/forms_test.py` asks | 14 |
| `encodings` | F03: encoding UTF-8 only | Pages in EUC-JP and windows-1252; the subtest of `accept-charset="iso-8859-1"` | 2 |
| `embedded-objects` | F14's frames | The focus of a document in an `object`; `submission-checks.window.html`, whose forms go to a `frame` element | 2 |
| `image-maps` | §9: the profile is finite, and names no image map | `autofocus-area.html`, and two cases of the pointer over areas | 3 |
| `pseudo-elements-in-script` | F07: the same | `UIEvent.pseudoTarget` | 1 |
| `invoker-commands` | F07: the same | By subtest: a button's `command` property | 0 |
| `contradicts-frozen-standard` | §3 D09: standards frozen in deps.lock | Two reftests, two submissions and `email-value-idn.html`, and by subtest: below | 5 |
| `over-budget` | §11: 100,000 live DOM nodes | `options-length-too-large.html`, whose select has 100,000 options; the page ends with RESOURCE_LIMIT | 1 |
| `scrollable-focus` | F12's lists of controls | `focus-delegatesFocus-scroller-already-focused-no-scroll.html`. In HTML the scrollable region of an element is a focusable area. In Flint an element has the focus as a control, a link or by its `tabindex` | 1 |
| `unspecified` | §3 D09 | By subtest: four of `pointerevent_after_target_removed_from_slot.html`, which expect the events of the pointer at a slot that has no box, once what it showed is gone. Pointer Events say what becomes of a target that is captured or disconnected, and nothing of one that no slot shows any more | 0 |

A case that was read and leaves by what its own page runs has a `needs` rule, which quotes the place.

`contradicts-frozen-standard` sets aside one subtest of `/html/semantics/forms/the-input-element/input-stepdown-02.html`, "stepDown() on input with
no initial value and positive min value". It expects 7 of an empty number field whose `min` is 7. In the HTML Standard's steps for `stepDown()` the value
counts as 0, and becomes 7 by the minimum; then "If either the method invoked was the `stepDown()` method and value is greater than
valueBeforeStepping, or the method invoked was the `stepUp()` method and value is less than valueBeforeStepping, then return". The field stays empty.

It sets aside one of `/html/semantics/forms/the-input-element/radio-click-events.html` too, which expects a click on a radio button that is checked to fire
neither `input` nor `change`. The standard's input activation behavior of a radio button makes no exception for one: "If the element is not connected, then
return", and then both events are fired.

It sets aside four of `/html/semantics/forms/the-label-element/forward-focus-to-associated-element.html`, which expect `focus()` of a label that cannot
have the focus to give it to the label's control. In the HTML Standard `focus()` runs the focusing steps for the element, which take the result of
"get the focusable area" for one that is no focusable area: that has steps for an `area`, a scrollable region, the document element, a navigable, its
container and a shadow host, none for a label, and "Otherwise, return null". The subtests of a label with a `tabindex` stay in.

It sets aside one of `/html/semantics/forms/form-submission-0/SubmitEvent.window.html`, which expects `submit` to be composed. HTML, "form submission algorithm", fires it
with "the submitter attribute initialized to submitterButton, the bubbles attribute initialized to true, and the cancelable attribute initialized to true", and no other. The
submitter that the subtest asks for too is there.

It takes out `/focus/focus-visible-element-in-overflow-hidden-container.html` and `/focus/focus-large-element-in-overflow-hidden-container.html`, whose
references show that `focus()` does not scroll a box in which the element is seen already. The HTML Standard's last step of `focus()` is to "scroll a target
into view" with "auto", "center" and "center", which brings the element's center to that of each box around it, seen or not. Both cases passed while
Flint scrolled no farther than it must, against that step.

It takes out `/html/semantics/forms/form-submission-0/form-double-submit-multiple-targets.html` and `form-submit-iframe-then-location-navigate.html`
beside it. The first expects three submissions of one form, each to another frame, to go to all three, and the second a location that script sets after
a submission to have the last word; each says of itself that this "is not explicitly specified". The HTML Standard's "plan to navigate" says: "If the form
has a non-null planned navigation, remove it from its task queue", and then has the form go in a task. So a later submission of a form takes the place of
one that has not gone yet, whatever its target. Both cases passed while Flint had submissions go at once, against that step.

It takes out `/html/semantics/forms/the-input-element/email-value-idn.html`, which expects the domain of an address in the `value` attribute to be converted
to ASCII. The value sanitization algorithm of the HTML Standard's E-mail state is: "Strip newlines from the value, then strip leading and trailing ASCII
whitespace from the value." It converts nothing; punycode is spoken of only for what the user interface shows and takes.

## Test262: the F05 JavaScript profile

| File | What it holds |
|---|---|
| `tests/profiles/test262/exclusions.json` | The roots in scope and the named exclusions, each with the contract text it maps to and the features, flags, includes, folders and exact paths it removes, and for one that rests on what its tests say of themselves, that `line` |
| `tests/profiles/test262/manifest.py` | Makes the manifest from the Test262 snapshot (2d7b22ad) and the exclusions |
| `tests/profiles/test262/manifest.tsv` | The manifest: every test file under the roots, included or excluded |
| `//tests/profiles:test262_manifest_test` | Fails unless `manifest.tsv` is what `manifest.py` makes |
| `//tests/test262:run` | Runs the manifest's included cases on the engine and writes one result line per case |

Scope: `test/annexB/`, `test/built-ins/`, `test/harness/`, `test/intl402/`, `test/language/` and `test/staging/`.

### A test

A line of `manifest.tsv` is a test file's path, then its cases and `-` when it is in the profile, or `-` and the
exclusions that match it when it is not. Its cases are the modes Test262's `INTERPRETING.md` runs it in: `module`,
`raw`, `strict`, `sloppy`, or `sloppy,strict` for a test that runs both ways. A test is out of the profile when one
of its features, flags or includes, a folder it is in, or its own path is named by an exclusion.

### Exclusions

| Name | Contract | Test files it removes |
|---|---|---|
| `sharedarraybuffer-atomics` | §9 F05, out of profile: SharedArrayBuffer/Atomics | 625: SharedArrayBuffer, Atomics, and the blocking and agents only they need |
| `weakref-finalizationregistry` | §9 F05, out of profile: WeakRef/FinalizationRegistry | 82 |
| `intl` | §9 F20, out of profile: DurationFormat, Temporal, other calendars and other languages | 2208: these, with six cases of the Chinese and the dangi calendar and three that need Manx, Slovenian or Serbian |
| `proposals` | §9 F05, out of profile: experimental proposals; §5: ECMA-262 2026 edition | 8359: features Test262 proposes, and standard features that reached ECMA-262 after the 2026 edition; and `test/staging/sm/statements/regress-642975.js`, which reads `RegExp.lastMatch` of the legacy-regexp proposal without its feature |
| `host-isHTMLDDA` | §14: native harness host-specific features | 42: `$262.IsHTMLDDA`, which only an HTML host's `document.all` provides |
| `post-es2026-normative-iterator-limit` | §5: ECMA-262 2026 edition; §14: a frozen snapshot of ECMA-262 2026 | 6, below |
| `post-es2026-normative-dataview-out-of-bounds` | the same | 6, below |
| `post-es2026-normative-sort-length-1` | the same | 1, below |
| `post-es2026-normative-promise-try-wrap` | the same | 2, below |
| `contradicts-es2026-text` | §5: ECMA-262 2026 edition | 1, below |
| `contradicts-ecma402-2026-text` | §9 F20: ECMA-402 2026 edition | 1: `Locale/prototype/getNumberingSystems/selected-outputs.js` expects all of a language's numbering systems, where §15.5.12 gives the first |
| `generated-from-unicode-17` | §5: ECMA-262 2026 edition; §14: standards frozen at their latest on 2026-12-18 | 1, below |
| `implementation-extension-caller` | §5: ECMA-262 2026 edition | 36, below |
| `implementation-defined-date-parse` | §5: ECMA-262 2026 edition | 2, below |
| `exceeds-resource-budget` | §11: fuel 10 million steps per task, JS heap 128 MiB | 10, below |

### Cases of a later edition

The engine follows the text of ECMA-262 2026 (deps.lock `ecma262-2026`, tag es2026). A Test262 case of the snapshot
that checks a normative change merged into ecma262 after that tag, and so contradicts the 2026 text, is excluded by
its exact path. A case that the 2026 text supports is in the profile whatever it costs to pass.

| Exclusion | ES2026 section | ecma262 change | The cases |
|---|---|---|---|
| `post-es2026-normative-iterator-limit` | §27.1.3.3.11 `Iterator.prototype.take`, §27.1.3.3.2 `Iterator.prototype.drop`: a RangeError only for NaN or a negative limit | #3776, merged 2026-08-21: a RangeError also for a finite limit above 2⁵³ − 1 | `limit-rangeerror.js`, `argument-effect-order.js` and `argument-validation-failure-closes-underlying.js` of `test/built-ins/Iterator/prototype/take/` and `drop/` |
| `post-es2026-normative-dataview-out-of-bounds` | §25.3.4.2 `get DataView.prototype.byteLength`, §25.3.4.3 `get DataView.prototype.byteOffset`: a TypeError for an out-of-bounds view | #3972, merged 2026-10-31: +0 for an out-of-bounds view | `detached-buffer.js`, `resizable-array-buffer-auto.js` and `resizable-array-buffer-fixed.js` of `test/built-ins/DataView/prototype/byteLength/` and `byteOffset/` |
| `post-es2026-normative-sort-length-1` | §23.1.3.30 `Array.prototype.sort`: SortIndexedProperties reads index 0 and the sort writes it back | #4103, merged 2026-12-17: an object of length 1 has no index read or written | `test/built-ins/Array/prototype/sort/precise-length-1-no-access.js` |
| `post-es2026-normative-promise-try-wrap` | §27.2.4.8 `Promise.try`: the callback's value resolves a new capability of the constructor, whose promise is returned | #3883, merged 2026-08-28: PromiseResolve of the value, so a promise of the constructor comes back as it is | `avoids-wrap.js` and `avoids-wrap-for-subclass.js` of `test/built-ins/Promise/try/` |

### Cases the edition contradicts

A case that the 2026 text contradicts, with no ecma262 change after the tag behind it, is excluded by its exact path.

| Exclusion | ES2026 text | What the case expects | The case |
|---|---|---|---|
| `contradicts-es2026-text` | §15.7: FieldDefinition[Yield, Await] : ClassElementName[?Yield, ?Await] Initializer[+In, ?Yield, ?Await]opt, so a class field's initializer in an async function is read with [Await], where `await;` is an AwaitExpression without its operand: a SyntaxError | `class { x = await; }` in an async function reads a variable named await | `test/staging/sm/fields/await-identifier-script.js` |

### A case of an earlier Unicode

Flint's strings have Unicode 18.0.0. ECMA-262 2026 maps their case by the Unicode Default Case Conversion algorithm (§22.1.3.28,
§22.1.3.30), and says in Annex F that ECMAScript 2017 "mandated always using the latest version of the Unicode Standard", which was 18.0.0 at
the freeze (`deps.lock`'s `unicode-data`).

| Exclusion | Generated from | What the case expects | The case |
|---|---|---|---|
| `generated-from-unicode-17` | Unicode 17.0.0 | U+0277, U+027C, U+AB4B and U+AB4C, which have the capitals U+A7DD, U+A7E2, U+AB6C and U+AB6D since Unicode 18.0.0, to be mapped to themselves, and those capitals too. On every other code unit its table and Flint's strings agree | `test/staging/sm/String/string-upper-lower-mapping.js` |

The exclusion holds while the file has the line `/* Unicode version: 17.0.0 */`. `manifest.py` refuses it, and the manifest test fails, once a
snapshot's file has another: the exclusion is then removed and the case runs again. The tests of `crates/js/string` check the four letters.

### Implementation extensions

A case that needs an extension the 2026 text leaves to the implementation and does not define, which Flint does not
add, is excluded by the Test262 feature that marks it.

| Exclusion | ES2026 text | The cases |
|---|---|---|
| `implementation-extension-caller` | §10.2.4 and §20.2.3: %Function.prototype% has `caller` and `arguments` accessors that are %ThrowTypeError%; §17.1 only constrains an own `caller` or `arguments` that an implementation adds. Flint adds none, so `f.caller` and `f.arguments` throw. | The 23 tests with the `caller` feature: `test/built-ins/Function/15.3.5.4_2-Ngs.js` for N of 12, 14 and 75 to 93, and `test/language/arguments-object/10.6-13-a-2.js`, `10.6-13-a-3.js`; and 13 SpiderMonkey staging tests that read `f.caller` or `f.arguments` with no feature: `Function/function-caller-restrictions.js`, `extensions/arguments-property-access-in-function.js`, `censor-strict-caller.js`, `function-caller-skips-eval-frames.js`, `function-properties.js`, and `regress/regress-577648-1.js`, `-577648-2.js`, `-584355.js`, `-586482-1.js` to `-586482-5.js` of `test/staging/sm/` |

### Implementation-defined behaviour

| Exclusion | ES2026 text | The cases |
|---|---|---|
| `implementation-defined-date-parse` | §21.4.3.2: what an implementation reads beside the Date Time String Format and the toString and toUTCString forms is its own; Flint's are written down (docs/interfaces.md), and the forms that these cases want are not among them | `test/staging/sm/Date/non-iso.js`, which checks SpiderMonkey's own fallback, as `1997-3-8 1:1:1`; `test/staging/sm/Date/two-digit-years.js`, which checks its rules for years of two digits, `yy/mm/dd` and `1 2000 may` |

### Resource budgets

A case whose own work passes a budget of §11, measured on the engine, is excluded by its exact path, with the
measurement. A case that is slow because of an engine defect is never excluded so.

| The cases | Budget | Measured |
|---|---|---|
| `test/staging/sm/Date/dst-offset-caching-1-of-8.js` to `-8-of-8.js` | fuel, 10 million steps | about 5 million function calls, about 14 million steps, in each eighth |
| `test/staging/sm/RegExp/unicode-braced.js`, `unicode-class-braced.js` | heap, 128 MiB | a RegExp of 16.7 million code units live four times at once, about 134 MB |

### Running

```sh
scripts/bazel run //tests/test262:run -- /abs/RESULTS.tsv [--jobs N] [--timeout SECONDS] [PREFIX ...]
```

runs every included case, or with PREFIXes those whose paths start with one of them, and writes each case's path,
mode, `pass` or `fail`, and what happened. It exits with 0 only when every case it ran passes.

### Regenerating

A change to the exclusions, or to the snapshot in deps.lock, is followed by:

```sh
python3 -I tests/profiles/test262/manifest.py --write TEST262/features.txt deps.lock \
  tests/profiles/test262/exclusions.json tests/profiles/test262/manifest.tsv
```

where `python3` is deps.lock's Python (`@python`) and `TEST262` the root of the snapshot.

## Text decoration lines

CSS Text Decoration 4 leaves the pattern of a decoration line, and most of its place, to the implementation (§2.2, §2.4, "Text Decoration Line
Uniformity"). Flint draws them as follows, in whole pixels, where t is the thickness.

- Thickness: a length, or a percentage of the decorating box's font size, rounded to the nearest whole pixel, at least 1. `thin`, `medium` and `thick` are 1, 3
  and 5 px, as for borders. `auto` and `from-font` are the underline
  thickness of the decorating box's first available font, rounded alike.
- Place: an underline begins at the font's underline position and goes down from there. An overline ends where one of the font's own thickness,
  which begins at the font's ascent, ends, and goes up from there. A line-through is about the middle of the x-height.
- What is taller than t goes away from the text: down from an underline, up from an overline, and both ways from a line-through.
- `double`: two strokes of t with a gap of t between them.
- `dotted`: dots t long with gaps of t, round where t is 3 px or more, else square.
- `dashed`: dashes 3t long with gaps of 3t.
- `wavy`: a stroke t thick along cubic curves. With s the larger of t and 2 px, a wave is 4s long, and its crests are s above and below its middle.
- A pattern begins where the decorated text of its line begins, or that of the decorating box's part on the line, and goes on through all of it, whatever
  boxes are in it. It is cut where the text ends.
- The margins, borders and paddings of the inline boxes in a decorating box are decorated as text is (§2). Its own are not, nor are atomic inlines.

`tests/goldens/text/decorations.html` works them out by hand.

## Small capitals

Where a font does not list the features of small capitals, CSS Fonts 4 has them made from its capitals and leaves their size to the implementation
("Capitalization: the 'font-variant-caps' property"). Flint draws them at 0.7 of the font size. Petite capitals that a font does not list are small
ones, and `unicase` makes them of the capitals alone. `tests/goldens/text/small-caps.html` has each value.

## Text in one-line fields

The line of a one-line text field has the height of the field's first available font where `line-height` is normal, and the faces that other letters
come from do not change it, so a field does not grow as one types. HTML's rendering section has a field cut its content at its padding edge
(`overflow: clip` with `overflow-clip-margin: 0`). flint cuts it above and below at the border's outer edge instead, for all text alike, and across
at the padding edge, where it scrolls. So the deep letters of Arabic are whole in a field as flint styles it, with 1px of padding and 2px of border.

What still reaches past the border is cut. At 16px in such a field that is part of a double kasra (U+064D): up to 1 row of pixels of it under most
letters, and under a deep final letter, as in عٍ or جٍ, up to 5 rows in Noto Sans Arabic and 2 in Noto Naskh Arabic. No letter, other vowel sign or
Latin text is cut, and nothing is with 8px of padding. A `height` or `line-height` that a page sets smaller cuts more.

## The arrow keys in a field

No standard says where an arrow key leads in text of two directions. flint goes by what is seen, and by the direction of the field at the end of
a line (docs/specification.md §8.2). WPT has two cases of it that fit flint, both tentative, which the manifests leave out:
`/selection/bidi/textarea-bidi-navigation.tentative.html` passes, and of `textarea-bidi-line-start.tentative.html` beside it all but one
subtest. That wants ArrowRight to lead somewhere at the right end of the last line, a Hebrew one in a field from left to right. flint stays
there, as at the end of any text: the line above is the only other, and a key held down would go back and forth between the two.

## Borders and outlines

CSS Backgrounds 3 leaves the patterns of `dotted`, `dashed` and `double` to the implementation, and how sides meet in a corner ("Line Patterns: the
'border-style' properties"). Flint draws borders, and outlines as borders, as follows, in whole pixels, where t is the side's width.

- `dotted` and `dashed`: marks with gaps of the same length, a dot t long and a dash 3t. A side has as many as come nearest to that and
  fill it from end to end, so that it begins and ends with a mark, which is in the corner. A dash's ends are at the nearest pixel.
  Dots are round where t is 3 px or more, else square.
- With rounded corners the marks lie along the middle of the border. A side goes from the middle of one corner's arc to that of the next, and has
  as many marks, each with its gap, as come nearest to these lengths, evenly spread; a dash is half of its period. What is wider than the
  border, where that goes over to another width, is cut off. Of the mark in a corner between two colors each side draws its half, or a dot whole.
- An outline has the radii of a shadow that spreads as far.
- `double`: two strokes, a third of t each, with the rest between them; solid where t is under 3 px.
- Sides of one color that are solid, dotted, dashed or double are drawn at once, so that their corners show no seam. Others meet along the line from
  the outer to the inner corner.

`tests/goldens/flow/borders.html` works them out by hand.

Where two lines share a baseline, as with `line-height: 0`, the background of an inline box on either is painted twice, once for each line. That shows
where the background is translucent.

## Masks

An element's box is painted through its mask layers as CSS Masking 1 §7 has them: `mask-image` as a `url()` of a PNG, JPEG or SVG file, a gradient or
another image that a background takes, with `mask-mode`, `mask-repeat`, `mask-position`, `mask-clip`, `mask-origin`, `mask-size`, `mask-composite`
and the shorthand `mask`. The Compatibility Standard's `-webkit-mask` and `-webkit-mask-` names are aliases of them, by which `-webkit-mask-composite`
takes the standard's keywords alone.

- The background, borders, shadows, outline, text and children of a box are one group, which its mask is applied to. It hides nothing from a pointer.
- An image is fetched with CORS and without credentials for another origin, apart from a background of the same URL. A layer whose image is loading,
  fails, is not shared by CORS or is no picture is transparent black, so that a box with that layer alone is not seen. `none` alone is no mask; in a
  list with others, or of several `none`, it is such a layer too.
- An SVG file is drawn at the size that it has, and stays sharp in a transformed box, where one tile of it shows. Where it repeats, a tile is a
  picture of at most 4,096 pixels a side. Within a `cross-fade()` an SVG file is no picture.
- An inline box on several lines has its fragments laid end to end, by the initial `box-decoration-break`, `slice`; its corners are square, as those
  of its background are. A block that breaks an inline box has the whole mask in its own box.
- The luminance of a layer is found from its sRGB colors as they are (§7.10.1).

Left out:

| What | Why | What a page sees |
|---|---|---|
| The `<mask>` element as a mask's source: `url(#id)`, and a file's `url(file.svg#id)` where `id` is such an element | F11 names images and gradients | `url(#id)` is an image that cannot be displayed, transparent black (§7.1). A file is shown as an `img` shows it, whatever its fragment is |
| Masks on the elements within an `svg` element, by the property or by the `mask` attribute | F11: masks of an element's box; SVG basic shapes, path, fill and stroke | The property computes, and the shapes are drawn whole |
| `mask-border` and its longhands, `mask-type` | F11 names neither | They are no properties, and `mask` resets nothing of them |

## Golden images

T04 compares Flint's rendering with golden PNGs that do not come from Flint. `tests/goldens` holds the cases, a
folder for each kind: `flow/NAME.html`, a page of tables or stacking with `NAME.rects`, its boxes' rectangles worked
out by hand from the frozen standards; `canvas/NAME.canvas`, a Canvas 2D script of one call a line; and
`svg/NAME.html`, a page of one or more `svg` elements whose `<meta name=size>` gives the viewport. `NAME.png` beside
each is its golden.

`tests/goldens/generate.py` draws the goldens. It shares no code with `crates/paint` and runs on deps.lock's Python
with only its standard library. A flow or text golden is its rectangles filled in order over white. Its `.rects` gives what
is no rectangle, such as a wavy underline, as an SVG shape. Shapes and the canvas and SVG goldens come from the reference
rasterizer, which draws as follows:

- Geometry: shapes, paths and Canvas 2D calls as SVG 2 and HTML define them. Curves and arcs are flattened to chords
  within 1/1000 px. A stroke is the union of its segments' rectangles, its joins (miter within the miter limit,
  else bevel; round) and its caps. Dashes restart on each subpath.
- Coverage: a pixel's coverage is the exact area of the pixel inside the shape, under the nonzero or even-odd rule.
  Each pixel row is cut into slabs at every edge's ends and every crossing of two edges, and each covered stretch
  of a slab is a trapezoid integrated over each pixel column in closed form. A clip intersects the shape's region
  before coverage is taken.
- Compositing: 8-bit premultiplied source-over. Every product of two 8-bit values is divided by 255 and rounded to
  nearest, a half up. A color's alpha, an opacity and a coverage each become 8-bit (`round(255·v)`, a half up)
  before they multiply. A group's opacity scales its layer as it is composited.
- Images: `drawImage` samples bilinearly between source pixel centers.
- Output: a canvas is shown over white, as a page shows it.

`//tests/goldens:goldens_current` fails unless every PNG is what `generate.py` draws. After adding or changing a
case, run `generate.py` with deps.lock's Python to rewrite the PNGs, and commit them with the case.
`//tests/goldens:golden_test` holds Flint to §14's tolerances against them:
- an interior pixel matches exactly;
- an edge pixel differs by at most 16 in a channel;
- at most 2% of the pixels differ at all.
