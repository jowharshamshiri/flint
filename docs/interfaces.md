# Process model and wire interfaces

Reference for Flint's interfaces: the processes and how they start,
the protocols between them, the `wire` crate that every other crate uses to read and write them, and the network
broker and browser state of `policy`, `transport` and `session`. The schemas in `schemas/` are the normative form of
each message; this page says where each is produced and checked.

## Processes

| Executable | Language | Runs as | Started by |
|---|---|---|---|
| `flint` | C (`native/launcher`) | the operator's process | the operator |
| `libexec/flint-supervisor` | proved Rattle (`crates/supervisor`) | child of `flint`, sandboxed | `flint`, at once |
| `libexec/flint-network` | C over libcurl (`native/network`) | child of `flint`, isolated, on the host's network | `flint`, when the supervisor asks (at start) |
| `libexec/flint-worker` | proved Rattle (`crates/worker`) | child of `flint`, isolated | `flint`, when the supervisor asks (at start, and for each document) |
| `libexec/flint-codec` | C over libpng, libjpeg-turbo, Little CMS, FreeType, HarfBuzz, FriBidi and woff2 (`native/codec`) | child of `flint`, isolated, with no network and only the bundled fonts | `flint`, when the supervisor asks |

`flint` finds the others beside it, and its data in `resources/`: the CA bundle and the bundled fonts in
`resources/fonts` (`runtime/package.bzl` assembles that layout). It
passes the supervisor its own arguments, standard input, output and error, an empty environment, and:

| Descriptor | What it is |
|---|---|
| 3 | the launcher's replies (frames), which the supervisor reads |
| 4 | the supervisor's control requests (frames), which the launcher reads |
| 5 | the launcher's private folder: a tmpfs reachable through no path, holding the children's FIFOs |
| 6 | the packaged CA bundle (`resources/ca-bundle.pem`, deps.lock's `ca-bundle`), read only if the configuration names no `caBundle` |

A worker or a helper gets its input FIFO as descriptor 0, its output FIFO as 1, `/dev/null` as 2, and nothing else.
The codec helper's one argument is `/fonts`, the bundled fonts in its root.

What each process may do is in docs/trust-register.md, "The launcher boundary".

## Command line and exit status (§8.1)

| Command | Result |
|---|---|
| `flint --version` | prints `flint 1.0.0 protocol=1`, exits 0 |
| `flint --self-test` | prints `{"selfTest":"passed"\|"failed","checks":{NAME:BOOL,...}}`; exits 0 only if every check holds, else 3 |
| `flint run --config PATH` | validates PATH, starts the worker, prints the ready line, serves JSON Lines |
| anything else | exits 2 with an `INVALID_ARGUMENTS` diagnostic |

| Status | When |
|---|---|
| 0 | `close`, the end of standard input, or the close that follows a request line over 16 MiB |
| 2 | invalid arguments or configuration (`INVALID_ARGUMENTS`, `INVALID_CONFIG`) |
| 3 | starting failed, a mechanism of isolation is missing (`STARTUP`, `SANDBOX`), or a self-test check failed (`SELF_TEST`) |
| 4 | the supervisor cannot go on, or was killed (`FATAL`) |
| 128 + n | `flint` received signal n (SIGTERM, SIGINT or SIGHUP), after ending every child |

Every diagnostic is one line of standard error (`wire-v1.json`, "diagnostic"); `field` names the configuration or
argument field at fault.

## External protocol (§8.2)

Requests and responses are `wire-v1.json`'s `request` and `response`. The supervisor reads standard input with
`wire::envelope::Lines`, checks each line with `wire::envelope::parse`, and answers with `success` or `failure`.

| A line that | is answered |
|---|---|
| is not one JSON object, is not UTF-8, repeats a key in any object, or has no valid `id` | `INVALID_REQUEST`, `id` null |
| reuses an `id` of the last 1024 requests that had a valid one | `DUPLICATE_ID`, with that id |
| has an unknown method, member or parameter, misses one, or breaks a parameter's schema | `INVALID_REQUEST`, with its id |
| is longer than 16 MiB | `INVALID_REQUEST`, `id` null; then the session closes and `flint` exits 0 |

A line over 16 MiB ends the session with status 0. §8.2 defines that close ("closes the connection after a bounded
error") and the error line tells the caller why, so it is an orderly close; of §8.1's statuses, 2 is for invalid
arguments and configuration, 3 for startup and the sandbox, and 4 for a supervisor that cannot go on, none of
which this is.

What a valid request gets depends on the session's state (`crates/supervisor/src/state.rt`, §7): in Idle and
Failed, `back` and `forward` answer `NO_HISTORY` and the methods that need a document answer `NO_DOCUMENT`.
`importState` is accepted only in Idle and Failed (`INVALID_REQUEST` in Ready). The methods of a document's
own (`query` to `screenshot`, `console`) answer `UNSUPPORTED` in Ready until the DOM, layout and script are part of the build.

### Navigation and state

`navigate` takes an absolute URL (`INVALID_REQUEST` otherwise) and fetches it through the network broker
(`crates/supervisor/src/broker.rt`), following up to 10 redirects. The document is committed once all of it has
arrived: a new generation with a fresh worker, a history entry, and Ready. `back` and `forward` reload the history
entry before or after (`NO_HISTORY` at either end), and `reload` the current one, each as a new generation.

| A navigation | is answered | and the session |
|---|---|---|
| whose URL, or any redirect's, the allowlist refuses: another scheme, credentials, another origin | `POLICY_DENIED`, before anything is sent for that URL | is as it was |
| to a domain that resolves to any address that is not public, or to a literal address that is link-local, unspecified or multicast (§12 S02) | `POLICY_DENIED` | is as it was |
| that fails in TLS, in the network, by its deadline, or over a limit | `TLS_ERROR`, `NETWORK_ERROR`, `TIMEOUT` or `RESOURCE_LIMIT` | is Failed, without a document |
| redirected more than 10 times | `NETWORK_ERROR` | is Failed |
| that got a response (404 included) | `{url, generation, status}` | is Ready |

Every request carries `User-Agent: flint/1.0.0` and its cookies; every response's `Set-Cookie` is stored, a
redirect's included. `exportState` answers `{snapshot}` (`schemas/snapshot-v1.json`): the cookie jar and
localStorage, in a stable order. `importState` checks the whole snapshot first (version, limits, each origin one
of `allowOrigins`, each cookie's fields and that an allowed origin could have set it) and replaces the jar and
localStorage only if it all holds; otherwise it answers `INVALID_REQUEST`, naming the field, and nothing changes.

## Internal protocol (§8.3)

Every private pipe carries `ipc-v1.json` frames: a 4-byte big-endian length (1 to 16 MiB), then one JSON object.
`wire::frame::Frames` splits a stream and refuses a bad length before allocating for it; `wire::ipc::parse` checks
the envelope; `wire::ipc::Channel::receive` checks a frame against the channel's state. A child whose frame fails
any check is ended through the launcher, and the session becomes Failed (`CHILD_TERMINATED` on standard error).

| Check | `Violation` |
|---|---|
| a length of 0 or over 16 MiB | `Length` |
| not the envelope `{v:1, kind, id, generation, payload}` or the kind's payload | `Malformed` |
| a kind that the child's role may not send (`ipc-v1.json`, "roles") | `Kind` |
| a reply or chunk for no outstanding request, or in the wrong stage | `Id` |
| a chunk whose sequence is not the next of its stream (0, 1, ...) | `Sequence` |
| a generation other than the channel's | `Generation` |
| a chunk over 1 MiB decoded, or a stream over 32 MiB | `Budget` |

A worker and the network helper may send `reply`, `chunk` and `fatal` (`ipc::Role::Worker`, `Role::Network`); a
stream's last chunk may carry the `error` it ended in. Later parts add roles and kinds to
`Role::may_send` and payload checks to `Channel::receive`; nothing else accepts a frame.

### Launcher control

The supervisor writes, and the launcher accepts only, these exact canonical frames on descriptor 4; anything else
ends the run with status 4.

| Request payload | The launcher |
|---|---|
| `{"op":"spawn","role":"worker"}`, `"network"` or `"codec"` | makes `w<generation>.in` and `.out` in the private folder and starts an isolated worker, the network helper or the codec helper on them |
| `{"op":"attached"}` | after the supervisor has opened both FIFOs: closes its own ends (a writer of `.in`, which kept the child's reads waiting, and a reader of `.out`) and removes their names |
| `{"op":"terminate"}` | kills the generation's child with SIGKILL and reaps it |

Each reply, on descriptor 3, is `{"ok":true,"streamed":false,"result":{}}` or `{"ok":false,"error":{...}}`, with
the request's id and generation. `wire::ipc::control` writes the requests and `wire::ipc::launcher_reply` checks
the replies; `crates/supervisor/src/child.rt` is the supervisor's side.

### Worker requests

| Payload | Reply result |
|---|---|
| `{"command":{"method":"viewport","params":{"width":W,"height":H}}}` | `{"width":W,"height":H}` |
| `{"selfTest":{}}` | `{"pid","parentPid","uid","noNewPrivs","socket","openRoot"}`, each a system call's answer |

The supervisor sends a viewport command when a worker starts, so the worker knows its surface before the ready line.

### Network helper requests

The network helper's generation is 18446744073709551615 for the launcher; its channel's frames carry generation 0,
and the supervisor keeps which document asked for each request.

| Payload | Reply result |
|---|---|
| `{"trust":{"bundle":BASE64}}` | `{}`: the trust roots for every HTTPS connection (sent once, at start) |
| `{"resolve":{"host":NAME}}` | `{"addresses":[...]}`: 1 to 32 IPv4 and IPv6 addresses |
| `{"fetch":{sourceOrigin, url, method, headers, body, destination, redirectCount, deadlineMs, addresses, maxBodyBytes}}` | `{"status","url","headers"}`, streamed: the decoded body follows as chunks |
| `{"selfTest":{}}` | `{"pid","parentPid","uid","noNewPrivs","openPasswd","exec","bind"}`, each a system call's answer |

A failure before the response is a reply with `ok` false; after it, the last chunk's `error`. `cancel` ends a fetch
with its last frame. The helper decides nothing (docs/trust-register.md, "The network helper").

### Codec helper jobs

The codec helper's generation is 18446744073709551614 for the launcher; its channel's frames carry generation 0.
The supervisor sends it `renderJob` frames, and it answers each, in order, with one `renderReply`, whose payload is a
reply's: `{"ok":true,"streamed","result":{NAME:{...}}}` or `{"ok":false,"error":{code,message}}`. A streamed
result's bytes follow as chunks. Sizes and positions are integers in 1/64 px (26.6), at 1 px per CSS px; fontId 0 to
9 are the bundled fonts (Noto Sans regular, bold, italic, bold italic; Noto Serif the same; Noto Sans Mono regular
and bold), and loaded fonts take the next ids.

| Job | Result |
|---|---|
| `{"selfTest":{}}` | `selfTest`: `{"pid","parentPid","uid","noNewPrivs","openPasswd","openWrite","socket","exec","fonts"}` |
| `{"decodeImage":{"mime","bytes"}}` (PNG or JPEG) | `image`: `{"width","height","stride"}`, streamed: premultiplied RGBA8 |
| `{"encodePng":{"width","height","bytes"}}` (premultiplied RGBA8) | `png`: `{}`, streamed: the PNG, lossless, written in one pass at zlib's fastest level with the Sub filter; `RESOURCE_LIMIT` past 32 MiB |
| `{"loadFont":{"bytes"}}` (TrueType, OpenType or WOFF2) | `font`: `{"fontId"}` |
| `{"unloadFont":{"fontId"}}` | `font`: `{"fontId"}` |
| `{"fontMetrics":{"fontId","size","variations"}}` | `metrics`: ascent, descent, line gap, x-height, cap height, the advances of "0" and " ", underline and strikeout position and thickness |
| `{"fontFeatures":{"fontId"}}` | `features`: the OpenType feature tags the font's GSUB table lists, each four characters (whether a feature is available, CSS Fonts 4 §6.6) |
| `{"fontAxes":{"fontId"}}` | `axes`: the variation axis tags the font's fvar table lists, each four characters |
| `{"covers":{"fontId","codePoints"}}` | `covers`: `{"covered"}`, a byte a code point, 1 if the font has its glyph |
| `{"shapeText":{"fontId","size","codePoints","before","after","direction","script","language","features","variations"}}` | `glyphs`: `[{"glyphId","cluster","advance","x","y"}]` in visual order, cluster the index of its first code point in `codePoints`; `before` and `after`, at most 16 code points each, are the text around the run, which HarfBuzz shapes it with (joining across a change of font) but gives no glyphs; `script` is the run's ISO 15924 code, which HarfBuzz shapes it in |
| `{"rasterGlyph":{"fontId","glyphId","size","x","variations"}}` | `mask`: `{"width","height","left","top","alpha"}`, 8-bit coverage with the pen `x`/64 px right of a pixel's edge, the outline grid-fitted vertically by FreeType's light hinting (`FT_LOAD_TARGET_LIGHT`: horizontal edges on whole pixels, horizontal spacing kept) |
| `{"bidiLevels":{"codePoints","direction"}}` (`ltr`, `rtl` or `auto`) | `bidi`: `{"paragraphLevel","levels"}`, a byte a code point, before a line's reordering |

A font job's `variations` are the variation axis values it draws at, `[{"tag","value"}]` with each value in
thousandths of the axis's unit: an axis not named takes its default, HarfBuzz clamps a value to the font's range,
and FreeType draws the outline at the same coordinates. The supervisor's font client derives them from
`font-weight`, `font-stretch` and `font-style` (CSS Fonts 4 §7.2, step 2): wght, wdth, and ital or slnt.

Bytes that do not decode fail with `UNSUPPORTED`, inputs over a limit with `RESOURCE_LIMIT`, a fontId or glyphId
that names nothing with `INVALID_REQUEST`. The helper decides nothing (docs/trust-register.md, "The codec helper").

## The `wire` crate

`crates/wire` is `#![total]`: every function ends, never panics and stays in bounds, for any input.

| Module | Public interface |
|---|---|
| `json` | `parse(&[u8]) -> Result<Document, Refusal>`; `Document::{node, member, element, unknown_member, is_string, text_of}`; `Node {kind, span, key, count, next}`; `MAX_DEPTH` = 256; `utf8_sequence`, `is_utf8` |
| `text` | `Text` (canonical JSON writer: `raw`, `string`, `number`, `counter`, `key`, `boolean`); `counter(&[u8]) -> Option<u64>` (§7 counters); `integer(text, low, high)` |
| `errors` | `Code` (the 17 response codes, `name`, `named`); `Diagnostic` (standard error's codes) |
| `origin` | `parse(&[u8]) -> Result<Origin, Refusal>` for canonical serialized origins; `Origin {scheme, host, port, text}`; `ipv6_text` |
| `config` | `validate(&[u8]) -> Result<Config, Problem>`, `Problem {field, message}`; `is_pem_bundle`; the §8.1 limits and defaults |
| `envelope` | `parse(line, &mut Recent) -> Result<Request, Rejection>`; `Method`; `Recent` (the 1024-id window); `Lines`; `success`, `failure`, `ready`, `diagnostic` |
| `frame` | `header`, `body_length`, `frame`, `Frames`, `MAX_BODY` |
| `ipc` | `parse(body) -> Result<Frame, Violation>`; `Channel {request, receive, open_requests}` (a codec channel's requests are `renderJob`s and its replies `renderReply`s); `Role {Network, Worker, Codec}` (`may_send`, `request_kind`); `FrameKind`; `Event`; `control`, `launcher_reply`; `base64_length`; the budgets |

Its `#[test]` functions run with `scripts/bazel test //crates/wire:wire_test`; the process tests are in
`tests/lifecycle` (one `sh_test` each for the command line, the configuration's rules, the envelope, T06's frame
cases, the lifecycle's signals, and isolation).

## The `policy` crate

`crates/policy` is `#![total]` and proved: URLs and origins, and which requests are allowed (F01, F14, §12 S02).

| Module | Public interface |
|---|---|
| `url` | `parse(input, base: Option<&Url>) -> Result<Url, Failure>` (the WHATWG basic URL parser, no state override); `Url {scheme, username, password, host, port, opaque_path, path, query, fragment}`; `serialize(fragment)`, `origin()` (tuple origins; a blob URL's inner origin), `effective_port`, `is_special`, `has_credentials`; `is_special`, `default_port`, `push_decimal` |
| `host` | `parse(text, special) -> Result<Host, Failure>`; `Host {Domain, Ipv4, Ipv6, Opaque, Empty}`, `serialize`; `push_ipv4` |
| `idna` | `to_ascii(&[u8]) -> Option<Vec<u8>>`: UTS #46 ToASCII as the URL standard runs it, on Unicode 18.0.0 (`unicode.rt`, generated from deps.lock by `tables/generate.py`) |
| `percent` | `Set` (the URL standard's percent-encode sets), `push`, `push_all`, `decode`, `escape_at`, `hex_value` |
| `address` | `Address {V4, V6}`, `Class`, `class_v4`, `class_v6`, `permits(host, address)`: a domain only at public addresses; a literal address only at itself, never link-local, unspecified or multicast |
| `allow` | `Allowlist {new, add, names, authorize, authorize_subresource}`; `Denial {Scheme, Credentials, Origin, MixedContent}` |
| `data` | `process(&Url) -> Result<DataUrl, DataError>`: the Fetch Standard's data: URL processor, a subresource's `DataUrl {mime, body}` with percent-decoding and forgiving-base64 (`forgiving_base64`); `DataError {NotData, NoComma, Base64, TooLarge}`, a body over `MAX_BODY` (16 MiB, §11's decoded resource) refused. Navigating to a data: URL stays refused by `allow`. |

Tests: `//crates/policy:policy_test`, `//crates/policy:unicode_tables_test`, and `//tests/url:url_test` (WPT's
urltestdata.json, toascii.json and IdnaTestV2 cases).

## The `transport` crate

`crates/transport` is `#![total]` and proved: the requests the supervisor sends the network helper, what its replies
mean, and where requests may connect.

| Module | Public interface |
|---|---|
| `exchange` | `Fetch`, `fetch_payload`, `resolve_payload`, `trust_payload`; `response(frame) -> Result<Response, Unbelievable>`, `Response {status, url, headers}`, `failure(frame)`, `chunk_bytes(frame)`, `resolved(frame)`, `address_of`, `address_text`; `Method`, `Destination`, `Header`; `MAX_HEADER_BYTES` (64 KiB), `MAX_BODY_BYTES` (16 MiB) |
| `route` | `route(url) -> Option<Route>` (`Literal` or `Resolve`), `permitted(host, addresses)` (all or none), `header`, `same_name`, `is_redirect`, `redirect_method`, `MAX_REDIRECTS` (10) |
| `base64` | `decode` (canonical, padded), `push` |

Tests: `//crates/transport:transport_test`; the helper itself, `//tests/network:helper_test`.

## The `session` crate

`crates/session` is `#![total]` and proved: the browser state that the supervisor owns (F13).

| Module | Public interface |
|---|---|
| `cookie` | `Jar {new, from_parts, set(url, header, now, context) -> Outcome, header(url, now, context), purge}`, `Cookie`, `Context {http, same_site, top_level, safe_method}`, `Outcome {Stored, Ignored, Full}`, `SameSite`, `parse_date`; `MAX_COOKIES` (300), `MAX_NAME_VALUE` (4096), `MAX_AGE` (400 days) |
| `site` | `suffix_labels`, `is_public_suffix`, `registrable`, `site`, `same_site` over the frozen Public Suffix List (`suffixes.rt`, generated by `tables/generate.py`) |
| `storage` | `Storage {get, set, remove, clear, length, key, area_size, clear_area}`, `Area {Local, Session}`, `Refusal`; `ORIGIN_QUOTA` (5 MiB), `TOTAL_QUOTA` (16 MiB) |
| `history` | `History {push, replace, back, forward, current, scroll}`, `Entry`; `MAX_ENTRIES` (100) |
| `snapshot` | `export(jar, storage) -> Vec<u8>`; `import(document, source, node, allowed, session_size, now) -> Result<(Jar, Storage), Problem>` |

Tests: `//crates/session:session_test`, `//crates/session:suffix_tables_test`; through `flint run`,
`//tests/navigation:transport_test`, `state_test` and `safety_test` (T01, T05, T06).

## The `dom` crate

`crates/dom` is `#![total]` and proved: the DOM Standard's node tree (F04, §6's DOM contract). Nodes live in one
store, `Dom`, and are named by `NodeId`; an id from outside is checked on every use, and one that names no node, or
a released one, gives `Exception::Stale`. Every operation returns its result or the standard's exception
(`HierarchyRequest`, `NotFound`, `InvalidCharacter`, `Namespace`, `NotSupported`, `InvalidState`, `IndexSize`,
`Syntax`, `InUseAttribute`, `WrongDocument`, `NoModificationAllowed`), or `ResourceLimit` past `MAX_LIVE_NODES`
(100,000) or `MAX_DEPTH` (256).

| Module | Public interface |
|---|---|
| `name` | `DomString` (UTF-16 units), `Namespace` and the namespace URLs, name validation (`validate_and_extract`, `is_valid_element_local_name`, ...), ASCII case helpers, `sum_capped` |
| `node` | `Dom {new, live, node, element, create_document, create_element, create_text, create_comment, create_processing_instruction, ...}`, `Node`, `Kind`, `Element`, `Attribute`, `Document`, `Mode` (quirks), `Exception`, the `nodeType` constants, tree navigation (`first_child`, `next_sibling`, `following`, `subtree`, `document_element`, ...) |
| `mutate` | `pre_insert`, `append_child`, `insert`, `remove`, `replace`, `replace_all`, `move_before`, `adopt`, `adopt_node`; `Effect` (inserted, connected, removed, moved, children changed, adopted), which `take_effects` hands the host for its own steps; `children_parsed` |
| `attr` | Attr nodes, made on demand for an element's attributes: `get_attribute_node(_ns)`, `set_attribute_node`, `remove_attribute_node`, `set_attr_value` |
| `content` | attributes (`get_attribute(_ns)`, `set_attribute(_ns)`, `remove_attribute(_ns)`, `toggle_attribute`, `attribute_names`), character data (`replace_data`, `substring_data`, `split_text`), `text_content`, `set_text_content`, `normalize`, `clone_node` |
| `query` | `get_element_by_id`, `elements_by_tag_name(_ns)`, `elements_by_class_name`, element navigation, `contains`, `compare_document_position`, `is_equal_node`, namespace lookups; `query_selector`, `query_selector_all` and `closest` over a `Matcher`, the hook the css crate's selectors implement |
| `tokens` | DOMTokenList (`token_set`, `token_add`, `token_remove`, `token_toggle`, `token_replace`, `token_contains`) and dataset (`dataset`, `dataset_set`, `dataset_delete`, `dataset_name`) |
| `api` | creation methods (`create_element_checked`, `create_element_ns`, `create_attribute(_ns)`, `create_document_type`, `create_html_document`, `create_xml_document`, `import_node`) and the ParentNode and ChildNode methods (`prepend`, `append`, `replace_children`, `before`, `after`, `replace_with`, `remove_self`, `insert_adjacent`, `move_before_method`) |
| `observe` | `Observers {create_observer, observe, disconnect, take_records}`, `Options`, `Record`, `RecordKind`: MutationObserver records, queued by the mutation algorithms |
| `traversal` | NodeIterator (`create_node_iterator`, `traverse_iterator`, live pointer adjustment on removal) and TreeWalker (`walker_parent`, `walker_children`, `walker_siblings`, `walker_previous`, `walker_next`) over a `Filter` |
| `events` | `Event`, `Listeners {add_event_listener, remove_event_listener, ...}`, `dispatch` over a `Host`, which runs listener callbacks: capture, target and bubble phases, `composedPath`, cancellation, passive listeners |
| `pi` | a processing instruction's pseudo-attributes (W3C's xml-stylesheet rules): `pi_get_attribute`, `pi_set_attribute`, `pi_remove_attribute`, `pi_toggle_attribute`, `pi_attribute_names` |

The node kinds are those of §7 (Document, Element, Text, Comment, DocumentType, DocumentFragment) and two more that
the pinned DOM and HTML standards define: ProcessingInstruction, which the HTML parser makes from `<?...>`, and Attr,
made when script asks for an attribute as a node. `move_before` is the pinned standard's moveBefore, which §7 does
not list. `Released` marks a node the host let go of: its id is never reused.

Tests: `//crates/dom:dom_test` (T02's mutation and tree-property tests, and T08's randomized test that the tree stays
acyclic with one owner document per node).

## The `html` crate

`crates/html` is `#![total]` and proved: incremental UTF-8 bytes and EOF become a document tree, with the parser's
actions in order (F03, §6's HTML contract). It builds the tree in a `dom::node::Dom`.

| Module | Public interface |
|---|---|
| `input` | `Input {feed, feed_chars, close, peek, peek_at, advance, available, steps_bound}`, `Next`: the input stream (the Encoding Standard's UTF-8 decoder, a BOM dropped, newlines normalized) and the insertion point (`set_insertion_point_here`, `insert_at_insertion_point`, `save_and_set_insertion_point`, `restore_insertion_point`, `limit_to_insertion_point`) |
| `entities` | the named character references (`COUNT`, `NAMES`, `STARTS`, `FIRST`, `SECOND`), generated by `tables/generate.py` from deps.lock's WPT snapshot |
| `tokenizer` | `Tokenizer {new, next_token, step, set_last_start_tag}`, `Token`, `Tag`, `Attribute`, `Doctype`, `State`; `Stuck`, when the tokenizer outruns `Input::steps_bound` (a defect, reported as `Exception::Corrupt`) |
| `tree` | `TreeBuilder` (the stack of open elements, the list of active formatting elements, the insertion modes' shared algorithms, the adoption agency), `Mode`, `Tok`, `Flow`; `NESTING` (16), the budget of nested "using the rules for" steps |
| `modes` | `TreeBuilder::process`: the tree construction dispatcher, every insertion mode and foreign content (SVG, MathML) |
| `parser` | `Parser {for_document, feed, end, run, run_nested, script_done, can_write, write, is_stopped}`, `Yield {NeedInput, Script, Done}`; `parse_fragment` (the fragment parsing algorithm); `code_points` |
| `markup` | HTML serialization (`serialize_children`, `fragment_serialize`), `inner_html`, `outer_html`, `set_inner_html`, `set_outer_html`, `insert_adjacent_html`, `parse_html_unsafe` |
| `elements` | `Elements {new, process, run_microtasks, selectedness}`: the steps of select, option and selectedcontent that change the tree, run over the DOM's effects |

A host drives a document's parse as navigation does: `feed` the bytes, `end`, then `run` until `Done`. At
`Script(element)` it prepares the script, which may call `write` (document.write) and `run_nested` to parse what was
written at the insertion point, then calls `script_done`. Nesting past `dom::node::MAX_DEPTH` stops the parse with
`ResourceLimit`.

Tests: `//crates/html:html_test` (T01's ordering, document.write, input split at every byte, decoding, fragments,
serialization, template patching and the depth limit), `//crates/html:entity_tables_test`, and
`//tests/html5lib:html5lib_test`, which runs the frozen manifest's data-only html5lib tree-construction cases as WPT's
`resources/test.js` compares them (docs/conformance.md).

## The `css` crate

`crates/css` is `#![total]` and proved: the DOM, its style sheets and the viewport become the computed style of each
element, by a deterministic cascade (F09, §6's CSS contract). It reads the tree of a `dom::node::Dom`. Numbers are
exact fixed-point values in millionths (`text::Num`), since CSSOM serializes at most six decimals; there is no
floating point in the crate.

| Module | Public interface |
|---|---|
| `text` | code-point strings (`Text`), `from_dom`, `to_dom`, `from_utf8`, ASCII case helpers; `Num` (`of_int`, `ratio`, `add`, `mul`, `div`, `write`: CSSOM's number serialization) |
| `token` | `preprocess`, `tokenize`: CSS Syntax 3's tokenizer, every token with the span of the text it came from |
| `parse` | `Stream {new, of_dom, stylesheet, one_rule, at_rule, qualified_rule, declaration, block_contents, declarations, split_commas, text_of, ...}`, `Rule`, `Decl`, `Item`, `Checker`: CSS Syntax 3's consumers on a flat token list with matched brackets |
| `selector` | `parse`, `parse_text` (querySelector's parse), `parse_supported` (`@supports selector()`), `Selectors {serialize, specificities, complex_specificity}`, `Namespaces`, `anb`, `write_ident`, `write_string`: Selectors 4 and CSSOM's selector serialization |
| `matching` | `matches`, `matches_complex`, `ElementState` (hover, active, focus and checkedness, which the host keeps), `Attributes` (state from attributes alone), `DomMatcher` (the DOM's `Matcher` for querySelector, closest and matches) |
| `attr` | `attr()` (CSS Values 5, "Attribute References"): `has_attr` and `all_valid` at parse time (a declaration holding a valid `attr()`, its namespace prefix declared, is parsed once substituted, as one with `var()` is); `Attributes`, an element's attributes as it reads them; `replacement`, what an `attr()` becomes: the attribute as a string (untyped or `raw-string`), a number, a dimension (`<attr-unit>`) or a value of a `type()` syntax, else its fallback or the guaranteed-invalid value |
| `values`, `calc`, `color`, `grammar` | specified values (`Value`, `Cv`, `Unit`) and their serialization; math functions (`calc`, `min`, `max`, `clamp`, `sign`, `abs`) with CSS Values 4's simplification, `infinity`, `-infinity` and `NaN` (an infinite value clamped to 2^25 px, NaN censored to zero) and CSS Values 5's `sibling-index()` and `sibling-count()`; CSS Color 4 and 5 colors (`Color {srgb, resolve}`: every form, `color-mix()` and relative colors among them, a color function whose math functions need the element's units kept as written until `with_units` is given them, a color function that depends on `currentcolor` kept as written until `resolve` is given it; a relative `rgb()`, `hsl()` or `hwb()`, and a mix in `srgb`, `hsl` or `hwb`, resolved to `color(srgb …)`); the shared grammars (positions, images: URLs, `image-set()`, `image()`, `cross-fade()`, `light-dark()`'s image form (its light image, `none` as `image(transparent)`), and linear, radial and conic gradients, repeating or not, with a color interpolation method before or after their geometry; shadows, 2D transforms, easing, grid tracks and lines, font families, box alignment) |
| `space`, `mix` | color spaces: each space's components to and from CIE XYZ in fixed point with 32 fraction bits (`convert`, `to_srgb`, and the `cbrt`, `pow`, `sin_cos` and `atan2` they use); gamut mapping into sRGB (`gamut_map`) by CSS Color 4's Binary Search Gamut Mapping with Local MINDE, the one of its three algorithms Flint uses wherever a color is gamut mapped; color interpolation (`mixable`, `pair`, `between`: missing and powerless components, hue methods, premultiplied mixing), which `color-mix()` and gradients share |
| `animate` | CSS animations and transitions: `ease` (CSS Easing 1's keywords, `cubic-bezier()`, `steps()`), `interpolate` (computed values component by component, discretely otherwise), `sample` (the timing model's phases, iterations and directed progress), `apply` (a style's animations sampled at `Computer::time`, which `Computer::style` does; a keyframe's `!important` declarations ignored and a property an `!important` declaration won left), `animation_events`, `Transition {value_at, events}` |
| `colors`, `ua` | the named colors of CSS Color 4 and the style sheets of the HTML Standard's Rendering section (`SHEET`, `QUIRKS`, `DROP_DOWN`, `HINTS`, `BORDERED`), generated by `tables/generate.py` and `tables/ua.py` from deps.lock's snapshots |
| `ua_svg` | `SHEET`: the rendering rules of SVG 2's user agent style sheet (Appendix A), written by hand: inner `svg` and the other viewport elements clip, never-rendered elements do not display; `REPLACED`: CSS Overflow 4 §3.1's rule that HTML's replaced elements clip their overflow |
| `svg` | SVG's attribute syntax that css and the crates over it share, in fixed point: `number`, `separator`, `transform_list` (SVG 2 §8.5), and the `Affine` it gives (`IDENTITY`, `multiply`) |
| `props`, `shorthand` | the 195 longhands (`PROPS`, `lookup`, `prop`, `initial`, `parse_longhand`, given the style sheet's namespace prefixes, which an `attr()` name may use, `physical` for the logical properties), the legacy aliases CSS requires (`ALIASES`, `unalias`: `word-wrap`, `grid-row-gap`, `grid-column-gap`, `grid-gap`) and the shorthands (`SHORTHANDS`, `expand`, `serialize`); `Specified` (a CSS-wide keyword, a value, or the text of a value with `var()` and the namespace prefixes it was declared with) |
| `decl` | `Block {parse, parse_text, set_property, get_property_value, get_property_priority, remove_property, length, item, css_text, set_css_text}`: CSSOM's declaration blocks; `parse` takes the namespace prefixes of the style sheet the block is in, and a style attribute's or CSSOM's block has none |
| `sheet` | `Sheet {parse, parse_dom, insert_rule, delete_rule, css_text, selector_text, set_selector_text, list}`, `Rule` (style, @import, @media, @supports, @layer, @namespace, @font-face, @keyframes), `List`, `Origin` |
| `media`, `supports`, `fontface` | `MediaList {parse, matches, serialize, items}` with `Env` (viewport, color scheme); `condition`, `supports_property`, `supports_condition` (`@supports` and `CSS.supports`); @font-face descriptors |
| `cascade` | `Styles {new, add_sheet, collect, cascade}`, `Collected`, `Element`, `Cascaded` (with which longhands an `!important` declaration won, which animations leave); `compute_customs` and `substitute` (custom properties and `var()`) |
| `computed` | `compute`, `Style`, `initial_style`; `resolved` and `resolved_by_name` (getComputedStyle's values) with `Used`, the used values layout supplies; `FontMetrics` (the x-height and "0" advance of an element's first available font, `FontQuery`, which `ex` and `ch` resolve against; layout's `text::CssMetrics` gives them from the fonts) and `NoFontMetrics` (half an em, as CSS Values 4 allows when there are no fonts) |
| `hints` | `hints`: the presentational hints the HTML Standard states in prose; `integer`, `non_negative_integer`, `dimension`, `legacy_color`, `legacy_font_size` |
| `document` | `Computer {new, style, pseudo_style, get_computed_style, invalidate, time}`, `style_element_sheets` (of the HTML and SVG `style` elements `has_style_sheet` says have one): a document's sheets and its elements' computed styles at its time (seconds, its animations sampled then), each method given the `FontMetrics` to measure `ex` and `ch` with |

The longhands are those F10's layout and F11's rendering use, with the counter properties (`counter-reset`,
`counter-increment`, `counter-set`, read with `counter()` and `counters()` in `content`) and the individual 2D
transform properties (`translate`, `rotate`, `scale`); a declaration of any other property is unsupported, so
invalid and ignored (§9 F11). The selectors are F09's, with `:scope`, `:enabled`, `:active`, `:link`, `:any-link`,
`:visited` (which never matches: every link is unvisited, the privacy Selectors 4 #link requires) and `::before` and `::after`; any other pseudo-class or pseudo-element makes a
selector invalid. Media queries evaluate `width`, `height`, `orientation` and `prefers-color-scheme` against the
configured viewport and the light color scheme; any other feature is unknown, so false.

A host builds a `Computer` for a document, adds the sheets of `<link>` elements and `@import` rules it loads
(`styles.add_sheet`), and calls `invalidate` when the DOM, a sheet, the element state or the viewport changes. The
resolved values of `width`, `height`, the margins, paddings and insets are their used values for a rendered element,
which layout gives through `Used`; without layout they are the computed values. Every walk is bounded: selector
and calc nesting at 32, @import at 16, selector matching by a budget of 4,096 steps, and var() substitution at 32
levels and a million code points.

Tests: `//crates/css:css_test` (T04's selector and cascade tests: matching of every F09 selector and its case rules,
specificity, the cascade's order through importance, the style attribute, layers, specificity and order, the revert
keywords, inheritance, custom properties, media queries, computed values, shorthand serialization, and invalid CSS
ignored), `//crates/css:color_tables_test`, `//crates/css:ua_sheet_test`, and `//tests/wpt_css:wpt_css_test`, which
runs the frozen CSS manifest's css-values pages as WPT's parsing and computed-value helpers check them
(docs/conformance.md).

## The JavaScript engine's crates

The engine of F05 is a set of crates under `crates/js`, each `#![total]` and proved. Source text flows through them
in this order: `js_lexer` and `js_parser` make a syntax tree with the grammar's early errors; `js_compiler` analyses
its scopes, applies the early errors that need them, and emits a `js_bytecode::Unit`; the `js` crate runs units.
The leaf crates never call user code: `js_number` (digits to doubles), `js_unicode` (identifier properties),
`js_regexp`, `js_math`, `js_bigint` (BigInt arithmetic and Number formatting), `js_string` (case mapping and
normalization) and `js_date`. Unicode data is UCD 17.0.0 (docs/trust-register.md says why).

| Crate | Public interface |
|---|---|
| `js_parser` | `parse(source, Goals) -> Parsed` (a flat `ast::Ast`, its root, and the lexer's UTF-16 units and digits) or a `SyntaxError` naming where and why; `parse_dynamic_function` for CreateDynamicFunction; `MAX_DEPTH`, the nesting budget |
| `js_compiler` | `compile(source, ast, root, units, digits, Goal, strict) -> Unit` or a `CompileError` (`Redeclaration`, `UndeclaredExport`, `TooDeep`, `Limit`), for a Script, Module, eval or dynamic function |
| `js_bytecode` | `Unit` (codes, strings, BigInt and RegExp literals, templates, scopes, a script's `Declarations`, a module's `Module` record) and `Op`, each op's stack effect documented with it |
| `js_regexp` | `parse_flags`, `compile(pattern, Flags) -> Program`, `execute(program, input, start, &mut steps) -> Outcome` |
| `js_math` | the Math functions on double bits, typed array float conversions, `sum_precise`, `Random` |
| `js` | `Agent<C: Clock>`, made by `Agent::new(clock)`, whose realm is 0; `create_realm() -> realm` and `enter_realm(realm) -> realm before`, for code to run in another realm; the trait `Clock` (`now() -> Option<i64>`, milliseconds since the epoch), which Date.now, `new Date()` and `Date()` read at each call (§21.4.3.1, F06), a clock that cannot be read stopping the task with `Defect`: the host gives a real clock (the Test262 runner's `RealClock`, from `SystemTime::checked_now`), a unit test a `FixedClock`, so the crate itself stays confined; `install_test262_host()` (Test262's `print` and `$262`, for a Test262 runner only) and `take_printed()`; `parse_script(source) -> unit` and `evaluate_script(unit)`; `parse_module(source) -> module`, `default_export_module(value)` (a JSON module's record), `run_module(module) -> promise`; `take_requests() -> Vec<LoadRequest>` and `finish_load(id, module or error)`; `run_jobs()`. Each fails with an `Abrupt`: `Throw(value)`, or the limits `Fuel`, `Heap` and `Defect` |

### Implementation-defined behaviour

`Date.parse`, and `new Date(string)`, accept the Date Time String Format (§21.4.1.32) in all its forms and the forms
that `Date.prototype.toString`, `toDateString` and `toUTCString` give, which ECMA-262 2026 §21.4.3.2 requires to read
back; any other string is NaN. §21.4.3.2 lets an implementation fall back to heuristics or formats of its own, and
Flint has none, so that a time value never depends on guessing. Local time is UTC.

### Modules

The host loads modules and keeps the module map; the agent keeps the module records and runs ECMA-262's loading,
linking and evaluation (§16.2.1). Each module the agent needs, for a module's imports or for `import()`, becomes a
`LoadRequest`: its id, its referrer (`Script(unit)`, `Module(module)` or `Realm`) and the request's specifier and
import attributes, sorted by key. The host takes the requests with `take_requests` and answers each, when it has the
module, with `finish_load`: a module it parsed with `parse_module`, the same one for the same specifier and attributes
from the same referrer, or the error to reject the import with (a TypeError for one it cannot fetch, the SyntaxError
of `parse_module`). The only import attribute key the agent accepts is `type`; any other fails the import before the
host is asked. `run_module` loads, links and evaluates a module the host parsed and gives a promise that settles once
it is evaluated: the host then answers requests and runs jobs until it is settled. `import.meta` is an object with no
properties.

### Limits

Each task runs within docs/specification.md §11's limits, which the `js` crate's agent enforces. A task is one call
of an entry point of the agent that runs code: `evaluate_script` (a script and the jobs it queues), `run_jobs` (a
microtask checkpoint, the jobs that loads and timers queued), `finish_load` (a module the host loaded, and the
loading it continues) or `run_module`; each starts with the whole fuel.

| Limit | Value | When it is reached |
|---|---|---|
| Fuel | 10,000,000 steps per task | the task stops; no `catch` sees it |
| Stack | 1,024 function activations at once | a RangeError, which code can catch |
| Heap | 128 MiB of JavaScript heap, live or not yet collected | the task stops; no `catch` sees it. The 128 MiB is the cap whatever the collector does: it reserves 16 MiB of it, collecting at the latest once the heap passes 112 MiB, and a task that starts above 112 MiB collects first |

A fuel step is charged for each call or construct, each backward jump of the bytecode (one per loop iteration), and
each unit of a builtin's or the regexp matcher's work (an element visited, 64 code units of text scanned or written,
64 matcher instructions). Compiling a pattern is work on its text, paid by the 64 code units, and the attempt
RegExpBuiltinExec makes at each start position is one matcher instruction. The ops between two of these are not
charged: there are at most as many as the code has, since only a backward jump or a call can run an op again. Every
unbounded computation therefore pays for each round it makes, which is what the budget bounds, while a loop of a
million short iterations costs a million steps rather than ten million. Charging one step per op would bound the
same computations but spend the budget on straight-line code; Test262's generated property-escape tests loop over
every code point in script and fit only with the first accounting. Text is charged by the 64 code units for the same
reason: work on text is still paid in proportion to its length, but a call on a short string costs its call's step,
and Test262's URI tests, which decode every four-byte UTF-8 sequence one call at a time, fit. The matcher is charged
by the 64 instructions for the same reason: a match pays in proportion to the instructions it runs, backtracking
included, and Test262's property-escape and character-class-escape tests, which match patterns against every code
point, fit. §11's wall-clock deadline stays authoritative over the fuel.

## The `layout` crate

`crates/layout` is `#![total]` and proved: the DOM, its computed styles and the fonts become a box tree and its
geometry (F10, §6's layout contract). Coordinates are integers in layout units, 1/64 of a CSS pixel (a device pixel
at the profile's device pixel ratio of 1), and every coordinate layout makes is clamped to ±2^28 units
(`geom::LIMIT`), so its arithmetic never overflows.

| Module | Public interface |
|---|---|
| `tree` | `build` (the DOM and a `css::document::Computer`, with the fonts' metrics through `text::CssMetrics`, become a `Tree` of `LayoutBox`es: elements, text, line breaks, `::before`, `::after` and list markers, with CSS 2 §9.2's anonymous block boxes and CSS 2 §17.2.1's anonymous table objects); `Tree {get, children_of, parent_of, replaced_of, spans_of, display, is_inline_level, is_out_of_flow, inline_ancestors}` (`inline_ancestors`: the inline boxes a block was split out of, CSS 2 §9.2.1.1); `Images`, the natural sizes of the images the host loaded (an `img`'s and each background layer's `url()`); `Tree::svgs`, the scenes of the outer `svg` elements, which `Replaced::svg` names |
| `style` | `BoxStyle::of`: the computed values layout and paint read, typed (lengths, percentages and calc() as `Len`, display, position, floats, borders, fonts, white space, vertical-align, counters, aspect-ratio, outline, opacity, z-index; box alignment, flex, grid, transforms and text-overflow through the modules below; and `decor`) |
| `decor` | `Decor {of, none, load, square}`: what paint alone reads of a style: the background layers (image, position, size, repeat, origin, clip, attachment, and the image the host loaded for a `url()`, an `image-set()` standing for the option a 1 dppx display shows, an `image()` for its URL or its color, mirrored by its `ltr`/`rtl` tag), the corner radii, the box shadows, `object-fit` and `object-position`, and the border image (`BorderImage`: its image, slices, widths, outsets and repeat); `content_image`, the image a `content` of one image replaces an element's content with; `marker_image`, what a list item's `list-style-image` makes its marker (`MarkerImage`: none, an image of natural size, an image without one drawn as a 1em square's layer, or one that failed, which leaves the marker to `list-style-type`) |
| `svg` | an outer `svg` element's natural size (`natural`: its `width` and `height` attributes where they are absolute lengths, none where absent or a percentage, and its ratio from its `viewBox`, else from both natural sizes) and its `Scene`: its shapes and paths with their computed fill and stroke, the gradients and patterns those name (`Server`, and `Pattern`s numbered so that a pattern's content names only smaller numbers), taken along their `href` chains (SVG text, outside F11, is not drawn), inside the viewports, transform properties and opacity groups of the elements around them, lengths that depend on a viewport left for paint to resolve |
| `block` | `layout(tree, fonts, width, height)`: the whole page in a viewport; block widths and heights (CSS 2 §10), margin collapsing (§8.3.1), floats and clearance (§9.5), relative and absolute positioning (§9.4.3, §10.3.7, §10.6.4), a transformed ancestor as the containing block of absolute and fixed descendants (CSS Transforms 1 §2), replaced elements' sizes (§10.3.2, §10.6.2, with §10.4's table of min and max sizes for a ratio), aspect-ratio and `stretch` (CSS Sizing 4), percentage heights definite against the containing block a box's sizing began with (an absolutely positioned box's padding box, or what its insets leave), and the quirks-mode line height and percentage height quirks; `Ctx::root_box(id, cb, x, y, width, depth)` lays out a formatting context root with its style's height, and `Ctx::root_box_imposed(id, cb, x, y, width, h, kind, depth)` with a content height its container imposes, for the `Imposed` `kind`: a percentage basis only (a table cell's second pass), a definite used height (an absolutely positioned box between two insets, a definite flexed or stretched size), a flexed height that is not definite (CSS Flexbox 1 §9.8), or its content's height whatever its style says (a flex item's content size); `Ctx::defer_positioned_aligned` gives an absolutely positioned child of a flex or grid container its aligned static position (`StaticAlign`) |
| `align` | box alignment (CSS Box Alignment 3): `AlignStyle` (the six alignment properties, flow-start and flow-end as flex-start and flex-end compute to, and the gaps) and `distribute`, content distribution of free space |
| `flex` | flex layout (CSS Flexbox 1 §9): `FlexStyle`; `layout`, the items' flex base sizes, automatic minimum sizes, lines, flexible lengths, cross sizes, stretching, baselines and alignment, and the static positions of absolutely positioned children; `intrinsic`; `sort_by_order`, order-modified document order |
| `grid` | grid layout (CSS Grid 1): `GridStyle` (track lists with line names and repeat(), areas, auto tracks and flow, line placement); `layout`, the explicit grid, line, name and span placement, auto-placement (sparse and dense), the track sizing algorithm (§11) for fixed, intrinsic, fit-content and flexible tracks, collapsed auto-fit tracks, content and self alignment and auto margins; `intrinsic`; `GridFrame`, the lines and track edges `layout` records on `Ctx` for each grid container, and `descendant_area`, the grid area an absolutely positioned descendant's grid-placement properties give it in the grid container that is its containing block (CSS Grid 2 §9.1) |
| `matrix` | two-dimensional transforms: `TransformStyle` (`transform`, `translate`, `rotate`, `scale`, `transform-origin`) and `matrix(style, border_box)`, a box's transform in page coordinates, about an origin found from the box on whole device pixels, as a fixed-point affine `Matrix` whose translation is held in 1/16384 px, and `in_viewport(style, w, h)`, an SVG element's in user units (`apply`, `apply_scaled`, `bounds`, `inverse`, `then_after`), sines and cosines exact at quarter turns |
| `sticky` | `apply`: sticky positioning with every scroll container at its initial scroll position (CSS Positioned Layout 3 §3.4), once the document is laid out |
| `scroll` | `is_scroll_container`: whether a box's `overflow` makes it a scroll container (CSS Overflow 3 §3.1). Flint's scrollbars are overlay scrollbars (CSS Overflow 3 §5.2, which leaves the kind to the user agent): a scroll container keeps no scrollbar gutter, and captures draw no scrollbar; the viewport takes the root's or the body's overflow in the box tree's construction (`tree`) |
| `ellipsis` | `TextOverflow`, and `apply`: `text-overflow`'s ellipsis and string markers on the lines that overflow a block container that clips (CSS Overflow 4 §5.1), the characters and atomic inlines they would cover hidden |
| `inline` | white space processing (CSS Text 3 §4), shaping in runs of one face, line breaking at UAX #14's opportunities, text-align and justification, UAX #9's reordering of each line (L2), half-leading and vertical-align (CSS 2 §10.8) |
| `table` | table layout (CSS 2 §17): `visual_order`, a table's parts in the order they are laid out and painted, the first header group first and the first footer group last; the grid with row and column spans, automatic and fixed column widths (CSS Tables 3's distribution: the four sizing-guesses with intrinsic percentage widths and constrained columns, and fixed mode's percentages of the assignable width), row heights, captions in the wrapper box, and the separated and collapsing border models |
| `intrinsic` | min-content and max-content widths (CSS Sizing 3 §5), a replaced element's by §5.1: its natural width, or what its min and max heights give through its ratio, or with a ratio and no natural size zero and a length min size's width or the initial containing block's |
| `lists` | list marker and counter text: `counter_text` for CSS Counter Styles 3's `decimal`, `decimal-leading-zero`, `lower-alpha`, `upper-alpha`, `lower-latin`, `upper-latin`, `lower-roman` and `upper-roman`, and the `disc`, `circle`, `square` and `disclosure-open`/`-closed` bullets |
| `frag` | `Layout`: by box, its `Geometry` (border box, margins, borders, paddings, inline fragments, baselines, overflow rectangle, whether it clips its content to its border box), its line boxes, and the page's text runs and collapsed borders |
| `text` | `Fonts`: face selection, metrics, shaping, glyph masks, UAX #14 line breaks and UAX #9 levels, which `font::helper::Helper` implements over the codec and font helper; sizes and positions in 1/64 px. `CssMetrics` gives css the x-height and "0" advance of an element's font for `ex` and `ch` |
| `geom` | layout units, `Rect`, `Pixels`, snapping, and the saturating `add`, `sub`, `scale`, `muldiv` and `wide` all layout arithmetic goes through |

Where CSS Text 3 §4.1.3 leaves the segment break transformation to the user agent ("The rules for this operation
are UA-defined in this level"), `inline` takes the CSS Working Group's draft rules, which the frozen specification
keeps in a comment, as Flint's choice: a collapsible segment break is removed when the character before or after it
is a zero width space (U+200B); or when both are in the draft's space-discarding character set (its Appendix F
blocks); or when both are of East Asian Width F, W or H, an Emoji counting as A, and neither is Hangul; or, in text
whose content language is Chinese, Japanese or Yi, when one is punctuation or a symbol of width A and the other of
width F, W or H and not Hangul. Otherwise it becomes a space. The tables are `crates/layout/src/casing.rt`'s.

Where CSS Text 3 leaves the prioritization of soft wrap opportunities to the user agent ("CSS does not define
prioritization of soft wrap opportunities"), `inline` gives none: a line breaks at the last soft wrap opportunity
whose content, with what hangs at its end hanging, fits.

Where CSS Text 3 §7.3 leaves `text-justify: auto`'s method to the user agent, `inline` expands a justified line at
its word separators and between a CJK unit (East Asian Width F, W or H, but Hangul) and the unit beside it, as the
specification's example of a universal compromise does; it expands at none before the line's last preserved tab, so
that tab stops still line up (§6.1).

Where UAX #24 leaves to the implementation how text of the Common and Inherited scripts is resolved for shaping,
`inline` shapes each run in one resolved script, one for each extended grapheme cluster so that a base and its
marks are shaped together: the Script of the cluster's first code point of a real script; for a cluster of Common,
Inherited and unassigned code points alone, the script of the text before it when all their Script_Extensions
allow that script (or are their Script alone), else the first of their Script_Extensions; and text before the
paragraph's first cluster with a script takes that script. A marked no-break space of Arabic text is so shaped as Arabic. The tables are
`crates/layout/src/casing.rt`'s, from ScriptExtensions.txt and PropertyValueAliases.txt.

Where CSS 2 §10.6.1 leaves an inline box's content area to the user agent (its height "should be based on the font,
but this specification does not specify how"), `inline` takes its first available font's (CSS Fonts 4 §5.2) ascent
above the baseline and descent below it; its background and borders are drawn around that. With `line-height:
normal`, the line's height also encloses the ascent and descent of the faces its fallback glyphs come from (CSS
Inline 3 §4.1).

A host builds the tree with `tree::build`, then lays it out with `block::layout` and gives `css::computed::Used` the
geometry it asks for. Every walk is bounded: the box tree at depth 512 (`tree::MAX_DEPTH`) and 1,048,576 boxes, a
table at 1,000 columns and 65,535 rows. Layout reaches boxes, geometry and per-character text data only through
checked lookups, and the proofs (`crates/layout/proofs/Invariants`) give every loop its measure and every
recursion a size that falls with depth.

Tests: `//crates/layout:layout_test` (block widths and auto margins, margin collapsing, line breaking, floats,
inline blocks, positioning, tables, counters, clearance, aspect-ratio, quirks, flex and grid layout, sticky
positioning and text-overflow, laid out with Ahem's metrics), `//tests/wpt_render:wpt_flow_test` and
`//tests/wpt_render:wpt_layout_test`, which render the frozen manifests' flow and layout reftests and
compare their pixels (docs/conformance.md), and `//tests/goldens:golden_test` (below).

## The `paint` crate

`crates/paint` is `#![total]` and proved: a laid-out page becomes a display list, and a display list becomes
premultiplied RGBA8 pixels (F11, §6's paint contract). No floating point is used; colors composite as 8-bit
premultiplied source-over, exact to the byte.

| Module | Public interface |
|---|---|
| `build` | `display_list(tree, layout, fonts, images)`: the display list in CSS 2 Appendix E's painting order (stacking contexts by z-index, block backgrounds and borders, floats, inline content line by line and element by element in tree order, flex and grid items painted atomically in order-modified document order and stacking with a z-index, positioned descendants, outlines), with overflow clips and opacity layers, transforms, replaced elements' images and SVG scenes, and the canvas color (CSS Backgrounds 3 §2.11.2); `images` are the decoded images the tree's image numbers name |
| `display` | `DisplayList {new, rect, path, fill, masked_fill, image, mask, push_clip, pop_clip, push_layer, push_path_clip, pop_layer, push_transform, pop_transform, mark, split_from}`, `Item`; `Transforms {new, current, inverse, depth, push, pop, map_point, map_rect}`, the transforms in force while a list renders, which every drawing item maps its geometry through; `render(list, target, scroll_x, scroll_y)`, which fails with `RenderError` on a malformed list (an unmatched pop, a missing path, mask or shader), nesting over 256, or layers over a surface's pixel limit. `push_path_clip` is a layer shown only where a path covers it, a rounded clip. Under a transform a rectangle snaps to device pixels before it is mapped, and one that stays axis-aligned maps exactly, others fill as antialiased quadrilaterals; paths map their points, glyph masks and shaders (a shaded fill's, a text-clipped background's) sample through the inverse, and clips and layers take their mapped bounds |
| `background` | a box's background color and image layers (CSS Backgrounds 3 §3: positioned, sized, repeated, clipped to their box areas, or through `Masks`, coverage masks that `build` gives: the text, what the border paints (`border-area`, its widths and styles drawn offscreen), and their union), the canvas's layers taken from the root or the body (`canvas`), its corner radii (`radii`, scaled where they overlap, `inner` and `outer` edges), its outer and inset box shadows (blurred by three box blurs, their radii outset-adjusted, and for a fragment of a box broken across lines sliced at its break edges, `sliced`), rounded borders (`ring_side`), and a replaced element's image by `object-fit` and `object-position`, cut to the content box along the axes its overflow clips |
| `gradient` | `gradient(image, w, h, current)`: a linear, radial or conic gradient value in a tile, its stops placed (CSS Images 4 §3.5.3) and interpolated in its color space, with its hue method and its hints, by stops added in premultiplied sRGB |
| `border_image` | `paint`: a box's border image in place of its border styles (CSS Backgrounds 3 §6): sliced in nine, the edges and middle stretched, repeated, rounded or spaced, drawn over the border image area |
| `shade` | `Shader` (a `Gradient` or an `Image` in a `Tile` that repeats or not, by each axis, showing the whole source or a `Crop` of it) and `Paint` (a solid color, a shader, seen through the inverse of the transform that draws it if any, or an image through an affine map), which a fill takes pixel by pixel, working out a shader that `varies` along one axis alone (a linear gradient along x or along y, and seen through no transform) once a column or once a row where it `shows_row` or `shows_column`; `Shader::at_point`, a shader's color at a point of its coordinates; a gradient's segment interpolated in a space other than sRGB, or bent by a hint, is a `Curve` evaluated in that space at each pixel's own position |
| `stroke` | polylines: curves flattened within 1/1024 px by their bend and arcs by their sagitta, `dashes`, and `stroke`: each subpath the union of pieces wound alike, filled by the nonzero rule: a rectangle along each segment through its ends on the centerline, a miter, round or bevel join on the outside of each turn, and a round or square cap at each open end; pieces that meet share their edges point for point; points through a transform round to the nearest layout unit |
| `svg` | `paint(list, scene, content)`: an SVG scene in its `svg` element's content box: viewports by `viewBox` and `preserveAspectRatio`, transforms, opacity groups, each shape filled by its rule and stroked, with a color, a gradient or a pattern, whose tile is drawn offscreen at its device size and repeated |
| `canvas` | `Canvas`: Canvas 2D drawing onto a bitmap: `fill_rect`, `stroke_rect`, `clear_rect`, paths (`move_to`, `line_to`, curves, `arc`, `ellipse`, `rect`), `fill`, `stroke`, `clip`, `draw_image`, `get_image_data`, `put_image_data`, `save` and `restore`, transforms, global alpha and line styles |
| `surface` | `Surface {new, width, height, data, bounds, get, set, blend, fill, clear, mask, composite}`: a width × height premultiplied RGBA8 buffer, each side 1 to 16,384 pixels and at most 16,777,216 pixels |
| `path` | `Path {new, move_to, line_to, move_to_fine, line_to_fine, quad_to, cubic_to, cubic_to_fine, close, rect, rounded_rect, append, translated, transformed, bounds, fill, fill_paint}`: polygons in fine units (`Fine`, 1/16384 px, 256 to a layout unit; `fine` takes a layout point there), curves flattened within 1/1024 px of the curve, a rounded rectangle's corners as four cubics each; filled by the nonzero or even-odd rule with each pixel's exact covered area (each row cut into slabs at edge ends and crossings, the inside stretches integrated as trapezoids), rounded to 8 bits, a half up; `coverage`, a path's 8-bit coverage of an area; `transformed`, the path mapped through a transform's `Matrix` in fine units, its horizontal edges, which a fill skips, kept for it |
| `color` | `Rgba` (`straight`, `scale`, `unpremultiplied`), `over`, `mul255`, `of_css`: 8-bit premultiplied colors; every product of two 8-bit values is divided by 255 rounded to nearest, a half up, and an alpha, opacity or coverage becomes 8-bit (`round(255·v)`, a half up) before it multiplies, so a group at opacity 0.5 (alpha 128) of green over yellow composites to red 127 |

Borders draw as trapezoids meeting on the corner diagonals, with the solid, double, groove, ridge, inset, outset,
dashed and dotted styles, and around rounded corners as the ring between the border and padding edges, cut into
each side's wedge; text draws as the glyph masks `Fonts` gives, each on its baseline rounded to a whole
pixel, which its mask is grid-fitted to vertically, and across at its pen's position, its mask made for the pen's
fraction of a pixel; with its underline, overline and line-through. Every pixel a surface holds is read and written through one checked index,
whose contract is that the four bytes it names lie inside the buffer, so no raster operation writes outside the
surface it is given (T08).

Tests: `//crates/paint:paint_test` (surfaces and their limits, compositing, snapping, path coverage and fill rules,
clips, layers, masks, malformed lists, whole pages painted end to end, flex items and transforms),
`//tests/wpt_render:wpt_flow_test` and `wpt_paint_test`, and the goldens.

## The goldens

`tests/goldens` holds T04's independent expected rectangles and golden PNGs, each folder a kind of case:
`flow/` pages for tables, stacking, flex and grid containers and overflow, `text/` pages for letter-spacing,
alignment, justification, text-transform, word-spacing and bidi reordering, set in Ahem, whose glyphs are boxes,
`svg/` pages of SVG, and `canvas/` Canvas 2D scripts. Each flow and text page holds, in a comment, the working from the frozen standards that places each of its
boxes, and `NAME.rects` the rectangles that working gives, in painting order, each a flat opaque color.
`generate.py`, a reference writer that shares no code with crates/paint, draws `NAME.png`: a flow or text page's from
its rectangles, an SVG page or canvas script with its reference rasterizer (exact area coverage, 8-bit compositing
rounded to nearest, docs/conformance.md); a developer
runs it when a case is added or changed. `//tests/goldens:golden_test` renders each page through the WPT runner at
its golden's size, and draws each canvas script with `//tests/goldens:canvas_golden`, and holds them to §14's
tolerances: an interior pixel (a flat 3×3 neighbourhood in the golden) exact, an edge pixel within 16 in each
channel, and at most 2% of the pixels different. Since every flow box has a color of its own, a box out of place
by a pixel fails, which holds §14's ±1 CSS px geometry. `//tests/goldens:goldens_current` fails unless every PNG is
what `generate.py` draws.

## The `font` crate

`crates/font` gives layout and paint their fonts and text (F10, F11): `layout::text::Fonts` over the codec and font
helper, and UAX #14's line-break opportunities. It is a proved build, so a proved crate can depend on it: no function
of it panics, whatever the helper answers, and every function ends but those that wait for the helper, whose reads
and writes may block. A caller of those is `#[unconfined]` and not `#[total]`.

| Module | Public interface |
|---|---|
| `helper` | `Helper {new(jobs, replies), install_face, add_face, alias_face, end_page, failure}`, which implements `layout::text::Fonts` over the codec helper's descriptors: CSS Fonts 4's face matching over the bundled faces (fontIds 0 to 9: sans-serif, serif and monospace, regular and bold, italic but for monospace), installed faces and a page's @font-face faces, with fallback through the bundled families for a character the chosen face lacks; metrics, shaping, glyph masks and bidi levels from the helper's jobs, each checked by `wire::ipc`'s codec channel. Layout's `Fonts` has no failure of its own: a helper that breaks the protocol or fails a job leaves every later answer empty and `failure` saying why, which the host checks before it uses a page |
| `linebreak` | `opportunities(text, uax14, word_break)`: `NONE`, `ALLOWED` or `MANDATORY` before each code point, by UAX #14's rules LB2 to LB31, one for each code point and `NONE` before the first, as its contract says; `word_break` gives each code point's `word-break`; `uax14` resolves CJ and SA as UAX #14 does, and its absence as CSS Text 3's `line-break: normal` does, with a soft wrap opportunity before and after U+FFFC, which stands for an atomic inline, beside any character but those of class GL, WJ and ZWJ other than U+00A0 |
| `unicode` | Unicode 18.0.0's line breaking classes and the East_Asian_Width, General_Category and Extended_Pictographic flags that UAX #14 asks, generated by `tables/generate.py` from deps.lock's files |

The host gives the helper's descriptors: the WPT runner (`tests/wpt_render`) starts the codec helper itself and
passes its pipes as descriptors 3 and 4, with Ahem installed as WPT requires of a browser under test.

Tests: `//crates/font:font_test` (face matching's ranks), `//tests/font:client_test` (selection, metrics, shaping, masks, levels and breaks against Ahem's design),
`//tests/linebreak:linebreak_test` (every case of Unicode 18.0.0's LineBreakTest.txt),
`//crates/font:unicode_tables_test`, and `//tests/wpt_render:wpt_text_test`, the text gate.
