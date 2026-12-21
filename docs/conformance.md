# Conformance profiles

The frozen case manifests of §14: which cases of a suite are in Flint's profile, why each other case is not, and
where each included case runs. Each manifest is generated from deps.lock's snapshot of its suite by a script and a
rules file under `tests/profiles/`; a test fails if the committed manifest is not what they give.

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

A rule with `declares` matches a case one of whose pages declares, in a style attribute, a `<style>` element or a
style sheet of the snapshot it links, a CSS property that `tests/profiles/wpt/css-properties.json` does not list:
the css crate's longhands, shorthands and aliases, which `//tests/profiles/wpt:css_properties_test` checks against
`crates/css/src/props.rt` and `shorthand.rt`. Declarations in the blocks of `@font-face`, `@page` and the other
at-rules that hold descriptors do not count. The rule's `in_profile` properties are ones a profile feature names
that the css crate does not support yet; they do not exclude. Its `about_only` properties, and vendor-prefixed ones,
exclude a case only when it is about them (its id or a help link of one of its pages names them): such
declarations often only switch something off, and are ignored harmlessly.

A rule with `values` matches a case one of whose pages' declarations uses a value outside the css crate: a
function its `functions` list names (`calc-size()`),
a dimension whose unit is in its `units` list (CSS Values' units) but not among the units
`css-properties.json` lists, which `css_properties_test` checks against `crates/css/src/values.rt`, or a keyword
that its `keywords` lists for the declaration's property. Strings and `url()` arguments do not count.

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

### Gates

A rules file lists its gates in order; a case runs at the first that takes it, and the last takes every case left.

| Gate rule | Takes |
|---|---|
| runner `html5lib` | The html5lib tree-construction wrapper pages that need no script (`html5lib_url.html` with any `.dat` file but `scripted_*.dat`). Every html5lib wrapper page, whatever its status, lists its subtests as `resources/test.js` names them. |
| runner `css-helpers` | A testharness page whose only scripts are WPT's harness, `css/support/parsing-testcommon.js` or `computed-testcommon.js`, and literal calls of their test functions (`test_valid_selector`, `test_invalid_selector`, `test_valid_forgiving_selector`, `test_valid_value`, `test_invalid_value`, `test_valid_rule`, `test_invalid_rule`, `test_computed_value`) with string or string-array arguments, and no event handler attributes. It lists one subtest per call, named as the helper names its test; a subtest whose arguments match a `subtests` pattern names that exclusion and is out of profile. |
| `types`, `without`, `with`, `id` | A case of one of the types, none of whose pages contains any of the `without` texts, one of whose pages matches one of the `with` patterns (when the gate gives them), whose id matches the `id` pattern. A gate with `with` patterns routes the cases that use a feature to the area that owns it, ahead of the gate that takes them by folder. |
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

## WPT: HTML parsing and DOM core

Scope: `dom/`, `domparsing/`, `html/syntax/`, `html/webappapis/dynamic-markup-insertion/` and the `dataset` tests of
`html/dom/elements/global-attributes/` (F03, F04).

### Where a case runs

- `html-tree`: the html5lib tree-construction cases of `html/syntax/parsing/html5lib_url.html`, every `.dat` file except
  `scripted_*.dat`. Their expected trees need no script to run, so the html crate's data runner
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
| `cross-origin-documents` | §2 Excluded; F14: no cross-origin frame embedding | Documents of another origin |
| `range` | F04, F07: APIs outside profile absent | Range, StaticRange, Selection |
| `shadow-dom` | the same | ShadowRoot, slots, declarative shadow roots |
| `custom-elements` | the same | CustomElementRegistry and reactions |
| `abort` | the same | AbortController, AbortSignal |
| `xpath-xslt` | the same | XPath and XSLT |
| `domparser-xmlserializer` | the same | DOMParser, XMLSerializer |
| `sanitizer` | the same | The Sanitizer API and the safe HTML methods that sanitize |
| `streams` | the same | `streamHTML` and its kin, which return a WritableStream |
| `trusted-types` | F04, F07, F08 | Trusted Types |
| `input-events-outside-profile` | F12: keyboard/pointer/mouse/input/change/submit events | Touch and wheel events |
| `layout-outside-profile` | F07, F10 | CSS scroll snapping, VisualViewport |

## WPT: CSS parsing, selectors and cascade

Scope: `css/css-cascade/`, `css/css-conditional/`, `css/css-syntax/`, `css/css-variables/`, `css/cssom/`,
`css/mediaqueries/` and `css/selectors/` (F09: the syntax, selectors, the cascade and its layers, custom
properties, @import, @media, @supports, CSSOM style and getComputedStyle).

### Where a case runs

- `css-values`: the pages that are only literal calls of WPT's CSS parsing and computed-value helpers. The css crate's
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
| `image-formats` | §2: PNG and JPEG resources | SVG documents shown as images |
| `vertical-writing` | §2: vertical writing excluded | Vertical and orthogonal writing modes |
| `shadow-dom` | F04, F07, F09: APIs outside profile absent | ShadowRoot, slots, `::slotted`, `::part`, `:host` |
| `custom-elements` | the same | Custom elements, `:defined`, `:state()` |
| `selectors-outside-profile` | F09's list of selectors | Pseudo-classes and pseudo-elements that F09 does not name |
| `media-features-outside-profile` | F09: @media width/height/orientation/prefers-color-scheme | Other media features |
| `at-rules-outside-profile` | F09's list of features | @container, @scope, @property, @counter-style, @font-feature-values, @custom-media, @starting-style, @view-transition, @position-try, @function |
| `css-nesting` | F09's list of features | CSS Nesting: nested style rules, `&`, nested declarations, and conditional or layer rules inside a style rule |
| `properties-outside-profile` | F09, F10, F11: unsupported declarations follow fallback | Properties no F10 or F11 feature uses (filters, multi-column, ruby, 3D, text emphasis and the like), and `css-conditional/at-supports-font-tech-001`, which takes `font-tech(color-COLRv0)` as supported: color fonts are outside the profile, so the helper renders no COLR glyphs and the condition is rightly false |
| `values-outside-profile` | F10: px/em/rem/vw/vh units, calc/min/max/clamp | Values the css crate does not parse: `calc-size()` and units it does not hold (cap, ic, rcap, ric, rex, rch, the small, large, dynamic and logical viewport units, container query units, frequencies) |
| `typed-om` | F07, F09: APIs outside profile absent | The CSS Typed OM |
| `web-animations` | F07: APIs outside profile absent | The Web Animations API |
| `cssom-view` | the same | CSSOM View: caretPositionFromPoint, matchMedia, element geometry |
| `top-layer` | F07, F12: APIs outside profile absent | Modal dialogs, popovers, fullscreen |
| `media-elements` | §2 Excluded: audio/video playback | Audio and video |
| `workers` | §2 Excluded: service/shared/dedicated workers | Workers |
| `cross-origin-documents` | §2 Excluded; F14 | Documents and style sheets of another origin |
| `superseded-by-standards` | §3 D09: standards frozen in deps.lock specify behaviour | Cases a frozen standard contradicts, each named by a `superseded` rule; css.json has none |
| `reference-cannot-match` | §14: suite-native harnesses, expected outputs unmodified | Reftests whose linked reference cannot match them, each named by an `unmatchable` rule; css.json has none |
| `contradicts-frozen-standard` | §3 D09: standards frozen in deps.lock specify behaviour | Cases whose expectation a frozen standard's normative text contradicts, each named by a `contradicts_frozen` rule; css.json has none |

The profile's selectors are those F09 names: type, class, id, attribute, the combinators, `:is`, `:not`, `:where`,
`:has`, the tree-structural pseudo-classes of Selectors 4 §14 (`:root`, `:empty`, `:first-child`, `:nth-child` with
`of S` and the rest), `:hover`, `:focus`, `:disabled` and `:checked`, with `:scope`, which F04's `querySelector` and
`closest` scope by. Its at-rules are `@import`, `@layer`, `@media`, `@supports` and `@namespace`, with `@font-face`
for §2's WOFF2 fonts and `@keyframes` for §9's CSS animations. CSS Cascade 5 (with `revert-rule`) is the cascade;
`@scope`, from CSS Cascade 6, is not in it.

## WPT: layout and rendering

Scope: the folders of WPT's CSS tests for F10's layout and F11's rendering, and SVG and Canvas 2D in HTML:
`css/CSS2/`, `css/css-align/`, `css/css-backgrounds/`, `css/css-box/`, `css/css-color/`, `css/css-display/`,
`css/css-flexbox/`, `css/css-fonts/`, `css/css-grid/`, `css/css-images/`, `css/css-inline/`, `css/css-masking/clip/`
(the `clip` property), `css/css-overflow/`, `css/css-position/`, `css/css-sizing/`, `css/css-tables/`,
`css/css-text/`, `css/css-text-decor/`, `css/css-transforms/`, the `box-sizing` cases of `css/css-ui/`,
`css/css-values/`, `css/css-writing-modes/` (its horizontal cases: direction and bidi), `html/canvas/element/`,
`svg/painting/`, `svg/path/` and `svg/shapes/`.

### Where a case runs

Rendering has four areas, and a case runs at the area its folder belongs to, unless its
pages use a feature another area owns. Each takes the reftests and crashtests none of whose pages has a script, an
iframe, a plugin or a form control: a reftest's pixels are compared with its references', both rendered by Flint,
and a crashtest passes when its page loads and renders without failing.

Ahead of `flow`, three gates with `with` patterns route a case of a flow folder whose pages use a feature
another area owns: web fonts (an `@font-face` rule, or a font sheet of `/fonts/` other than Ahem's) to
`text`; a flex or grid container to `layout`; images, canvas, SVG, rounded corners, shadows, gradients,
CSS animations and transitions to `paint`. One more, by its id, sends
`/css/css-values/viewport-units-scrollbars-auto-vhw-001.html` to `layout`: it matches its reference only with
classic scrollbars, a root scrollbar covering what it draws at 100vw as a div's scrollbar does in the reference.
Eight more, each by its id, go to the area whose feature decides them, since their flow layout is exact:

| Case | Gate | Feature it needs |
|---|---|---|
| `/css/CSS2/borders/border-conflict-style-107.html` | `paint` | Border joins: two sides of one colour meeting at a corner join without a seam |
| `/css/CSS2/normal-flow/intrinsic-size-with-negative-margins.html` | `paint` | Border joins, as above |
| `/css/CSS2/stacking-context/root-element-creates-stacking-context.html` | `paint` | Border joins, as above |
| `/css/CSS2/lists/list-style-image-007.html` | `paint` | List marker images: one that does not load leaves the `list-style-type` marker |
| `/css/css-inline/empty-span-size-002.html` | `paint` | Outline painting: an outline edge at a fractional position snaps to device pixels as border edges do |
| `/css/CSS2/positioning/auto-position-rtl-child-viewport-scrollbar.html` | `layout` | Overflow and scrolling: the viewport's classic scrollbars narrow the containing block |
| `/css/css-tables/table-cell-overflow-auto.html` | `layout` | Overflow and scrolling: a table cell's horizontal scrollbar takes room from the cell |
| `/css/css-sizing/stretch/positioned-non-replaced-1.html` | `layout` | Stretch sizing: an absolutely positioned box's `width` and `height: stretch` |

`flow` then holds only the cases its own features decide.

| Gate | Folders | What it needs |
|---|---|---|
| `text` | `css-fonts`, `css-text`, `css-text-decor`, `css-writing-modes` | The codec and font helper, fonts, shaping, bidi, line breaking and text decoration |
| `flow` | `CSS2`, `css-box`, `css-display`, `css-inline`, `css-sizing`, `css-tables`, `css-values`, `css-ui` | The display list and raster core; block and inline flow, floats, tables, sizing, values and the box model |
| `layout` | `css-flexbox`, `css-grid`, `css-position`, `css-overflow`, `css-transforms`, `css-align`, `css-masking` | Flex, grid, positioning, overflow and scrolling, 2D transforms, alignment and clipping |
| `paint` | `css-backgrounds`, `css-images`, `css-color`, `svg` | Backgrounds, borders, shadows, gradients, images, color and opacity, and SVG in HTML |
| `page` | any | Every other included case: a page with a script, testharness.js, an iframe, a plugin or a form control, which needs the JavaScript VM, the bindings, the controls and the page worker. Every Canvas 2D case is one: a canvas is drawn by script. |

css.json's reftests and crashtests with no script run at `flow`, routed the same way: they check the cascade
with block boxes and text.

### Exclusions

The exclusions are css.json's, with the same contract text and the same `content` rules (selectors, media features, at-rules, nesting, shadow DOM and the other features outside F09), applied to these folders.

| Name | Contract | Cases it removes |
|---|---|---|
| `tentative` | §3 D09: conformance scope is fixed at contract baseline | Cases WPT marks tentative |
| `not-automated` | §14: suite-native harnesses | Manual and visual tests, which WPT's runner does not run |
| `xml-documents` | §2: supported documents are UTF-8 HTML | XHTML, SVG and XML documents, and cases compared with one: most of `CSS2/`, which is XHTML, and the cases whose reference is `css/reference/ref-filled-green-100px-square.xht` or another XHTML page |
| `printing` | §2 Excluded: printing | Print reftests, @page and its descriptors |
| `image-formats` | §2: PNG and JPEG resources | SVG documents shown as images, and GIF, WebP, AVIF, BMP and ICO images |
| `platform-fonts` | §2, §5: bundled sans/serif/monospace fonts | Cases that name a platform's installed fonts by family in quotes (`'ui-serif'`, `'ui-monospace'`, Apple's `AppleSystemUI` names): with only the bundled Noto fonts and a page's own, such a name falls back to the default font, as CSS Fonts 4 says, so their results depend on a platform Flint is not (css-fonts' standard-font-family cases) |
| `default-font-metrics` | §2, §5: bundled sans/serif/monospace fonts | Cases that pass only with a default font whose metrics differ from the bundled face's, each named by a `default_font_metrics` rule (below) |
| `vertical-writing` | §2: vertical writing excluded | Vertical and orthogonal writing modes, text-orientation and text-combine-upright |
| `shadow-dom` | F04, F07, F09: APIs outside profile absent | Declarative shadow roots, slots, `::slotted`, `::part` |
| `properties-outside-profile` | F10, F11: no 3D filters/compositing requirement; unsupported declarations follow fallback | 3D transforms and perspective, filters, blend modes and isolation, masks and clip-path, multi-column, ruby, scroll snapping and scroll-driven animation, anchor positioning, containment, view transitions, text emphasis and stroke, initial-letter, line-clamp, zoom, color fonts and font palettes; and any case that declares a property the css crate does not support (a `declares` rule), F11's SVG fill and stroke properties excepted |
| `values-outside-profile` | F10: px/em/rem/vw/vh units, calc/min/max/clamp | `calc-size()`, units the css crate does not hold, and the `display` keyword `math`, which only MathML Core defines (frozen CSS Display 3's `<display-inside>` is flow, flow-root, table, flex, grid or ruby): `/css/css-display/display-math-on-non-mathml-elements.html`, `display-math-on-pseudo-elements-001.html` and `-002.html` (a `values` rule) |
| `top-layer` | F07, F12: APIs outside profile absent | Modal dialogs, popovers, fullscreen |
| `media-elements` | §2 Excluded: audio/video playback | Audio and video |
| `cross-origin-documents` | §2 Excluded; F14 | Documents of another origin |
| `superseded-by-standards` | §3 D09: standards frozen in deps.lock specify behaviour | Cases a frozen standard contradicts, each named by a `superseded` rule (below) |
| `reference-cannot-match` | §14: suite-native harnesses, expected outputs unmodified | Reftests whose linked reference cannot match them in any engine, each named by an `unmatchable` rule (below) |
| `contradicts-frozen-standard` | §3 D09: standards frozen in deps.lock specify behaviour | Cases whose expectation a frozen standard's normative text contradicts, each named by a `contradicts_frozen` rule (below) |
| `open-issue-in-frozen-standard` | §3 D09: standards frozen in deps.lock specify behaviour | Cases whose expectation rests on behaviour a frozen standard leaves open with an issue, each named by an `open_issue` rule (below) |

The cases a frozen standard contradicts:

| Case | Frozen section it contradicts | The case that asserts the frozen behaviour |
|---|---|---|
| `/css/CSS2/cascade/inherit-computed-001.html` | CSS Color 4 §15.5 and §6.4: `currentcolor` computes to itself and inherits as a keyword; the case expects CSS 2.1's inheritance of the parent's resolved color | `/css/css-color/currentcolor-002.html` |

The reftests whose linked reference cannot match them, with what each renders (y from the page's top in the
800×600 viewport; the errata cases' tables start at 53.79):

| Case | Linked reference | The case renders | The reference renders |
|---|---|---|---|
| `/css/CSS2/css21-errata/s-11-1-1b-002.html` | `s-11-1-1b-002-ref.html` | the black square at y 53.79–73.79, clipped by the table box | the black square at y 97.79–117.79: only the reference gives its table `margin-top:60px` |
| `/css/CSS2/css21-errata/s-11-1-1b-003.html` | `s-11-1-1b-001-ref.html` | nothing below y 58.79: a 5px table box, the div at y 38.79–58.79 | the black square at y 63.79–83.79, below a caption with a 10px bottom margin that the case does not have |
| `/css/CSS2/css21-errata/s-11-1-1b-004.html` | `s-11-1-1b-001-ref.html` | the same as 003, with `overflow:scroll` | the same as for 003 |
| `/css/css-tables/baseline-empty-cell-001.html` | `baseline-empty-cell-ref.html` | the empty second cell 3px wide | the second cell 7.15px wide: its `&nbsp;` keeps 4.15px of min-content, as CSS Tables 3's outer min-content width of a cell, max(min-width, min-content width), is not narrowed by its `max-width:0` |

The cases a frozen standard's normative text contradicts:

| Case | Frozen text | The case expects | The standard gives |
|---|---|---|---|
| `/css/css-tables/table-cell-width-0-excess-width-distribution.html` | CSS Tables 3 #gridmax: GRIDMAX "is the sum of the max-content width of all the columns plus cell spacing or borders"; #used-width-of-table: an auto table's used width "is the greater of min(GRIDMAX, the table's containing block width), the used min-width of the table" | the table filling its 656px container, enlarged by a `width: 1%` column holding 82px | 612.79px, GRIDMAX, which percentages do not enter |
| `/css/css-values/calc-width-table-fixed-1.html` | CSS Tables 3 #width-distribution-in-fixed-mode: "Columns whose size is computed as a sum of a percentage and a pixel length must be sized as if they counted as two columns, one with the pixel value, the other with the percentage value" | the fixed-mode cells of width `calc(50% + 1px)` and `calc(2 * 10% + 0.5 * 500px)` sized as `width: auto`, 394px beside the 104px cell | 251.35px and 246.64px, and 380.93px and 117.06px: a percentage column and a length column each, the excess width going in proportion to the length columns' widths |
| `/css/css-tables/fixed-layout-calc-width-001.html` | The same text; the `<wpt>` block of #distributing-width-to-columns lists this case, while #width-distribution-in-fixed-mode's text gives the two-column rule | the `<col>` of width `calc(20% + 80px)` in the 200px fixed-mode table sized as `width: auto`, its cells 100px and 100px | 120px and 80px: a 20% column and an 80px column, the auto column taking the 80px left |
| `/css/css-tables/fixed-table-layout-collapsed-border-rtl-001.html` | CSS Tables 3 #width-distribution-in-fixed-mode: "Cells ignore their border and padding size if their width is a percentage ('box-sizing' is ignored)" | the `width: 50%` cell of the 100px fixed-mode table 75px wide, its 50% with its two 12.5px collapsed half-borders, leaving the auto columns 12.5px each | 50px, 25px and 25px: the 50% column takes 50px whatever its borders, and the auto columns share the rest |
| `/css/css-tables/collapsed-border-large-rowgroup-001.html` | CSS Tables 3 #dimensioning-the-row-column-grid--step1 applies the HTML table formatting algorithm, whose processing of rows raises yheight to ycurrent+rowspan and whose ending of a row group adds rows up to yheight; #dimensioning-the-row-column-grid--step2 merges a track only if "both the said track and the previous one are spanned by the exact same set of cells"; #missing-cells-fixup fills only "table-row" boxes | its tbody's one row, B's `rowspan=2` clamped to it, so the table's 8px cyan bottom border wins under A | a second row with no row box that only B spans, so A's 4px black bottom border lies between the rows, black at x 8–31, y 40–47 where the reference is cyan |

The cases whose expectation rests on behaviour a frozen standard leaves open:

| Case | Frozen text | The case relies on |
|---|---|---|
| `/css/css-tables/visibility-collapse-colspan-003.html` | CSS Tables 3: "ISSUE(478): We need a resolution on what visibility:collapse does."; CSS 2 §17.5.5: the suppression of a collapsed row or column "does not otherwise affect the layout of the table", and §17.5.2.2's automatic table layout is not required | the extra min-content of a `colspan=3` cell, longer than in its reference, going wholly to the collapsed column, so that the visible columns stay as in the reference |

A case whose standing against the frozen text its gate settles by measuring Flint's rendering, before any rule names
it:

| Case | Gate | What is to settle |
|---|---|---|
| `/css/css-tables/auto-layout-calc-width-001.html` | `page` | It expects a `<col>` of width `calc(20% + 80px)` in a 200px auto-mode table sized as `width: auto` (cells 100px and 100px); CSS Tables 3 counts no percentage-plus-length width as auto, and makes such a column constrained (#computing-column-measures) |

The cases that assume a default font's metrics other than the bundled face's:

| Case | Bundled face | Metric layout uses | Metric the case assumes |
|---|---|---|---|
| `/css/css-text/tab-size/tab-size-inheritance-001.html` | Noto Sans Mono Regular, the generic monospace | Ascent 1.069 em, descent 0.293 em, no line gap: at 20px CSS 2 §10.8.1 puts the 20px inline-block that sits on the baseline 1.38px below the line's top | A monospace ascent under 1 em (DejaVu Sans Mono's 0.928 em), which puts the inline-block at the line's top |
| `/css/css-text/tab-size/tab-size-spacing-001.html` | Noto Serif Regular, the initial serif | A '0' of 0.559 em: at 16px the red guard's `8ch` is 71.55px, which puts it 177.6px to 193.6px, past the green square the tab places at 166.4px to 186.4px | A serif '0' of 0.47 em to 0.5 em (Times New Roman's 0.5 em), which hides the guard under the green square |

Where a standard leaves a value to the user agent, Flint takes the one browsers share, so that pages and cases
written against them hold:

| Choice | The standard that leaves it open | Flint's value |
|---|---|---|
| The absolute-size keywords for the generic family monospace alone | CSS Fonts 4 §2.5, "Absolute Size Keyword Mapping Table": the user agent may fine-tune the keywords' sizes for different fonts | medium is 13px, and xx-small to xxx-large 9, 10, 12, 13, 16, 20, 26 and 39px, as Firefox and Chrome size them; a size in em or a percentage of a size that comes from a keyword follows it, and a family list naming any other family keeps the 16px sizes |

## Test262: the F05 JavaScript profile

| File | What it holds |
|---|---|
| `tests/profiles/test262/exclusions.json` | The roots in scope and the named exclusions, each with the contract text it maps to and the features, flags, includes, folders and exact paths it removes |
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
| `intl` | §9 F05, out of profile: Intl beyond locale-neutral defaults | 3447: ECMA-402 and its locale-sensitive behaviour |
| `proposals` | §9 F05, out of profile: experimental proposals; §5: ECMA-262 2026 edition | 8359: features Test262 proposes, and standard features that reached ECMA-262 after the 2026 edition; and `test/staging/sm/statements/regress-642975.js`, which reads `RegExp.lastMatch` of the legacy-regexp proposal without its feature |
| `host-isHTMLDDA` | §14: native harness host-specific features | 42: `$262.IsHTMLDDA`, which only an HTML host's `document.all` provides |
| `post-es2026-normative-iterator-limit` | §5: ECMA-262 2026 edition; §14: a frozen snapshot of ECMA-262 2026 | 6, below |
| `post-es2026-normative-dataview-out-of-bounds` | the same | 6, below |
| `post-es2026-normative-sort-length-1` | the same | 1, below |
| `post-es2026-normative-promise-try-wrap` | the same | 2, below |
| `contradicts-es2026-text` | §5: ECMA-262 2026 edition | 1, below |
| `implementation-extension-caller` | §5: ECMA-262 2026 edition | 36, below |
| `implementation-defined-date-parse` | §5: ECMA-262 2026 edition | 1, below |
| `implementation-approximated-math` | §5: ECMA-262 2026 edition | 1, below |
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

### Implementation extensions

A case that needs an extension the 2026 text leaves to the implementation and does not define, which Flint does not
add, is excluded by the Test262 feature that marks it.

| Exclusion | ES2026 text | The cases |
|---|---|---|
| `implementation-extension-caller` | §10.2.4 and §20.2.3: %Function.prototype% has `caller` and `arguments` accessors that are %ThrowTypeError%; §17.1 only constrains an own `caller` or `arguments` that an implementation adds. Flint adds none, so `f.caller` and `f.arguments` throw. | The 23 tests with the `caller` feature: `test/built-ins/Function/15.3.5.4_2-Ngs.js` for N of 12, 14 and 75 to 93, and `test/language/arguments-object/10.6-13-a-2.js`, `10.6-13-a-3.js`; and 13 SpiderMonkey staging tests that read `f.caller` or `f.arguments` with no feature: `Function/function-caller-restrictions.js`, `extensions/arguments-property-access-in-function.js`, `censor-strict-caller.js`, `function-caller-skips-eval-frames.js`, `function-properties.js`, and `regress/regress-577648-1.js`, `-577648-2.js`, `-584355.js`, `-586482-1.js` to `-586482-5.js` of `test/staging/sm/` |

### Implementation-defined behaviour

| Exclusion | ES2026 text | The cases |
|---|---|---|
| `implementation-defined-date-parse` | §21.4.3.2: a string outside the Date Time String Format and the toString and toUTCString forms may be read by implementation heuristics; Flint has none and returns NaN (docs/interfaces.md) | `test/staging/sm/Date/non-iso.js`, which checks SpiderMonkey's own fallback |
| `implementation-approximated-math` | §21.3.2.14: Math.exp is implementation-approximated; Flint's is fdlibm's `e_exp.c` (FreeBSD msun), bit-identical to that file compiled with deps.lock's GCC 15.3 and `-ffp-contract=off`, which gives exp(1) one unit in the last place above Math.E | `test/staging/sm/Math/exp-exact.js`, which asserts Math.exp(1) === Math.E, by its own note not guaranteed by the specification |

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
