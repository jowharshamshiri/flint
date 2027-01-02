# Supported profile

flint is its own engine, for pages that you control or are authorized to use. It does not aim to show every site. This page says what
a page may use. What is left out is absent, or fails as the standards say: flint never pretends.

## Documents and network

| Supported | Not supported |
|---|---|
| HTML, and text, JSON and images shown by themselves | XML documents, PDF |
| UTF-8 | Any other encoding: `UNSUPPORTED` |
| HTTP/1.1 and HTTP/2, TLS 1.2 and later, gzip | WebSocket, HTTP/3, proxies |
| Redirects, cookies with SameSite and the Public Suffix List, CORS, mixed-content blocking, `upgrade-insecure-requests`, a page's refresh by a `meta` element or the `Refresh` header | Third-party cookies |
| Content Security Policy for scripts, connections, images, styles, fonts, `base` and forms; Subresource Integrity | Any other policy that would affect execution, from a header or a `meta` element, and one of a `meta` element that is longer than 64 KiB: `UNSUPPORTED`, and in a frame a blank document |
| Frames of the page's own origin, and what their `sandbox` keeps from them | Frames of another origin, and those whose `sandbox` has `allow-scripts` without `allow-same-origin`, which stay blank |
| A response with 204 or 205, which leaves the page or the frame as it is | Downloads (`Content-Disposition: attachment`): `UNSUPPORTED`, and the page stays |

## JavaScript and Web APIs

