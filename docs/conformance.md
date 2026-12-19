# Conformance profiles

The frozen case manifests of §14: which cases of a suite are in Flint's profile, why each other case is not, and
where each included case runs. Each manifest is generated from deps.lock's snapshot of its suite by a script and a
rules file under `tests/profiles/`; a test fails if the committed manifest is not what they give.

## WPT: HTML parsing and DOM core

| File | What it holds |
|---|---|
| `tests/profiles/wpt/html-dom.rules.json` | The folders in scope, the named exclusions, each with the contract text it maps to, and the rules that apply them |
| `tests/profiles/wpt/generate.py` | Makes the manifest from the WPT snapshot (6b199f22) and the rules |
| `tests/profiles/wpt/html-dom.json` | The manifest: every case in scope, included or excluded |
| `//tests/profiles/wpt:html_dom_manifest_test` | Fails unless `html-dom.json` is what `generate.py` makes |

Scope: `dom/`, `domparsing/`, `html/syntax/`, `html/webappapis/dynamic-markup-insertion/` and the `dataset` tests of
`html/dom/elements/global-attributes/` (F03, F04).

WPT's own manifest code (`tools/manifest/sourcefile.py` of the snapshot) decides which files are tests, their type
(testharness, reftest, crashtest) and their ids, variants included, so a case id is the id WPT's runner reports.

### A case

| Field | Meaning |
|---|---|
| `id` | WPT's test id: path and variant |
| `type` | WPT's test type |
| `status` | `included` or `excluded` |
| `exclusion` | For an excluded case, the named exclusion of the first rule whose `id` pattern matches the id |
| `partial` | For an included case, the exclusions whose `content` pattern its source matches. Its subtests that use those features are out of profile: they are reported apart and never counted as passes. Every other subtest must pass. |
| `run` | For an included case, the gate that runs it: `html-tree` or `page` |
| `subtests` | For the html5lib wrapper pages, the name of every subtest, as `resources/test.js` names it |

### Where a case runs

- `html-tree`: the html5lib tree-construction cases of `html/syntax/parsing/html5lib_url.html`, every `.dat` file except
  `scripted_*.dat`. Their expected trees need no script to run, so the html crate's data runner parses each one
  with the scripting flag on and compares the tree with the one the case expects, serialized as
  `resources/test.js` serializes it.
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

`html-dom.json` gives the number of cases each exclusion removes (`excluded_by`) and the totals (`counts`).

### Regenerating

A change to the rules, or to the snapshot in deps.lock, is followed by:

```sh
python3 -I tests/profiles/wpt/generate.py WPT tests/profiles/wpt/html-dom.rules.json tests/profiles/wpt/html-dom.json
```

where `python3` is deps.lock's Python (`@python`) and `WPT` the root of the snapshot. §14 allows removing a case
from the profile only to correct an inclusion that was objectively wrong, never because the case fails.
