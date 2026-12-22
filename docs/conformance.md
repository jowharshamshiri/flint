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
| `linked` | A rule, its selector and block, of a style sheet of the snapshot that one of the case's pages links and that can apply there: the page has every class, id and element one of the rule's selectors names |

A rule with `declares` matches a case one of whose pages declares, in a style attribute, a `<style>` element or a
style sheet of the snapshot it links, a CSS property that `tests/profiles/wpt/css-properties.json` does not list:
the css crate's longhands, shorthands and aliases, which `//tests/profiles/wpt:css_properties_test` checks against
`crates/css/src/props.rt` and `shorthand.rt`. Declarations in the blocks of `@font-face`, `@page` and the other
at-rules that hold descriptors do not count. The rule's `in_profile` properties are ones a profile feature names
that the css crate does not support yet; they do not exclude. Its `about_only` properties, and vendor-prefixed ones,
exclude a case only when it is about them (its id or a help link of one of its pages names them): such
declarations often only switch something off, and are ignored harmlessly.

A rule with `values` matches a case one of whose pages' declarations uses a value outside the css crate: a
function its `functions` list names (`calc-size()`), a dimension whose unit is in its `units` list (CSS Values'
units) but not among the units `css-properties.json` lists, or a keyword that its `keywords` lists for the
declared property but that `css-properties.json` does not list among the keywords the css crate's grammar parses
for it. `css_properties_test` checks those lists against
`crates/css/src/values.rt` (units) and against the grammars of `display` (`props.rt`), the grid track lists and
`justify-self` and `align-self` (`grammar.rt`) and the `grid-template` and `grid` shorthands (`shorthand.rt`).
Strings and `url()` arguments do not count. The rule's exclusion says which kind of value it is: CSS Grid 2 and
3's track and display keywords are `values-outside-profile`, and anchor positioning's `anchor-center` is
`properties-outside-profile`.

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
fails if the case is not in the snapshot. Flint freezes no phrase model: it renders `word-break: auto-phrase` as
`normal`, as CSS Text 4 requires of a user agent that detects no phrase boundaries.

