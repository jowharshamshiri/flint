# Rattle Browser — Project Specification and Implementation Contract

**Contract version:** 1.0 · **Date:** 18 December 2026  
**Project code name:** Flint (internal working name, not a trademark clearance)  
**Status:** Binding engineering specification. This document defines a single release, not a roadmap.  
**Normative language:** MUST, MUST NOT and REQUIRED designate acceptance obligations. All numeric limits are inclusive unless otherwise stated.

## 1. Project definition

Flint is a standalone, headless, graphical web browser engine written from scratch in Anthropic's Rattle language, distributed as an unpack-and-run Linux runtime that application developers control over a local, language-neutral automation protocol.

The consumer is a software developer who needs to navigate, render and interact with modern web applications under their own or otherwise authorized control, without installing a conventional browser or shipping Chromium, Firefox, WebKit or a wrapper around one of them. The consumer's first successful outcome is to unpack Flint, start one process, navigate to an HTTPS application, execute an interaction that changes the document, obtain structured data and a PNG screenshot, then close the browser.

Flint implements its own HTML parser, DOM, JavaScript interpreter, web platform bindings, CSS cascade, layout, paint, input handling, navigation and browser state. It is not a request-only scraper. Browser semantics are driven by standards, rather than targeted at reproducing proprietary browser fingerprints. The deliverable is a fully functional browser for the explicitly defined compatibility profile below, not a claim of parity with every current desktop browser or website.

**Owner-established constraints:** from-scratch browser; Rattle as implementation language; modern automation, portable distribution, small footprint; no dependence on an installed browser; no existing browser engine. These decisions are final.

**Adopted decisions:** launch platform is x86-64 Linux, headless graphical output only, one top-level page per instance, process-based isolation and local JSON Lines control. The engine includes a real JavaScript VM, not a foreign JavaScript engine. The compatibility profile is deliberately measurable. It is intended for modern document and application workflows, not unlimited arbitrary-web compatibility.

**Infrastructure scope:** no continuously operated service, accounts, browser cloud, subscription infrastructure or GPU farm is required. Build/test infrastructure consists of Linux x86-64 workers, isolated test networks and an artifact repository.

**Completion:** all profile requirements, conformance manifests, resource budgets, isolation tests, language proof gates, clean-host package tests and independent release security gates in §17 pass for the same immutable release candidate. An installed Chrome is never a runtime dependency.

## 2. Product boundary

| Capability | Committed value |
|---|---|
| HTTPS navigation and history | Reach real documents and application routes, follow links, submit forms and retain page state |
| HTML/CSS/DOM engine | Parse real documents and expose a live, scriptable tree |
| Native JavaScript VM | Execute application code and asynchronous interactions |
| Software rendering | Produce visually useful viewport and full-page PNG captures without display server or GPU |
| User input simulation | Click, type, keyboard navigation, scroll, select controls and submit forms through normal DOM event behavior |
| Browser state | In-memory origin storage and cookies; intentional persistence through explicit export/import |
| Local automation | Language-neutral commands, inspection, the responses that a page gets, script evaluation, errors and deterministic waits |
| Dependency-free browser installation | Extract one signed archive; no system browser, daemon or graphical desktop |

Supported workloads: document extraction after scripts run; navigation through linked public or private authorized applications; deterministic UI testing; form flows; screenshot generation and visual assertions; authenticated workflows using supplied authorized session credentials; multiple isolated sessions through multiple processes.

Supported documents are UTF-8 HTML served using HTTP(S). JSON and text are supported as fetch bodies. PNG and JPEG resources, SVG files shown by `img` or as a mask within F11's shapes, bundled sans/serif/monospace fonts and packaged WOFF2 fonts are rendered. The bundled fonts have the letters and digits of Latin, Greek, Cyrillic, Arabic (with those of Persian, Urdu and the other languages that are written in it) and Hebrew. Supported application patterns include client-side routing, ES modules, async fetch, timers and normal DOM updates. Developer-controlled pages and fixtures are the acceptance workloads.

Excluded: desktop chrome, arbitrary browser extensions, installed browser attachment, browser extension compatibility, device emulation, WebRTC, audio/video/DRM playback, WebGL/WebGPU, WebAssembly, PDF viewing, printing, OS integration, passkeys, service/shared/dedicated workers, push notifications, IndexedDB, cross-origin embedded documents, accessibility platform bridges, remote debugging server, third-party cookie access, proxy rotation, identity/fingerprint impersonation and challenge/CAPTCHA bypass. International text is supported through Unicode, shaping and bidi, and dates, numbers, plurals, lists and order in the languages of F20; vertical writing and complex print layout are excluded. Out-of-profile content can be partially rendered according to standard graceful fallback; unsupported APIs are absent or return their specified unsupported-operation result, never fabricated success.

No promises of automation undetectability are made. Flint honestly identifies itself in browser metadata and honors site authorization boundaries. It does not imitate another browser to circumvent bot defenses.

## 3. Binding design decisions

| ID | Decision and implementation consequence |
|---|---|
| D01 | New native engine, not a browser fork or embedding. All browser logic and JS runtime source is Rattle `.rt`. |
| D02 | Linux x86-64 with AVX2, kernel 6.8+ for distribution; build on a fixed Ubuntu 24.04 x86-64 image. Native Windows/macOS/ARM binaries are out of scope because upstream Rattle's documented target is x86-64 Linux. |
| D03 | Headless from inception: CPU rasterization, RGBA framebuffer, no X11, Wayland or GPU dependencies. That holds for an embedded session too: Flint gives pixels, and the application that embeds it draws them. |
| D04 | Own bytecode interpreter; no JIT or native code generation from webpage scripts. Interpreter step budget and bounded GC permit predictable resource accounting. |
| D05 | Single main-thread deterministic event loop per worker. No parallel JS execution; network broker handles concurrent I/O. Distinct OS processes provide cross-instance isolation. |
| D06 | One automation client uses inherited stdin/stdout pipes, serial commands; a host that shows the page has two inherited streams of its own beside them (§8.4); no listening socket or remote control endpoint. Nothing but the ready line comes unasked, unless the configuration asks for events. |
| D07 | Supervisor owns allowlists, privileged I/O, cookies, navigation authority, resource limits and session state. Sandboxed worker owns DOM, JS, style, layout and pixels. A fresh worker is spawned for cross-origin top-level navigation and terminated when its generation is retired. |
| D08 | Ancillary audited libraries may handle transport/TLS, text shaping and image codec primitives only. All browser policy, layout, parsing, execution and control remain Rattle. Foreign code is outside proofs and isolated from the supervisor in helpers. |
| D09 | Web standards are the specification for behavior within the committed feature set. Test262 and WPT exercise the actual executable; conformance scope is fixed at contract baseline, not a moving target. Where the frozen cases and the browsers agree on another behavior than a standard's text, Flint has theirs and docs/conformance.md records it: an IntersectionObserver's `isIntersecting` is false until the lowest threshold is reached. |
| D10 | Rattle proof builds are the release path, not unproved fast builds. The project owns a pinned toolchain fork and does not rely on upstream maintenance. |
| D11 | All network access is confined to exact operator-configured origins. Redirects and subresource/fetch requests are reauthorized by the broker. Default session is ephemeral. |
| D12 | No broad production/untrusted-web claim is permitted on the strength of proofs. Audit and release gate §12 apply to the pinned toolchain, kernel assumptions, proof specifications and composed browser. |
| D13 | No browser cache persisted between jobs. Within one page, resources may use bounded memory cache with HTTP validation rules. Persistence is explicit through a versioned state snapshot over the control channel. |
| D14 | Any application can embed Flint as its web view. The application owns its window and everything that touches the system; Flint gives the picture and takes the input, by one interface that is the same on every system and in every language. What shows a page to a person, Flint's own programs among it, is a host like any other, without a way in that another lacks (§8.4). |

"From scratch" means new browser implementation, not reimplementing cryptography, OS process isolation, font shaping or image codecs. The only project-authored non-Rattle runtime code is narrow foreign-library adapter/launcher code; there is no off-the-shelf browser or JS engine in the distribution.

## 4. System architecture

```text
 Caller application (trusted operator)
       │ stdin/stdout: JSON Lines v1
       ▼
 ┌──────────────────────────────────────────┐
 │ flint / Supervisor (Rattle)              │
 │ command queue · policy · session · limits│
 │ cookies · origin storage · navigation   │
 └──────┬──────────────────┬───────────────┘
        │ typed framed IPC │ typed framed IPC
        ▼                  ▼
 ┌─────────────────┐    ┌─────────────────────────────┐
 │ Network helper  │    │ Sandboxed page worker        │
 │ libcurl + TLS   │    │ Rattle HTML/DOM + JS/GC        │
 │ DNS/HTTP/2      │    │ CSS/style/layout/input/event   │
 └──────┬──────────┘    │ display list + CPU raster      │
        ▼               └──────────────┬───────────────┘
   Allowed origins                     │ framed pixel/font jobs
                                       ▼
                        ┌─────────────────────────────┐
                        │ Sandboxed codec/font helper │
                        │ PNG/JPEG · FreeType/HarfBuzz │
                        └─────────────────────────────┘
```

All components run on one host. No cloud dependencies exist. One launcher starts the supervisor, network helper and page worker, and the worker communicates with the codec/font helper via supervisor-routed IPC. The worker cannot invoke host processes, access network sockets or open arbitrary files. The network helper has no user data filesystem access, and accepts only broker-generated requests. The codec/font helper has no networking and reads only bundled fonts and bounded byte inputs. The supervisor never interprets webpage JavaScript or HTML. It treats all helper outputs as input requiring validation.

**Control flow:** Start → validate config → start auxiliaries → idle page. A navigate command triggers authorized document request. Worker consumes chunks, parses tree, queues subresources/scripts, computes styles, lays out and paints. A script or interaction may mutate DOM; dirty flags invalidate computed styles/layout as needed. A response to an inspection command waits for applicable microtask checkpoint and required layout/paint. Each navigation has a unique generation, and responses for retired generations are dropped. Supervisor cancels obsolete loads and caps all outstanding requests. Cross-origin navigation replaces the worker, preventing inherited script realm or document handles. Same-origin document replacement creates a new realm and invalidates handles.

**State ownership:** supervisor is authoritative for session ID, generation, navigation history, cookie jar, storage, deadlines, allowlist and network transactions. Worker owns transient DOM/realm and a per-document storage mirror updated synchronously through IPC; supervisor accepts writes only for active generation and origin. Each cache is bounded and owned by the supervisor. There is no global database. Multiple instances do not share files, caches, state or workers.

**Failure isolation:** worker/helper crash yields typed error; the supervisor terminates/cancels the affected generation and cleans up all owned processes. A failed navigation invalidates the partial page. Restarting a page requires an explicit new navigate. No invisible replay of mutations or form submissions.

## 5. Technology stack and toolchain

