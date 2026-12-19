# Process model and wire interfaces

Reference for Flint's interfaces: the processes and how they start, the
protocols between them, and the `wire` crate that every other crate uses to read and write them. The schemas in
`schemas/` are the normative form of each message; this page says where each is produced and checked.

## Processes

| Executable | Language | Runs as | Started by |
|---|---|---|---|
| `flint` | C (`native/launcher`) | the operator's process | the operator |
| `libexec/flint-supervisor` | proved Rattle (`crates/supervisor`) | child of `flint`, sandboxed | `flint`, at once |
| `libexec/flint-worker` | proved Rattle (`crates/worker`) | child of `flint`, isolated | `flint`, when the supervisor asks |

`flint` finds the other two beside it (`runtime/package.bzl` assembles that layout). It passes the supervisor its
own arguments, standard input, output and error, an empty environment, and:

| Descriptor | What it is |
|---|---|
| 3 | the launcher's replies (frames), which the supervisor reads |
| 4 | the supervisor's control requests (frames), which the launcher reads |
| 5 | the launcher's private folder: a tmpfs reachable through no path, holding the children's FIFOs |

A worker gets its input FIFO as descriptor 0, its output FIFO as 1, `/dev/null` as 2, and nothing else.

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
`navigate`, `importState` and `exportState` answer `UNSUPPORTED` until the network broker and session store
are part of the build.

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

A worker may send `reply`, `chunk` and `fatal` (`ipc::Role::Worker`). Later parts add roles and kinds to
`Role::may_send` and payload checks to `Channel::receive`; nothing else accepts a frame.

### Launcher control

The supervisor writes, and the launcher accepts only, these exact canonical frames on descriptor 4; anything else
ends the run with status 4.

| Request payload | The launcher |
|---|---|
| `{"op":"spawn","role":"worker"}` | makes `w<generation>.in` and `.out` in the private folder and starts an isolated worker on them |
| `{"op":"attached"}` | after the supervisor has opened both FIFOs: closes its own ends and removes their names |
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