A rule with `bundled_font_coverage` matches the one case it names: a case that needs glyphs of a script none of the
bundled Noto Sans, Serif and Mono faces covers, and whose layout rests on their metrics. The rule names the script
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
| `svg-outside-profile` | §9 F11: SVG basic shapes, path, fill and stroke in HTML | Cases whose pages use SVG beyond F11: text, tspan, textPath, marker, foreignObject, filter or filter primitive (`fe…`) elements inside an svg element |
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
| `default-font-metrics` | §2, §5: bundled sans/serif/monospace fonts | `css-variables/vars-font-shorthand-001`, which passes only with a default serif whose 16px space is a whole pixel (Times New Roman's 0.25 em): Noto Serif's 0.2598 em space puts its inline-blocks at fractional x, where each snapped background shows a column of red beside the antialiased edge of the glyph covering it |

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
| `svg-outside-profile` | §9 F11: SVG basic shapes, path, fill and stroke in HTML | Cases whose pages use SVG beyond F11: text, tspan, textPath, marker, foreignObject, use, symbol, filter or filter primitive (`fe…`) elements inside an svg element |
| `recorded-choice` | §3 D09: standards frozen in deps.lock specify behaviour | Cases that expect a behaviour a frozen standard leaves to the user agent, where Flint chose another (below) |
| `non-standard-metadata` | §3 D09: standards frozen in deps.lock specify behaviour | Cases that expect an image's layout metadata read from where no standard puts it (below) |
| `platform-fonts` | §2, §5: bundled sans/serif/monospace fonts | Cases that name a platform's installed fonts by family in quotes (`'ui-serif'`, `'ui-monospace'`, Apple's `AppleSystemUI` names): with only the bundled Noto fonts and a page's own, such a name falls back to the default font, as CSS Fonts 4 says, so their results depend on a platform Flint is not (css-fonts' standard-font-family cases) |
| `default-font-metrics` | §2, §5: bundled sans/serif/monospace fonts | Cases that pass only with a default font whose metrics differ from the bundled face's, each named by a `default_font_metrics` rule (below) |
| `vertical-writing` | §2: vertical writing excluded | Vertical and orthogonal writing modes, text-orientation and text-combine-upright |
| `shadow-dom` | F04, F07, F09: APIs outside profile absent | Declarative shadow roots, slots, `::slotted`, `::part` |
| `properties-outside-profile` | F10, F11: no 3D filters/compositing requirement; unsupported declarations follow fallback | 3D transforms and perspective (with a three-value `scale` or `translate` and a `rotate` about an axis), filters, blend modes and isolation, masks and clip-path (the `clip-path` attribute of an SVG element too, a `source` rule), multi-column, ruby, scroll snapping and scroll-driven animation, anchor positioning, containment, view transitions, text emphasis and stroke, the Compatibility Standard's `-webkit-text-fill-color`, initial-letter, line-clamp, zoom, color fonts and font palettes; and any case that declares a property the css crate does not support (a `declares` rule), F11's SVG fill and stroke properties excepted; and a case whose pages set font-variant-ligatures to a value other than none (a `source` rule), on which its result rests, as font-feature-resolution-001 and -002's precedence does; and text-spacing-trim-end-span-001, which rests on text-spacing-trim's initial value trimming a fullwidth closing bracket at a line's end, where Flint applies no text-spacing-trim behaviour; and anchor positioning's `anchor-center` value of `justify-self` and `align-self` (a `values` rule) |
| `values-outside-profile` | F10: px/em/rem/vw/vh units, calc/min/max/clamp; grid as explicit/implicit tracks, auto placement, minmax/fr | `calc-size()`, units the css crate does not hold, and CSS Grid 2 and 3's layout keywords that F10's grid does not name and the css crate does not parse: `subgrid` and `masonry` tracks and `display: grid-lanes`; and the `display` keyword `math`, which only MathML Core defines (frozen CSS Display 3's `<display-inside>` is flow, flow-root, table, flex, grid or ruby): `/css/css-display/display-math-on-non-mathml-elements.html`, `display-math-on-pseudo-elements-001.html` and `-002.html` (a `values` rule) |
| `top-layer` | F07, F12: APIs outside profile absent | Modal dialogs, popovers, fullscreen |
| `media-elements` | §2 Excluded: audio/video playback | Audio and video |
| `cross-origin-documents` | §2 Excluded; F14 | Documents of another origin |
| `superseded-by-standards` | §3 D09: standards frozen in deps.lock specify behaviour | Cases a frozen standard contradicts, each named by a `superseded` rule (below) |
| `reference-cannot-match` | §14: suite-native harnesses, expected outputs unmodified | Reftests whose linked reference cannot match them in any engine, each named by an `unmatchable` rule (below) |
| `contradicts-frozen-standard` | §3 D09: standards frozen in deps.lock specify behaviour | Cases whose expectation a frozen standard's normative text contradicts, each named by a `contradicts_frozen` rule (below) |
| `open-issue-in-frozen-standard` | §3 D09: standards frozen in deps.lock specify behaviour | Cases whose expectation rests on behaviour a frozen standard leaves open with an issue, each named by an `open_issue` rule (below) |
| `linguistic-analysis` | §3 D09: standards frozen in deps.lock specify behaviour | Cases that need a language's phrase analysis, which CSS Text 4 makes a should with `normal` as the required fallback, each named by a `linguistic_analysis` rule (below) |
| `bundled-font-coverage` | §2, §5: bundled sans/serif/monospace fonts, the bundled Noto Sans/Serif/Mono | Cases that need glyphs of a script the bundled faces do not cover, whose layout rests on those glyphs' metrics: Flint draws .notdef, whose advance is not the script's. Each is named by a `bundled_font_coverage` rule with the script and the metric it assumes |
| `ua-defined` | §3 D09: standards frozen in deps.lock specify behaviour | Cases that rest on behaviour a frozen standard leaves to the user agent and expect a choice Flint does not make, each named by a `ua_defined` rule quoting the section |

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
| `/css/css-tables/table-cell-width-0-excess-width-distribution.html` | CSS Tables 3 #gridmax: GRIDMAX "is the sum of the max-content width of all the columns plus cell spacing or borders"; #used-width-of-table: an auto table's used width "is the greater of min(GRIDMAX, the table's containing block width), the used min-width of the table" | the table filling its 656px container, enlarged by a `width: 1%` column holding 82px | 612.79px, GRIDMAX, which percentages do not enter |
| `/css/css-values/calc-width-table-fixed-1.html` | CSS Tables 3 #width-distribution-in-fixed-mode: "Columns whose size is computed as a sum of a percentage and a pixel length must be sized as if they counted as two columns, one with the pixel value, the other with the percentage value" | the fixed-mode cells of width `calc(50% + 1px)` and `calc(2 * 10% + 0.5 * 500px)` sized as `width: auto`, 394px beside the 104px cell | 251.35px and 246.64px, and 380.93px and 117.06px: a percentage column and a length column each, the excess width going in proportion to the length columns' widths |
| `/css/css-tables/fixed-layout-calc-width-001.html` | The same text; the `<wpt>` block of #distributing-width-to-columns lists this case, while #width-distribution-in-fixed-mode's text gives the two-column rule | the `<col>` of width `calc(20% + 80px)` in the 200px fixed-mode table sized as `width: auto`, its cells 100px and 100px | 120px and 80px: a 20% column and an 80px column, the auto column taking the 80px left |
| `/css/css-tables/fixed-table-layout-collapsed-border-rtl-001.html` | CSS Tables 3 #width-distribution-in-fixed-mode: "Cells ignore their border and padding size if their width is a percentage ('box-sizing' is ignored)" | the `width: 50%` cell of the 100px fixed-mode table 75px wide, its 50% with its two 12.5px collapsed half-borders, leaving the auto columns 12.5px each | 50px, 25px and 25px: the 50% column takes 50px whatever its borders, and the auto columns share the rest |
| `/css/css-tables/collapsed-border-large-rowgroup-001.html` | CSS Tables 3 #dimensioning-the-row-column-grid--step1 applies the HTML table formatting algorithm, whose processing of rows raises yheight to ycurrent+rowspan and whose ending of a row group adds rows up to yheight; #dimensioning-the-row-column-grid--step2 merges a track only if "both the said track and the previous one are spanned by the exact same set of cells"; #missing-cells-fixup fills only "table-row" boxes | its tbody's one row, B's `rowspan=2` clamped to it, so the table's 8px cyan bottom border wins under A | a second row with no row box that only B spans, so A's 4px black bottom border lies between the rows, black at x 8–31, y 40–47 where the reference is cyan |
| `/css/css-tables/table-cell-overflow-auto.html` | CSS Tables 3 #outer-min-content: "The outer min-content width of a table-cell is max('min-width', min-content width) adjusted by the cell intrinsic offsets"; CSS Sizing 4 #propdef-min-intrinsic-sizing: its initial value `legacy` handles a box's min-content contribution "as normal", a scroll container's too | as its reference draws, the first `overflow-x: auto` cell with `max-width: 100px` 100px wide inside its 100px bordered div, scrolling its 120px pink child behind a horizontal scrollbar | the cell 120px wide, its child's min-content, at x 11–131 over the div's right border and past it, with nothing to scroll and no scrollbar |
| `/css/css-align/abspos/align-self-static-position-003.html` | CSS Positioned Layout 3 #static-position-rectangle: the rectangle comes from "the formatting context the box would have participated in if it were position: static", and for a block-level box is "a zero-thickness rectangle spanning between the inline-axis sides of the box's static-position containing block and positioned at its block-start static position" | each `display: block` abspos inside an inline aligned as an inline-level box, in a zero-width rectangle at the start of the second line box: `justify-self: end` at x −50 and `center` at x −25, `align-self: end` at y 0 and `center` at y 12.5 | a block-level box's rectangle across the container's 100px, zero-thick at the first line's bottom: `end` at x 50 and `center` at x 25; with Noto Serif's 1.069 em ascent that line is 26.6px, not 25px, a font metric that lowers every static block-start position by 1.6px |
| `/css/css-align/abspos/align-self-static-position-007.html` | The same | each `display: block` abspos inside an inline aligned as an inline-level box in a zero-width rectangle: `justify-self: self-end`, and `self-start` on a right-to-left box, at x −50 | a block-level box's rectangle across the container's 100px: both at x 50 |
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
| `/css/css-color/oklch-l-almost-1.html` | CSS Color 4 #css-gamut-mapping: of the three algorithms, implementations "must use their chosen algorithm wherever CSS mandates that gamut mapping be performed" | Binary Search Gamut Mapping with Local MINDE (2026-12-21) | `oklch(99.9999% 0.2 45)` drawn white, as `oklch(1 0.2 45)` is | rgb(255, 251, 242): only a lightness of 100% or more maps to white |
| `/css/css-color/xyz-d50-004.html` | The same | The same | `color(xyz-d50 0 1 0)` drawn as its sRGB coordinates rounded to six digits are | rgb(116, 255, 188) against rgb(115, 255, 188) |
| `/css/css-images/image-light-dark.html` | CSS Color Adjustment 1: a box's used color scheme is the UA default when none of its listed schemes is supported | The light scheme only (2026-12-21) | `light-dark()`'s second image in the boxes of `color-scheme: dark` | its first image in every box |

The case that expects metadata no standard places:

| Case | The standards | The case expects | The standards give |
|---|---|---|---|
| `/css/css-images/image-orientation/image-orientation-exif-png.html` | CSS Images 3 #url-metadata: orientation is metadata the image format carries, before the image data; PNG's standard carrier is the eXIf chunk. `support/F-exif-early.png` has none: its EXIF is hex in a zTXt "Raw profile type exif" chunk, ImageMagick's convention | the image turned by that chunk's orientation | the image upright |

The cases that assume a default font's metrics other than the bundled face's:

| Case | Bundled face | Metric layout uses | Metric the case assumes |
|---|---|---|---|
| `/css/css-text/tab-size/tab-size-inheritance-001.html` | Noto Sans Mono Regular, the generic monospace | Ascent 1.069 em, descent 0.293 em, no line gap: at 20px CSS 2 §10.8.1 puts the 20px inline-block that sits on the baseline 1.38px below the line's top | A monospace ascent under 1 em (DejaVu Sans Mono's 0.928 em), which puts the inline-block at the line's top |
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

