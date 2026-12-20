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
| `partial` | For an included case, the exclusions whose `content` pattern its source matches. Its subtests that use those features are out of profile: they are reported apart and never counted as passes. Every other subtest must pass. |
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

### Gates

A rules file lists its gates in order; a case runs at the first that takes it, and the last takes every case left.

| Gate rule | Takes |
|---|---|
| runner `html5lib` | The html5lib tree-construction wrapper pages that need no script (`html5lib_url.html` with any `.dat` file but `scripted_*.dat`). Every html5lib wrapper page, whatever its status, lists its subtests as `resources/test.js` names them. |
| runner `css-helpers` | A testharness page whose only scripts are WPT's harness, `css/support/parsing-testcommon.js` or `computed-testcommon.js`, and literal calls of their test functions (`test_valid_selector`, `test_invalid_selector`, `test_valid_forgiving_selector`, `test_valid_value`, `test_invalid_value`, `test_valid_rule`, `test_invalid_rule`, `test_computed_value`) with string or string-array arguments, and no event handler attributes. It lists one subtest per call, named as the helper names its test; a subtest whose arguments match a `subtests` pattern names that exclusion and is out of profile. |
| `types`, `without`, `id` | A case of one of the types, none of whose pages contains any of the `without` texts, whose id matches the `id` pattern |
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
- `flow`: the reftests and crashtests none of whose pages has a script, an iframe, a plugin or a form control.
  Their pixels are compared with their references', which needs the display list, the raster core and block and
  inline layout.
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
| `css-nesting` | F09's list of features | CSS Nesting: nested style rules, `&`, nested declarations |
| `properties-outside-profile` | F09, F10, F11: unsupported declarations follow fallback | Properties no F10 or F11 feature uses (filters, multi-column, ruby, 3D, text emphasis and the like) |
| `typed-om` | F07, F09: APIs outside profile absent | The CSS Typed OM |
| `web-animations` | F07: APIs outside profile absent | The Web Animations API |
| `cssom-view` | the same | CSSOM View: caretPositionFromPoint, matchMedia, element geometry |
| `top-layer` | F07, F12: APIs outside profile absent | Modal dialogs, popovers, fullscreen |
| `media-elements` | §2 Excluded: audio/video playback | Audio and video |
| `workers` | §2 Excluded: service/shared/dedicated workers | Workers |
| `cross-origin-documents` | §2 Excluded; F14 | Documents and style sheets of another origin |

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

Rendering has four areas, and a case runs at the area its folder belongs to. Each
takes the reftests and crashtests none of whose pages has a script, an iframe, a plugin or a form control: a
reftest's pixels are compared with its references', both rendered by Flint, and a crashtest passes when its page
loads and renders without failing.

| Gate | Folders | What it needs |
|---|---|---|
| `text` | `css-fonts`, `css-text`, `css-text-decor`, `css-writing-modes` | The codec and font helper, fonts, shaping, bidi, line breaking and text decoration |
| `flow` | `CSS2`, `css-box`, `css-display`, `css-inline`, `css-sizing`, `css-tables`, `css-values`, `css-ui` | The display list and raster core; block and inline flow, floats, tables, sizing, values and the box model |
| `layout` | `css-flexbox`, `css-grid`, `css-position`, `css-overflow`, `css-transforms`, `css-align`, `css-masking` | Flex, grid, positioning, overflow and scrolling, 2D transforms, alignment and clipping |
| `paint` | `css-backgrounds`, `css-images`, `css-color`, `svg` | Backgrounds, borders, shadows, gradients, images, color and opacity, and SVG in HTML |
| `page` | any | Every other included case: a page with a script, testharness.js, an iframe, a plugin or a form control, which needs the JavaScript VM, the bindings, the controls and the page worker. Every Canvas 2D case is one: a canvas is drawn by script. |

css.json's reftests and crashtests with no script run at `flow`: they check the cascade with block boxes and
text.

### Exclusions

The exclusions are css.json's, with the same contract text, applied to these folders.

| Name | Contract | Cases it removes |
|---|---|---|
| `tentative` | §3 D09: conformance scope is fixed at contract baseline | Cases WPT marks tentative |
| `not-automated` | §14: suite-native harnesses | Manual and visual tests, which WPT's runner does not run |
| `xml-documents` | §2: supported documents are UTF-8 HTML | XHTML, SVG and XML documents, and cases compared with one: most of `CSS2/`, which is XHTML, and the cases whose reference is `css/reference/ref-filled-green-100px-square.xht` or another XHTML page |
| `printing` | §2 Excluded: printing | Print reftests, @page and its descriptors |
| `image-formats` | §2: PNG and JPEG resources | SVG documents shown as images, and GIF, WebP, AVIF, BMP and ICO images |
| `vertical-writing` | §2: vertical writing excluded | Vertical and orthogonal writing modes, text-orientation and text-combine-upright |
| `shadow-dom` | F04, F07, F09: APIs outside profile absent | Declarative shadow roots, slots, `::slotted`, `::part` |
| `properties-outside-profile` | F10, F11: no 3D filters/compositing requirement; unsupported declarations follow fallback | 3D transforms and perspective, filters, blend modes and isolation, masks and clip-path, multi-column, ruby, scroll snapping and scroll-driven animation, anchor positioning, containment, view transitions, text emphasis and stroke, initial-letter, line-clamp, zoom, color fonts and font palettes |
| `top-layer` | F07, F12: APIs outside profile absent | Modal dialogs, popovers, fullscreen |
| `media-elements` | §2 Excluded: audio/video playback | Audio and video |
| `cross-origin-documents` | §2 Excluded; F14 | Documents of another origin |
