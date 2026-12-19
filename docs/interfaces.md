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

`flint` finds the others beside it, and its data in `resources/` (`runtime/package.bzl` assembles that layout). It
passes the supervisor its own arguments, standard input, output and error, an empty environment, and:

| Descriptor | What it is |
|---|---|
| 3 | the launcher's replies (frames), which the supervisor reads |
| 4 | the supervisor's control requests (frames), which the launcher reads |
| 5 | the launcher's private folder: a tmpfs reachable through no path, holding the children's FIFOs |
| 6 | the packaged CA bundle (`resources/ca-bundle.pem`, deps.lock's `ca-bundle`), read only if the configuration names no `caBundle` |

A worker or the network helper gets its input FIFO as descriptor 0, its output FIFO as 1, `/dev/null` as 2, and
nothing else.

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
| `{"op":"spawn","role":"worker"}` or `"network"` | makes `w<generation>.in` and `.out` in the private folder and starts an isolated worker, or the network helper, on them |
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
| `ipc` | `parse(body) -> Result<Frame, Violation>`; `Channel {request, receive, open_requests}`; `Role`; `FrameKind`; `Event`; `control`, `launcher_reply`; `base64_length`; the budgets |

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