| Responsibility | Selected technology |
|---|---|
| Engine and supervisor | Rattle, native x86-64 Linux executable; upstream repository initial commit (abbreviated 3237c149, resolve to full SHA and lock at setup) |
| Specifications and proofs | AnTT at the identical upstream revision; crate-local specs/ and proofs/ |
| Build | Upstream Bazel rules via Bazelisk; the Rattle compiler from the fork's release of the pinned commit; GCC/Rustup only for toolchain and C adapters |
| Core JS semantics | ECMA-262 2026 edition, bounded profile in §9; own lexer/parser/bytecode/VM |
| Web semantics | WHATWG HTML, DOM, URL, Fetch, Encoding; CSSWG modules in §9; pinned snapshot identifiers |
| Transport | libcurl with OpenSSL backend, HTTP/1.1 and HTTP/2 via nghttp2; packaged static helper |
| Image codecs | libpng, libjpeg-turbo; Little CMS 2 for color management of tagged images; zlib for codec support; packaged static helper. An SVG file is no codec's: the engine reads it and draws it as it draws SVG in HTML |
| Fonts and bidi | FreeType, HarfBuzz, FriBidi, WOFF2 decoder, bundled Noto Sans/Serif/Mono fonts, and for Arabic and Hebrew Noto Sans Arabic, Noto Naskh Arabic, Noto Sans Hebrew and Noto Serif Hebrew, each regular and bold |
| Browser graphics | Rattle display list and CPU rasterizer, premultiplied RGBA8 surfaces |
| Embedding library | `flint_view`, C11 without a dependency: a header and a source that a host may build in. It runs in the host's process, not in Flint's, and does nothing that the documented streams do not allow |
| OS security | Linux namespaces, no_new_privs, seccomp-BPF, resource limits, process groups and cgroups v2 where available; narrow launcher adapter |
| Protocol | UTF-8 JSON Lines v1 externally; length-prefixed UTF-8 JSON internally |
| Fixtures | Python 3 standard library HTTP(S) test server, pinned WPT runner and Test262 harness; development only |
| Languages and time zones | Unicode CLDR for languages and their order, IANA's Time Zone Database for zones; what F20 uses of both is one data file in the package |
| Package | tar.zst archive with executables, resources, manifest, SBOM, notices, README and SHA-256/signature verification |

Dependencies are vendored by immutable version/hash, not floating branch/head. For ancillary libraries select the latest stable security-supported release published as of the lock date (18 December 2026), record exact archive URL, checksum, license, build flags and transitive dependencies in deps.lock; rebuild only when required to correct a defect or security advisory. The immutable lock is produced before any dependent work and also pins the CA bundle, Public Suffix List, standard snapshots and test suite revisions. A rattle can, a Rattle library that the index github.com/rattlerack/cans lists, is the version that the index lists for the commit that deps.lock records or at the version that rack.lock does, whatever its date. The Time Zone Database alone may be raised to a later release by itself, since governments change their clocks at short notice; `deps.lock` then names that release. This deterministic selection rule is binding; specific ancillary compatibility has not been tested. The build rejects unrecorded dependencies and unauthorized network fetches. Retain all required upstream notices and confirm redistribution rights in release SBOM; no GPL/AGPL browser implementation or JS engine is incorporated.

### Rattle-specific contract

Upstream is a research release with known trust and completeness limitations. The published toolchain compiles to x86-64 Linux, uses contracts in AnTT, and provides Bazel integration. Proofs concern modeled execution and do not automatically establish browser-level conformance, absence of resource exhaustion, correctness of the frontend, correctness of foreign code or security of the deployed kernel. [R1–R3]

Use `.rt` files, `rattle_library` and `rattle_binary` rules; toolchain fork remains Rattle. The compiler is the fork's release of the pinned commit: the fork's workflow bootstraps it from source with that commit's own unmodified `bootstrap.sh`, from nothing or from the compiler of a release that was, which fails unless its stages 4 and 5 match byte for byte, and flint takes it only by the SHA-256 and the commit that `deps.lock` records. Confirm the actual upstream full SHA and import upstream agent skills into the engineering repository. Preserve `src/`, `specs/`, `proofs/` organization. Release crates use proved builds; no project-written unproved Rattle modules, unchecked proof holes or project-authored new axioms may enter a release. For pure validation and transformations prove bounded access, relevant functional invariants and termination where representable. Runtime inputs are validated before invoking functions with preconditions; contracts alone do not validate untrusted bytes. The external process/TLS/OS/codec boundary is explicitly trusted, reviewed and tested. Never assert a whole-browser proof based solely on a successful compile.

## 6. Repository and component boundaries

```text
flint/
  MODULE.bazel                 # pinned Rattle module/toolchain integration
  BUILD.bazel
  deps.lock                    # source/revision, digest, license, build flags
  THIRD-PARTY-NOTICES.md       # outside code and data that files here derive from
  licenses/                    # their license texts
  toolchain/rattle/            # vendored upstream + reviewed patch history
  crates/
    wire/                      # JSON, framing, value schemas, error enums
    policy/                    # URL/origin validation and permission model
    transport/                 # broker request state, cache, HTTP semantics
    session/                   # cookies/history/origin storage
    html/                      # tokenizer/tree builder
    dom/                       # nodes, mutation, traversal, events
    js/                        # lexer, parser, bytecode, VM, GC, builtins
    webapi/                    # DOM/JS binding, fetch, timers, storage
    css/                       # parser, selectors, cascade, computed styles
    layout/                    # boxes, text, dimensions, scroll
    paint/                     # display lists, raster, surface
    automation/                # command dispatch, serialization, waits
    flint/                     # the package that is installed
      src/bin/
        flint_supervisor/      # main process
        flint_worker/          # page process
      native/
        launcher/              # bounded OS adapter
        network/               # libcurl adapter, TLS/HTTP I/O, no policy
        codec/                 # image/font adapter, no browser semantics
        build.sh               # builds the native programs
      resources/               # the runtime's data: fonts with their licenses, CA bundle, languages and time zones
      docs/                    # for its users: getting started, operator guide, API reference, supported profile
      build.rt                 # has the native programs built, and leaves them and the data for rack install
  schemas/                     # wire-v1.json, ipc-v1.json, view-v1.json, snapshot-v1.json
  tests/
    unit/ integration/ contracts/ e2e/ safety/ perf/
    profiles/                  # immutable WPT + Test262 case manifests
    fixtures/                  # controlled applications, pixels, TLS fixtures
  examples/                    # Python script using only stdlib; a small application that embeds Flint
  docs/                        # for work on flint: specification, interfaces, proof and trust register
  scripts/                     # bootstrap, build, test, packaging, verify
  dist/                        # CI-produced archive and signatures
```

Every Rattle crate contains `src/`, `specs/`, `proofs/`, and `BUILD.bazel`. Contract models are separate from implementation. Lower-level crates MUST NOT import supervisor or automation. Dependencies flow wire → policy/session/transport; HTML → DOM via typed tree builder interface; JS does not depend on DOM; webapi binds realm host calls to DOM/session and fetch; CSS reads DOM snapshots; layout reads computed styles; paint reads immutable layout results; worker orchestrates engine modules; supervisor imports policy/session/transport/automation. No shared mutable memory across process boundary.

| Internal contract | Inputs → outputs and invariants |
|---|---|
| HTML | incremental UTF-8 bytes + EOF → document tree and ordered parser actions; consumes bounded tokens |
| DOM | node reference + operation → result or exception; acyclic tree, one owner document per node; a shadow tree is a tree of its own, whose root knows its host, and no walk of the host's tree meets it |
| JS | source/module graph + realm, fuel budget → completion/exception/suspended job; only declared host functions |
| Web API | validated host call + origin/generation → host result; no raw supervisor handles exposed to script |
| CSS | DOM + stylesheets of the document and of each shadow root + viewport → computed style map, inherited along the flat tree; deterministic cascade |
| Layout | computed style + tree + font metrics → boxes, line fragments, hit-test data; finite checked geometry |
| Paint | ordered display list + clip bounds → RGBA8 pixels; writes only inside validated surface |
| Broker | generation + origin + request ID + method/URL/header/body → status, headers, chunks or error; never bypasses policy |
| Storage | origin + generation + operation → acknowledged state update or error; isolation/quota checks precede mutation |

## 7. Data model

Identifiers are unsigned 64-bit counters serialized as decimal strings (maximum 20 digits, no leading zeros except "0"). Session IDs are 128-bit cryptographically random lowercase hex, 32 characters. Browser timeouts use monotonic milliseconds. API coordinates are CSS pixels, origin top-left, x rightward/y downward; viewport device pixel ratio is 1. Colors in paint are premultiplied RGBA8. Numbers in JS obey ECMAScript Number semantics, including special values; wire JSON excludes NaN/Infinity unless explicitly tagged.

| Record | Fields and rules |
|---|---|
| Session | id; state; currentGeneration; history[]; historyIndex; cookieJar; originStorage; allowOrigins[]; viewport{width,height}; limits; createdAt monotonic timestamp; session is destroyed on process exit |
| Document | generation; origin; committedUrl; state; title; rootNode; realm; scrollX/Y; resources[]; loading timestamps; new generation on every document navigation |
| Origin | scheme:http/https, canonical ASCII host, effective port integer 1–65535; unique serialized scheme://host[:nondefaultport]; never wildcard |
| History entry | URL, optional serialized pushState JSON, scrollX/Y; at most 100; trim oldest on overflow; back/forward navigation reloads cross-document entries rather than restoring an old worker |
| Node | nodeId; generation; kind Document/Element/Text/Comment/DocumentType/Fragment/ShadowRoot; parent nullable; a ShadowRoot's host, and an element's ShadowRoot, if any; children ordered IDs; element namespace/name/ordered attributes; text data; detached nodes may remain reachable until GC |
| Node handle | {generation, nodeId}; valid only while generation matches and node is retained; clicks also require connectedness; never reuse node IDs within generation |
| Request | requestId; generation; sourceOrigin; destination URL; method; ordered header pairs; body bytes; kind document/script/style/image/font/fetch; redirectCount; status; monotonic deadline |
| Cookie | name, value, domain, hostOnly, path, secure, httpOnly, sameSite, expiresAt nullable, creation order; uniqueness (name,domain,hostOnly,path), checked per origin and cookie rules |
| Storage | origin→map of UTF-16 DOMString keys/values; localStorage persists across same-session navigations; each window has a sessionStorage of its own, which outlives its documents and begins as a copy of its opener's, or empty without an opener; quota measured as UTF-8 encoded snapshot size |
| Layout | nodeId, rect{x,y,w,h} in CSS pixels, fragment order, clip, stacking order; hidden/nonplaced nodes have no box |
| Console | sequence ID, generation, severity, UTF-8 message (max 4 KiB); bounded last 128 entries; no network headers or credentials |
| Filter | name; url pattern; kinds of §7's Request; methods; a text that the request's body has; at most 16 in a session, and none until the program gives them (§8.2) |
| Kept response | filter; generation that asked, null for the session's own document; kind; request method, URL, body and its type; status; headers without §8.2's secrets; body; error; kept from the last byte until the program takes it |
| Snapshot | version:1; cookies[]; origins[] with localStorage key/value arrays; sorted stable serialization; no document, history, sessionStorage, JS VM, network cache or executable data |

Session state machine:

| State | Accepts | Next |
|---|---|---|
| Idle | navigate, viewport, import/export, collect, take, info, close | Loading, Idle, Closed |
| Loading (while command outstanding) | supervisor-only work; no concurrent external command | Ready, Failed |
| Ready | all defined commands | Loading, Ready, Failed, Closed |
| Failed | navigate, viewport, import/export, collect, take, info, close | Loading, Failed, Closed |
| Closed | none | terminal |

A page that navigates during click/evaluate follows the same Loading transition. A same-document fragment or history-state change preserves generation and realm. Snapshots are supplied by the caller, are not encrypted by Flint, require explicit opt-in, and are validated atomically before application. The state export is the caller's secret-bearing artifact. On import validate version, limits, allowed origins, cookie scope and fields before replacing cookie/localStorage maps; import only in Idle or Failed. Reject an invalid snapshot without changing state. No browser-generated state file remains on disk.

## 8. Automation and IPC contracts

### 8.1 Invocation

```sh
./flint --version
./flint --self-test
./flint run --config ./flint.json
./flint run --config ./flint.json --view
```

With `--view` the caller gives two more descriptors, 3 to read from and 4 to write to, which are the view (§8.4); one that is missing is exit 2. `--version` prints one line, `flint 0.1311.77681 protocol=1`. `--self-test` tests executable compatibility and process isolation without external networking; exit 0 only if all checks pass. Invalid arguments/configuration exit 2 with JSON error on stderr. Startup/sandbox failure exit 3. Normal close/EOF exit 0. Fatal supervisor error exit 4. SIGTERM performs cleanup within two seconds; SIGKILL is handled by launcher parent-death cleanup of children, verified by tests.