The cases that need a script the bundled fonts do not cover:

| Case | Script | Metric the case assumes |
|---|---|---|
| `/css/css-text/word-break/word-break-keep-all-005.html` | Han | 字 1em wide, so that 字字　字字 in a 4em box wraps into two lines of two |
| `/css/css-text/word-break/word-break-keep-all-006.html` | Han | The same, with 、 between the pairs |
| `/css/css-text/word-break/word-break-keep-all-007.html` | Han | The same as 005, under pre-wrap |
| `/css/css-text/word-break/word-break-keep-all-008.html` | Han | The same as 005, under break-spaces |
| `/css/css-text/overflow-wrap/overflow-wrap-normal-keep-all-001.html` | Han: no bundled face maps U+6587 (font_coverage.py) | Ideographs 1em wide, which decide where keep-all and overflow-wrap wrap |
| `/css/css-text/word-break/word-break-keep-all-003.html` | Thai: no bundled face maps U+0E01, U+0E02, U+0E04, U+0E0A, U+0E14, U+0E15 and 18 more (font_coverage.py) | Thai glyphs of a Thai font, whose widths decide where the line wraps |
| `/css/css-fonts/font-variant-emoji-1.html` | Emoji: no bundled face maps U+263A (font_coverage.py) | A font with emoji presentation glyphs for U+263A, which the case compares |
| `/css/css-fonts/matching/font-unicode-PUA-primary-font.html` | Private Use Area: no bundled face maps U+E0AD, U+E0AE, U+E0AF, U+E0B0, U+E0B1, U+E0C0 and 3 more (font_coverage.py) | A primary font with glyphs for the private-use code points, which the case matches by them |
| `/css/css-fonts/size-adjust-unicode-range-system-fallback.html` | Hiragana: no bundled face maps U+3042 (font_coverage.py) | An installed font that has あ, which system fallback draws at the element's size: with none, its missing glyph comes from the primary font, the size-adjusted Ahem |
| `/css/css-text/i18n/css3-text-line-break-opclns-201.html` | Thai: no bundled face, nor the page's mplus-1p WOFF font, maps U+0E5B (font_coverage.py) | A Thai glyph for ๛ about 1em wide, so that the third 中 no longer fits and goes to the next line with it |
| `/css/css-fonts/system-ui-ar.html` | Arabic: system-ui is the bundled Noto Sans, which maps none of U+0627 U+0633 U+0644 U+0645 (font_coverage.py --generic system-ui) | A system-ui face for the page's Arabic text, other than the page's own fallback (noto-naskh at 50%); with none, the text falls to that fallback, as in the mismatched system-ui-ar-notref.html, and the two render identically (0 pixels differ) |
| `/css/css-fonts/system-ui-ur.html` | Arabic: system-ui is the bundled Noto Sans, which maps none of U+0627 U+0633 U+0644 U+0645 (font_coverage.py --generic system-ui) | A system-ui face for the page's Arabic text, other than the page's own fallback (noto-naskh at 50%); with none, the text falls to that fallback, as in the mismatched system-ui-ur-notref.html, and the two render identically (0 pixels differ) |
| `/css/css-fonts/system-ui-ur-vs-ar.html` | Arabic: system-ui is the bundled Noto Sans, which maps none of U+0627 U+0633 U+0644 U+0645 (font_coverage.py --generic system-ui) | A system-ui face for the page's Arabic text, other than the page's own fallback (noto-naskh at 50%); with none, the text falls to that fallback, as in the mismatched system-ui-ar.html, and the two render identically (0 pixels differ) |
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
| `/css/css-text/white-space/trailing-ogham-001.html` | Ogham: no bundled face maps U+168B, U+168C, U+1690, U+1691, U+169B, U+169C (font_coverage.py) | Ogham glyphs, U+1680 a visible mark among them, of the widths the case's min-content box is sized to |
| `/css/css-text/white-space/trailing-ogham-002.html` | Ogham: no bundled face maps U+168B, U+168C, U+1690, U+1691, U+169B, U+169C (font_coverage.py) | Ogham glyphs, U+1680 a visible mark among them, of the widths the case's min-content box is sized to |
| `/css/css-text/white-space/trailing-ogham-003.html` | Ogham: no bundled face maps U+168B, U+168C, U+1690, U+1691, U+169B, U+169C (font_coverage.py) | Ogham glyphs, U+1680 a visible mark among them, of the widths the case's min-content box is sized to |
| `/css/css-text/white-space/trailing-ogham-004.html` | Ogham: no bundled face maps U+168B, U+168C, U+1690, U+1691, U+169B, U+169C (font_coverage.py) | Ogham glyphs, U+1680 a visible mark among them, of the widths the case's min-content box is sized to |
| `/css/css-text/white-space/trailing-ogham-006.html` | Ogham: no bundled face maps U+05D0, U+05D1, U+05D2, U+05D3, U+05D4, U+05D5 (font_coverage.py) | Ogham glyphs, U+1680 a visible mark among them, of the widths the case's min-content box is sized to |
| `/css/css-text/white-space/trailing-ogham-007.html` | Ogham: no bundled face maps U+168B, U+168C, U+1690, U+1691, U+169B, U+169C (font_coverage.py) | Ogham glyphs, U+1680 a visible mark among them, of the widths the case's min-content box is sized to |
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
| `/css/css-values/viewport-units-scrollbars-auto-vhw-001.html` | The same | Classic scrollbars 15px wide along the viewport's right and bottom edges, covering the 4px borders at the end edges of a 100vw by 100vh body |
| `/css/css-position/sticky/position-sticky-table-pixel-rounding.html` | CSS Cascade 5 #actual: "a user agent may not be able to make use of the value in a given environment [...] and may therefore have to approximate the used width" | Text drawn from whole pixels: columns 83.338px and 83.2px wide (CSS Tables 3, 64.138px and 64px with their padding) start the text after them 0.14px apart, which Flint, drawing glyphs at their fraction of a pixel, shows |