| Supported | Not supported |
|---|---|
| ECMAScript 2026: classes, modules with import maps, async functions, generators, regular expressions, BigInt, typed arrays, Proxy | SharedArrayBuffer and Atomics, WeakRef and FinalizationRegistry, Temporal, WebAssembly |
| `Intl`: `NumberFormat`, `DateTimeFormat`, `PluralRules`, `ListFormat`, `RelativeTimeFormat`, `DisplayNames`, `Collator`, `Segmenter` and `Locale`, and `toLocaleString`, `localeCompare` and their like by them, in 24 languages with their regions: English, Arabic, Chinese, Czech, Danish, Dutch, French, German, Hebrew, Hindi, Indonesian, Italian, Japanese, Korean, Persian, Polish, Portuguese, Russian, Spanish, Swedish, Thai, Turkish, Ukrainian and Vietnamese. Dates in the calendars `gregory`, `iso8601`, `buddhist`, `japanese`, `persian`, `roc`, `islamic-civil`, `islamic-tbla` and `islamic-umalqura`, and in every time zone of the IANA database. The page's own locale and time zone are the session's | `DurationFormat`; other calendars, such as the Hebrew and the Chinese one; other languages, for which the session's locale stands in; words of Thai found by a dictionary |
| Custom elements: `customElements`, upgrades and callbacks, elements that extend HTML's own by `is`, `attachInternals` with `:state()`, and form-associated elements, which a form submits, resets and checks as it does its controls | Registries other than the window's, the ARIA members of `ElementInternals` |
| Shadow trees, open and closed, that script makes or markup declares: slots, `slotchange`, events across them, sheets of their own, adopted ones too, `:host`, `:host()` and `::slotted()`, `getHTML`, and the Tab key through them | `::part()`, `:host-context()`, `:has-slotted` |
| DOM, events, `DOMParser`, MutationObserver, timers, `requestAnimationFrame`, `matchMedia` for the width, height, orientation and color scheme, `IntersectionObserver` with a root, a root margin and thresholds, `ResizeObserver` | Workers of every kind, custom rendering APIs |
| `performance`: `now`, `mark`, `measure`, `timing`, `getEntries` and its like, and `PerformanceObserver`, for marks, measures and the entry of the navigation | Entries of resources, paints, long tasks and input. What was before the response came, such as the connection: it is 0 |
| `fetch`, XMLHttpRequest, FormData, Blob, FileReader, URL, TextEncoder and TextDecoder. `AbortController` and `AbortSignal`, with `timeout` and `any`, for `fetch`, `Request` and listeners | Streams: the `body` of a request or a response. WebRTC, push, notifications |
| `localStorage`, `sessionStorage`, `document.cookie`, history | IndexedDB |
| `postMessage` between a page and its frames, `MessageChannel`, `MessagePort`, `structuredClone`, with `ArrayBuffer`s and ports transferred; `BroadcastChannel`, among all pages of the session | |
| `navigator.userActivation` | |
| `window.open`, `opener`, and links and forms that name a new window, where a host shows [opened pages](api-reference.md#opened-pages): `postMessage`, `closed`, `close`, `focus`, `location`, and `Cross-Origin-Opener-Policy` | The document of another window, of the same origin too; ports sent there; `sessionStorage` of its own for each window |
| `crypto.getRandomValues`, `crypto.randomUUID` | Web Crypto's other operations, passkeys |

## Styles, layout and pictures

| Supported | Not supported |
|---|---|
| Cascade layers, custom properties, `:is`, `:not`, `:where`, `:has`, `@media`, `@supports`, `@import` | |
| Block and inline layout, flexbox, grid, tables, floats, positioning with `sticky`, overflow, 2D transforms | Vertical writing, printing |
| Sizes: `width`, `height`, their `min-` and `max-` forms, `aspect-ratio`, and `size`, `min-size` and `max-size`, which set both directions at once | `calc-size()`, and `stretch()` and `fit-content()` as sizes |
| Animations and transitions of transforms, opacity and colors | Animations of other properties |
| Borders, shadows, gradients, clipping, opacity | 3D transforms and filters |
| Masks from pictures and gradients: `mask` and its longhands, with `-webkit-` before them too | The `<mask>` element as a mask, `mask-border`, `clip-path`, and masks of elements inside an `svg` |
| Underlines, overlines and lines through text, in each style and any thickness | Their offset, and gaps in them around letters |
| PNG, JPEG, and SVG shapes, in HTML, as pictures and as masks | Other picture formats, audio, video |
| The scale of a page that a host shows ([API reference](api-reference.md#the-view)), which `devicePixelRatio` tells: text, lines, shadows and SVG are drawn for it | `srcset` and `image-set()` by that scale: the picture for a scale of 1 is shown. Media queries for the resolution |
| Canvas 2D: shapes, text, images, transforms, pixels, and whether a point is in the path or its stroke. `getTransform` gives a `DOMMatrix`, and through it a `DOMMatrixReadOnly`, whose numbers script reads and sets | WebGL, WebGPU. Gradients, patterns, `Path2D`, shadows, filters and `toDataURL` of a canvas. A constructor or transform methods of `DOMMatrix` |
| Text in any direction; Noto Sans, Serif and Mono, with Noto Sans Arabic, Noto Naskh Arabic, Noto Sans Hebrew and Noto Serif Hebrew, and WOFF2, TrueType and OpenType fonts that a page brings | Fonts of the host, which flint never reads |

An `img` with `loading=lazy` is fetched once it is rendered within 1250 CSS pixels of the viewport, or of the part that a scroll container
around it shows, and the load event does not wait for it. With `sizes=auto` its source is chosen by the width it is rendered at.

The bundled fonts have the letters of Latin, Greek, Cyrillic, Arabic, with Persian's and Urdu's, and Hebrew, regular and bold. Those of Arabic and
Hebrew need not be named: a page gets them letter by letter where its own font has none. They have no italic, and Urdu is drawn in Naskh and not in
Nastaliq. A page in another script brings its own font.

## Forms and input

| Supported | Not supported |
|---|---|
| `input` of the types `text`, `search`, `tel`, `url`, `email`, `password`, `number`, `checkbox`, `radio`, `hidden`, `submit`, `reset` and `button` | The types for dates, times, months and weeks, and `range`, `color` and `file`, each of which is a text field. No file can be chosen: `files` of an `input` of the type `file` is an empty `FileList`. `image`, which submits, but shows no picture. Uploading local files |
| `beforeunload`, which asks the user where a host shows the page and its dialogs and he did something in the page before |  |
| `alert`, `confirm` and `prompt`, where a host shows the page and its dialogs. Without one they return at once as if dismissed, and the console says so | `print`, `showModalDialog` |
| `button`, `textarea`, `select` with `option` and `optgroup`, as a menu or a list box, `fieldset`, `legend`, `label` | `meter`, `progress`, `output` and `datalist` as controls; a `select` that the page takes apart (`appearance: base-select`); `showPicker`; `contenteditable`; `command` and `commandfor` |
| Submission by GET and POST, URL-encoded, multipart and as plain text, to the page or to a frame of its; `requestSubmit`, `submitter`, `formdata`; reset | `method=dialog` |
| Validation by `required`, `type`, `min`, `max`, `step`, `minlength`, `maxlength` and `pattern`, custom messages, `ValidityState` | `:valid`, `:invalid`, `:required`, `:read-only`, `:placeholder-shown`, `::placeholder` and their like in a style sheet |
| The selection in a field, by script, by the pointer and by keys | A selection of the page's own text, `Range` |
| Focus: `focus()`, `blur()`, `tabindex`, `autofocus`, `inert`, `:focus` and `:focus-visible`, the Tab key through the page and its frames | The focus of an image map's areas |
| Pointer, mouse, keyboard, focus and input events, the wheel, and copying, cutting and pasting with their texts; double clicks, and clicks of other buttons; what an event does when no listener cancels it | Touch, pen, drag and composition events; capture of the pointer; pointer lock; events that tell of more than one movement; files and markup on the clipboard, and `navigator.clipboard` |

A page is used through flint's commands. `click`, `type` and `key` are for a program that means an element: `type` puts text into a field at once, with `beforeinput`, `input` and, once
the field is left, `change`, and without `keydown`. `input` is for one that acts as a hand does: it moves the pointer, holds its buttons, turns the wheel and
presses each key. When the page changes under a pointer that stays, the page is told what is there then.

flint draws no buttons that step a number and no handle that resizes a field, and gives access keys no key.

Image maps do nothing: scripts read and set `useMap`, `isMap` and an area's `coords`, but a click on the picture
goes to no `area`, and a link around it is followed without the place that was clicked. The mouse finds each SVG shape by its outline,
and goes through what has `pointer-events: none`.

A form goes where it is sent by a task of its page: if it is submitted again before that, only the later submission goes.

## How flint shows itself

`navigator.userAgent` and the `User-Agent` header are `flint/0.1311.77681`. flint does not imitate another browser, and makes no attempt to hide
that it is automated. The device pixel ratio is 1, and the preferred color scheme is light.

The cases of web-platform-tests and Test262 that this profile stands on are listed in [docs/conformance.md](https://github.com/jowharshamshiri/flint/blob/main/docs/conformance.md) of flint's source.