Config schema, with unknown fields rejected:

```json
{
  "version": 1,
  "allowOrigins": ["https://127.0.0.1:8443"],
  "viewport": {"width": 1280, "height": 720},
  "timeoutMs": 30000,
  "maxParallelRequests": 8,
  "limits": {"memoryMiB": 512, "requests": 512},
  "timeZone": "UTC",
  "locale": "en-US",
  "caBundle": "./fixture-ca.pem"
}
```

allowOrigins REQUIRED, 1–64 unique origins, exact canonical matches only; loopback HTTP permitted only when deliberately specified by operator. Other non-HTTPS document requests are rejected. viewport defaults as example, each dimension 1–1920, height up to 1080; device scale 1. timeoutMs defaults 30000, 100–60000. maxParallelRequests defaults 8, range 1–8. limits is optional, an object whose members are optional too. Each is an integer from its default, the least, to its bound, and raises one cap of §11 for the whole session; no command and no page changes it. Of the session: memoryMiB, all its processes together, 512–2048. Of a page, each for itself with the documents in it: heapMiB 128–512, scriptMiB 16–64, decodedMiB 64–256, timers 256–4096. Of a document, a frame's for itself: requests 512–4096, styleSheets 100–1000. Of a task: taskSteps 10,000,000–100,000,000, which costs time, as the page answers nothing within a task. The deadline of a command ends what runs past it, whatever the limits. An unknown member, and a value that is no integer or out of its range, are invalid configuration that names the field, such as `limits.memoryMiB`. What tells that a cap was passed has the value in force. Flint does not ask whether the host has the memory. File must be ≤64 KiB. caBundle is optional: an operator-supplied path to a PEM CA trust bundle, resolved relative to the config file, max 4 MiB. events is optional, default false: whether Flint says unasked how the session is, as it changes (§8.4). Without caBundle the packaged public CA bundle is used. The operator owns trust decisions; chain and hostname checks remain enabled for all HTTPS connections. The bundle is read only during startup and supplied to the network helper as bytes, not a path. No flags disable TLS verification or isolation. Program inherits no proxy or credential environment variables. timeZone is a name of the IANA Time Zone Database that the package has, in any case of letters, and UTC when absent; an unknown one is invalid configuration. It is the local time zone of the page's Date and the default of its Intl.DateTimeFormat. Flint never reads the host's own. locale is one of F20's languages with a region, `en-US` when absent; anything else is invalid configuration. navigator.language, navigator.languages, the Accept-Language header and Intl's default locale are that one value.

### 8.2 External protocol

One fully buffered JSON object per line, newline \n, max 16 MiB per line, UTF-8. Stdout carries only protocol; stderr receives sanitized diagnostic JSON. Host sends one command then waits for its response. Request IDs are unique nonempty strings of 1–64 ASCII alphanumeric/hyphen/underscore characters per process. Duplicate IDs in the last 1024 requests return DUPLICATE_ID; caller must never reuse IDs. A malformed line returns INVALID_REQUEST with id:null and consumes that line; an oversized line closes the connection after a bounded error. Unknown method/parameter is INVALID_REQUEST. JSON object duplicate keys rejected. All schema fields are required unless specified as optional. Errors do not expose stack/host paths/secrets.

```json
{"event":"ready","version":1,"session":"0123456789abcdef0123456789abcdef"}
{"id":"1","method":"navigate","params":{"url":"https://127.0.0.1:8443/","wait":"load"}}
{"id":"1","ok":true,"result":{"url":"https://127.0.0.1:8443/","generation":"1","status":200}}
{"id":"2","method":"query","params":{"selector":"#status"}}
{"id":"2","ok":true,"result":{"node":{"generation":"1","nodeId":"18"}}}
{"id":"3","ok":false,"error":{"code":"STALE_NODE","message":"Node belongs to a retired document."}}
```

Request envelope {id,method,params}; response exactly {id,ok:true,result} or {id,ok:false,error:{code,message}}. The ready line is the only unsolicited event, unless the configuration's `events` is true (§8.4). No protocol server, access token or multiplexer. The parent process owns control authority; page scripts cannot send control commands.

| Method | Params → result | Semantics |
|---|---|---|
| info | {} → {version,protocol,session,state,url,generation,viewport,refused} | url and generation null until document committed; refused as below |
| navigate | {url,wait?:"domcontentloaded"|"load"} → {url,generation,status} | absolute URL, default load; follows ≤10 redirects; HTTP error document still returned if parsed; transport failure is error |
| back, forward | {} → same result as navigate | NO_HISTORY at boundary; restore scroll for existing entry, reload across documents |
| reload | {} → same as navigate | replaces current document, no history append |
| viewport | {width,height} → {width,height} | resizes surface, marks layout dirty; INVALID_REQUEST while a host shows the page, which has the size of its place there (§8.4) |
| query | {selector,within?:NodeHandle} → {node:NodeHandle|null} | first matching connected element in document order; invalid selector error. A selector sees one tree: the document's, or with `within`, which names a host, its shadow tree's, open or closed. INVALID_REQUEST for a node that is no host |
| queryAll | {selector,within?} → {nodes:NodeHandle[]} | as query; max 1000, RESOURCE_LIMIT rather than silent truncation |
| text | {node} → {text:string} | textContent, not innerText |
| attribute | {node,name} → {value:string|null} | DOM attribute value |
| rect | {node} → {rect:{x,y,width,height}|null} | bounding client rectangle, including scroll offset |
| click | {node} → {} | scroll into view, use center hit test, reject hidden/occluded/disabled element; normal pointer/mouse/focus/click and activation behavior; wait for initiated top-level load if any |
| type | {text} → {} | send text to focused writable input/textarea; replacement/selection semantics and input/change events as appropriate; no clipboard |
| key | {key:"Tab"|"Shift+Tab"|"Enter"|"Escape"|"Backspace"|"Delete"|"ArrowLeft"|"ArrowRight"|"ArrowUp"|"ArrowDown"|"Home"|"End"} → {} | keyboard events and applicable default actions |
| input | {events:[1 to 256 events]} → {copied:string|null} | input as a person's hand gives it, below; one that the schema does not have makes the whole INVALID_REQUEST; wait for initiated top-level load if any |
| scroll | {x,y} → {x,y} | absolute document scroll, finite CSS pixels clamped to scrollable range |
| evaluate | {source,args?} → {value} | source is JS function expression, invoked once with JSON array args (default []); await returned Promise; deep JSON-compatible result; top-level undefined represented null; cycles/functions/symbols/nonfinite numbers reject SERIALIZATION |
| wait | {selector,within?,state:"attached"|"visible"|"hidden",timeoutMs?} → {node:NodeHandle|null} | selector rechecked after relevant document changes, as query's, a host without a shadow tree having nothing in it yet; visible means nonzero rendered box with visible display/visibility; hidden includes detached; default session timeout |
| collect | {filters:[{name,url?,kinds?,methods?,requestBody?}]} → {} | from now on keeps the responses to requests that a filter matches, in place of the filters before; [] ends that and drops what is kept; in every state |
| take | {timeoutMs?} → {lost,item:object|null} | the next kept response, or a further part of its body; waits for one if none is there; in every state |
| screenshot | {fullPage?:boolean} → {mime:"image/png",width,height,base64} | default viewport; full-page max 1920×4096; if larger or PNG body exceeds 11 MiB error RESOURCE_LIMIT; flush current layout/paint before capture |
| console | {} → {entries:[{sequence,generation,severity,message}]} | snapshot of ring; returns empty list if no logs; has nothing that an opened page's scripts log, and what the supervisor says of one |
| exportState | {} → {snapshot} | explicit secret-bearing snapshot, no logging |
| importState | {snapshot} → {} | apply §7 validation atomically |
| handOver | {} → {} | gives the page to the host's user alone (§8.4); NO_HOST if no host shows it |
| takeBack | {} → {} | ends that; does nothing if it is not so |
| close | {} → {} | ack then terminate child processes and exit |

**The events of `input`.** They are what a person's hand does, in order, and the page hears of them as a browser's page does: `isTrusted`, with the button and the modifiers that are down, and a script that cancels one cancels what follows from it. Places are in CSS pixels of the viewport, to the nearest 1/64.

| Type | Has | Does |
|---|---|---|
| move, out | x, y; out nothing | the pointer moves, or leaves the view. While a button is down the page hears of the pointer out of its viewport too, and the document in which the button went down alone hears of it |
| down, up | x, y, button:"left"|"middle"|"right"|"back"|"forward" | a button goes down or up, after a move there if the pointer is elsewhere. Flint counts clicks that follow one another. The left button selects in a field as the pointer moves, a word or a line after a second or third click, and up to the place with Shift |
| wheel | x, y, dx, dy | a turn of the wheel over a place, by so many CSS pixels |
| keyDown, keyUp | key, code?; keyDown also text?, repeat?, command? | a key by UI Events' `key` and `code`, the text that it types, and the editing command that it is on the sender's system |
| text | text | text without a key, as an input method makes it |
| edit | command, text? | an editing command without a key, as from a menu |

All but text and edit take `modifiers`, a list of "Shift", "Control", "Alt", "Meta", "AltGraph", "CapsLock" and "NumLock". The commands are a closed list, since systems have different keys for them: copy, cut, paste with its `text`, selectAll; move and select by Backward, Forward, WordBackward, WordForward, LineStart, LineEnd, Start, End, Up, Down; and delete by the first six. A key does its command after a `keydown` that no script canceled. Without one the twelve keys of `key` do what they do there, an arrow, Home or End with Shift selects, the space bar clicks a button, a checkbox or a summary as it goes up, and Page Up and Page Down scroll. A page reads the clipboard's text from a paste alone; `copied` is what the events copied or cut, by the page's own word if it has one, and never a password. A text over 1 MiB is not copied, nor cut: RESOURCE_LIMIT, the events before it done and those after it not, and the page stays. Text with no field to take it is lost, as a person's is.

**The arrows left and right** move the insertion point the way they point, as it is seen, in text of either direction and where both meet.

- *By a character*, a letter with its marks being one: the insertion point passes the one that is next to it on that side on its line, and is then at that one's far side.
- *Where two directions meet*, one spot belongs to two places in the text. The place is the one beside the character that was passed: in `abc אבג def` ArrowRight comes after the first space to place 4, still beside that space, and not to the far side of the Hebrew word, where place 4 is shown otherwise. What is typed there goes to that place. Any other way to a place, by the pointer, by script or by typing, shows it where the character after it begins.
- *At the end of a line* the field's direction says which line is next: in a field from left to right ArrowRight goes on to the line below and ArrowLeft to the one above, and in one from right to left the other way around, whatever direction the lines have themselves. It comes in at the side that it comes from, so that one key held down goes through all of the text. At the end of the text it stays. Where a page cannot be laid out, it goes by the order of the text in the field's direction.
- *With Shift* the end of the selection that moves goes the same way. Without it, of what is selected the insertion point goes to the start or the end: in a field from left to right ArrowLeft to the start, in one from right to left to the end.
- *By words and to an end of the line*, as a command that comes with one of these keys: to the next border of a word, or the line's end, in the order of the text for the key that points the way the field's text runs, and back to the one before, or the line's start, for the other.

Home, End, Backspace and Delete, and each command that comes with another key or none, go by the order of the text.