`/css/css-text/letter-spacing/letter-spacing-212.html` is outside the profile by an `outside_profile` rule: it checks
letter-spacing on `<ruby>` annotations, and ruby is outside it.

Where a standard leaves a value to the user agent, Flint takes the one browsers share, so that pages and cases
written against them hold:

| Choice | The standard that leaves it open | Flint's value |
|---|---|---|
| The absolute-size keywords for the generic family monospace alone | CSS Fonts 4 §2.5, "Absolute Size Keyword Mapping Table": the user agent may fine-tune the keywords' sizes for different fonts | medium is 13px, and xx-small to xxx-large 9, 10, 12, 13, 16, 20, 26 and 39px, as Firefox and Chrome size them; a size in em or a percentage of a size that comes from a keyword follows it, and a family list naming any other family keeps the 16px sizes |
| The color schemes Flint supports | CSS Color Adjustment 1 §2.1: a user agent supports the schemes it chooses; an element's used scheme is the first of its `color-scheme` that is supported, else light | light only, the scheme its media environment prefers: `light-dark()` is its first color whatever `color-scheme` asks |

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

## Golden images

T04 compares Flint's rendering with golden PNGs that do not come from Flint. `tests/goldens` holds the cases, a
folder for each kind: `flow/NAME.html`, a page of tables or stacking with `NAME.rects`, its boxes' rectangles worked
out by hand from the frozen standards; `canvas/NAME.canvas`, a Canvas 2D script of one call a line; and
`svg/NAME.html`, a page of one or more `svg` elements whose `<meta name=size>` gives the viewport. `NAME.png` beside
each is its golden.

`tests/goldens/generate.py` draws the goldens. It shares no code with `crates/paint` and runs on deps.lock's Python
with only its standard library. A flow golden is its rectangles filled in order over white. Canvas and SVG goldens
come from its reference rasterizer, which draws as follows:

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
