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
| Content Security Policy for scripts, connections, images, styles, fonts, `base` and forms; Subresource Integrity | Any other policy that would affect execution, from a header or a `meta` element: `UNSUPPORTED`, and in a frame a blank document |
| Frames of the page's own origin | Frames of another origin, which stay blank |
| A response with 204 or 205, which leaves the page or the frame as it is | Downloads (`Content-Disposition: attachment`): `UNSUPPORTED`, and the page stays |

## JavaScript and Web APIs

| Supported | Not supported |
|---|---|
| ECMAScript 2026: classes, modules with import maps, async functions, generators, regular expressions, BigInt, typed arrays, Proxy | SharedArrayBuffer and Atomics, WeakRef and FinalizationRegistry, Intl beyond neutral defaults, WebAssembly |
| DOM, events, MutationObserver, timers, `requestAnimationFrame` | Workers of every kind, custom rendering APIs |
| `fetch`, XMLHttpRequest, FormData, Blob, URL, TextEncoder and TextDecoder | WebRTC, push, notifications |
| `localStorage`, `sessionStorage`, `document.cookie`, history | IndexedDB |
| `crypto.getRandomValues`, `crypto.randomUUID` | Web Crypto's other operations, passkeys |

## Styles, layout and pictures

| Supported | Not supported |
|---|---|
| Cascade layers, custom properties, `:is`, `:not`, `:where`, `:has`, `@media`, `@supports`, `@import` | |
| Block and inline layout, flexbox, grid, tables, floats, positioning with `sticky`, overflow, 2D transforms | Vertical writing, printing |
| Sizes: `width`, `height`, their `min-` and `max-` forms, `aspect-ratio`, and `size`, `min-size` and `max-size`, which set both directions at once | `calc-size()`, and `stretch()` and `fit-content()` as sizes |
| Animations and transitions of transforms, opacity and colors | Animations of other properties |
| Borders, shadows, gradients, clipping, opacity | 3D transforms and filters |
| Underlines, overlines and lines through text, in each style and any thickness | Their offset, and gaps in them around letters |
| PNG, JPEG, and SVG shapes, in HTML and as pictures | Other picture formats, audio, video |
| Canvas 2D: shapes, text, images, transforms, pixels. `getTransform` gives a `DOMMatrix`, and through it a `DOMMatrixReadOnly`, whose numbers script reads and sets | WebGL, WebGPU. Gradients, patterns, `Path2D`, shadows, filters and `toDataURL` of a canvas. A constructor or transform methods of `DOMMatrix` |
| Text in any direction; Noto Sans, Serif and Mono, and WOFF2, TrueType and OpenType fonts that a page brings | Fonts of the host, which flint never reads |

The bundled fonts have Latin, Greek and Cyrillic letters. A page in another script brings its own font.

## Forms and input

Text fields, checkboxes, radio buttons, buttons, `select`, `textarea`, labels, validation, and submission are supported, with the events
that a user's mouse and keyboard cause. Image maps do nothing: scripts read and set `useMap`, `isMap` and an area's `coords`, but a click on the picture
goes to no `area`, and a link around it is followed without the place that was clicked. The mouse finds each SVG shape by its outline,
and goes through what has `pointer-events: none`. Uploading local files is not.

## How flint shows itself

`navigator.userAgent` and the `User-Agent` header are `flint/1.0.0`. flint does not imitate another browser, and makes no attempt to hide
that it is automated. The device pixel ratio is 1, and the preferred color scheme is light.

The cases of web-platform-tests and Test262 that this profile stands on are listed in `docs/conformance.md` of flint's source.