`type` text ≤64 KiB UTF-8, as is a text of `input`. Selector ≤4 KiB. `evaluate` source ≤256 KiB, args/result ≤1 MiB. No script-level access to application files, pipes, process APIs, browser supervisor metadata, or foreign adapter entry points. Commands that need a current document in Idle/Failed return NO_DOCUMENT. TimeoutMs measured from full command validation; every external command terminates by timeout+250 ms including watchdog cancellation. Timeout or resource exhaustion during script/interaction invalidates worker, returns error and leaves Failed (may have performed authorized network side effects; never auto-retry). A failed read-only wait leaves the page intact, also where the page is within a task when the wait's time is over: the wait is answered then, and the page goes on. What it says of that wait later is dropped, and the next command is asked with its whole time. A page that has answered nothing for 60 s since the end of such a wait, and is asked nothing else, is ended. A command starting a navigation waits up to the same deadline; navigation by JS outside commands settles independently and info reports current state.

**What was refused.** `refused` of `info` is {origins:[{origin,kinds}],more}: the origins that `allowOrigins` does not have and that any page of the session asked for, each once, in the order in which it was asked for first, with the kinds of `collect` that asked. It has 64 at the most, and `more` counts the requests to others. It begins anew when the program goes to a document by navigate, back, forward or reload, and not where a page goes by itself. What is refused for another reason than its origin is not in it, as a frame of another origin is, which is shown in no case, nor the URL of a refused navigate. Nothing is added of what the page asks while it is handed over, since a script can put what its user types into a host's name. For the same reason nothing is added of what an opened page asks for (§8.4) once its user has pressed or typed something in it, in its later documents neither; until then what it lacks is there, so that a program sees why a window is bare.

**Responses.** A program can have what the page's requests were answered with. It says which by `collect`, before it does what makes the page ask, and has them one by one by `take`. Nothing comes unasked: what is asked for waits in the supervisor, also while another command runs, so that a click and then `take` misses nothing. Without filters nothing is kept, decoded or compared.

```json
{"id":"5","method":"collect","params":{"filters":[{"name":"items","url":"https://app.example/graphql","methods":["POST"],"requestBody":"\"ItemList\""}]}}
{"id":"5","ok":true,"result":{}}
{"id":"6","method":"take","params":{"timeoutMs":5000}}
{"id":"6","ok":true,"result":{"lost":0,"item":{"type":"response","filter":"items","generation":"1","kind":"fetch","request":{"method":"POST","url":"https://app.example/graphql","type":"application/json","size":24,"base64":"eyJvcGVyYXRpb24iOiJJdGVtTGlzdCJ9"},"status":200,"headers":[{"name":"content-type","value":"application/json"}],"error":null,"size":11,"base64":"eyJkYXRhIjp7fX0=","more":false}}}
```

*Which.* A filter matches a request when all that it has does. `url` is the whole address as it is sent, without fragment, in which `*` stands for any characters or none and every other character for itself; absent, any address. `kinds` are of document, script, style, image, font and fetch, the last being what scripts ask for and all that is none of the others; absent, fetch alone. A document is the session's own or a frame's. `methods` are as sent; absent, any. `requestBody` is a text of which the bytes are somewhere in the body that is sent, such as the name of a GraphQL operation. Of several filters that match, the first counts, and the response has its `name`. Filters are compared when the page asks: a request that was made before `collect` is not matched. They stay over navigations.

*What is a response.* Each request that is matched comes as exactly one item, or is counted in `lost`. Each redirect is a request of its own, matched by its own address, and comes with its status and `Location`, `base64` null, as nobody reads its body. The responses come in the order of their last bytes. One that failed comes too: `error` is TLS_ERROR, NETWORK_ERROR, TIMEOUT, RESOURCE_LIMIT, POLICY_DENIED, or CANCELED where the page gave it up or was left; `status` is null and `headers` empty if no response had come, and the body is as far as it came. What scripts may not read by CORS comes as well: the program is no script. A CORS preflight is the browser's and does not come. What the page has from its memory cache came before and does not come again; a 304 comes as the 304 that it is. A response whose body goes on is one item, which comes when it ends. Flint changes neither the page's requests nor its cache for this, and the page's scripts may not have run on a response yet when the program has it.

*What of it.* Of the request its method, its address, its body and that body's Content-Type, and no other header. Of the response its status, its headers in their order, each byte of a value as one code point, and its body without transfer or content coding. Bodies are base64, whatever they hold; `size` is the length in bytes, and `base64` is null where the body was not kept. A body of more than 9 MiB comes in parts: `more` is true, and the next `take` answers {"type":"rest","base64","more"} before anything else.

*Secrets.* No cookie and no credentials of the browser's come out, in either direction: no header of a request but its body's Content-Type, no name or password in an address, and of a response none of `Set-Cookie`, `Set-Cookie2`, `Cookie`, `Cookie2`, `Authorization`, `Authentication-Info` and those that start with `Proxy-`, whatever the case of their letters. They are left out as the item is made, before it is kept. Cookies are had by `exportState` alone. Bodies and addresses are as they were sent: what a site puts there, a token or a password among them, the program gets, and has to keep as it would keep a snapshot. None of it is in the console, a diagnostic or an error.

*While the page is handed over* (§8.4) no request is matched, and what was sent then does not come later either, nor where a redirect sends it on or what its CORS preflight was for: what the user types could be in it. That holds for all that came of what he did until the page was taken back, however long the page takes over it, and not for what its script sends of itself later, as by a timer, once an answer has come or for a message from another page: that is the page's to send, as it is to show. Filters that `collect` gives then hold for what is sent once the page is the program's again. What was kept before can still be taken, and what was sent before may still come. None of what is left out is counted in `lost`. An opened page's requests are matched at no time, nor is a navigation by which one sends the session's own page elsewhere, handed over or not, with a form's body or without, nor where a redirect sends that on: it is its user's.

*How long, and how much.* An item is kept until it is taken, `collect` has no filters, or the session closes; the page may be gone by then. All items together have at most 64 MiB, those that still arrive among them, each counting its bodies, its other texts, 32 bytes for each header and 256 for itself. A program that takes too slowly holds up neither the page nor a command: a response of which the body does not fit comes without it, and one that does not fit at all is counted in `lost`, which says how many were lost between the item before and this one, or until now if `item` is null. Of a request's body 1 MiB is kept or none. What is kept counts toward the session's memory. An answer that the program does not read to its end stops the session until it does, as every answer.

*Waiting.* `take` answers at once if something is kept. Otherwise it waits for at most `timeoutMs`, 0 to 60000, the session's time by default, and then answers `item` null, which is no error; so it does at once if nothing can come, without filters and with nothing under way, or without a page. The page goes on meanwhile, and where it goes by itself is followed, as in `wait`.

Error codes: INVALID_REQUEST, DUPLICATE_ID, UNSUPPORTED, POLICY_DENIED, TLS_ERROR, NETWORK_ERROR, TIMEOUT, RESOURCE_LIMIT, NO_DOCUMENT, NO_HISTORY, INVALID_SELECTOR, STALE_NODE, NOT_INTERACTABLE, JS_EXCEPTION, SERIALIZATION, PROCESS_CRASH, NO_HOST, HANDED_OVER, INTERNAL. Codes are stable; messages human-readable and not parsed. Invalid input has no mutation; runtime errors may leave permitted prior side effects. External retries only by caller with new ID and knowledge of side effects.

### 8.3 Internal protocol

Each private pipe uses 4-byte unsigned big-endian byte length followed by JSON, max 16 MiB. Internal frame {v:1,kind,id,generation,payload}; kinds are request, reply, chunk, cancel, storageRead, storageWrite, renderJob, renderReply, view, fatal. IDs uniquely correlate request/reply; chunks have monotonic sequence starting 0, bytes base64, eof boolean. Request payload is the §7 Request record; reply carries status, canonical URL, ordered header pairs or error code; renderJob is decode image (MIME+bytes), encode RGBA (width,height,bytes), shape text (fontId, UTF-8, size, direction, language), or glyph raster (fontId,glyphId,size); renderReply returns dimensions/stride/pixels or ordered glyph IDs/position/cluster and error. Larger pixel buffers split into chunks, reassembled only up to the surface budget. Storage operations carry origin, key/value or clear and storage kind; supervisor validates established origin and active generation before accepting. Internal messages are never interpreted as externally authorized operations; unexpected kind, sequence, ID, length or generation fails closed and terminates offending child. All buffers, frame counts and outstanding request counts are bounded before allocation.

A `view` frame, from the supervisor to the worker, says where a host shows the page and what its user does. It has no reply, and comes also while a request waits there. A worker's pictures go to the supervisor by a pipe of their own, as bytes with a head of fixed size (§8.4).

### 8.4 Embedding

**What it is.** An application shows a session's page in a place of its own window, as it would with a system's web view: the whole window, a part of it, or something that is no window at all. The application, the *host*, owns the window, its frame, title, size and place, the clipboard and the keyboard. Flint makes the picture of the page, and does in the page what the host says that its user did. Flint opens no window, connects to no display and asks the system for nothing.

**Two parties.** The *program* drives the session by the protocol (§8.2). The *host* shows it by the *view*, two streams of bytes beside the protocol: descriptors 3, host to Flint, and 4, Flint to host. Whoever starts Flint makes both and may keep the view, as an application that embeds does, or hand it to another process. A view costs nothing until a host shows the page: without that Flint paints nothing, and a session started without `--view` is as it was.

| | The program | The host |
|---|---|---|
| Loads pages, reads documents, runs script in them, has cookies and snapshots | yes | no |
| Sees the page | `screenshot` | every change, as it comes |
| Acts in the page | the commands, `input` among them | input |
| Learns of | answers; events, if it asked for them | the page's origin and title, the pointer's shape, dialogs |
| When it ends | the session ends | the view ends; the session and the page go on |

**The view's streams** are frames: a length of 4 bytes, big-endian, at most 16 MiB, a byte that says the kind, and the frame. Kind 1 is a JSON object, kind 2 a picture. Everything of one direction is in one stream, so that its order says what came first. Input from the host that does not fit this, or `schemas/view-v1.json`, ends the view, and is told in a last frame. There are no descriptors, handles or memory that two processes share: any language and any system has streams of bytes. An application may speak this itself, or build in the library `flint_view` (`crates/flint/view`), which starts Flint, keeps the host's copy of the picture, and has Linux's table of keys.

| Host to Flint | Says |
|---|---|
| `show` | show the page in this width, height and scale, or in others than before; whether the host can show dialogs |
| `hide` | paint it no more |
| `end` | the user closed a page that was opened |
| `input` | a number that rises, the generation of the document that the user saw, and events: those of the command `input` (§8.2) |
| `focus` | the view has the keyboard, or lost it; come to by Tab from before it or after it |
| `done` | the user has done with a page that was handed over |
| `answer` | what the user said to a dialog |

| Flint to host | Says |
|---|---|
| a picture | a rectangle of a page's pixels (below) |
| `page` | a page's document: its generation, URL, origin, whether it came securely, whether it has loaded, its title; or that it failed to load or ended, and by which code |
| `cursor` | the pointer's shape, by CSS's names |
| `float` | where the page has something that lies over it, such as the open list of a drop-down box, or that it is gone |
| `opens`, `closes` | a page was opened by another, with the size that it wishes for; or is no more |
| `raise` | script wants a page brought to the front |
| `unused` | the number of an input whose key neither the page nor its fields did anything with, so that the host may: a shortcut of its own. It goes to the host alone, and the program hears nothing of it |
| `leave` | Tab went past the last thing in the page, or before the first: the focus is the host's to move |
| `caret` | where the insertion point is, for what the host's system shows beside it |
| `holder` | the page was handed to the host's user, or is the program's too again |
| `copied` | text that the user copied or cut in a field |
| `dialog` | script of the page asks its user something by `alert`, `confirm` or `prompt`, or a page that asks first is left: the text and whose it is; or that it does no more |
| `ended` | that the host broke the view, and how |

**The picture.** A picture frame has the page, the generation of its document, the layer, the number of the last input that the page had done with before, the size of the whole, a rectangle, whether it is the last of this picture, and then the rectangle's rows as RGBA, 8 bits each, opaque. The host keeps the whole picture, puts each rectangle into it, and shows it after the last. The page is painted when something changed and a host shows it, at most once for each of its animation frames, 60 a second, after all input that waits; only the rectangle around what changed is sent. No picture is painted while the last one is not taken, so a slow host gets fewer pictures and not later ones. What floats over the page is a layer of its own with its own size and place: the host lays it over the picture, and may let it reach out of the view, where the page itself cannot. The insertion point, a field's selection, the message of a field that is not valid and what floats are in the view and never in a `screenshot`.

From a key's arrival at the example application until its window is painted with what the key did it takes 19 to 41 ms in the median: on X11 and on Wayland, at scales from 1 to 2, in a window of 700 by 460, on four processors and without a graphics card. Flint's own part, from the input to the picture, is 4 to 12 ms for a small page of 1280 by 720.

**Size and scale.** Width and height are in CSS pixels; the picture has as many pixels as they come to at the scale, from 1 to 4, and at most 3840 by 2160. The scale is taken to the nearest 120th. The page is painted for it, text and lines sharp in it, and `devicePixelRatio` says it. All places in input are in CSS pixels, taken to the nearest 64th. While a host shows the page its size is the page's viewport, and the command `viewport` answers INVALID_REQUEST. Of several pictures that a page offers for screens of several densities (`srcset`, `image-set()`) the one for a scale of 1 is shown.

**Input.** The events are those of the command `input`, and do what they do there. The host says which editing command a key is, since systems differ. Input for the generation of a document that is not there any more is dropped.

**Dialogs.** Script that calls `alert`, `confirm` or `prompt` waits for the host's answer. Where no host shows the page, or one that cannot show dialogs, the call returns at once as if the user had dismissed it, and the console says so. One that is open when nine tenths of a command's time are over is dismissed, so that the page can do what the command asks; so is one that the host leaves, and one of a page that is left. Input while a dialog is open is dropped, and no key or button is held after it. The text is the page's, and the host has to say whose it is: the message has the origin.

**A page that asks before it is left.** `beforeunload` is fired as HTML has it, whoever leaves the page or a frame in it. Where the page or a document in its frames then asks that its user be asked, he is, once for each navigation, by a dialog of its own kind, which has the origin and no words of the page's: the host says it in its own. He is asked where the page goes of itself or by him, and did something in it before: a press of a button or a key, or text, that came by the view. The program's `navigate`, `back`, `forward`, `reload` and `close` ask nobody, and end a question that is open; nor does the end of a page by a limit. Without a host that shows dialogs the page is left, and so it is where the host goes while the question is open. Where nine tenths of a command's time are over it stays, and the console says so.

**Who has the page.** In general both act, one whole act after the other: an application that embeds is both. `handOver` gives the page to the host's user alone. Then `navigate`, `back`, `forward`, `reload`, `click`, `type`, `key`, `input`, `scroll`, `importState`, `evaluate`, `screenshot`, `text`, `attribute` and `console` answer HANDED_OVER and do nothing: some would act under his hands, and the others could bring what he types. `info`, `query`, `queryAll`, `rect`, `wait`, `exportState`, `collect`, `take`, `takeBack` and `close` go on, so that a program can wait with `wait` for what only a signed-in person's page has. A selector of `query`, `queryAll` or `wait` may then name an attribute's presence or, by `=`, its whole value, and nothing else of it, and never the attribute `value`; any other use of an attribute is HANDED_OVER. Flint itself gives the program nothing of what is typed. What the page's own script does with it is another matter: a page that copies it into an attribute, its address (which events have too), its title, its storage or a text whose size is asked for tells a program that looks for it, and by guesses of a whole value too, since a program may ask again and again while he types. The rule for selectors takes away the parts of values and the attribute `value`, which is where common libraries copy it. A page that does none of this tells nothing. So a page is to be handed over only where its site is trusted with what is typed. What the page logs meanwhile is kept, and `console` has it once the page is the program's again. It ends by `takeBack`, by the host's `done`, by its `hide`, or with the view. Keys and buttons that are held are released for the page then, and as it is handed over. A program that has the page back gets, by `evaluate` for the value of a field that is still there or by `screenshot`, what the page has, and `exportState` has the cookies of a sign-in. So for a person who must type what the program is not to see, the host is another process than the program.

**Events.** With `events` in the configuration, Flint writes a line whenever this is other than the last such line said:

```json
{"event":"session","shown":true,"holder":"host","pages":[{"page":"0","opener":null,"url":"https://app.example/","refused":null}]}
```

`refused` names an origin that the page asked to go to, or that a redirect went to, the program's own navigation's too, and that `allowOrigins` does not have, until the next document. An event stands between answers, never within one, and says how things are, not each step to there: while the program does not read, Flint goes on and keeps the newest alone. It has the page's address while the page is handed over too, and `refused`: a sign-in that goes by way of another site is where a program needs it, and a script that puts what is typed into the name of a host tells it so.

**Opened pages.** A page may open others, by `window.open` or by a link or a form that names a window that is not there. A session has four pages at the most, its own among them, and each has a worker, a codec helper and lines of its own. A window is opened where a host says with `show` that it shows such pages, and its user pressed a button or a key in the page that asks in the last 5 seconds, which opens one. The supervisor knows that of the page by itself, and the worker of the document, whose frames the supervisor does not know: a frame in which, and around which, the user did nothing opens none. Both have to say so, else script gets null at once. A window that is there is found by its name only by a page that may know it: one of its origin, one that it opened, or that opened it, or whose opener it may know. Two pages have no part of each other's process: what script has of the other's window is what HTML gives any origin (`closed`, `close`, `focus`, `location`, `postMessage` and the rest), of the same origin too, and `document` is a SecurityError. The supervisor says who speaks and of which origin, hands a message to the document of the origin that it is for, one at a time, and lets a page reach only those that it opened, that opened it, or that they opened (HTML's browsing context group); `noopener`, `noreferrer` and the `Cross-Origin-Opener-Policy` of a document in a secure context part them. What stands for another page's window is of the document that has it, so that no document gets a function of another's by it. What a document says on a `BroadcastChannel` goes to every page whose document is of its origin, those too that do not know each other, and is heard there by the channels of that name; a document without an origin is heard by nobody else. It counts as one message of its page's until all of them were given it. A page closes one that it opened, itself if it was opened, or one of its own origin; the host closes any but the session's own, and where it ends its stream, or takes nothing any more, the opened ones end, since nobody can show them. A form goes into another page's window with its body, and where it is redirected on its way the supervisor asks the document that sent it, whose `form-action` decides, and not that of the document that goes; once the sender is gone, an enforced one lets no redirect through. A page that does not read gets no more input once 4 MiB wait for it, and keeps nobody from the others: the host is heard all the same. Each page has a copy of the cookies and the localStorage of its site, and the supervisor tells each what the others, and responses to them, change: before it hands on a message or another word of theirs, so that an opener finds in its handler what the window wrote before it spoke or closed. A page is told of its cookies only where one that its script can read is another, and of many changes at once; of changes to one key that it has not read it is told as of one. What it wrote itself and the supervisor has not heard of stays. A write that fits a page's copy and no longer the session's limit is taken back there, and the console says so. An opened page outlives the document that opened it, and ends with the session. The commands are of the session's own page. An opened page is its user's: the program sees its address, its opener and the origin that it was refused, by the events, and has nothing of what it sends, into the session's own page either, or logs.

**What a person types** is in no line of the protocol, no diagnostic, no error and no console entry that Flint writes of itself. It comes by the view and goes through the supervisor to the page. The page then holds it as a page does: its script can do with it what it will, and a program can read it there by the commands that read a page. It stays in the supervisor's memory until that is used again, and in the page's processes, the worker and the codec helper that shapes its text, as long as the page keeps it and until that memory is used again. None of these processes leaves a core dump, nor lets another program of the same user read its memory: each makes itself undumpable before it has anything, which the self-test checks. Flint does not guard it from a system that swaps, which writes memory to its disk, nor from the system's administrator, who can read all memory.

**What each process may reach.**

| Process | Gets for the view | Never has |
|---|---|---|
| Launcher | passes the two descriptors to the supervisor, if it was started with `--view`, and closes its own | what comes over them |
| Supervisor | reads and writes the view; checks every frame of the host's, and the head of every picture of a worker's against the page's size and generation, before it passes them on | a display; it has no way to make a socket |
| Page worker | input events that the supervisor checked; the write end of a pipe to the supervisor, for its pictures | the view's streams, the host, the display: no descriptor, path or socket of any |
| Network and codec helper | nothing | the same |
| Host | the pictures and messages | cookies, storage, the document, script in it |

The supervisor puts the page's number and generation into each picture itself. So a page cannot give its picture out as another's, and a host that shows whose page it is takes the origin of the generation that the picture has, which `page` told before the first picture of it.

**Left out.** A window, menu or tray of Flint's own; drawing on a surface of the host's, and textures of a GPU; a picture that lets the host's window shine through; the text that an input method is still composing, of which the page gets only the result; touch, pen and drag and drop; selecting and copying text that is in no field; files to upload or download; screen readers; the page's own icon; frames of another origin, which stay blank (F14).

## 9. Functional requirements and compatibility profile

The following profile is intentionally finite. The frozen requirements-to-test mapping in §14 is part of the release contract. Implement specified standard algorithms for included features; do not treat each supported API name as merely a stub.

| ID | Required behavior and observable acceptance |
|---|---|
| F01 | Navigation: WHATWG URL parse/resolve, normalize ports/host, relative URL/base element, fragment, reload, history and pushState/replaceState/popstate. Correct final origin and generation; invalid input rejected; 10 redirects max; redirects to unauthorized origin denied before request. |
| F02 | HTTP: any method that is an HTTP token, except Fetch's forbidden methods (CONNECT, TRACE and TRACK, the Fetch Standard's "forbidden method"), via Fetch and form operations; preserve body bytes; HTTP/1.1 and HTTP/2; TLS ≥1.2 with hostname and chain verification; chunked/gzip responses; cookies and origin policy under supervisor. Invalid certificate fails. No transparent non-idempotent retry. |
| F03 | HTML: HTML Living Standard tokenizer and tree construction for text/character references, comments, doctype, malformed nesting, tables, templates, SVG foreign content parsing, forms, script/style/link/image, meta/base. Encoding UTF-8 only; unsupported declared encodings fail explicitly for main document. Implement parser insertion marker and document.write for active synchronous parser scripts only. A `template` with `shadowrootmode` is a declarative shadow root where the standard allows one: in a document, `setHTMLUnsafe` and `parseHTMLUnsafe`, and not in `innerHTML`. An element whose name is defined is made by its constructor, before it is in the tree. DOMContentLoaded follows parsing + defer/module completion; load follows load-blocking resources settling. |
| F04 | DOM Core: Document, Node, Element, HTMLElement, Text, Comment, DocumentFragment; creation/insert/append/remove/replace/clone, attributes, classList, dataset, textContent, innerHTML, outerHTML, querySelector(All), getElementById, basic collections, traversal, mutation observer, AbortController and AbortSignal, DOMParser. Shadow trees: `attachShadow`, open and closed, `ShadowRoot`, slots with named and manual assignment, `slotchange`, `getRootNode` and `getHTML`; an event's path goes through slots and shadow roots, each listener sees the target and related target of its own tree, and an event that is not composed stays in the tree where it began. Custom elements: `customElements` with `define`, `get`, `getName`, `whenDefined` and `upgrade`, autonomous ones and customized built-in ones, each reaction at the standard's moment, and `attachInternals` with the shadow root and the states of an autonomous one, and with the form, the labels, the submitted value and the validity of a form-associated one, which hears of its form, of its being disabled and of a reset. No scoped registries. Maintain identity and correct connectedness; invalid mutation throws standard exception. |
| F05 | JS language: lexical grammar, literals, destructuring, functions/closures, arrow functions, lexical environments, hoisting, object/prototype semantics, getters/setters, classes, private members, modules (static/dynamic import, export, top-level await), generators/iterators, async/await, Promise, try/catch/finally, operators including optional chaining/nullish, regular expressions, eval and Function bounded by policy, strict/non-strict semantics. ECMAScript Number, BigInt, String, Boolean, Symbol, null/undefined, Object, Array, Map/Set/WeakMap/WeakSet, Date, Math, JSON, RegExp, Error, ArrayBuffer/DataView/typed arrays, Reflect/Proxy and Promise builtins. Out of profile: SharedArrayBuffer/Atomics, WeakRef/FinalizationRegistry, experimental proposals, and what F20 leaves out of Intl. Date's local time is that of §8.1's `timeZone`. No JIT. Test262 profile verifies semantics, including abrupt completions and UTF-16 indexing. |
| F06 | Web event loop: tasks, promise/mutation microtasks at standard checkpoints, setTimeout/setInterval/clear, requestAnimationFrame, performance.now with its marks, measures, navigation entry and observers, Date.now. Execute queued jobs fairly within CPU/fuel budget. Script errors surface to console, do not crash supervisor. Timers use real monotonic time; no detection-related timing manipulation. |
| F07 | Web APIs: window/document, location/history, navigator truthful metadata, screen/viewport dimensions, matchMedia over F09's media features, IntersectionObserver with its root, root margin and thresholds, ResizeObserver, console, URL/URLSearchParams, TextEncoder/TextDecoder, atob/btoa, Blob and FileReader, Headers/Request/Response, Fetch, XMLHttpRequest, FormData, localStorage/sessionStorage, document.cookie, crypto.getRandomValues and randomUUID, structuredClone, messages between the documents of a page by postMessage and MessageChannel, BroadcastChannel among the documents of an origin in all the session's pages, navigator.userActivation, and window.open with messages to other pages where a host shows them (§8.4). Implement synchronous DOM bindings, asynchronous network jobs, standard failure behaviors and same-origin/CORS constraints. APIs outside profile absent. |
| F08 | Scripts: inline/external classic scripts with sync/defer/async order, module graph resolution using relative/absolute URLs and import maps, module evaluation and rejection, script MIME checks and integrity for SHA-256/384/512 SRI. No bypass of Content Security Policy. CSP enforce script-src/default-src/connect-src/img-src/style-src/font-src/base-uri/form-action, inline nonces/hashes/eval restrictions; reject documents with unimplemented mandatory security directives that affect execution rather than silently ignoring them. |
| F09 | CSS parsing and cascade: stylesheet, inline styles, selectors (type/class/id/attribute/descendant/child/sibling, :is/:not/:where, :has, structural nth-child, :hover/:focus/:disabled/:checked, :defined, :state(), and for shadow trees :host, :host() and ::slotted()), specificity, inheritance, important, cascade layers, custom properties/var, shorthand expansion, @import, @media width/height/orientation/prefers-color-scheme, @supports, CSSOM style and getComputedStyle. The sheets of a shadow root, its adopted ones among them, style its tree and its host alone, and the document's do not reach into it; custom properties and inheritance do. Invalid CSS ignored under normal CSS rules. |
| F10 | Layout of the flat tree, in which a host has its shadow tree and a slot what is assigned to it: normal block/inline formatting, text wrap, margin collapse, box sizing, percentage/auto and px/em/rem/vw/vh units, calc/min/max/clamp, flexbox, grid (explicit/implicit tracks, auto placement, minmax/fr), tables, floats/clear, positioned boxes (relative/absolute/fixed/sticky), overflow/scroll, stacking contexts, z-index, 2D transforms, aspect-ratio. Geometry uses checked finite coordinates; pathological nesting/size reaches limits rather than corrupting state. Each character is drawn from the first font of the page's list that has it. A generic family has the letters of Arabic and Hebrew in faces of their own, the sans ones for sans-serif and monospace and the serif ones for serif, whose italic is upright; a list without the character falls back to serif, then to the other generic families. Such a face is read only once a character of its script is to be drawn that the family's own face has not, so that a page without one reads none of them. |
| F11 | Rendering: solid fills, borders/radius, box shadow, backgrounds with images/linear gradients, opacity, masks of an element's box by images and gradients (CSS Masking 1's `mask` and its longhands, and their `-webkit-` names; the image a PNG, JPEG or SVG file, fetched with CORS; no `<mask>` element, `mask-border` or mask of an SVG element's own), clipping, text decoration, shaped Unicode/bidi text, image object-fit/position, SVG basic shapes/path/fill/stroke in HTML and in an SVG file that an `img` or a mask shows (there also `use` of the file's own elements; no scripts run and nothing is loaded for it), basic Canvas 2D (rect/path/fill/stroke/text/image, save/restore, transform, imageData). Exact stable paint order, compositing and hit test. Screenshot returns real pixels, not DOM approximation. CSS unsupported declarations follow fallback; no 3D filters/compositing requirement. |
| F12 | Forms/input: native button/input text/password/email/search/number/checkbox/radio/hidden/submit, textarea, select/option, labels, focus/blur, selection ranges, validation for required/type/min/max/pattern, keyboard/pointer/mouse/wheel/clipboard/input/change/submit events, disabled/readOnly, FormData and URL-encoded/multipart submission excluding local file upload. Default activation follows standard behavior, including event cancellation. A one-line text field's line, where its `line-height` is normal, is as high as its first available font's, whatever is typed into it; the field cuts its text above and below at its border's outer edge, and across at its padding's. A focused element in a shadow tree is its host for the document (`activeElement`). The Tab key goes through the shadow tree of a host and the content of a slot where the host or the slot is, in an order of their own by `tabindex`; a host with `delegatesFocus` passes the focus to the first element in its tree that can have it. |
| F13 | Session state: honor host-only/domain/path/Secure/HttpOnly/SameSite/expiry cookies, public suffix restrictions with frozen maintained PSL data, browser storage isolation by canonical origin, quota and export/import. No file side effects. HttpOnly invisible to scripts. State is cleared on session close; explicit snapshot round-trips exactly for allowed origins. |
| F14 | Security: same-origin restrictions, CORS preflights and credentials, mixed-content blocking, CSP, no file:// or javascript: top-level navigation, no raw host I/O, remote network restricted by policy; data/blob URLs for bounded internal resources only. No cross-origin frame embedding (blocked). HTTPS→HTTP subresources always denied. |
| F15 | Automation: every §8 method validated, with response schema, timeout, state effects, input semantics, screenshot and stale handles tested. Host automation is privileged, but still origin-bounded. |
| F16 | Process lifecycle: successful self-test, no inherited secrets, clean close and EOF, reset on worker crash, watchdog termination and process cleanup; no silent sandbox disable. |
| F17 | Distribution: clean-host archive works with no installed browser, language runtime, compiler, package manager or display server. Files executable in unpack directory, depend only on stated kernel/CPU and namespace prerequisites. |
| F18 | Proof compliance: proved builds, checked API invariants, review of proof assumptions and foreign boundaries, no unproved release artifacts. |
| F19 | Embedding: everything in §8.4. A session without a view behaves, and starts, as if there were none. |
| F20 | Internationalization: ECMA-402 2026 edition. Intl with getCanonicalLocales and supportedValuesOf; Locale, NumberFormat (currencies, units, compact, scientific and engineering notation, ranges), PluralRules, DateTimeFormat (named and offset time zones, formatToParts, ranges), ListFormat, RelativeTimeFormat, DisplayNames, Collator and Segmenter; and the locale-sensitive methods of Number, BigInt, Date, String, Array and typed arrays by them. Languages, each with its regions in CLDR: English, Arabic, Chinese (simplified and traditional), Czech, Danish, Dutch, French, German, Hebrew, Hindi, Indonesian, Italian, Japanese, Korean, Persian, Polish, Portuguese, Russian, Spanish, Swedish, Thai, Turkish, Ukrainian and Vietnamese, with their own digits. Calendars: gregory, iso8601, buddhist, japanese, persian, roc, islamic-civil, islamic-tbla and islamic-umalqura. The default locale is that of §8.1's `locale`. A well-formed tag of another language falls back to the default locale, `resolvedOptions().locale` says so and `supportedLocalesOf` leaves the tag out; a malformed tag is a RangeError. Out of profile: DurationFormat, Temporal and other calendars. Segmenter finds words by UAX #29 without a dictionary, so each ideograph is a segment, and a run of Thai without spaces is cut between its clusters. |

CSS animations/transitions accept time-based 2D transform/opacity/color interpolation and normal completion events; viewport screenshots represent current actual animation time. No claim of fixed-time deterministic animation unless fixture controls time/state. Media queries report actual configured viewport and default light color preference rather than impersonating client hardware.

The engine MUST produce meaningful rendering for plain documents even when they request non-profile features. Unsupported features may fail the affected application workflow; no pretend success. Cross-origin subresource fetch from a permitted origin is subject to normal Fetch rules, not automatically granted by allowlist. Denied resources produce standard errors/events without exposing body data to a disallowed script.

## 10. Consumption and developer experience

Package root contains `flint`, private runtime executables, resource data, docs and examples. Caller makes one process per independent session; no system installation. For headless Linux hosts, no DISPLAY setting is needed. The API reference lists every method, error, supported feature, limit, isolation prerequisite and snapshot privacy implication. An operator guide explains allowed origins, certificate trust, verifying archive integrity, sandbox prerequisites and crash recovery.

The examples directory ships a local HTTPS fixture bound to 127.0.0.1:8443 with an IP SAN certificate and standard-library Python example. Fixture serves an HTML document containing a scripted submit form, asynchronous GET, storage write and result area. The example uses the bundled test fixture CA as its explicit caBundle configuration and restricts origins to the fixture. The example sequence (each line expects the preceding success):

```jsonl
{"id":"1","method":"navigate","params":{"url":"https://127.0.0.1:8443/"}}
{"id":"2","method":"query","params":{"selector":"#name"}}
{"id":"3","method":"click","params":{"node":{"generation":"1","nodeId":"9"}}}
{"id":"4","method":"type","params":{"text":"Ada"}}
{"id":"5","method":"key","params":{"key":"Enter"}}
{"id":"6","method":"wait","params":{"selector":"#result.ready","state":"visible","timeoutMs":5000}}
{"id":"7","method":"evaluate","params":{"source":"() => ({result: document.querySelector('#result').textContent})"}}
{"id":"8","method":"screenshot","params":{}}
{"id":"9","method":"close","params":{}}
```

The example script MUST read and substitute the actual handle returned by query (number 9 is illustrative for a fixture), check all responses, assert result equals "Hello, Ada", base64-decode PNG to `result.png`, and verify positive image dimensions. It prints a clear success/failure status. No manually patched client code, browser download, WebDriver or external browser tool is necessary.

## 11. Non-functional requirements and resource limits

Performance targets are engineering acceptance budgets, not present-day measurements. Test platform: fixed x86-64 Linux host with AVX2, 8 logical CPU cores (modern 3 GHz class), 16 GiB RAM, SSD, no GPU use, fixture server on loopback. Run release build, fresh process and no other intensive workloads. Report exact hardware, kernel, compiler SHA, fixture and run logs. Resource measures cover supervisor **and all helpers**, using cgroup total memory peak where supported. Repeat each latency workload 30 times, cold startup 20 times; use nearest-rank p95.

| ID | Workload | Pass threshold |
|---|---|---|
| N01 | Compressed entire archive, excluding source/build tools | ≤60 MiB compressed; ≤160 MiB extracted |
| N02 | Fresh process ready/self-test init | ≤500 ms p95 startup; idle RSS total ≤80 MiB |
| N03 | 100 KiB HTML, 1000 nodes, 100 CSS rules, 3 local PNGs, 1280×720 | ready+first screenshot ≤1.5 s p95, total peak ≤160 MiB |
| N04 | Scripted fixture, 5000 nodes, 500 KiB JS, 20 async requests totaling ≤4 MiB | navigation ready ≤4 s p95; click→result ≤1 s p95; total peak ≤256 MiB |
| N05 | 1280×720 current viewport screenshot on fixture | ≤300 ms p95 after page Ready; valid PNG |
| N06 | 100 sequential navigations and interactions in one instance | no crash, 100 exact results; after final GC, memory ≤initial post-warmup peak +32 MiB |
| N07 | 4 independent sessions running N04 | all finish; aggregate peak ≤1.1 GiB; no cookie/storage leakage |
| N08 | Watchdog and limit tests | terminate exceeding generation by command deadline+250 ms; process tree cleaned ≤2 s on close |
| N09 | Network failures and crash recovery | no hidden replay; next valid navigation after failure works without restarting supervisor unless supervisor itself crashed |

Hard caps per session, where † marks the default of one that the configuration's limits may raise (§8.1): 100,000 live DOM nodes, those of shadow trees among them; DOM depth 256, a shadow root being one deeper than its host; depth 256 of the flat tree, where a page is styled or laid out; 512 elements that markup has open at once, those within `template` elements counted together; 1024 attributes of an element in markup, those that a tag repeats among them; for one document or one piece of markup that script sets, copies of formatting elements that markup does not nest right of 16,777,216 characters of their attributes' names and values, and 32 for each attribute, and 16,777,216 nodes looked at for the places that `<template for>` fills; 100† active stylesheet resources of a document, and 1,000 of its shadow roots, among these one for all that have the same text or are the same object; 100,000 CSS rules, those of sheets that are one counted once; 200,000 rules in the lists of sheets that shadow roots have, each list that differs counted once with all of its rules; 512† requests of a document at a stretch, of which one comes back every quarter of a second; 8 simultaneous requests; decoded resource 16 MiB each; decoded resources that a page has at one time 64 MiB†, which are those that it was given less those that it says it let go of: the page's process measures this, so against one that lies only the session's memory holds; header bytes 64 KiB per response; JS heap 128 MiB†; the texts of the scripts and modules that a page has at one time 16 MiB†, those of a document whose window is gone until nothing of it can run any more; per task bytecode fuel 10 million† steps; stack depth 1024 activations; 256† pending timers; 64 MiB of messages that wait and values that are being copied; 1024 open BroadcastChannels of a page; 32 MiB surface buffer (screenshot dimensions §8); 16 MiB memory cache; 8 MiB of F20's data in the page process, outside the JS heap, a language's part read when a page first asks for the language; 5 MiB localStorage and 5 MiB sessionStorage per origin with 16 MiB combined total, the sessionStorage of every window among them; 10 MiB for a navigation's URL and the body that a form posts, in this page or another's, and for the URL and the state of a history entry; 300 cookies total, 4 KiB each; 512 MiB† aggregate process memory hard ceiling; max 64 allowed origins. All accounting includes decoded, not just compressed, size. Supervisor wall-clock deadline is authoritative if bytecode limit cannot account for native loops or helper stalls. Reject resource creation before exceeding limits; if page integrity cannot be preserved, invalidate generation and return RESOURCE_LIMIT. Do not silently drop authorized state writes. Document limits explicitly.

Hard caps of what a program asks for (§8.2): 16 filters, each with a name as a request's `id` is, a `url` of 4 KiB and a `requestBody` of 256 bytes; 64 MiB kept; 1 MiB of a request's body; 9 MiB of a body in one answer; an address of 64 KiB, a request with a longer one being counted in `lost` if the rest of a filter matches.

## 12. Security, privacy and resilience

**Threat model:** local parent application and its explicit config are trusted. Web documents, script, network data, font/image bytes, URLs, protocol parameters, and worker/helper output are not trusted as data. The committed distribution initially permits only explicitly authorized origins; a hostile web document can still occur on such an origin. Upstream explicitly warns that Rattle is unaudited and not appropriate for deployment/verification of untrusted code. [R1] This contract does not erase that warning.

S01 — Launcher requires functioning isolated namespaces and seccomp; hard fail if unavailable. Worker/codec helper use distinct restricted process identities, read-only packaged inputs, empty temporary directories, no inherited application fds except assigned IPC and, in the worker, the packaged file of languages and time zones, opened for reading alone, no access to host home, credentials, /proc memory, devices, executable downloads, ptrace, network or process creation. Restrict system calls to audited allowlists verified against the pinned kernel; prohibit exec after startup and writable+executable memory. No host paths in protocol. Resource caps are enforced in processes and supervisor watchdog.

S02 — Network helper cannot decide policy. Supervisor authorizes canonical origins for all requests, redirects and DNS results; block private/link-local/loopback destination addresses, except an explicitly allowed literal IPv4/IPv6 address origin with an exact port and matching resolved address (link-local destinations are always denied). Domain-name URL resolving to any private/link-local/loopback address is rejected. Revalidate each connection/redirect; connect only to checked resolved addresses and preserve TLS hostname verification. No environment proxies, no unrestricted file protocols, no URL userinfo, no direct DNS rebinding bypass. Establish controls for secure cookie/SOP/CORS/CSP checks.

S03 — Secrets: no inherited credential-bearing environmental variables, login/password/body/cookie contents in logs, source-code dumps or telemetry. What `take` gives has no cookie and none of the headers that §8.2 leaves out. No external telemetry. ExportState only over private parent-owned pipe; document sensitivity prominently. No persistent user profile. Explicit operator trust roots only, no certificate-ignore switch. CI uses isolated fixture CA; no production trust bypass.

S04 — Validate every boundary field and every length using checked arithmetic. Preserve atomic state updates, cap decompression, font/image dimensions, redirects, memory and stack. Reject noncanonical/invalid protocol JSON before execution. Parent controls network authorization even if page worker is compromised. Failure may leave external side effects; report this to caller, do not retry mutations.

S05 — Toolchain security: freeze full commit and transitive sources; independently inspect known holes, patch exploitable or contract-invalidating defects in local fork; maintain reviewed patch history; verify upstream bootstrap reproducibility and backend proof recheck; track exact proof assumptions (frontend, kernel, CPU, AnTT, foreign library and bootstrap trust). Fuzz release binaries in isolated environments. No undocumented axioms, disabled proof checks or unreviewed FFI.

S06 — Release authorization: independent security review of pinned Rattle/AnTT trust base, process isolation, browser policy, exposed parsers, VM and helper boundaries is REQUIRED before product shipment, even into authorized-origin use. Deliver written findings with reproductions, remediation and retest evidence. Accept only if every critical/high issue and any finding undermining memory isolation, origin policy or proof claims is remediated and independently retested. Explicit approval must delimit authorized-origin deployments and residual limitations. If the review cannot establish that bounded deployment is acceptable, source/code/fixtures and isolated lab build can be delivered for engineering evaluation, but the distributable release is blocked. No public unrestricted hostile-web use or claim of audited security until this gate passes. Formal proofs do not substitute for the audit.

S07 — Embedding: a page's process has no way to the host or to a display; its picture reaches the host only through the supervisor, which checks its form and says itself whose it is. Whatever a page does, it cannot have its picture taken for another document's, get input that was made for another, read the clipboard, or learn of the host more than the size, the scale and whether it has the focus. A worker that breaks the form of its pictures is ended. A host is trusted with what its user does and with nothing else of the session.

## 13. Build, deployment and operation

Build prerequisites: x86-64 Linux AVX2, clean Ubuntu 24.04 build container, 12 CPU cores, 32 GiB RAM minimum, 100 GiB workspace (provision 200 GiB for project artifacts), Bash, GCC, Rustup, Bazelisk, Python 3, zstd tool. Network only in dependency acquisition; actual release builds use trusted locked inputs. Upstream Rattle documents a multi-hour bootstrap, which runs in the fork's release workflow and not in a flint build; plan CI caches isolated by trust domain. [R2]

Baseline procedure, using upstream documented commands. The fork's release workflow bootstraps the compiler at the pinned commit:

```sh
cd rattle
./bootstrap.sh
```

In flint, `scripts/bootstrap.sh` installs that release's compiler as `toolchain/rattle/rattle/build/rattle`, checked by SHA-256 and commit against `deps.lock`, and runs upstream's checks in the vendored tree:

```sh
cd toolchain/rattle/rattle
echo hello | bazel run //tests/programs/cat
bazel test //tests/runner/stack:stack_test
cd ../../..
```

The repository must implement these project-owned scripts with exact interfaces (they are contract deliverables, not alleged existing commands):

```sh
./scripts/bootstrap.sh          # validate deps.lock, acquire pinned inputs, install the released compiler
./scripts/build.sh --release    # complete proved Bazel builds, native auxiliaries
./scripts/test.sh --all         # unit, contracts, integration, e2e, profiles, security, perf
./scripts/package.sh           # create dist/flint-0.1311.77681-linux-x86_64.tar.zst and manifest
./scripts/verify.sh dist/flint-0.1311.77681-linux-x86_64.tar.zst
```

Bootstrap records compiler hash, upstream build/test output and compatibility probes. Build fails on unmet proofs or unpinned dependencies. Package includes statically built executables and resources, executable launcher, CA roots data, font licenses, protocol/config schemas, example client, SBOM, notices, release manifest and README. Build artifacts outside package include source/proofs, conformance reports, benchmark report and security evidence. Produce SHA-256 digest and detached maintainer signature; verification requires trusted public key distributed separately. Signing key never enters build job. Build deterministic package ordering, permissions and timestamps; demonstrate clean rebuild identity for package contents excluding external signature. Release archive unpacks to a single directory without root privileges.

Deploy: verify signature/checksums → unpack → `./flint --self-test` → `./flint run --config ...`. Hosts must support required namespace/seccomp facilities; app does not setuid or request installation. If host blocks those mechanisms, fail closed. Logs on stderr, no background service. Embedded application monitors exit codes, retries only safe explicit operations and may restart with a caller-provided snapshot. Rollback swaps archive to previous previously accepted release; no persistent on-disk database migration. Do not load unsupported snapshot versions. Maintenance owner controls pinned security updates and must rerun complete acceptance gates for a changed release.

## 14. Testing and verification

Freeze before implementation: timestamped source snapshots of ECMA-262 2026, WHATWG and CSS specifications, Test262 and WPT repos; record full commits. For standards without immutable release, use the latest commit reachable from official default branch at or before 2026-12-18T23:59:59Z. Use suite-native harnesses; no modification to expected outputs. No arbitrary percentages and no skipping a failing in-profile test.

**Profiles:** generate deterministic Test262 case manifest of all tests in included language/builtins feature families in F05 and F20, with explicit exclusion only for named excluded APIs/proposals, native harness host-specific features, or dependencies requiring an excluded feature. WPT profile includes html parsing/scripting/forms, DOM core/events, URL, Fetch/CORS, storage/cookies, CSS selectors/cascade/layout/paint and canvas 2D cases corresponding to F03–F14. The team must produce a case-level manifest plus exclusion reasons mapped to exact contract exclusion, before implementing the respective module. Independent reviewer checks it against the fixed scope; subsequent removal requires correcting objectively erroneous inclusion, never because a test fails. Each included test runs and passes; expected-unsupported out-of-profile tests are reported separately and never counted as passes. WPT rendering reftests use actual pixels; reference runs in Flint. Use an independently verified golden-image fixture for layout to catch engine-self-comparison blind spots. External reference browsers may be used for development/oracle generation only, never shipped or required to run Flint.

| Gate | Mandatory automated verification |
|---|---|
| T01 F01–F03 | Controlled HTTPS/HTTP server; 200/404/redirect chain, invalid TLS, gzip/chunks, malformed HTML, parser ordering, URL edge cases, denied redirects. Verify request logs and actual tree. |
| T02 F04–F06 | DOM mutation/tree properties; Test262 manifest; event ordering fixture; GC cyclic references; interpreter fuel and stack limits; malformed source and runtime failures. |
| T03 F07–F08 | SPA modules with import map, dynamic import, await, XHR/fetch, event loop; CSP nonce/hash and denied eval, SRI mismatch, invalid MIME, CORS credentials/preflight and blocked mixed content. |
| T04 F09–F11 | WPT reftests; independent expected rects and golden PNGs for table/flex/grid/text/bidi/overflow/stacking/SVG/canvas; compare exact geometry ±1 CSS pixel, interior flat colors exact, raster antialias boundary tolerance ≤2% pixels with ≤16 per-channel difference, no missing region. |
| T05 F12–F13 | Real local scripted login/form flow; cancelled events, hidden/disabled controls, keyboard and focus, validation, form submission, cookie/path/domain/HttpOnly, session storage and snapshot roundtrip; separate instance isolation. |
| T06 F14–F16, S01–S04 | All protocol success/error paths; malicious page attempts denied host resource access; unauthorized destination/redirect/DNS address blocked; worker/helper crash, malformed/oversize frame, image decompression, process cleanup, command replay; assertions check host filesystem and network logs. Responses: every sentence of §8.2's, on pages of its own. Each secret is a marker of its own, which the server says it got or sent; every line of the protocol and of the diagnostics, and every base64 in it, is searched for all of them. A program that takes nothing, or reads slowly, while the page loads and is clicked. |
| T07 F17, N01–N09 | Extract package on clean Linux host without browser, perform §10 E2E and every resource/latency test; benchmark artifacts use same release candidate. |
| T08 F18, S05 | Proof builds and independent backend check; inspect proof/axiom register; property tests on length bounds, URL policy, DOM tree invariants, JS stack accounting, layout geometry and raster bounds. |
| T09 S06 | Independent audited security evidence; automated regressions for every remediated finding; explicit release approval scoped to authorized origins. |
| T10 F19, S07 | A host without a display, in Python alone, holds the view: every message and every sentence of §8.4, broken and oversized frames both ways, a host that does not read, one that ends. What was typed is a marker, looked for as text, base64 and single keys in every protocol line, diagnostic and error, and asked for by `query`, `queryAll`, `wait` and `rect` while the page is handed over, one whose script copies its field into the attribute `value` among them. A child in the worker's place tries each way to the host and to a display, and is refused; another forges pictures and words, and the host gets none. The same acts by the view and by `input` give a page the same events. On an X11 and on a Wayland desktop the example host shows a page in a part of its window, pixel for pixel as Flint made it, and its form is filled in. The time from a key to the changed picture is measured, by the input's number in the picture. |

Fuzz parser, JS lexer/VM, CSS, wire, URL, DOM operation sequences, image/font adapter and IPC under process isolation for ≥24 CPU-hours per listed target, each with valid and invalid corpus. Zero unresolved crashes, out-of-bounds, leaks across origin, deadlocks or unbounded growth; minimized reproducers become mandatory regression tests. Run own tests on every change; profile+security/perf gates on release candidate. Unit coverage percentages do not substitute for passing behavior. Security audit manually reviews meaningful proofs against requirements and tests actual OS confinement.

## 15. Implementation order

The parts of the release in the order they depend on each other; they do not represent multiple products or releases. Each is complete with reviewed source, tests, contracts and its named gate portion passing.

| Part | Depends on | Objective, outputs, acceptance |
|---|---|---|
| Build baseline | — | Establish build baseline: lock manifests, upstream full SHA, build image, bootstrap, agent skill copies, basic proof build, IPC/process/sandbox/time/entropy/file-I/O compatibility probes; independently check proof backend. Pass all probes before dependent work; §5, T08. |
| Wire and processes | Build baseline | Wire/config/schemas, typed errors, IPC framing, launcher/supervisor lifecycle and child isolation. Publish crate interfaces and protocol fixtures; pass framing/cleanup/isolation tests. F15–F16, T06. |
| Network and state | Wire and processes | URL/origin policy, transport adapter, request broker, cookies/history/storage, trust roots, snapshots. Pass T01 transport and T05 state, T06 network safety. F01–F02, F13–F14. |
| HTML and DOM | Wire and processes | Original HTML parser and DOM tree/event core; publish DOM refs and parser interfaces. Pass HTML/DOM tests T01/T02. F03–F04. |
| JavaScript | Wire and processes | Original JS parser, bytecode, VM, GC, builtins, module execution, fuel and interpreter contracts. Pass frozen Test262 profile and T02 safety. F05. |
| CSS | HTML and DOM | CSS parser/cascade/computed style, CSSOM, frozen CSS profile. Pass T04 selector/cascade tests. F09. |
| Layout and paint | CSS | Layout and CPU paint; codec/font helper; display list, hit test, text, SVG and canvas. Pass T04, N03/N05 budgets with static fixtures. F10–F11. |
| Web APIs | Network and state, HTML and DOM, JavaScript | Web APIs, script scheduling/module integration, CSP, Fetch, event loop, storage binding. Pass T03 and applicable T02/T06. F06–F08, F14. |
| Page worker | Layout and paint, Web APIs | Input, controls/forms, page worker orchestration, all automation commands and screenshots. Pass T05 and protocol/E2E T06/T07. F12,F15. |
| Embedding | Page worker | A person's input, what a field and a list show, the view, its library and the example host. Pass T10. F19, S07. |
| Integration and packaging | Embedding | Integrate limits, failure recovery, cache, clean build and packaging, operator docs and examples; run full acceptance candidate on clean host. F16–F17, N01–N09, T07. |
| Release review | Integration and packaging | Independent proof/spec/security review, fuzz gates, reproducible release, remediation/retest and final security signoff. T08,T09, S05–S06, F18. |

Network and state, HTML and DOM, and JavaScript can proceed in parallel. No part may change public schema or scope independently. Contract changes require coordinated update and retest before merging.

## 16. Dependencies, assumptions and delivery blockers

| Matter | Evidence / verification | Binding consequence |
|---|---|---|
| Rattle platform and toolchain | Official upstream [R1–R3] documents x86-64 Linux, incomplete library and research status. The build baseline must compile verified samples, launch isolated children, perform framed I/O, monotonic clocks, entropy and memory accounting, and integrate its Bazel rules. | Fix minimal missing Rattle capabilities in the pinned local toolchain; do not replace Rattle with Rust/C++ for browser components. If a necessary capability cannot be implemented and proved, block shipment rather than silently switching language or scope. |
| Security research warning | Upstream explicitly disclaims production readiness and documents proof assumptions. | Independent release review mandatory; no deployment release without affirmative evidence. Lab artifact is not completion. |
| Dependency licensing/compatibility | Rattle Apache-2.0 except noted portions; ancillary library licensing varies. Actual linked build not tested. | Lock, license review, source/notices archive and compile/link probes in the build baseline; no unapproved dependency. External code stays narrow and isolated. |
| Linux distribution | Kernel namespace availability varies by host policy. | Self-test must fail closed; supported host is only one satisfying §13. No native other-OS fallback. |
| Feature coverage | No evidence that this independent engine already achieves target compatibility or performance. | Full profile and workload gates required; no extrapolation to all websites. |
| Independent audit access | No reviewer is currently contracted or audit complete. | Actual release acceptance requires audit evidence and authorization. Source, proofs, test results and lab artifact remain feasible while gate is pending. |

## 17. Final deliverables and acceptance contract

| Artifact | Required contents and verification |
|---|---|
| Source repository | All implementation, Rattle and AnTT proof sources, minimal native adapters, immutable toolchain/deps, build scripts, sources or legally redistributable acquisition paths, no unfinished stubs; clean checkout builds |
| `flint-0.1311.77681-linux-x86_64.tar.zst` | Ready-to-run runtime, helper binaries, fonts/CA data, schemas, README, example, notices and SBOM; verify integrity, size, host self-test and §10 end-to-end |
| Release integrity | SHA-256 manifest and signature, build and dependency hashes, reproducible file-content comparison |
| Verification bundle | Case-level frozen Test262/WPT manifests, unit/integration/E2E/security/fuzz reports, per-case results, performance raw data and summaries, regression fixtures |
| Proof and trust report | Proved build evidence, backend check evidence, functional invariant mapping, explicit trusted base and foreign boundaries, audit and remediation evidence |
| Operator/developer documentation | Install/unpack/run, API and errors, supported feature matrix, sample client, trust setup, origin policy, limits, recovery, snapshot privacy, rollback instructions |
| End-to-end demonstration | Independent reviewer runs packaged executable with fixture; obtains Hello, Ada, real screenshot, and clean exit; then runs release verification suite |

### Final release checklist

- [ ] Rattle browser and JavaScript VM are original implementations; no existing engine shipped or used at runtime.
- [ ] Pinned toolchain and native helper dependencies pass the compatibility probes and license review.
- [ ] All F01–F19 requirements implemented and demonstrated.
- [ ] All commands, schemas, state transitions and error paths conform to the contracts.
- [ ] Every in-profile Test262/WPT test passes; all exclusions have scope-based rationale.
- [ ] All T01–T08 and T10 automated gates, including fuzzing and failure recovery, pass.
- [ ] N01–N09 limits achieved and raw evidence retained.
- [ ] Process isolation, origin policy, TLS, CSP and secret handling verified.
- [ ] Proof builds verified; trust assumptions and foreign boundaries documented.
- [ ] Independent security audit and T09/S06 scoped release signoff completed.
- [ ] Package reproducibly built, signed, verified, and works on clean supported host without existing browser.
- [ ] Delivered docs/examples reproduce the end-to-end workflow without missing manual engineering.
- [ ] No known outstanding defect violates any contract requirement.

**Definition of done:** every checkbox is checked against the exact artifact hash, with evidence available to independent reviewer. Any failed mandatory gate blocks release. This is the single accepted delivery; additional feature work is outside this commission.

---

## Normative references and evidence

- R1. Anthropic, [Rattle repository and release documentation](https://github.com/anthropics/rattle), accessed 18 Dec 2026. Primary evidence for language, target, research status, licensing and trust limitations.
- R2. Anthropic, [Rattle toolchain README](https://github.com/anthropics/rattle/blob/main/rattle/README.md), accessed 18 Dec 2026. Bootstrap, build/test and platform prerequisites.
- R3. Anthropic, [Rattle guide](https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md) and [threat model](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md). Contract/proof organization and assumptions.
- R4. TC39, [ECMAScript 2026](https://tc39.es/ecma262/2026/) and [Test262](https://github.com/tc39/test262); [ECMA-402 2026](https://tc39.es/ecma402/2026/), with [Unicode CLDR](https://cldr.unicode.org/) and the [Time Zone Database](https://www.iana.org/time-zones).
- R5. WHATWG [HTML](https://html.spec.whatwg.org/), [DOM](https://dom.spec.whatwg.org/), [URL](https://url.spec.whatwg.org/), [Fetch](https://fetch.spec.whatwg.org/), [Encoding](https://encoding.spec.whatwg.org/).
- R6. W3C CSSWG [CSS specifications](https://www.w3.org/Style/CSS/); [Web Platform Tests](https://web-platform-tests.org/running-tests/).
- R7. Curl [certificate verification](https://curl.se/libcurl/c/CURLOPT_SSL_VERIFYPEER.html) and [CA trust](https://curl.se/libcurl/c/CURLOPT_CAINFO.html).
- R8. [Public Suffix List](https://publicsuffix.org/); RFC 9110 (HTTP semantics), RFC 9113 (HTTP/2), RFC 6265 with applicable current cookie specification; W3C CSP Level 3 and Subresource Integrity recommendations.

**Provenance note:** fixed owner decisions are adopted as stated. Project name, launch platform, profile, budgets, process architecture, external protocol, ancillary dependencies and security gate are decisions introduced by this specification. They are binding design choices, not claims about existing implementation or independently validated performance. Toolchain documentation was consulted; the browser has not been built or benchmarked.
