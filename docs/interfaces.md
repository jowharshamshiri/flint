# Process model and wire interfaces

Reference for Flint's interfaces: the processes and how they start, the protocols between them, the `flint_wire` crate that
every other crate uses to read and write them, and the network broker and browser state of `flint_policy`, `flint_transport` and
`flint_session`. The schemas in `schemas/` are the normative form of each message; this page says where each is produced and
checked.

## Processes

| Executable | Language | Runs as | Started by |
|---|---|---|---|
| `flint` | C (`crates/flint/native/launcher`) | the operator's process | the operator |
| `flint_supervisor` | [proved](trust-register.md#what-proved-means) Rattle (`crates/flint/src/bin/flint_supervisor`), as rack builds it | child of `flint`, sandboxed | `flint`, at once |
| `flint_network` | C over libcurl (`crates/flint/native/network`) | child of `flint`, isolated, on the host's network | `flint`, when the supervisor asks (at start) |
| `flint_worker` | [proved](trust-register.md#what-proved-means) Rattle (`crates/flint/src/bin/flint_worker`) | child of `flint`, isolated | `flint`, when the supervisor asks (at start, and for each document) |
| `flint_codec` | C over libpng, libjpeg-turbo, Little CMS, FreeType, HarfBuzz, FriBidi and woff2 (`crates/flint/native/codec`) | child of `flint`, isolated, with no network and only the bundled fonts | `flint`, when the supervisor asks |

The five lie side by side in one folder. `flint` finds the others beside it, and its data in `resources/` there: the CA bundle, the
languages and time zones (`intl.dat`) and the bundled fonts in `resources/fonts`, as `crates/flint/resources/` has them (`runtime/package.bzl` assembles that layout). It
passes the supervisor its own arguments, standard input, output and error, an empty environment, and:

| Descriptor | What it is |
|---|---|
| 3 | the launcher's replies (frames), which the supervisor reads |
| 4 | the supervisor's control requests (frames), which the launcher reads |
| 5 | the launcher's private folder: a tmpfs reachable through no path, holding the children's FIFOs |
| 6 | the packaged CA bundle (`resources/ca-bundle.pem`, deps.lock's `ca-bundle`), read only if the configuration names no `caBundle` |
| 7 to 26 | the lines of four page workers, five for each: its requests to the network helper, which the supervisor reads, and their answers, which it writes; its jobs for the codec helper, and their answers, likewise; and its pictures and words for the host, which the supervisor reads |
| 27 | the packaged languages and time zones (`resources/intl.dat`, which `tables/intl` makes), whose first part the supervisor reads to check a configuration |
| 28, 29 | with `--view`, the host's stream and the one to it: the caller's descriptors 3 and 4, which the launcher sets to be read and written without waiting |

A worker or a helper gets its input FIFO as descriptor 0, its output FIFO as 1 and `/dev/null` as 2. A worker also gets the
other ends of five lines that no other has as its descriptors 3 to 6 and, with `--view` alone, 8, and the languages and time zones as 7, which it reads at the places that the file's index names, or, on a tmpfs, from its start to its end. Each worker has that file in an opening of its own, and so none learns where another is in it. The launcher chooses the lines, and empties them before. They are pipes since the worker reads and writes them without waiting, which Linux does for a pipe and not for a FIFO.
Nothing else is open in a child.
The codec helper's one argument is `/fonts`, the bundled fonts in its root.

Linux counts the pipes of a user who is not root by their size, over all of that user's sessions, and past `fs.pipe-user-pages-soft`, 16,384 pages of
4 KiB unless the host sets it, it gives a new pipe 8 KiB in place of 64. Lines that no worker has are therefore kept at 8 KiB. An idle session
takes as much as 16 pipes of 64 KiB, its caller's two among them: so about 64 sessions of one user have pipes of the full size. Those beyond work
the same, with smaller reads and writes: with that share used up, `view_test`'s parts `shows`, `loads`, `slow`, `types` and `timed` passed, `loads`, which
opens 60 pages, in 37 seconds and not 14, and a key was in the host's picture in 12 ms and not 10. An operator who runs more raises the setting.

What each process may do is in docs/trust-register.md, "The launcher boundary".

## Command line and exit status (§8.1)

| Command | Result |
|---|---|
| `flint --version` | prints `flint 0.1311.77681 protocol=1`, exits 0 |
| `flint --self-test` | prints `{"selfTest":"passed"\|"failed","checks":{NAME:BOOL,...}}`; exits 0 only if every check holds, else 3 |
| `flint run --config PATH` | validates PATH, starts the worker, prints the ready line, serves JSON Lines |
| `flint run --config PATH --view` | the same, and shows the page to the host that has the view's streams at descriptors 3 and 4 ("The view" below); without one of them exits 2 |
| anything else | exits 2 with an `INVALID_ARGUMENTS` diagnostic |

| Status | When |
|---|---|
| 0 | `close`, the end of standard input, or the close that follows a request line over 16 MiB |
| 2 | invalid arguments or configuration (`INVALID_ARGUMENTS`, `INVALID_CONFIG`) |
| 3 | starting failed, the host has no AVX2 or a kernel before 6.8, the caller's hard limit of the stack is under 16 MiB (`STARTUP`), a mechanism of isolation is missing (`STARTUP`, `SANDBOX`), or a self-test check failed (`SELF_TEST`) |
| 4 | the supervisor cannot go on, or was killed (`FATAL`) |
| 128 + n | `flint` received signal n (SIGTERM, SIGINT or SIGHUP), after ending every child |

Every diagnostic is one line of standard error (`wire-v1.json`, "diagnostic"); `field` names the configuration or
argument field at fault.

## External protocol (§8.2)

Requests and responses are `wire-v1.json`'s `request` and `response`. The supervisor reads standard input with
`flint_wire::envelope::Lines`, checks each line with `flint_wire::envelope::parse`, and answers with `success` or `failure`.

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

What a valid request gets depends on the session's state (`crates/automation/src/state.rt`, §7): in Idle and
Failed, `back` and `forward` answer `NO_HISTORY` and the methods that need a document answer `NO_DOCUMENT`.
`importState` is accepted only in Idle and Failed (`INVALID_REQUEST` in Ready). While the document of a page's own
navigation comes, `collect`, `take` and `close` are carried out at once, and any other method waits for the document.

### Reading a page

| Method | Answers | and an error |
|---|---|---|
| `query`, `queryAll` | the handle of the first match or null; every match in document order | `INVALID_SELECTOR`; over 1000 matches `RESOURCE_LIMIT` |
| `text`, `attribute`, `rect` | the textContent; the value or null; the rectangle around the element's boxes in the viewport, through its transforms, or null without a box | `STALE_NODE` for a node of a retired document, or one that is gone |
| `wait` | the first match once it is attached, visible or hidden (null where nothing matches `hidden`) | `INVALID_SELECTOR`; `TIMEOUT` by `timeoutMs`, which leaves the page as it is. Where the page is within a task then, the supervisor answers and lets go of the question (`Hub::let_go`): the worker answers it once its task is over, which nobody hears, and no further wait is asked of it until then. A page that is silent for 60 seconds so is ended |
| `evaluate` | the function's value, awaited if it is a promise. As JSON.stringify writes it: an undefined member is left out, an undefined element is null, and `toJSON` is called | `JS_EXCEPTION` with what was thrown, or for a source that is no function; `SERIALIZATION` for a function, symbol, BigInt, cycle or number that is not finite; over 1 MiB `RESOURCE_LIMIT`. A script that runs past a limit, or a promise that is not settled by the timeout, ends the page (Failed) |
| `console` | the session's last 128 entries, those of its earlier documents among them | |
| `screenshot` | the viewport, or with `fullPage` the page from its top | a page over 1920 × 4096, or a PNG over 11 MiB, `RESOURCE_LIMIT` |

### The page's responses

`collect` and `take` are the supervisor's alone: the worker is not told of them, and what it says of a request is its kind, by the fetch's `destination`, where a
frame's document is a `document`. `crates/automation/src/responses.rt` has the filters, what is kept, its limit and the texts; the supervisor tells it

| When | By |
|---|---|
| the page asks for a fetch that is no CORS preflight, before it waits for room | `Hub::heed` |
| a navigation's request is about to be made, or is refused by the allowlist | `Hub::heed_trip` |
| a head or a piece of a body comes from the network helper, for the page or for a document | `Hub::overhear` |
| a request ends otherwise: refused, past a limit, given up, by the end of its page or of the network helper | `Hub::refuse`, `cut_off`, `cancel`, `drop_page`, `drop_own`, `lose_network`, `proceed` |

The origins that `allowOrigins` refuses are in `crates/automation/src/refusals.rt`, for `info`: `Hub::make` notes those of resources and `Hub::authorize` those of documents.

While the page is its host's user's alone, `heed` and `heed_trip` tell of nothing, and no refused origin is noted. What the user did until then may still be on its way as it is taken back, so the
page itself marks what it sends: `held`, of each fetch with its preflight and its redirects, and of each navigation, which stays so to its end. Input and the word of who
has the page come to the worker in one stream, in their order, and the mark is lifted by a task of the page's that stands behind all that the input had it do
(`flint_webapi::history::hand_over`), which the worker has it come to before it does what a program asks.

The page is given an answer by `Hub::pass_on`, `refuse` and `cut_off` alone, each of which tells of it. Without filters there is one look at the empty list for
each request. `take` waits in the supervisor's loop, as `wait` does, and follows where the page goes by itself; it asks the worker nothing.

### Acting on a page

| Method | Does | and an error |
|---|---|---|
| `click` | scrolls the element into view, moves the pointer to its center, presses and releases, with the pointer, mouse, focus and `click` events of a user's click, and activates what a click there activates: a link, a `summary`, a button, a checkbox or radio button, a label's control, or an option of a list box | `NOT_INTERACTABLE` for an element that is hidden, has no box, is disabled, or is covered by another at its center; `STALE_NODE` |
| `type` | puts the text at the insertion point of the field that has the focus, or in place of its selection, as one edit: `beforeinput` and `input` of `insertText`. A field of one line leaves line ends out, and `maxlength` cuts the text. `change` follows when the field is left, or by Enter | `NOT_INTERACTABLE` when no field that takes text has the focus, or a disabled or read-only one |
| `key` | fires `keydown`, `keypress` for Enter, and `keyup` at the focused element, or the body, and does what the key does unless `keydown` was canceled: Tab moves the focus. In a field, Backspace and Delete delete, the arrows, Home and End move the insertion point, and Enter submits the form or, in a `textarea`, breaks the line; the arrows step a number, a drop-down box and a group of radio buttons. Elsewhere Enter activates, and the arrows, Home and End scroll the page | |
| `input` | does the events of its list in order, each as a task of the page's (`flint_wire::input` reads them, `flint_webapi::hand` does them; specification §8.2). `copied` is the last text that they copied or cut, and one over 1 MiB is `RESOURCE_LIMIT`, at which the list ends. `click` is a press and a release of a hand that holds nothing | |
| `scroll` | scrolls the page, as far as there is content, and answers where it is. A page that runs from right to left starts at 0, and what is to the left of that is below 0 | |

A command that makes the page navigate is answered once the new document has loaded, or with what the navigation failed with. One
page is all there is, so a link goes there whatever its `target` names, and one with `download` nowhere.

A response that has no document to show leaves the page, its generation and the history as they are (HTML, "navigate"). Status 204 or 205
ends a page's own navigation, and is `NO_DOCUMENT` for `navigate`, `back`, `forward` and `reload`, which have no document to answer with. A
download (`Content-Disposition: attachment`) is `UNSUPPORTED`, in the console if the page went there by itself. A frame stays as it is after either.

A navigation that a page starts by itself, by a timer or a request's answer, settles by itself. Until its document has arrived,
commands have the page that is there, and a later navigation of the page's or of the caller's takes its place. Its document is
committed once a worker has it, and is still loading then. `info` tells where the session is, and the console what the navigation
came to if it failed. A `wait` goes on through it: in the page that is there, and then in the document that comes. One that ends by
its time leaves the page and the navigation as they are; one whose page's navigation fails ends in that failure, as no page is left.

### Navigation and state

`navigate` takes an absolute URL (`INVALID_REQUEST` otherwise) and fetches it through the network broker
(`crates/flint/src/bin/flint_supervisor/broker.rt`), following up to 10 redirects. With the head of the document's response the page that is there ends, and
a fresh worker, a new generation, has the document: its bytes go there in pieces as they come, and are parsed so, its scripts running
before the rest is here (HTML §7.4.5). The session is Loading meanwhile, and a command waits. The document is committed, with a history
entry and Ready, once the worker has all of it, and the command is answered once the page has loaded as far as `wait` says. A page that
stops its load, or goes elsewhere where it may, before all of it is here takes no more of it: the rest is given up, and what came is its
document.

What refuses a document does so before any of it runs: its type, its policies and an encoding that its header or byte order mark names,
and one that a `meta` element in its first 1,024 bytes declares, which are waited for, for half a second at most, where nothing else says
the encoding (HTML §13.2.3.2). A `meta` that comes later refuses it where the parser meets it: the scripts before it have run.

A document may fail after its scripts began to run: its body breaks off (`NETWORK_ERROR`), it passes 16 MiB (`RESOURCE_LIMIT`), or the rest of
it does not come in time (`TIMEOUT`). The session is Failed then, as after any navigation that fails, with no page and no entry for it in the
history; its requests are given up. What its scripts stored and the cookies that it set stay in the session, and what it sent was sent.

`load` also waits for the images and fonts that the page's styles use as it loads, and not for those that they come to use later, as script
changes them. One that fails holds nothing up; one that does not come in time is the navigation's `TIMEOUT`. A document in an encoding other than UTF-8, or whose
policy has a directive that is not implemented, is `UNSUPPORTED`, and the session is Failed. The policy may be a header's or a `meta`
element's: the scripts before that element have run, and one that a script adds to a page that is there ends the page, which the command that
ran it, or the next, is told. In a frame such a document is not shown: an empty one is in its place, and the console says `UNSUPPORTED`. What a document is, its Content-Type says
(`crates/webapi/src/loading.rt`; its first bytes, by MIME Sniffing's rules, if it has none): HTML goes to the parser; JSON, scripts, style
sheets and other text are shown as text in a `pre`, and an image by an `img`, and nothing in them runs, whatever markup they hold. Any
other type, XML among them, is `UNSUPPORTED` too: the profile's documents are HTML (specification §2). `back` and `forward` go to the history
entry before or after (`NO_HISTORY` at either end), and `reload` loads the current one again. An entry of the page's own document, as
`pushState` and fragments make, keeps the document and its generation; any other is loaded again as a new one, with the state
that the entry has and scrolled as it was, unless the page restores that itself. A page that asks for another document as it
loads is followed, at most 20 times for a command.

A `meta` element with `http-equiv=refresh`, or a `Refresh` header, has its document go to the URL that it names, or load again, so many
seconds after it has loaded, in the place of its history entry (HTML §4.2.5.3, `crates/webapi/src/refresh.rt`). The first that can be followed
counts. One of no seconds goes as the page loads, so the command that led there follows it; a later one is a navigation that the page starts by
itself. A frame's refresh is its own, and a `meta` element's does nothing in a `sandbox` without `allow-scripts`.

| A navigation | is answered | and the session |
|---|---|---|
| whose URL, or any redirect's, the allowlist refuses: another scheme, credentials, another origin | `POLICY_DENIED`, before anything is sent for that URL | is as it was |
| to a domain that resolves to any address that is not public, or to a literal address that is link-local, unspecified or multicast (§12 S02) | `POLICY_DENIED` | is as it was |
| that fails in TLS, in the network, by its deadline, or over a limit | `TLS_ERROR`, `NETWORK_ERROR`, `TIMEOUT` or `RESOURCE_LIMIT` | is Failed, without a document |
| redirected more than 10 times | `NETWORK_ERROR` | is Failed |
| that got a response (404 included) | `{url, generation, status}` | is Ready |

A navigation that a page starts carries the `Referer` that its policy lets it (Referrer Policy §8.3): the `referrerpolicy` of its link,
or its document's; none with `rel=noreferrer`. The page names the policy, and the supervisor the page. A redirect says no more than
the request before it, and its own `Referrer-Policy` counts from then on. A document that is loaded again has the referrer it had.

A page whose policy says `upgrade-insecure-requests` says so with each navigation that it asks for: the supervisor then goes over HTTPS to the
page's own host and port, and with every form, by its redirects too, and asks the allowlist of the URL that it goes to. Every navigation, of the
page or of a frame, carries `Upgrade-Insecure-Requests: 1`, by which a server knows that flint upgrades.

Every request carries `User-Agent: flint/0.1311.77681` and its cookies; every response's `Set-Cookie` is stored, a
redirect's included. `exportState` answers `{snapshot}` (`schemas/snapshot-v1.json`): the cookie jar and
localStorage, in a stable order; a key or value with a lone surrogate is written as its code units (`{"units":[...]}`). One longer than a line may be is `RESOURCE_LIMIT`. `importState` checks the whole snapshot first (version, limits, each origin one
of `allowOrigins`, each cookie's fields and that an allowed origin could have set it) and replaces the jar and
localStorage only if it all holds; otherwise it answers `INVALID_REQUEST`, naming the field, and nothing changes.

## The view (§8.4)

`schemas/view-v1.json` has every frame, and `flint_wire::view` reads and writes them. In the supervisor `group.rt` beside it knows the pages that opened each other: who may reach whom, what the user did in each, and the messages that wait. It is the only one that says whose a message is. `shared.rt` has what each page is yet to be told of the cookies and the storage that others changed. `serve.rt` serves one page at a time (`turn_to`), and the opened ones go on between its rounds and while a command of page 0 waits (`drift_others`).
`crates/flint/src/bin/flint_supervisor/view.rt` stands between the host and the page's worker: it reads `show`, `hide`, `input`, `focus`, `answer` and `done` from the one
and passes them on in frames of the kind `view`, and checks each picture and word of the other. `Hub::round` watches its streams with all
others, so the view goes on while a command waits. A frame of the host's that is none of the schema's, or the end of its stream, ends the view
with `ended`, and so does a host that reads no more, without a word. The page then has the size again that the program gives it. One of the worker's ends the worker, as any violation of the internal protocol does.

In the worker, `crates/flint/src/bin/flint_worker/screen.rt` paints after the page's steps, at most 60 times a second, when something changed
(`flint_webapi::live`) and the picture before is out of the worker. The supervisor reads no more of the worker's pictures while 1 MiB waits for
the host. So a host that is slow gets fewer pictures, and the newest, and holds up neither the page nor the commands. Nothing is painted
while what blocks the page's rendering loads. A part of a picture has at most 4 MiB of pixels: a larger one comes as several, each some of its
rows.

`//tests/page:view_test` is a host in Python alone, which has the two streams and nothing else of Flint's; it prints how long it takes from a
key to the picture that has it.

The supervisor keeps who has the page: while it was handed over `flint_automation::state::goes_on` says which methods it still serves, and the
worker, which is told, refuses a selector that asks for more than whole attributes
(`flint_webapi::inspect::tells_more_than_whole_attributes`).

Where the configuration asks for events, `crates/flint/src/bin/flint_supervisor/events.rt` writes them: a line at a time, at most 4,096 bytes
after each poll that says standard output is ready, so that it never waits for a program that does not read. A line that was begun is
finished before an answer.

A dialog of the page's script is a request on the page's line to the network, `{"dialog":{"kind","text","offered"}}`, which the supervisor
answers itself, by `{"accept","late","text"}`. The worker does nothing else meanwhile, so the supervisor dismisses it a tenth of a command's time,
and at least 300 ms, before that ends (half of a time under 600 ms), and as the document is left. A page that is about to go elsewhere is told and its user asked before the worker says where to
(`flint_webapi::history::decide`), so a command's answer still comes after that; a frame, in a task of its own, where something in it listens.
For the program's own navigation the supervisor asks the worker, by `{"leave":{}}`, to tell the page, and waits 250 ms at the most.
`late` in the answer to a dialog says that the time was over. The supervisor passes on no input while a dialog is open, so that the
host's answer is never behind more than the worker takes. The request has room beside the 8 exchanges that a page may have open: a line
takes 64.

## Internal protocol (§8.3)

Every private pipe carries `ipc-v1.json` frames: a 4-byte big-endian length (1 to 16 MiB), then one JSON object.
`flint_wire::frame::Frames` splits a stream and refuses a bad length before allocating for it; `flint_wire::ipc::parse` checks
the envelope; `flint_wire::ipc::Channel::receive` checks a frame against the channel's state. A child whose frame fails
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
| `{"op":"spawn","role":"worker","page":N}`, the same for `"codec"`, or `{"op":"spawn","role":"network"}` | makes `w<generation>.in` and `.out` in the private folder and starts an isolated worker, the network helper or the codec helper on them. For a worker it says which lines it has, `{"lines":N}`: those from descriptor 7 + 5 N of the supervisor's on. With four workers it refuses another. A worker that has ended keeps its set until it is terminated, and the supervisor ends the session if the launcher names a set that there is not, or that another worker has |
| `{"op":"memory","mib":N}` | sets what the session's processes may have together (below), once and before the first `spawn` |
| `{"op":"attached"}` | after the supervisor has opened both FIFOs: closes its own ends (a writer of `.in`, which kept the child's reads waiting, and a reader of `.out`) and removes their names |
| `{"op":"terminate"}` | kills the generation's child with SIGKILL and reaps it, and says why it ended: `{"ended":"memory"}` if the launcher had ended it for the session's memory (below), else `{"ended":"other"}` |

Each reply, on descriptor 3, is `{"ok":true,"streamed":false,"result":{}}`, for `terminate` and for a worker's `spawn` with what it says in `result`,
or `{"ok":false,"error":{...}}`, with the request's id and generation.

#### The session's memory

Section 11 gives a session 512 MiB for all its processes, or what the configuration's `limits.memoryMiB` says, up to 2048. The supervisor tells
the launcher before it has anything started, by `{"op":"memory","mib":N}`, whatever N is. The launcher takes that once, within those bounds, and only
while it has started no child but the supervisor; at any other time the supervisor has broken the protocol, and the session ends with status 4. So no page,
and no supervisor that a page has got hold of, gives a session more. The launcher adds up what they have taken of the machine: what
they have resident and what the kernel has moved to swap (`VmRSS` and `VmSwap` of `/proc/PID/status`, its own
included) and once that is over 32 MiB less than the session may have, 480 MiB without a configured limit, ends a page, its worker and its codec helper: of the pages that were opened the one that has the most, and then the next, until the rest is within; the session's own page only where there is no other. The supervisor hears of it when it has the
generation ended, and answers `RESOURCE_LIMIT`; the console has the same words. A process that ends in any other way is
`PROCESS_CRASH`, one that is refused memory too: Rattle's runtime ends it with SIGTRAP and without a word, as it does one whose stack
is used up, so that nothing tells the two apart. A session
that is over this without a page ends with status 4 and a `FATAL` diagnostic.

So a worker has more address space (`RLIMIT_AS`) than it can fill within the session's memory: 3 GiB for 512 MiB, 9 GiB for 2048. Every Rattle program reserves 256 MiB of it that it does not
use, and a vector that grows by doubling maps up to four times what it holds, since half of its room may be empty and a block over 252 KiB is
mapped in whole units: 2.1 GiB in all for 512 MiB, and 8.1 for 2048. The launcher's code holds that sum (`worker_space_kib`), and gives the next whole
number of GiB. Only one request for more than is left of it is still refused, and ends the worker. The supervisor and the helpers have 1 GiB each.

Each process may also have at most 16 MiB of stack
(`RLIMIT_STACK`), whatever the caller's limit is. A caller whose hard limit is lower gets a `STARTUP` diagnostic and status 3, since
the launcher cannot raise it. The deepest page that the limits allow, laid out from the deepest calls of a script, took a worker up to
6.9 MiB (measured on 2026-12-24 with an unproved build).

The launcher looks again after as long as it would take to fill the room that is left at 8 MiB a millisecond, and after 1 ms at the
least. The 32 MiB are for what is taken between two looks, and for what no look sees, such as pipes and page tables. They were
measured on 2026-12-24 with `tests/children/greedy.c`, a worker that does nothing but touch new pages,
which the kernel gave it at 4.5 MiB a millisecond: the kernel's peak for all the session's memory (`memory.peak` of a cgroup of its own)
was 477 to 482 MiB in 6 runs, and 477 to 480 in 8 runs beside two busy loops for each processor. On 2026-12-26, with the 3 GiB of address space, it was 476 MiB in one
run. The same worker built with `THIN` touches one page of every 2 MiB that it can map, each with a page table of its own, which no look sees: it was
refused more at 3 GiB, and the kernel's peak was 15 MiB, 6 of them page tables. An idle session is looked at 17 times a second, for 0.15%
of a processor. Reading `status` takes two to three times as long as `statm`, which has no swap: 36 to 44 microseconds for six processes, measured on 2027-01-02. A host whose memory fills faster than the 8 MiB a millisecond that the looks are paced for can pass the budget by more
than that.

This count is the bound; the launcher makes no cgroup of its own (docs/specification.md §5, "cgroups v2 where available"). The kernel does
not let a group hand its memory controller on while a process is in it, and flint's caller is in flint's own group, so only a group
beside the caller's would do. There the caller's scope or service would no longer reach flint's processes when it is stopped, and a
launcher that is killed would leave the group behind. Tried on 2026-12-24 from an ordinary user's systemd scope: memory could not be turned
on for a group inside its own ("Device or resource busy"), and could in one beside it. An operator who wants the kernel to hold the bound
as well starts flint in a scope: `systemd-run --user --scope -p MemoryMax=512M -p MemorySwapMax=0`. The launcher's budget comes first
there, so a page still ends with `RESOURCE_LIMIT`; without `MemorySwapMax=0` the kernel moves memory over the bound to swap.

Source that a page compiles with `eval` or `Function`, and what the caller gives `evaluate`, is not in the 16 MiB of its scripts and modules, or what `limits.scriptMiB` says.
A task's steps and the JavaScript heap bound it, and in the end the session's memory: a page that goes on compiling new source ends with
`RESOURCE_LIMIT` (tests/page/memory_test.py, `evaluated`). `flint_wire::ipc::control` writes the requests and `flint_wire::ipc::launcher_reply` checks
the replies; `crates/flint/src/bin/flint_supervisor/child.rt` is the supervisor's side.

### Worker requests

| Payload | Reply result |
|---|---|
| `{"command":{"method":"viewport","params":{"width":W,"height":H}}}` | `{"width":W,"height":H}` |
| `{"open":{"url","status","headers","cookies","stored","before","after","state","scroll","referrer","visit","locale","timeZone","limits","window"}}` | `{}`: the page of the document that this response brings; `cookies` are its host's, `stored` the bytes that other origins store; `before` and `after` count the history's entries around the document's, `state` is the JSON of the state that its entry has, or null, and `scroll` how far that was scrolled, in 1/64 of a CSS pixel: the page is scrolled there once it has loaded, unless its `scrollRestoration` is `manual`; `referrer` is what the request said, or empty, and `visit` how the document is come to, `navigate`, `reload` or `back_forward`; `limits` has `heapMiB`, `scriptMiB`, `decodedMiB`, `timers`, `taskSteps`, `requests` and `styleSheets`, each what the configuration says or its least |
| `{"store":{"storage","entries","eof"}}` | `{}`: more of the origin's localStorage or sessionStorage, before the document |
| `{"feed":{"bytes","eof"}}` | `{}`: more of the document |
| `{"load":{"wait":"domcontentloaded"\|"load"}}` | `{}`, once the document has loaded so far; for `load` the page is laid out then, and one that cannot be is refused as a picture of it would be |
| `{"command":{"method","params"}}` for a method of §8.2's that the page answers | the method's result; for `screenshot` its width and height, with the PNG streamed; for `console` what was written since it was asked last |
| `{"command":{"method":"traverse","params":{"back":BOOL}}}` | `{}`: the page goes to the entry of its own document before or after the current one |
| `{"selfTest":{}}` | `{"pid","parentPid","uid","noNewPrivs","dumpable","socket","openRoot","intl"}`, each a system call's answer, but `intl`, which is 1 if the worker can read the packaged time zones |

A `cancel` frame gives up the request that waits, which is then answered with a failure; one that crossed the answer is ignored.

The supervisor sends a viewport command when a worker starts, so the worker knows its surface before the ready line. The page's
event loop runs between requests and while one waits.

The page works on a copy of its origin's storage and its host's cookies, and the worker tells each write of its scripts in a
`storageWrite` frame on its line to the network (descriptor 3): at the end of a task, and in the middle of one before it asks there for a fetch, a window or a
dialog, so that a request has the cookie that script set just before it. The supervisor always reads that line, also while the network helper is slow to read,
and reads it before it acts on what came on the worker's standard output: an answer, a message or a navigation has the writes before it. The supervisor applies each to the document's own origin,
so a later document, a request and `exportState` have it. An HttpOnly cookie is in the copy without its value.

What the page tells of its history and of its end, or asks of the session, are `request` frames of the worker's, which have no reply and also come
before the answer to what caused them. One of another origin than the document's, or none of these, ends the worker.

| Payload | Means |
|---|---|
| `{"scrolled":{"x":N,"y":N}}` | how far the page is scrolled now, in 1/64 of a CSS pixel; `x` is below 0 to the left of where a page that runs from right to left starts |
| `{"entry":{"url","state","replace"}}` | the document has a new history entry, or its current one another URL and state (JSON, or null) |
| `{"moved":{"delta":N}}` | the page went to another entry of its document |
| `{"navigate":{"url","replace","form","post","policy","upgrade","held"}}`, `form` null or the number of a form's submission, `post` null or its `{"type","body"}`, `policy` the referrer policy, or empty, `upgrade` whether the document upgrades its insecure requests, `held` whether the page was its user's alone as it asked (§8.4); `{"reload":{"held":BOOL}}`, `{"traverse":{"delta":N,"held":BOOL}}` | the page is to go elsewhere; of several, the last counts |
| `{"ended":{"entries":[{"severity","message"}]}}` | the page has ended, by a limit, a defect, or a document or policy that is not supported: what it wrote to its console since that was asked last, and the limit after it; once, and at most 128 entries |

### A page's requests and jobs

The page's client of the network (`flint_webapi::line`) and of the codec helper (`flint_font::helper`) write to the worker's descriptors 3
and 5 the frames that they would write to the helper itself, and read its answers from 4 and 6. `flint_wire::ipc::Served` checks each:
its kind, its generation, and an id that is one more than the last. The supervisor (`crates/flint/src/bin/flint_supervisor/hub.rt`) then acts:

| The page asks | The supervisor |
|---|---|
| for a fetch, `{"fetch":{...},"credentials":BOOL,"crossed":BOOL,"held":BOOL}` with no addresses | ends the worker unless `sourceOrigin` is its document's; refuses a URL that the allowlist or S02 does not permit (`POLICY_DENIED`); resolves the host, whose addresses it uses again for 60 s and checks each time; takes out any `Cookie` header and, with credentials, puts in the session's cookies, those of a cross-site request alone where `crossed` says that a redirect to it came by way of another site; and passes on the answer, whose `Set-Cookie` it stores |
| to cancel a fetch | tells the network helper, whose last frame of it still goes to the page |
| for a codec job, any but `selfTest` | passes it to a codec helper of the page's own, which it starts for the first job and ends with the worker |

What a process does not read waits in a queue; while over 4 MiB waits, what fills the queue is not read. But the host always is, and input for a page that
has so much waiting is dropped. A codec helper that
breaks ends its page; a network helper that breaks fails the requests that are open and is started again. One
that does not start by the time that the command being served has for its answer is ended, the session is Failed, and the next
navigation starts another. A command that ran out of its time before that is `TIMEOUT` all the same; `PROCESS_CRASH` is one for which the helper broke, or would not start. `flint` ends with 4 if one cannot be started at all, or takes 5 s between commands.

### Network helper requests

The network helper's generation is 18446744073709551615 for the launcher; its channel's frames carry generation 0,
and the supervisor keeps which document asked for each request.

| Payload | Reply result |
|---|---|
| `{"trust":{"bundle":BASE64}}` | `{}`: the trust roots for every HTTPS connection (sent once, at start) |
| `{"resolve":{"host":NAME}}` | `{"addresses":[...]}`: 1 to 32 IPv4 and IPv6 addresses |
| `{"fetch":{sourceOrigin, url, method, headers, body, destination, redirectCount, deadlineMs, addresses, maxBodyBytes}}` | `{"status","statusText","url","headers"}`, streamed: the decoded body follows as chunks; `statusText` is the status line's reason phrase, empty for HTTP/2. In `headers`, both ways, and `statusText`, each byte is one code point, U+0000 to U+00FF. The method is any token that is not a forbidden method, sent as given; a request whose method is not safe (GET, HEAD or OPTIONS) never goes over a reused connection, so it is never sent twice; a safe one that the reused connection fails before any response goes once more, on a fresh connection, and so at most twice. The reply goes as soon as the head has come, and each chunk as its bytes do |
| `{"selfTest":{}}` | `{"pid","parentPid","uid","noNewPrivs","dumpable","openPasswd","exec","bind","readlink","readlinkat"}`, each a system call's answer |

A failure before the response is a reply with `ok` false; after it, the last chunk's `error`. `cancel` ends a fetch
with its last frame. The helper decides nothing (docs/trust-register.md, "The network helper").

### Codec helper jobs

The codec helper's generation is 18446744073709551614 for the launcher; its channel's frames carry generation 0.
The supervisor sends it `renderJob` frames, and it answers each, in order, with one `renderReply`, whose payload is a
reply's: `{"ok":true,"streamed","result":{NAME:{...}}}` or `{"ok":false,"error":{code,message}}`. A streamed
result's bytes follow as chunks. Sizes and positions are integers in 1/64 px (26.6), at 1 px per CSS px; fontId 0 to
17 are the bundled fonts (Noto Sans regular, bold, italic, bold italic; Noto Serif the same; then regular and bold of
Noto Sans Mono, Noto Sans Arabic, Noto Naskh Arabic, Noto Sans Hebrew and Noto Serif Hebrew), and loaded fonts take the
next ids.

| Job | Result |
|---|---|
| `{"selfTest":{}}` | `selfTest`: `{"pid","parentPid","uid","noNewPrivs","dumpable","openPasswd","openWrite","socket","exec","fonts"}` |
| `{"part":{"bytes"}}` | `part`: `{}`. The first bytes of the file of the next `decodeImage` or `loadFont`, which does not fit a frame whole |
| `{"decodeImage":{"mime","bytes"}}` (PNG or JPEG) | `image`: `{"width","height","stride"}`, streamed: premultiplied RGBA8 |
| `{"encodePng":{"width","height","bytes"}}` (premultiplied RGBA8) | `rows`: `{}`, while rows of the picture are to come: `bytes` is its next whole rows, and one that does not fit a frame comes in several jobs. With the last, `png`: `{}`, streamed: the PNG, lossless, written at zlib's fastest level with the Sub filter; `RESOURCE_LIMIT` past 32 MiB |
| `{"loadFont":{"bytes"}}` (TrueType, OpenType or WOFF2) | `font`: `{"fontId"}` |
| `{"unloadFont":{"fontId"}}` | `font`: `{"fontId"}` |
| `{"fontMetrics":{"fontId","size","variations"}}` | `metrics`: ascent, descent, line gap, x-height, cap height, the advances of "0" and " ", underline and strikeout position and thickness |
| `{"fontFeatures":{"fontId"}}` | `features`: the OpenType feature tags the font's GSUB table lists, each four characters (whether a feature is available, CSS Fonts 4 §6.6) |
| `{"fontAxes":{"fontId"}}` | `axes`: the variation axis tags the font's fvar table lists, each four characters |
| `{"covers":{"fontId","codePoints"}}` | `covers`: `{"covered"}`, a byte a code point, 1 if the font has its glyph |
| `{"shapeText":{"fontId","size","codePoints","before","after","direction","script","language","features","variations"}}` | `glyphs`: `[{"glyphId","cluster","advance","x","y"}]`, with `"unsafe":true` for one before whose cluster the text cannot be parted and shape as it did, in visual order, cluster the index of its first code point in `codePoints`; `before` and `after`, at most 16 code points each, are the text around the run, which HarfBuzz shapes it with (joining across a change of font) but gives no glyphs; `script` is the run's ISO 15924 code, which HarfBuzz shapes it in |
| `{"rasterGlyph":{"fontId","glyphId","size","x","variations"}}` | `mask`: `{"width","height","left","top","alpha"}`, 8-bit coverage with the pen `x`/64 px right of a pixel's edge, the outline grid-fitted vertically by FreeType's light hinting (`FT_LOAD_TARGET_LIGHT`: horizontal edges on whole pixels, horizontal spacing kept) |
| `{"bidiLevels":{"codePoints","direction"}}` (`ltr`, `rtl` or `auto`) | `bidi`: `{"paragraphLevel","levels"}`, a byte a code point, before a line's reordering; at most 262,144 code points, where any other job has at most 65,536 |

A font job's `variations` are the variation axis values it draws at, `[{"tag","value"}]` with each value in
thousandths of the axis's unit: an axis not named takes its default, HarfBuzz clamps a value to the font's range,
and FreeType draws the outline at the same coordinates. The supervisor's font client derives them from
`font-weight`, `font-stretch` and `font-style` (CSS Fonts 4 §7.2, step 2): wght, wdth, and ital or slnt.

Bytes that do not decode fail with `UNSUPPORTED`, inputs over a limit with `RESOURCE_LIMIT`, a fontId or glyphId
that names nothing with `INVALID_REQUEST`. No file ends the helper: a font whose variation tables FreeType refuses is not
loaded (`UNSUPPORTED`), a run whose glyphs would pass a frame's 16 MiB and a file that the helper has no memory left for are
over a limit, and a glyph that a font's tables name and the font lacks is .notdef. The helper decides nothing (docs/trust-register.md, "The codec helper").

## The `flint_wire` crate

`crates/wire` is `#![total]`: every function ends, never panics and stays in bounds, for any input.

| Module | Public interface |
|---|---|
| `text` | `Text` (canonical JSON writer: `raw`, `string`, `number`, `counter`, `key`, `boolean`); `read(&[u8]) -> Result<jaws::Document, jaws::JsonError>`, which reads one JSON value by the can `jaws`, strictly and at most `MAX_DEPTH` = 256 deep; `unknown_member(object, allowed)`; `integer(value, low, high)`, `signed(value, low, high)`; `counter(&[u8]) -> Option<u64>` and `counter_of(value)` (§7 counters) |
| `errors` | `Code` (the 17 response codes, `name`, `named`); `Diagnostic` (standard error's codes) |
| `origin` | `parse(&[u8], PlainHttp) -> Result<Origin, Refusal>` for canonical serialized origins; `PlainHttp {Loopback, TestServer}`, which hosts an `http` origin may have: Flint takes literal loopback addresses alone; `Origin {scheme, host, port, text}`; `ipv6_text` |
| `config` | `validate(&[u8]) -> Result<Config, Problem>`, `Problem {field, message}`; `is_pem_bundle`; the §8.1 limits and defaults |
| `envelope` | `parse(line, &mut Recent) -> Result<Request, Rejection>`; `Request {id, method, parameter(name)}`; `Method`; `Recent` (the 1024-id window); `Lines`; `success`, `failure`, `ready`, `diagnostic` |
| `frame` | `header`, `body_length`, `frame`, `Frames`, `MAX_BODY` |
| `input` | `events_of(list) -> Option<Vec<Event>>`, whole or not at all; `Event {act, modifiers}`, `Act`, `Key`, `Button`, `Command {named}`, `Step` |
| `view` | the view's frames: `said(body) -> Option<Said>`, what a host says; `words(json)`; `Head {frame(pixels)}` and `picture(body)`, a part of a picture written and read; `parts(size)`, the rows that a large one is sent in; `show`, `hide` and `input`, what the worker is told; `Place {width, height, scale}`, its scale in 120ths |
| `ipc` | `parse(&[u8]) -> Result<Frame, Violation>`; `Frame {kind, id, generation, payload(), member(name)}`; `Channel {request, cancel, receive, open_requests}` (a codec channel's requests are `renderJob`s and its replies `renderReply`s); `Role {Network, Worker, Codec}` (`may_send`, `request_kind`); `FrameKind`; `Event`; `control`, `launcher_reply`; `base64_length`; the budgets |
| `records` | the index of `resources/intl.dat`: `head(&[u8]) -> Option<Head>`, `Index {read(&[u8]), find(name) -> Option<Place>, zone(name)`, a time zone's name as the Time Zone Database writes it, `has_locale(tag)}` |

Its `#[test]` functions run with `rack test` in its folder ([rack.md](rack.md)); the process tests are in
`tests/lifecycle` (one `sh_test` each for the command line, the configuration's rules, the envelope, T06's frame
cases, the lifecycle's signals, and isolation).

## The `flint_automation` crate

`crates/automation` is `#![total]` and [proved](trust-register.md#what-proved-means): commands as data (§6, §8.2), over `flint_wire` and, for `responses`, `flint_transport`. It reads no pipe and no clock. The supervisor and the worker both write and read
their messages with it, so each text has one definition.

| Module | Gives |
|---|---|
| `state` | `State`, `admit(state, method) -> Admission`: what a method gets in each state of the session (§7), with its contract |
| `request` | `integer`, `string`, `is_set`, `generation_of`: a request's checked parameters; `to_page(request, time)`, `viewport`, `screenshot`, `CONSOLE`: the page's command for it; `acts(method)`: whether what it makes the page go to is waited for |
| `reply` | `refusal`, `result_of(frame, method)`, `size`, `entries`: a page's reply, each `None` where it is not what the method answers |
| `responses` | `Responses {collect(request), is_asked, asks(Ticket, Asked), is_open, head, body, give_up, ended, cancel, leave, take, nothing}`: the filters of `collect`, and the responses that are kept until `take` has given them, by their `Ticket` (`Page(id)`, `Document`, `Refused`); `is_withheld(name)`: a header that is never given; `is_preflight(fetch)`; `matches(pattern, text)`; `MAX_KEPT` (64 MiB), `MAX_SENT`, `MAX_ADDRESS` |
| `result` | `node`, `nodes`, `member`, `place`, `rect`, `size`, `picture_head`, `info`: the results' texts, a length exact in CSS pixels; `cut(text, most)` |
| `wait` | `Awaited {named, is_reached(visible)}`: when a wait ends; `time_of(request, session)`, `GRACE_MS` |
| `console` | `Console {new, push(generation, severity, message), result}`: the last 128 entries |

## The `flint_policy` crate

`crates/policy` is `#![total]` and [proved](trust-register.md#what-proved-means): URLs and origins, and which requests are allowed (F01, F14, §12 S02).

| Module | Public interface |
|---|---|
| `url` | `parse(bytes, base: Option<&Url>) -> Result<Url, UrlError>`: the can slither's `Url` ([cans.md](cans.md)) from bytes, those that are not UTF-8 percent-encoded; `origin(url) -> Option<Vec<u8>>`, a tuple origin's serialization; `upgrade(url)`, from http to https; what the getters of the web's `URL` give: `protocol`, `hostname`, `host_and_port`, `port_text`, `search`, `hash`. Its setters are slither's `web` |
| `address` | `Address {V4, V6}`, `Class`, `class_v4`, `class_v6`, `permits(host, address)`: a domain only at public addresses; a literal address only at itself, never link-local, unspecified or multicast |
| `origin` | `Origin`: `of(url)`, `opaque`, `tuple() -> Option<&slither::Origin>`, `same`, `serialize`, `is_potentially_trustworthy`; `url_is_potentially_trustworthy`: origins as pages have them, and Secure Contexts' trust (§3) |
| `referrer` | `Policy {name, or}`, `named(word)`, `of_meta(content)`, `of_header(value)`, `value(policy, from, to) -> Option<Vec<u8>>`, `hides_origin(policy, from, to)`, `without_credentials(url)`, `Source {url, policy}`: the referrer policies, and the `Referer` and `Origin` that each gives (Referrer Policy §3, §8; Fetch §3.2) |
| `allow` | `Allowlist {new, add, names, authorize, authorize_subresource}`; `Denial {Scheme, Credentials, Origin, MixedContent}` |

Tests: the crate's own (`rack test`), with properties of URLs, origins and addresses made from a seed (T08), and `//tests/url:url_test` (WPT's
urltestdata.json, setters_tests.json, toascii.json and IdnaTestV2 cases).

## The `flint_transport` crate

`crates/transport` is `#![total]` and [proved](trust-register.md#what-proved-means): the requests the supervisor sends the network helper, what its replies
mean, and where requests may connect.

| Module | Public interface |
|---|---|
| `exchange` | `Fetch`, `fetch_payload`, `resolve_payload`, `trust_payload`; `response(frame) -> Result<Response, Unbelievable>`, `Response {status, status_text, url, headers}`, `failure(frame)`, `chunk_bytes(frame)`, `resolved(frame)`, `address_of`, `address_text`; `method(name) -> Option<copperhead::Method>` (an HTTP token of at most 64 bytes, never CONNECT, TRACE or TRACK: `is_forbidden_method`), `Destination`, `Header`, `header_list(headers) -> Result<copperhead::Headers, HeaderError>`; `MAX_HEADER_BYTES` (64 KiB), `MAX_LIST_SIZE` (256 KiB, 32 bytes counted for each header beside its own), `MAX_BODY_BYTES` (16 MiB) |
| `route` | `route(url) -> Option<Route>` (`Literal` or `Resolve`), `permitted(host, addresses)` (all or none), `header`, `same_name`, `is_attachment` (a `Content-Disposition` that makes a response a download), `is_without_document` (204 and 205), `is_redirect`, `redirect_method`, `MAX_REDIRECTS` (10) |
| `base64` | `decode` (canonical, padded), `push`: the internal protocol's base64, by the can basilisk ([cans.md](cans.md)) |
| `cache` | `Cache {new(limit, generation), begin, lookup -> Lookup, store, freshen, invalidate, bytes}`, `Lookup {Miss, Fresh, Stale}` (a stale entry with its validators, if any, and its response, which force-cache and only-if-cached may serve), `http_date`: the bounded memory cache of one page (D13), keyed by generation, origin and URL. RFC 9111's rules and the store within a byte limit are the can larder's; the cache adds a Date to a response without one, and keeps out a response whose Pragma says no-cache. When `freshen` gives `Miss`, the request has to be sent again without conditions |

Tests: the crate's own (`rack test`); the helper itself, `//tests/network:helper_test`.

## The `flint_session` crate

`crates/session` is `#![total]` and [proved](trust-register.md#what-proved-means): the browser state that the supervisor owns (F13).

| Module | Public interface |
|---|---|
| `cookie` | The jar, its cookies and the context of a request are the can crumbs' (`crumbs::{Jar, Cookie, Context}`). Here: `jar()` and `jar_of(cookies)`, with the session's limits; `address(url)`, with the host's public suffix; `set(jar, url, header, now, context) -> Result<(), CookieError>`, `header(jar, url, now, context) -> Option<Vec<u8>>`, `told(error, origin)` for the console, `is_copied(cookie, address)`; `MAX_COOKIES` (300) |
| `site` | `suffix_labels`, `public_suffix`, `is_public_suffix`, `registrable`, `site`, `same_site` over the frozen Public Suffix List (`suffixes.rt`, generated by `tables/session/generate.py`) |
| `storage` | `Storage {get, set, set_beside, which counts what others keep, put, which asks for no quota, remove, clear, fill, length, key}`, `Area {Local, Session}`, `Refusal`; `ORIGIN_QUOTA` (5 MiB), `TOTAL_QUOTA` (16 MiB) |
| `history` | `History {push, replace, back, forward, at, current, scroll}`, `Entry`, with the generation of the document that it is of; `MAX_ENTRIES` (100) |
| `snapshot` | `export(jar, storage) -> Vec<u8>`; `push_page_cookies(out, jar, url)` and `read_cookies(list, allowed)`, for the copy that a page has; `import(snapshot, allowed, session_size, now) -> Result<(Jar, Storage), Problem>`, where `snapshot` is a `jaws::Value` |

Tests: the crate's own (`rack test`), `//tables/session:suffix_tables_test`; through `flint run`,
`//tests/navigation:transport_test`, `state_test` and `safety_test` (T01, T05, T06).

## The document tree

The DOM Standard's node tree (F04, §6's DOM contract) is the can nest ([cans.md](cans.md)), whose README describes it: nodes in one store,
`nest::node::Dom`, named by `NodeId`, with their attributes, changes, queries, events, mutation observers and traversal. An id that names no
node, or a released one, gives `Exception::Stale`, and a tree past `MAX_LIVE_NODES` (100,000) or `MAX_DEPTH` (256) `ResourceLimit`.

What a page adds to it is flint's: script's objects of the nodes, their release once script holds none of a tree, and the steps that HTML
gives an element as it comes, goes or changes, which `take_effects` tells of, are `flint_webapi`'s; the steps of `select`, `option` and
`selectedcontent` are `flint_html`'s; and whether the declarations of a `style` attribute count is `flint_css`'s, which keeps it as the note on the
attribute.

Beside the node kinds of §7 the tree has two that the pinned DOM and HTML standards define: ProcessingInstruction, which the HTML parser
makes from `<?...>`, and Attr, made when script asks for an attribute as a node. `move_before` is the pinned standard's moveBefore, which
§7 does not list.

Tests: nest's own, which its repository runs, not flint's build. Among them are changes made at random from a seed
(`random_mutations_keep_the_tree_invariants`), after each of which the tree's links agree, it has no cycle, no node is deeper than the limit,
and every node has its tree's document (T08). They pass before the registry serves a version: the version's proof report, which `rack info nest`
names, has their result with the archive that `rack.lock` pins and the Rattle toolchain that flint has.

## The `flint_html` crate

`crates/html` is `#![total]` and [proved](trust-register.md#what-proved-means): a page's side of its HTML parser (F03, §6's HTML contract). The can
hatch ([cans.md](cans.md)) reads UTF-8 bytes in pieces into a tree of nest's, a document or a fragment, and writes HTML. The crate adds what the elements
of a page and its scripts need of it.

| Module | Public interface |
|---|---|
| `parser` | `Parser {for_document, for_page, for_text, script_created, feed, end, run, is_paused, begin_script, script_done, write, close_script_created, text_place, declared_encoding, stop_at_customs}`, `Yield {NeedInput, Script, Custom, Done}`: hatch's parser, which ends a run at each element that may be a custom one where its host asks for that, with the steps of `elements` after each token, before the next can change the tree; `parse_fragment`, `parse_text`; `exception`, which gives hatch's errors as the DOM's |
| `markup` | `fragment_serialize`, `inner_html`, `outer_html`, `set_inner_html`, `set_outer_html`, `insert_adjacent_html`, `parse_html_unsafe`: what HTML checks and changes around hatch's parsing and writing |
| `elements` | `Elements {new, process, run_microtasks, selectedness, left_out}`: the steps of select, option and selectedcontent that change the tree, run over the DOM's effects; and the nodes that a parser left out of the tree, for the host to release |
| `xml` | `parse(dom, content_type, bytes)`: an XML 1.0 file with namespaces, as a document tree, or `Refused {Xml(vertebra::XmlError), TooLarge}`, which leaves no node behind. The can vertebra ([cans.md](cans.md)) reads it, checks that it is well formed and reads nothing outside of it; bytes that are UTF-8 are read as that, whatever encoding they declare. Comments, processing instructions and the document type are left out of the tree, whose nodes share the name of a namespace. For the SVG files that `img` elements show and the XML documents of frames |

A host drives a document's parse as navigation does: `feed` the bytes, `end`, then `run` until `Done`. At `Script(element)` it prepares the script, which
may call `write` (document.write); `run` then parses what was written and no more, until the host calls `script_done`. document.open makes a
`script_created` parser, whose input takes writes at its end until document.close puts an explicit EOF there with `close_script_created`. A document of
text is the same parser's, given its text as markup that stands for it.

**A limit stops the parse** with one of hatch's errors: `TooManyNodes`, `TooDeep`, `TooManyAttributes`, `TooMuchCopying` or `TooMuchPatching`
([api-reference.md](../crates/flint/docs/api-reference.md#limits) has their values). `flint_webapi`'s `nodes::unread` ends the page then, with a line in the console for each.

Tests: `rack test` in `crates/html` (T01's ordering, document.write, fragments, markup that script sets, inputs made to be slow, and XML files), hatch's own,
which its repository runs, not flint's build, and `//tests/html5lib:html5lib_test`, which runs the frozen manifest's data-only html5lib tree-construction
cases as WPT's `resources/test.js` compares them (docs/conformance.md).

## The `flint_css` crate

`crates/css` is `#![total]` and [proved](trust-register.md#what-proved-means): the DOM, its style sheets and the viewport become the computed style of each
element, by a deterministic cascade (F09, §6's CSS contract). It reads the tree of a `nest::node::Dom`. Numbers are
exact fixed-point values in millionths (`text::Num`), since CSSOM serializes at most six decimals; only the components of
colors are doubles, those of the can coral ([cans.md](cans.md)).
A session's style sheets hold at most `sheet::MAX_RULES` (100,000) rules, and declarations and parts of values that come to
`sheet::MAX_WEIGHT` (2,000,000) together, which bounds their memory. `Block::weight` counts them, and as one part each 25 characters of a
custom property's name and of a text that waits for its element (a custom property's value, or one with `var()` or `attr()`), once for
the longhands of one shorthand. A sheet is parsed no further than just past either, and `flint_webapi` then ends the page with RESOURCE_LIMIT.

| Module | Public interface |
|---|---|
| `text` | code-point strings (`Text`), `from_dom`, `to_dom`, `from_utf8`, ASCII case helpers; `Num` (`of_int`, `ratio`, `add`, `mul`, `div`, `write`: CSSOM's number serialization) |
| `token` | `Token`, a view on a token of the can snip ([cans.md](cans.md)) with what this crate asks of one: `value` as code points, `num` in millionths, `is_ident`, `is_function` and `is_delim`; `Kind` |
| `parse` | `Stream {new, with_tainted, of_dom, stylesheet, one_rule, contents, rules_in, declarations, declaration, declaration_list, split_commas, text_of, closed_text_of, nth, unicode_ranges, possible, ...}`, `Rule`, `Decl`: CSS Syntax 3's rules and declarations as the can snip finds them, by the numbers of their tokens. Whoever takes a declaration says if it is not valid, and its text is then read again as a rule |
| `selector` | `parse`, `parse_text` (querySelector's parse), `parse_supported` (`@supports selector()`) and `serialize`, over the `Selectors` of the can forage ([cans.md](cans.md)), which reads, weighs and writes them; `Namespaces`; CSSOM's `write_ident` and `write_string` |
| `matching` | `may_tell_apart` and `between`: whether selectors may match otherwise in one `forage::State` than in another, which decides whether styles are computed again; `is_auto`, `reads_rtl` and `strongly_rtl`, of the direction of a text; `refusal`. What matches is found by the can forage's `Finder` |
| `attr` | `attr()` (CSS Values 5, "Attribute References"): `has_attr` and `all_valid` at parse time (a declaration whose every `attr()` matches the argument grammar is parsed once substituted, as one with `var()` is), `parts`, its arguments; `Attributes`, an element's attributes as it reads them; `asked`, which attribute it asks for and as what: a string (untyped or `raw-string`), a number, a dimension (`<attr-unit>`) or a value of a `type()` syntax. `cascade` substitutes it, the `var()` and `attr()` in the attribute's own value too, by its fallback where the attribute is missing, does not parse so or depends on itself. The text it gives is marked (`parse::Stream`'s `tainted`), and no URL is parsed from it |
| `values`, `calc`, `color`, `grammar` | specified values (`Value`, `Cv`, `Unit`) and their serialization; math functions (`calc`, `min`, `max`, `clamp`, `sign`, `abs`) with CSS Values 4's simplification, `infinity`, `-infinity`, `NaN` and the negative zero within a calculation (at its top an infinite value is 2^25, an angle 33554160deg, NaN zero), units converted by their exact ratios in millionths; and CSS Values 5's `sibling-index()` and `sibling-count()`. Two things differ from the standards: `sign()` takes a percentage where nothing can resolve it, and `sibling-index()` and `sibling-count()` are taken within a math function alone; CSS Color 4 and 5 colors (`Color {value, of, to_rgb8, resolve}`, `value` being the can coral's color, which has the spaces, their conversion, gamut mapping into sRGB by CSS Color 4's Binary Search Gamut Mapping with Local MINDE, the one of its three algorithms Flint uses wherever a color is gamut mapped, and mixing, which `color-mix()`, animations and gradients share: every form, `color-mix()` and relative colors among them, a color function whose math functions need the element's units kept as written until `with_units` is given them, a color function that depends on `currentcolor` kept as written until `resolve` is given it; a relative `rgb()`, `hsl()` or `hwb()`, and a mix in `srgb`, `hsl` or `hwb`, resolved to `color(srgb …)`); the shared grammars (positions, images: URLs, `image-set()`, `image()`, `cross-fade()`, `light-dark()`'s image form (its light image, `none` as `image(transparent)`), and linear, radial and conic gradients, repeating or not, with a color interpolation method before or after their geometry; shadows, 2D transforms, easing, grid tracks and lines, font families, box alignment) |
| `colorform` | the declared values of `color-mix()`, `light-dark()`, `contrast-color()` and relative colors as text (CSS Color 5 §9), which `Color` keeps in `written` until it is computed |
| `space` | fixed-point numbers with 32 fraction bits, in which geometry and animations are worked out: `mul`, `div`, `ratio`, `sqrt`, `log2`, `exp2`, `sin_cos`, `atan2`, `to_real` and `of_real`, to doubles and back, and `geometry_of_real`, `of_real` for the geometry of a page, at most 2³⁰ in size |
| `change` | `Change`, what `Computer::time_changed` says became another in the document's styles: nothing; transforms and opacities alone, with the elements, for which the boxes stay in the flow that they are in (`flint_layout::place::stir`); what is only painted, for which they are made again on the same layout; or more. A property that is on neither list counts as more |
| `animate` | CSS animations and transitions: `ease` (CSS Easing 1's keywords, `cubic-bezier()`, `steps()`), `interpolate` (computed values component by component, discretely otherwise), `sample` (the timing model's phases, iterations and directed progress), `apply` (a style's animations sampled at `Computer::time`, which `Computer::style` does; a keyframe's `!important` declarations ignored and a property an `!important` declaration won left), `animation_events`, `Transition {value_at, events}` |
| `ua` | the style sheets of the HTML Standard's Rendering section (`SHEET`, `QUIRKS`, `DROP_DOWN`, `HINTS`, `BORDERED`, `LATER_HINTS`), generated by `tables/css/ua.py` from deps.lock's snapshot |
| `ua_svg` | `SHEET`: the rendering rules of SVG 2's user agent style sheet (Appendix A), written by hand: inner `svg` and the other viewport elements clip, never-rendered elements do not display; `REPLACED`: CSS Overflow 4 §3.1's rule that HTML's replaced elements clip their overflow |
| `svg` | `Affine`, an affine transform in fixed point that css and the crates over it share (`IDENTITY`, `multiply`), and `affine`, which makes one of a matrix of the can squiggle ([cans.md](cans.md)). squiggle reads what SVG writes in attributes: transform lists here, path data, `points`, `viewBox`, `preserveAspectRatio` and lengths in layout and paint |
| `props`, `shorthand` | the 195 longhands (`PROPS`, `lookup`, `prop`, `initial`, `parse_longhand`, given the style sheet's namespace prefixes, which an `attr()` name may use, `physical` for the logical properties), the legacy aliases CSS requires (`ALIASES`, `unalias`: `word-wrap`, `grid-row-gap`, `grid-column-gap`, `grid-gap`) and the shorthands (`SHORTHANDS`, `expand`, `serialize`); `Specified` (a CSS-wide keyword, a value, or `Waiting`: the text of a value with `var()` or of a custom property, the namespace prefixes it was declared with, and `Holds`, what the text has in it, read once as it is parsed) |
| `decl` | `Block {parse, parse_text, set_property, get_property_value, get_property_priority, remove_property, length, item, css_text, set_css_text}`: CSSOM's declaration blocks; `parse` takes the namespace prefixes of the style sheet the block is in, and a style attribute's or CSSOM's block has none |
| `sheet` | `Sheet {parse, parse_dom, insert_rule, delete_rule, css_text, selector_text, set_selector_text, list}`, `Rule` (style, @import, @media, @supports, @layer, @namespace, @font-face, @keyframes), `List`, `Origin` |
| `media`, `supports`, `fontface` | `MediaList {parse, matches, serialize, items}` with `Env` (viewport, color scheme); `condition`, `supports_property`, `supports_condition` (`@supports` and `CSS.supports`); @font-face descriptors |
| `cascade` | `Styles {new, add_sheet, collect, cascade}`, `Collected`, `Element`, `Cascaded` (with which longhands an `!important` declaration won, which animations leave); `compute_customs` and `substitute` (custom properties and `var()`) |
| `matched` | `Matched`: the steps that selectors' long questions take, and once those about one come to eight times the nodes of the tree, which elements it matches, asked of all by one `Finder` and kept as long as the styles are. So a page is styled in steps that grow with its nodes times its selectors, also where many elements stand beside many comments |
| `memo` | `Memo`, what the last 16 long values with `var()` came to (1,024 characters or more, as written or substituted), taken again by each element for which every custom property that the substitution looked up has the same shared text; none with `attr()` |
| `computed` | `compute`, `Style`, `initial_style`; `resolved` and `resolved_by_name` (getComputedStyle's values) with `Used`, the used values layout supplies; `FontMetrics` (the x-height, "0" advance and normal line height of an element's first available font, `FontQuery`, which `ex`, `ch` and `lh` resolve against; layout's `text::CssMetrics` gives them from the fonts) and `NoFontMetrics` (half an em, as CSS Values 4 allows when there are no fonts, and lines of 1.2em) |
| `hints` | `hints`: the presentational hints the HTML Standard states in prose; `integer`, `non_negative_integer`, `dimension`, `legacy_color`, `legacy_font_size` |
| `document` | `Computer {new, style, pseudo_style, get_computed_style, invalidate, time, state}`, `style_element_sheets` (of the HTML and SVG `style` elements `has_style_sheet` says have one), `StyleAttribute` with `style_checked` and `set_style_checked` (whether the declarations of a `style` attribute count): a document's sheets and its elements' computed styles at its time (seconds, its animations sampled then), each method given the `FontMetrics` to measure `ex` and `ch` with; `state`, what has the pointer and the focus and what the URL names |

The longhands are those F10's layout and F11's rendering use, with the counter properties (`counter-reset`,
`counter-increment`, `counter-set`, read with `counter()` and `counters()` in `content`) and the individual 2D
transform properties (`translate`, `rotate`, `scale`); a declaration of any other property is unsupported, so
invalid and ignored (§9 F11). The selectors are F09's, with `:scope`, `:enabled`, `:active`, `:focus-visible`, `:target`, `:link`, `:any-link`,
`:visited` (which never matches: every link is unvisited, the privacy Selectors 4 #link requires) and `::before` and `::after`; any other pseudo-class or pseudo-element makes a
selector invalid. Media queries evaluate `width`, `height`, `orientation` and `prefers-color-scheme` against the
configured viewport and the light color scheme; any other feature is unknown, so false.

A host builds a `Computer` for a document, adds the sheets of `<link>` elements and `@import` rules it loads
(`styles.add_sheet`), and calls `invalidate` when the DOM, a sheet, the element state or the viewport changes. The
resolved values of `width`, `height`, the margins, paddings and insets are their used values for a rendered element,
which layout gives through `Used`; without layout they are the computed values. Every walk is bounded: selector
and calc nesting at 32, @import at 16, and var() substitution at 32 levels and a million code points. A selector may take
268,435,456 steps (`forage::MAX_STEPS`), asked of one element or, by `matched`, of the whole tree. Past that no style is worked out
any more (`Computer::has_refused_selector`), and `flint_webapi` ends the page with RESOURCE_LIMIT and a line in the console that names the limit: as
it loads, where script asks for a style or a layout, and once the styles of a page that has loaded are worked out again
(tests/page/limits_test.py, `named`).

Tests: the crate's own, by `rack test` (T04's selector and cascade tests: matching of every F09 selector and its case rules,
specificity, the cascade's order through importance, the style attribute, layers, specificity and order, the revert
keywords, inheritance, custom properties, media queries, computed values, shorthand serialization, and invalid CSS
ignored), `//tables/css:ua_sheet_test`, and `//tests/wpt_css:wpt_css_test`, which
runs the frozen CSS manifest's css-values pages as WPT's parsing and computed-value helpers check them
(docs/conformance.md).

## The JavaScript engine's crates

The engine of F05 is a set of crates under `crates/js`, each `#![total]` and [proved](trust-register.md#what-proved-means). Source text flows through them
in this order: the can `diamondback` makes a syntax tree with the grammar's early errors; `flint_js_compiler` analyses
its scopes, applies the early errors that need them, and emits a `flint_js_bytecode::Unit`; the `flint_js` crate runs units.
The leaf crates never call user code: `js_number` (digits to doubles),
`js_math`, `js_bigint` (what BigInt adds to the can mathcan's integers, and Number formatting), `js_string` (UTF-16 text over
the can unicoil's case mapping and normalization), `js_date` and `js_intl` (ECMA-402's locales, and numbers and dates as languages
write them, over the cans polyglot and sundial). Identifiers and regular expressions have Unicode 17.0.0's data, strings 18.0.0's
(docs/trust-register.md says why).

| Crate | Public interface |
|---|---|
| `flint_js_compiler` | `compile(source, tree, Goal, strict) -> Unit` or a `CompileError` (`Pattern`, for a regular expression that is not valid, `TooDeep`, `Limit`), for a Script, Module, eval or dynamic function; `regexp::compile(pattern, flags) -> (Flags, Regex)`, for literals and RegExp objects, over the can `strike`, which matches |
| `flint_js_bytecode` | `Unit` (codes, strings, BigInt and RegExp literals, templates, scopes, a script's `Declarations`, a module's `Module` record) and `Op`, each op's stack effect documented with it |
| `js_math` | the Math functions that are JavaScript's own, on double bits: `round`, `sign`, `clz32`, `imul`, `pow`; and `Random` |
| `flint_js` | `Agent<H: Host>`, made by `Agent::new(host)`, whose realm is 0, or by `Agent::with_library(host, library)`, whose realms have `Intl`: a `Library` is the packaged file of languages and time zones, for a session's locale and time zone, and without one the methods named toLocaleString are those of ECMA-262 alone. If the library lacks a language or a time zone that a script needs, the agent calls the function `bringer` of its host with the record's number, as it calls any, and the host gives it to `agent.library`; one that is still lacking ends the task with `Defect`; `create_realm() -> realm` and `enter_realm(realm) -> realm before`, for code to run in another realm; `use_global_proxy(given) -> proxy`, the object that stands for the current realm's global object in script, `given` being one that stood for another realm's until now; `retire_realm(realm)`, whose intrinsics then live while script can reach an object of the realm, and `take_dead_realms()`, those that it cannot reach any more; the trait `Host`, which is a `Clock` with `call(agent, id, function, this, arguments, new_target, budget)`, run for each function made with `Builtin::Host(id)` or `Builtin::HostConstructor(id)`, during which the collector keeps what the function allocates and what `get`, `call` and `construct` give it, and what it hands to `keep`, `trace(out: &mut Roots)`, the values it keeps for the collector (`values` always, each of `links` while the object beside it lives, and those of `realms` while an object of the realm beside them does; `heap.take_freed()` then gives the platform objects that collections freed), and `may_compile(realm, source, place) -> bool`, asked before eval or Function compiles a string in a realm, an EvalError if not (§19.2.1.2); `Kind::Platform {class, handle}`, a host's object, read by `platform_object(value)`; the trait `Clock` (`now() -> Option<i64>`, milliseconds since the epoch), which Date.now, `new Date()` and `Date()` read at each call (§21.4.3.1, F06), a clock that cannot be read stopping the task with `Defect`: the host gives a real clock (the Test262 runner's, from `SystemTime::checked_now`), a unit test a fixed one, so the crate itself stays confined; `parse_script(source) -> unit` and `evaluate_script(unit)`; `parse_module(source) -> module`, `default_export_module(value)` (a JSON module's record), `run_module(module) -> promise`; `take_requests() -> Vec<LoadRequest>` and `finish_load(id, module or error)`; `run_jobs()`. Each fails with an `Abrupt`: `Throw(value)`, or the limits `Fuel`, `Heap` and `Defect` |

### Implementation-defined behaviour

`Date.parse`, and `new Date(string)`, accept the Date Time String Format (§21.4.1.32) in all its forms and the forms
that `Date.prototype.toString`, `toDateString` and `toUTCString` give, which ECMA-262 2026 §21.4.3.2 requires to read
back. §21.4.3.2 lets an implementation have formats of its own. Flint has those that pages write most and all browsers
read alike (`crates/js/date/src/written.rt`), in English and with letters of any case; the whole string has to fit:

```text
date [[","] " " time]
date   M "/" D "/" YYYY
       month " " D [","] " " YYYY
       D " " month [","] " " YYYY
time   h ":" mm [":" ss] [" " ("AM" | "PM")] [" GMT" [("+" | "-") HHMM]]
```

M, D and h have one or two digits, and a month is its name or the first three letters of it: `1/5/2027`, `January 5, 2027`,
`5 Jan 2027 1:07 PM`. It is local time but with GMT, and 00:00 without a time. Any other string is NaN, as is a day that its month
does not have (`2/30/2027`), an hour out of its range and a year of two digits: nothing is guessed. Local time is that of the agent's `zone`, a time zone of the can `sundial`, or UTC without one.

The texts of `Intl`, and of the methods named toLocaleString, are implementation-defined (ECMA-402 2026 §4.4). Flint has those of Unicode CLDR 49 as
UTS #35 says to put them together, with a plain space where CLDR has a narrow one before `PM`, as browsers write it. `hour12: true` counts hours from 0 in Japan and
from 1 elsewhere. A locale that is asked for and not there gives the session's.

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

What is compiled is a unit, and the agent has each by a number (`Units`). A unit, and a module's record, lives as long as the realm that it was loaded in, whose
objects its functions are: once the host has let go of a realm's window (`retire_realm`), and a collection finds no object that was made in the realm, `take_dead_realms`
lets go of its units and modules with it. The number of one that is gone is given to no other. What runs or waits keeps its realm by its environments, which end at the
realm's global object. So a page that keeps one object of a frame's document keeps the scripts of that document. Texts and code are not in the heap, so the host asks for
a collection itself where a window is gone: once a quarter of the texts that the page may have came, or the heap grew by a quarter of its budget, since the last
(`flint_webapi::window::step`).

### Limits

Each task runs within docs/specification.md §11's limits, which the `flint_js` crate's agent enforces. A task is one call
of an entry point of the agent that runs code: `evaluate_script` (a script and the jobs it queues), `run_jobs` (a
microtask checkpoint, the jobs that loads and timers queued), `finish_load` (a module the host loaded, and the
loading it continues) or `run_module`; each starts with the whole fuel.

| Limit | Value | When it is reached |
|---|---|---|
| Fuel | 10,000,000 steps per task (`FUEL`), or what the host sets (`Agent::task_fuel`) | the task stops; no `catch` sees it |
| Stack | 1,024 function activations at once | a RangeError, which code can catch |
| Heap | 128 MiB of JavaScript heap (`HEAP_LIMIT`), or what the host sets (`Heap::limit`), at most 512, live or not yet collected | the task stops; no `catch` sees it. That is the cap whatever the collector does: it reserves 16 MiB of it, collecting at the latest once the heap is within 16 MiB of the cap, and a task that starts there collects first |
| A match | 128 MiB for the ways that a regular expression may still go back to, beside the heap: up to 1.4 million iterations of a quantifier over a group. One over a single character, as `.*`, keeps the same few bytes for any length | the task stops as for the heap |

A fuel step is charged for each call or construct, each backward jump of the bytecode (one per loop iteration), and
each unit of a builtin's or the regexp matcher's work (an element visited, 64 code units of text scanned or written,
64 matcher instructions, 64 steps of the can forage's `Finder` for querySelector, querySelectorAll, closest and matches). Compiling a pattern is work on its text, paid by the 64 code units, and the attempt
RegExpBuiltinExec makes at each start position is one matcher instruction. The ops between two of these are not
charged: there are at most as many as the code has, since only a backward jump or a call can run an op again. Every
unbounded computation therefore pays for each round it makes, which is what the budget bounds, while a loop of a
million short iterations costs a million steps rather than ten million. Charging one step per op would bound the
same computations but spend the budget on straight-line code; Test262's generated property-escape tests loop over
every code point in script and fit only with the first accounting. A BigInt is charged by the
work that its size gives: 512 products of two of its 32-bit limbs are a step, as in multiplying, 128 where its digits are written, and 64 in dividing. So three powers of 4,096 bits modulo such a number, as logins have them, go through in a task. Text is charged by the 64 code units for the same
reason: work on text is still paid in proportion to its length, but a call on a short string costs its call's step,
and Test262's URI tests, which decode every four-byte UTF-8 sequence one call at a time, fit. The matcher is charged
by the 64 instructions for the same reason: a match pays in proportion to the instructions it runs, backtracking
included, and Test262's property-escape and character-class-escape tests, which match patterns against every code
point, fit. §11's wall-clock deadline stays authoritative over the fuel: a task may take as long as its fuel times the longest run of ops
between two charges, which for a long loop body is many minutes, and it is the deadline of the command, kept from outside the worker, that
bounds its time.

## The `flint_webapi` crate

`crates/webapi` is `#![total]` and [proved](trust-register.md#what-proved-means): the bindings of the DOM, fetch, timers and storage to a page's
JavaScript realm (F06–F08, F14). `Window` is the engine's host in a page: its functions are unconfined, since they read
the monotonic clock and the time of day, and every call of them ends, script they call back into running on the
activations that are left (`proofs/Invariants/Window.antt`).

| Module | Public interface |
|---|---|
| `activation` | `note(agent, type, values)`: an event that the user made, which counts for its document, those around it and those in it that are of its origin; `counts(then, now)`, for 5 seconds; `member`: `navigator.userActivation` (HTML §6.4) |
| `base64` | `btoa(units)`, `atob(units)` (none for an InvalidCharacterError): HTML §8.4, by the can basilisk ([cans.md](cans.md)) |
| `blob` | `Blob {bytes, kind, new(parts, type, native), slice(start, end, content_type), size}`, `File {blob, name, last_modified}`, `Part`, `normalize_type`, `native_line_endings`, `Store {new, add(origin, realm, uuid, blob) -> url, resolve(url), revoke(url, origin), unload(realm), bytes}`, `MAX_BLOB_BYTES` (16 MiB, for one blob and for a page's store): Blob, File and blob URLs (File API §3, §4, §8) |
| `body` | `FormData {new, append, delete, get, get_all, has, set}`, `Entry`, `Value`, `Given`, `create_entry(name, value, filename, now)`, `multipart(entries, boundary)`, `crlf`, `scalar`; `Init`, `extract(init, boundary) -> Extracted {bytes, kind}`; `parse_multipart(bytes, boundary, now)`, `form_data_of(bytes, mime_type, now)`, `utf8_decode`: FormData's entry list (XHR §5), the multipart/form-data encoding (HTML §4.10.21.8), extracting a body with type (Fetch §5.2), and the Body mixin's formData() and text() (Fetch §5) |
| `canvas` | `Canvases {shows(element), picture(element), forget}`: the bitmaps of the canvases that have a context; `member`, `of_node`, `attribute_changed`: `getContext`, the 2D context, ImageData and TextMetrics (HTML §4.12.5), over `flint_paint::canvas`. A drawing may take as much work as the task's fuel still pays for, 17 of `flint_paint::canvas`'s to a step, and is then paid by what it took; one that would take more draws nothing and ends the task. What only adds to a path is paid by its call. The 10 million steps of a task reach the most that a path keeps, 56 MiB for each canvas, and a path grows with `limits.taskSteps`; what it and many canvases' paths keep is bounded by the session's memory alone |
| `caret` | `moved(text, at, step, forward)`: where a step by a character, a word, a line or a row leads; `word_at`, `line_at`, `splits_pair` |
| `clipboard` | `fire(agent, target, kind, transfer)`: `copy`, `cut` and `paste` with their DataTransfer, and what came of them; `Transfer`; `member` |
| `broadcast` | `Channels`, a page's and its frames' BroadcastChannels; `member`; `told`, what another page said on one; `hear` and `done`, for the task of a message; `MAX_CHANNELS` (1024) (HTML §9.5) |
| `clone` | `serialize(agent, value, ports, budget) -> Parts` and `deserialize(agent, parts, ports, budget)`, which reads the parts once; `deserialize_foreign(agent, parts, budget)`, for what another page sent, which makes at the most half of what the heap has left: structured cloning (HTML §2.7). The parts are of no realm, and name a port that goes along by its place. They are outside the heap, and counted as they are written: `MAX_PARTS_BYTES` (64 MiB) for those of all messages that wait and of what is being copied; `clone(agent, value, budget)` does both at once |
| `collections` | `List`, `Lists`, `install(agent)`, `list(agent, List) -> Value`, `platform(agent, value) -> Option<(class, handle)>`, `trap`, `member`, `of_node`: NodeList, HTMLCollection, NamedNodeMap, DOMTokenList and DOMStringMap, each an engine Proxy whose handler is the host's own, so that their indexed and named properties are live (Web IDL §3.9) |
| `dialogs` | `member`: `alert`, `confirm` and `prompt`. Script waits in them for the supervisor's reply to a request of the page's (`Line::ask`), which comes when the host has answered |
| `console` | `Console`, `member`: console's functions, which write text to the page's messages (Console §1) |
| `construct` | `request_url`, `referrer -> ReferrerInit`, `mode`, `cache`, `method`, `no_cors_method`, `body`, `response_init`, `redirect_status`, `is_reason_phrase`, each a `Thrown` (TypeError or RangeError) when it fails: the checks of the Request and Response constructors (Fetch §5.4, §5.5) |
| `cors` | `needs_preflight`, `preflight_headers`, `preflight_allows -> Option<Allowance {methods, header_names, max_age}>`, `check(response_headers, origin, Credentials)`, `exposed_names`, `basic_filtered`, `cors_filtered`: the CORS protocol (§3.2, §4.9, §4.10) |
| `crypto` | `uuid(random) -> Vec<u8>`, `random_values_allowed(ArrayKind, byte_length) -> Result<(), Refusal>`, `MAX_RANDOM_BYTES` (65536): randomUUID and getRandomValues (Web Cryptography §10.1) |
| `csp` | `List {csp: Rc<muzzle::Csp>, integrity}`, whose policies a document's open fetches share; `List::none(origin)`, `add_meta(content) -> bool`, which takes no policy longer than `MAX_META` (64 KiB); `unimplemented(list)`: a directive that has a document refused; `upgrades(list)`: whether it upgrades its insecure requests; `check_inline`, `check_form`, `kind_of(destination)`: Content Security Policy Level 3, by the can muzzle ([cans.md](cans.md)), whose own `check_request` and the like callers ask for the rest |
| `cssom` | `Styles {attach(element, sheet, url, origin_clean, title, alternate), import, detach, used, ...}`, `PageSheet`, `Declarations`, `Used`, `sheet_object(agent, number)`, `module_sheet(agent, source, base)`, `property`, `is_styles`, `member`, `of_node`: the page's style sheets and which of them count, their rules and declarations as script sees them, the sheets a document adopts, and getComputedStyle, over `css` (CSSOM §6, §7) |
| `details` | `Details`, `changed(agent, element)`, `run_task`, `TOGGLE_TASK`: the toggle event of a `details` element (HTML §4.11.1) |
| `drawing` | `read(bytes, fragment)`: an SVG file as a `flint_layout::svg::Drawing`: its `use` elements hold copies of what they name, `:target` is what the URL's fragment names, no script runs and nothing is loaded; `size(drawing)`: its natural size, or what the default object size of 300 × 150 gives it |
| `dynamic` | `Document {xml, throw_counter, ignore_destructive_writes, unload_counter, active_parser_aborted}`; `open -> Open`, `write -> Write`, `close -> Close`, each or a `Refusal` (InvalidStateError, SecurityError), and `text`: dynamic markup insertion's decisions (HTML §8.4) |
| `encoding` | `Decoder {new(fatal, ignore_bom), decode(bytes, stream) -> Option<Vec<u16>>}`, `encode`, `encode_into(source, capacity) -> (bytes, read)`: TextDecoder and TextEncoder for UTF-8 (Encoding §4.2, §7); `declared` and `prescan`: the encoding that a document declares, by its header, its byte order mark and its first bytes (HTML §13.2.3) |
| `encodings` | `LABELS`: the Encoding Standard's labels, generated |
| `event_loop` | `EventLoop {new, queue(id, now), set_timer(Handler, timeout, repeat, now), clear_timer, start_timer, finish_timer, request_frame, take_frame, begin_frame, want_frame, next(now) -> Next, trace}`, `Next` (`Task(id)`, `Timer(handle)`, `Frame`, `Wait(until)`, `Idle`), `relative_time(now, origin)`, `MAX_TIMERS` (256), `FRAME`, `RESOLUTION` (100 microseconds): the queued tasks, timers and animation frame callbacks, what became due first running first (HTML §8.1.7, §8.6, §8.11) |
| `events` | `Events`, `member`, `create_event`, `fire(agent, target, shown, type, interface, (bubbles, cancelable), values, budget) -> bool`, `handler(agent, receiver, place, new)`, `body(dom, document)`, `WINDOW_TARGET`: the Event interfaces and their dictionaries, EventTarget, event handler attributes, and firing an event at a node or at an object of the page's (DOM §2, HTML §8.1.8) |
| `exception` | `throw(agent, name, message) -> Abrupt`, `quota_exceeded(agent, message) -> Abrupt`, `construct`, `attribute`, `code(name)`: DOMException and QuotaExceededError (Web IDL §2.8, §3.14) |
| `fetch` | `Fetcher {new(Request, Client), start, received(cache, preflights, Outcome, request_time, response_time), takes_head, head, body_came, blob, violations, entry}`, whose times are milliseconds since the epoch, and the `Step` it asks of its host (`Send(Exchange)`, `Blob(url)`, `Done(Response)`); `Request` (method, URL list as `url` and `earlier`, headers, body, origin, destination, `Mode`, credentials, `RedirectMode`, `CacheMode`, `Referrer`, the use-CORS-preflight and unsafe-request flags, integrity, nonce, `Tainting`), `Client {origin, csp, generation, accept_language, referrer_policy, entries}`, `Response {kind: Kind, failure: Option<Failure>, status, status_message, url_list, headers, body, exposed}` and what a script sees of it (`visible_status`, `visible_status_message`, `visible_url`, `visible_headers`, `visible_body`, `redirected`), `Outcome`, `PreflightCache`, `is_bad_port`, `is_script_like`, `is_null_body_status`, `MAX_REDIRECTS` (20): Fetch's main fetch, scheme fetch, HTTP fetch, HTTP-redirect fetch, HTTP-network-or-cache fetch and CORS-preflight fetch (§4), with the page's memory cache (D13). A data: URL is read by the can canister ([cans.md](cans.md)), and one whose body has more than `MAX_DATA_BODY` (16 MiB, §11's decoded resource) is a network error |
| `files` | `member`, `blob_of(agent, value)`, `blob_object`, `entry_value(agent, handle, index, budget)`, `fulfilled(agent, value)`: Blob, File, FormData and blob URLs as scripts see them |
| `float` | what floats over the page for a user who sees it live (`Window::live`), each with a place and a picture of its own: `open(host, select)`, the list of a drop-down box, which the pointer and the keys go to first (`at`, `go_to`, `step`, `seek`, `scroll`, `take`), and `tell(host, control, text)`, why a control is not valid; both no larger than a picture may be at the scale, a list no wider than the view or its box; `picture(host) -> Option<Shown {x, y, picture}>`, `close`. Neither is in a screenshot |
| `live` | what a user who sees the page live is to be shown: `show(host, Some((viewport, scale)))` or `None`; `Live::next(host, now) -> Option<Change {page, floats, shape, caret}>`, nothing painted where nothing changed that a picture is made from, and else the smallest rectangle around what did, a `Part {whole, x, y, width, height, pixels}` in device pixels; `wait(now)`, until the next may come, 60 in a second; `MOST` (3840 × 2160) |
| `geometry` | `member`: the geometry and scrolling members of CSSOM View, and DOMRect; `scroll(agent, element, to, by)`, `into_view`, `run_steps` (the `resize`, `scroll` and `scrollend` events of a frame, those of media queries, and then those of animations), `element_at(host, x, y)`, `bounding_rect`, `mouse_place` |
| `headers` | `get(list, name)`, `normalize`, `is_nosniff`, `referrer_policy`, `extract_mime_type`: what Fetch, its MIME types and Referrer Policy read of a header list, which is the can copperhead's `Headers` ([cans.md](cans.md)), whose names, values, methods, token lists and ranges the other modules use themselves; `is_cors_safelisted_method`; and the guards (`is_forbidden_request_header`, `is_forbidden_response_header_name`, `is_cors_safelisted_request_header`, `cors_unsafe_request_header_names`, `is_no_cors_safelisted_request_header`, `is_cors_safelisted_response_header_name` and the rest); `Guarded {new(Guard), append, delete, get, get_set_cookie, has, set, pairs}` with `Guard` and `Thrown`: Headers objects (§5.1). A request's list takes 64 KiB and any other 256 KiB, by copperhead's count; a header past that is a RangeError |
| `history` | `History {new(url, before, after), set_place, take_changes -> Vec<Change>, take_navigations -> Vec<Navigation>}`, `navigate`, `traverse`, `restore_state`, `Navigation` (`To {url, replace}`, `Reload`, `Traverse(delta)`), `note_submission`, `may_redirect`, for the forms that are on their way, here or in another page's window; `member`, `run_task`, `OWN_TASK`: location and history: what keeps the document is done here (fragments, pushState, going back, with popstate and hashchange), and what leaves it is given to the page's host (HTML §7.2, §7.4) |
| `forms` | what controls hold: `value_of`, `set_value`, `selection_of`, `is_checked`, `options_of`, `choose`; `validity`, `check`, `check_form`; `submit`, `entries_of`, `reset`; `edit` and the moves of the insertion point; `shown`, what a control's box shows |
| `controls` | `member`: the members of forms, controls, options, labels and ValidityState (HTML §4.10) |
| `hand` | `take(agent, event)`: an event of `input`, in a task of its own; `click_at`, `key_down`, `key_up`, `insert`, `go`; `Hand`, what is held: the buttons, each with the document that it went down in, which alone hears of the pointer until they are up; `Pointer` |
| `input` | `click(agent, element)`, `press(agent, key)`, `type_text(agent, text)`: the operator's pointer and keyboard; `Input`, `state(host)`: what has the pointer and the focus, for selectors; `activated_by`, `activate`: what a click activates and what that does; `show_fragment`; `cursor(host)`, the name of the pointer's shape over what it is on; `point_out`, a point of a frame in the page's viewport; `member`: `focus`, `blur`, `click`, `tabIndex`, `activeElement` |
| `html_api` | `Implementations`, `without_node`, `of_node`: what Document, DOMImplementation and HTML's elements add to the node tree's members |
| `hyperlink` | `member(agent, id, element, arguments, budget)`: the parts of the URL of an `a` or `area` element (HTML §4.6.3) |
| `importmap` | `parse(units, base) -> Result<ImportMap, Error>`, `empty`, `merge(old, new, resolved)`, `resolve(map, base, specifier, resolved) -> Result<Url, Error>`, `resolve_url_like`, `integrity`, `Resolution`: import maps (HTML §8.1.5.3) |
| `interfaces` | `INTERFACES`, `MEMBERS`, `FUNCTIONS` and the tables and constants beside them: the page's Web IDL interfaces, which `tables/webapi/generate.py` writes from the profile |
| `json` | `parse(units) -> Option<Document>`, `Document {nodes, node, member}`, `Node {kind, string, keys, children}`: JSON parsed to an Infra value as JSON.parse reads it |
| `loading` | `Kind {Html, Text, Image, Xml, Other}`; `kind_of(headers, start) -> (Kind, type)`: what a response is shown as (HTML §7.4.5), by its Content-Type or its first bytes (MIME Sniffing §7.1); `show_image`: the tree of an image's document; `fill` |
| `line` | `Line {new(requests, replies, generation, hosts), trust(bundle, deadline), start(fetch) -> id, pump(deadline), take(id) -> Option<Ended>, head(id), take_bytes(id), abandon(id), which cancels it, abandon_all, exchange(fetch) -> Ended, has_room, address(name), patience}`, `Ended`, `Failure` (`Timeout`, `Network`, `Refused(code)`), `now_ms`, `PATIENCE` (30 s), `MAX_OPEN` (8): the page's exchanges with the network over a pair of descriptors that its host gives it, in `flint_wire`'s frames with `flint_transport`'s payloads. Several are open at once, and script may wait for one until its deadline (a synchronous XMLHttpRequest). `hosts` are the names the page may reach, each with its subdomains, and their addresses |
| `markup` | `member(agent, id, node, arguments, budget)`, `parse_unsafe`: querySelector, querySelectorAll, closest and matches by the can forage's `Finder`, which may take as many steps as the task has fuel for, and innerHTML, outerHTML, insertAdjacentHTML, setHTMLUnsafe and Document.parseHTMLUnsafe over `flint_html`'s fragment parser (DOM §4.2.6, HTML §8.5) |
| `matrix` | `Matrix {elements, is_2d, of_2d, set}`, `object`, `member`: the DOMMatrix that a canvas's `getTransform` gives (Geometry Interfaces 1 §5) |
| `messages` | `Ports`, the ends of the channels of a page and its frames, and the messages on their way; `member`: `postMessage` of a window, MessageChannel, MessagePort and `structuredClone` (HTML §9.3, §9.4); `take_room` and `give_back`, the count of their bytes; `discard(realm)`, for a document that goes; `start(agent, number)`; `run_task`, `MESSAGE_TASK`, which gives a document one message. A port that is transferred is a new object over the same end |
| `mime` | `parse(units) -> Option<mimic::MimeType>` and `is_javascript_essence_match(units)`: MIME types in UTF-16 text, such as an attribute's. The MIME Sniffing Standard's MIME types (§4) are the can mimic's ([cans.md](cans.md)), which the other modules call with bytes |
| `mixed` | `prohibits(client)`, `upgrade(url, Destination, from_image_set, client) -> bool`, `should_block_request`, `should_block_response`: Mixed Content (§4) |
| `modules` | `Modules`, `Origins` (what a script was fetched with), `answer_requests`, `fetch_script`, `inline_script`, `preload`, `arrived`, `settled`, `resolve`, `register`, `origins_of(agent, referrer)`: the page's module map and import map, and the engine's loads of modules; a script element has a module of the map only where the page's policies allow it (HTML §8.1.4, §8.1.5) |
| `allowance` | `Allowance {new, count(most, now) -> Counted}`, `BACK_AFTER` (a quarter of a second): how many requests a document may make at a stretch (`Window::limits`), of which one comes back after each `BACK_AFTER` of the monotonic clock. `Counted` says whether the request is made, and whether the console is to be told that it is not: once, until all has come back |
| `held` | `Held {new, is_due, measured}`, `measure(agent)`, which the worker calls between tasks: after half of `limits.decodedMiB` came since the last time, after an eighth if the page may have three quarters by now, and at most once a second where something was refused, it has the collector run, adds up what the page has (bodies under way and unread, the memory cache, pictures, the text of scripts) and says it with what the page was given by then, as `{"holds":{"bytes","given"}}`. Fonts and blobs are not in the sum, and it is never more than what was given. The supervisor (`gifts.rt`) counts what it gives beside the last such word |
| `net` | `Net {new(generation), take_exchanges -> Vec<(id, Exchange)>, is_busy, cache, preflights}`, `begin(agent, request, Goal)`, `begin_preload`, whose response the first request that asks for the same takes (HTML §4.6.7.18), `run_now(agent, request) -> Response`, `drive(agent, longest)`, which makes the page's exchanges over its line, or in parts, for a host that waits itself, `hear_all`, `send_waiting` and `hand_out`, `terminate(agent, id)`, `stop(agent)`, `received(agent, id, outcome, request_time, response_time)`, or in parts `takes_head`, `head_received`, `body_received` and `body_finished`, `is_refused(agent, request)` (whether the policies refuse what needs no fetch), `member`, `extracted`, `CACHE_BYTES` (16 MiB): fetch, Request and Response as scripts see them; the page's host makes each exchange and gives its outcome, and a fetch ends in a task of the page's own (Fetch §5) |
| `node_api` | `member(agent, id, this, arguments, new_target, budget)`: the methods and attributes of a page's nodes, by their numbers in `interfaces` (DOM §4) |
| `nodes` | `Nodes {dom, document, elements, new, release_if_unseen(node), trace}`, `object(agent, node) -> Value`, `object_or_null`, `constructed`, `node_of(agent, value) -> Option<NodeId>`, `failed(agent, exception) -> Abrupt`: the page's node store and the one script object of each node, those of a tree living and freed together, and its nodes released with them |
| `custom` | `Registry`, a window's `customElements`; `Customs {new, trace}`, what is kept of each custom element and its reactions; `parsed`, `cloned` and `created(agent, node, is, budget) -> Value` for the elements that a parser, a copy and `createElement` made; `begin`, `note(agent, effects)`, `end` and `react`, by which `node_api::settle` runs the reactions of an operation; `by_user`, for one that no script called; `html_constructor`; `member`: custom elements (HTML §4.13) |
| `internals` | `attach(agent, element) -> Value`, `member`, `States`, the set that a CustomStateSet is, and `Said`, what an element says to its form, its value and its fault: what a custom element has of itself (HTML §4.13.7). `input::state` gives the sets to the selectors |
| `observers` | `Observers`, `member`, `notify(agent, budget)`: MutationObserver and MutationRecord, and the microtask that gives each observer its records (DOM §4.3) |
| `origin` | `same_site`, `schemelessly_same_site`: which origins are of one site (HTML §7.1.1) |
| `intersections` | `Intersections`, `member`, `wants_look(host)`, `look(agent, budget)`, `run_task(agent, budget)`: intersection observers and their entries (Intersection Observer). A frame calls `look` once for all documents, after its callbacks and beside `resources::look`: it lays out what changed, asks each observed element how much of it the containers around it leave, up to the root, and queues `NOTIFY_TASK`, which tells the observers. While nothing is observed, or nothing changed since the last look, it does nothing. An observer lives as long as an element that it observes |
| `queries` | `Queries`, `member`, `report_changes(agent, budget)`: `matchMedia` and its MediaQueryLists, each of the viewport as it is when it is asked, and the `change` events of a frame (CSSOM View §4.2). One that has a listener lives as long as its document |
| `packed` | `pack(parts) -> Result<Vec<u8>, Unsendable>` (`Port`, `Long`), `unpack(bytes) -> Option<Parts>`, `MAX_PACKED_BYTES` (1 MiB), with BigInts of 54,000 bits at the most: a serialized value as bytes, for a document of another process. `unpack` takes nothing that `serialize` could not have written, as the sender is not to be believed |
| `pages` | `Pages`, the other pages of the session as far as this one knows them, and what it says to them; `window(agent, realm, place)`, what stands for a window of another page in the document of `realm`; `member`: `window.open`, `opener`, `close`; `opened_for`, for a link or a form that names a new window or another page's, with the form's body; `told(agent, ToPage)` |
| `page` | `Objects`, `install`, `member`, `random_uuid`, `LANGUAGE`: navigator, screen, crypto and the Window's own attributes |
| `realm` | `Interfaces {none, install(agent, secure), prototype(place), object(place), own_properties(place), create(agent, place, handle, prototype, own), inherits(place, ancestor), trace}`: the interfaces made in a realm, over any host (Web IDL §3.7) |
| `reflect` | `attribute(agent, receiver, place, kind, flags, new, budget)`, `base_url(agent, node) -> Url`, `base_changed(agent, element, is_changed)`, which asks the policies of a new base, `base_uri`, `document_url`: attributes that reflect content attributes, and a document's URL and base URL (HTML §2.4, §2.6.1) |
| `refresh` | `parse(units) -> Option<Said {seconds, url}>`, `declare(agent, units, by_meta)`, `come_due(agent, now)`, `go(agent, budget)`, `REFRESH_TASK`, `Refresh {due(loaded)}`: where a document goes by itself once it has loaded (HTML §4.2.5.3, "shared declarative refresh steps") |
| `request` | `Destination`: Fetch's request destinations |
| `pictures` | `Pictures {add(number, picture, readable), hold, release, list(key, number), find(key), style(url, number), styled(url), idle, make_room(most)}`, `Picture {Pixels, Drawing}`, `Key {url, setting}`, `size_in(bytes)` (the size that a PNG or JPEG file says in its first bytes): the decoded pictures of a document and its list of available images (HTML §4.8.4.3.3); what nothing shows shares the page's 16 MiB of memory cache and leaves it first |
| `resources` | `Resources {take_decodes -> Vec<Decode>, take_fonts, has_decodes, delays_load, blocks_scripts, ...}`, `appeared`, `connected`, `disconnected`, `attribute_changed`, `children_changed`, `decoded(agent, number, Option<Picture>)`, `shown_picture`, `natural_size`, `environment_changed`, `look` (the lazy images that came near the viewport, in each frame), `arrived`, `run_task`, `ELEMENT_TASK`: what elements load beside scripts (images, whose requests for one picture share its fetch while it comes, style sheets with their imports, fonts, prefetches and preloads) and their events (HTML §4.2.4, §4.8.4) |
| `script` | `kind(type, language) -> Option<Kind>` (`Classic`, `Module`, `ImportMap`, `SpeculationRules`), `cors_setting(crossorigin) -> CorsSetting`, `classic_request`, `module_credentials`, `placement(Element) -> Placement` (`AsSoonAsPossible`, `InOrder`, `WhenParsingFinished`, `ParsingBlocking`, `BlockedByStyleSheet`, `Immediately`): preparing a script element (HTML §4.12.1.1) |
| `scripting` | `Scripting`, `Content`, `Readiness`, `open(agent, headers)`, `feed(agent, bytes)`, `end`: the one way in for the document of the page or of a frame, whole or in pieces cut anywhere; `begin`, `halt`, `prepare`, `arrive`, `changed`, `meta_pragma`, `run_task`, `PARSE_TASK`: a document's scripts as its page loads: the parser, when each script runs, document.write, and what `meta` elements with an `http-equiv` do (HTML §4.12.1, §8.4, §13.2.6) |
| `sources` | `Written {url, line, column, muted}`, `Shown`, `Sources`, `here(agent)`, `of_error`, `refused`: where the page's scripts were written, which reports and violations show |
| `srcset` | `parse(units) -> Vec<Candidate>`, `source_size`, `select -> Chosen`, `is_supported_type`: which image an `img` element shows (HTML §4.8.4.3) |
| `sri` | `parse_metadata(units) -> tinseal::Integrity`, `matches(bytes, metadata) -> bool`, `may_consume(consumer, existing) -> bool`: Subresource Integrity's checks (§3.3), by the can tinseal; `Policy`: the `Integrity-Policy` header (§3.10) |
| `storage` | `area(agent, Area)`, `member`, `set`, `cookie(agent, document, new, budget)`, and `shared(agent, Shared)`, what other pages changed, under what this one did since (`Lately`), `tell_writes(host) -> bool`, which tells the session what the page wrote: localStorage, sessionStorage and document.cookie, over the page's `storage` and `jar`, `flint_session`'s own (HTML §12.2, §3.1.4) |
| `text` | `utf8(units)`, `units(bytes)`: UTF-16 strings and UTF-8; `whole(units)`, `units_of_whole(bytes)`: a string and the bytes that keep it whole, its lone surrogates too |
| `things` | `Things`, `Thing`, `make`, `new_headers`, `byte_string`, `member`, `next`: URL, URLSearchParams, TextEncoder, TextDecoder and Headers as scripts see them, with their iterators |
| `traversal` | `Traversers`, `create`, `member`: NodeIterator and TreeWalker, whose filters are script (DOM §6) |
| `urlencoded` | `parse(bytes)`, `serialize(pairs)`, `SearchParams {list, from_string, append, delete, get, get_all, has, set, sort, serialize}`: application/x-www-form-urlencoded, by the can slither's `form`, on UTF-16, and URLSearchParams' list (URL §5, §6.2) |
| `violations` | `Noted`, `Resource`, `note` and `note_of(policies, ..)`, `report_first(agent, budget)`: what the page's policies refused, as `securitypolicyviolation` events (CSP §5) |
| `window` | `Window {page(url, policies, secure) -> Agent<Window>, elapsed, log, take_messages, pass}`, `step(agent) -> Step` (`Again`, `Task(id)`, `Wait(microseconds)`, `Idle`), `report(agent, error, budget)`, which fires an error event at the Window before it writes to the console, `Message {error, text}`, `MAX_MESSAGES` (1000), `MAX_MESSAGE`: the page's Window as the engine's host, a step of its event loop with its microtask checkpoint, and the console that a script's errors reach |
| `xhr` | `Xhr {new, open, set_request_header, set_timeout, set_with_credentials, set_response_type, override_mime_type, final_mime_type, send -> (fetch::Request, events), still_sending, request_body_sent, headers_received, after_headers, body_chunk, end_of_body, request_error, abort, after_abort, get_response_header, get_all_response_headers}`, `State`, `Event`, `Target`, `Progress`, `Failure`, `Thrown`: XMLHttpRequest's state and the events each step fires, in order, with the bindings asking again where a handler may have reopened or aborted it (XHR §3) |
| `xhr_api` | `Requests`, `member`, `finish`, `time_out`: XMLHttpRequest and its upload object as scripts see them, over the page's fetches; a synchronous one waits on the page's `line`, and without a line is a network error |

Tests: the crate's own, by `rack test` (`src/fetch_tests.rt` drives the fetch machine as a host would; `src/data_tests.rt` covers blobs, blob URLs, FormData, bodies, crypto, Headers objects, atob and btoa, the Request and Response constructors' checks, dynamic markup insertion's decisions, XMLHttpRequest's state and events, and script elements' preparation; `src/event_loop_tests.rt` covers what runs next, `src/realm_tests.rt` the interfaces as scripts see them, `src/node_tests.rt` nodes as scripts see them, `src/events_tests.rt` events and their targets, and `src/window_tests.rt` scripts with timers, frames, microtasks, errors and policies in a page), whose import map cases (`src/importmap_tests.rt`)
`tables/webapi/importmap_cases.py` writes from WPT's `import-maps/data-driven/resources`, and whose urlencoded parser cases
(`src/urlencoded_tests.rt`) `tables/webapi/urlencoded_cases.py` writes from WPT's `url/urlencoded-parser.any.js`.
`tables/webapi/idl.py` parses Web IDL, from which the bindings' tables are generated; `//tables/webapi:idl_test` checks it on
every form of the grammar and on every IDL file of the WPT snapshot's `interfaces/`.
`tables/webapi/profile.json` is Flint's profile of the interfaces (F07: what it leaves out is absent): the IDL files read, the
interfaces kept with their members, the types dropped from unions and the dictionary fields left out. `tables/webapi/bindings.py`
applies it to the IDL and checks that it is whole; `//tables/webapi:bindings_test` checks the model and each rule.
`tables/webapi/generate.py` writes `src/interfaces.rt` from both; `//tables/webapi:generate_test` checks its rows and what it
refuses, and `//tables/webapi:interfaces_test` that the file is what they generate.

The webapi runner, `tests/webapi` (docs/conformance.md), runs WPT's pages against WPT's own server through the network
helper; `//tests/webapi:network_test` checks its exchanges: both test hosts and a subdomain over HTTP and HTTPS, a
Python handler, wptserve's pipes, a redirect left to the caller, TLS host verification, and names outside the test
server's refused before anything is sent. `//tests/webapi:fetch_test` runs fetches as a page makes them through the
`fetch` machine with the runner as its host (the helper, a cookie jar, the page's memory cache and preflight cache):
CORS responses and checks, preflights and their cache, redirects, opaque responses, credentials, the memory cache
within one page and not across pages, integrity, mixed content and data: URLs.
`tests/webapi/gate.py` selects the gate's cases from the frozen manifest and gives each the URL WPT's own manifest code
says it loads at (`//tests/webapi:gate_test`).

## The `flint_layout` crate

`crates/layout` is `#![total]` and [proved](trust-register.md#what-proved-means): the DOM, its computed styles and the fonts become a box tree and its
geometry (F10, §6's layout contract). Coordinates are integers in layout units, 1/64 of a CSS pixel (a device pixel
at the profile's device pixel ratio of 1), and every coordinate layout makes is clamped to ±2^28 units
(`geom::LIMIT`), so its arithmetic never overflows.

| Module | Public interface |
|---|---|
| `tree` | `build` (the DOM and a `flint_css::document::Computer`, with the fonts' metrics through `text::CssMetrics`, become a `Tree` of `LayoutBox`es: elements, text, line breaks, `::before`, `::after` and list markers, with CSS 2 §9.2's anonymous block boxes and CSS 2 §17.2.1's anonymous table objects); `Tree {get, children_of, parent_of, replaced_of, spans_of, display, is_inline_level, is_out_of_flow, inline_ancestors}` (`inline_ancestors`: the inline boxes a block was split out of, CSS 2 §9.2.1.1); `Images`, the natural sizes of the images the host loaded (an `img`'s and each background layer's `url()`, and by `masked` a mask layer's, which may be an SVG file), the `svg::Drawing` of an `img` that shows an SVG file, and the `Control` that a form control shows in place of its children; `Tree::svgs`, the scenes of the outer `svg` elements and of those files, which `Replaced::svg` names |
| `style` | `BoxStyle::of`: the computed values layout and paint read, typed (lengths, percentages and calc() as `Len`, display, position, floats, borders, fonts, white space, vertical-align, counters, aspect-ratio, outline, opacity, z-index; box alignment, flex, grid, transforms and text-overflow through the modules below; and `decor`) |
| `decor` | `Decor {of, none, load, square}`: what paint alone reads of a style: the background layers (image, position, size, repeat, origin, clip, attachment, and the image the host loaded for a `url()`, an `image-set()` standing for the option a 1 dppx display shows, an `image()` for its URL or its color, mirrored by its `ltr`/`rtl` tag), the corner radii, the box shadows, `object-fit` and `object-position`, the border image (`BorderImage`: its image, slices, widths, outsets and repeat), and the mask layers (`MaskLayer`: a layer as a background's is, or the `svg::Drawing` that it shows, whether it is clipped, whether its luminance counts, and its `Composite`); `content_image`, the image a `content` of one image replaces an element's content with; `marker_image`, what a list item's `list-style-image` makes its marker (`MarkerImage`: none, an image of natural size, an image without one drawn as a 1em square's layer, or one that failed, which leaves the marker to `list-style-type`) |
| `svg` | an outer `svg` element's natural size (`natural`: its `width` and `height` attributes where they are absolute lengths, none where absent or a percentage, and its ratio from its `viewBox`, else from both natural sizes) and its `Scene`: its shapes and paths with their computed fill and stroke, the gradients and patterns those name (`Server`, and `Pattern`s numbered so that a pattern's content names only smaller numbers), taken along their `href` chains (SVG text, outside F11, is not drawn), inside the viewports, transform properties and opacity groups of the elements around them, lengths that depend on a viewport left for paint to resolve; `Drawing`, an SVG file as a picture: a scene with `picture` set, which paint sizes and places as `object-fit` and `object-position` say, its natural size and its ratio |
| `block` | `layout(tree, fonts, width, height)`: the whole page in a viewport; block widths and heights (CSS 2 §10), margin collapsing (§8.3.1), floats and clearance (§9.5), relative and absolute positioning (§9.4.3, §10.3.7, §10.6.4), a transformed ancestor as the containing block of absolute and fixed descendants (CSS Transforms 1 §2), replaced elements' sizes (§10.3.2, §10.6.2, with §10.4's table of min and max sizes for a ratio), aspect-ratio and `stretch` (CSS Sizing 4), percentage heights definite against the containing block a box's sizing began with (an absolutely positioned box's padding box, or what its insets leave), and the quirks-mode line height and percentage height quirks; `Ctx::root_box(id, cb, x, y, width, depth)` lays out a formatting context root with its style's height, and `Ctx::root_box_imposed(id, cb, x, y, width, h, kind, depth)` with a content height its container imposes, for the `Imposed` `kind`: a percentage basis only (a table cell's second pass), a definite used height (an absolutely positioned box between two insets, a definite flexed or stretched size), a flexed height that is not definite (CSS Flexbox 1 §9.8), or its content's height whatever its style says (a flex item's content size); `Ctx::defer_positioned_aligned` gives an absolutely positioned child of a flex or grid container its aligned static position (`StaticAlign`) |
| `align` | box alignment (CSS Box Alignment 3): `AlignStyle` (the six alignment properties, flow-start and flow-end as flex-start and flex-end compute to, and the gaps) and `distribute`, content distribution of free space |
| `flex` | flex layout (CSS Flexbox 1 §9): `FlexStyle`; `layout`, the items' flex base sizes, automatic minimum sizes, lines, flexible lengths, cross sizes, stretching, baselines and alignment, and the static positions of absolutely positioned children; `intrinsic`; `sort_by_order`, order-modified document order |
| `grid` | grid layout (CSS Grid 1): `GridStyle` (track lists with line names and repeat(), areas, auto tracks and flow, line placement); `layout`, the explicit grid, line, name and span placement, auto-placement (sparse and dense), the track sizing algorithm (§11) for fixed, intrinsic, fit-content and flexible tracks, collapsed auto-fit tracks, content and self alignment and auto margins; `intrinsic`; `GridFrame`, the lines, tracks and track edges `layout` records in `Layout::grids` for each grid container (`tracks`, its sizes and line names along an axis), and `descendant_area`, the grid area an absolutely positioned descendant's grid-placement properties give it in the grid container that is its containing block (CSS Grid 2 §9.1) |
| `matrix` | two-dimensional transforms: `TransformStyle` (`transform`, `translate`, `rotate`, `scale`, `transform-origin`, `transform-box`), `reference_box(style, geometry)`, the box of a CSS box that they refer to, and `matrix(style, reference_box)`, its transform in page coordinates, about an origin found from that box on whole device pixels, as a fixed-point affine `Matrix` whose translation is held in 1/16384 px, and `in_user_space(style, [x, y, width, height])`, an SVG element's for a reference box in user units, which paint finds: the nearest viewport, or the bounding box of what the element holds (`apply`, `apply_scaled`, `bounds`, `inverse`, `then_after`), sines and cosines exact at quarter turns |
| `place` | where boxes are once the page is scrolled: `scroll`'s, `sticky`'s and `ellipsis`'s passes, which rest on the flow and on nothing that they change; `Layout::placing` notes what they did, and `place_again` takes it back and does it again for another `Scrolled`, or for transforms of other values, so that the page needs no new layout. It gives the layout back as it is where a coordinate met `geom::LIMIT`, from which there is no way back |
| `sticky` | `apply`: sticky positioning with every scroll container where it is scrolled to (CSS Positioned Layout 3 §3.4), once the document is laid out; `scrollport`, that of the nearest box that scrolls along an axis |
| `scroll` | `is_scroll_container`: whether a box's `overflow` makes it a scroll container (CSS Overflow 3 §3.1); `Scrolled`, how far a document's page and elements are scrolled, which `block::layout_scrolled` lays it out with: the content of a scroll container moves within it, the page stays and `Layout::viewport` moves over it with what is fixed; `Layout::scrollers`, how far each box is scrolled and may be; `beyond_port`; `scrolls_along`, for one axis; `moved_by`, how far scrolling has moved a box. Flint's scrollbars are overlay scrollbars (CSS Overflow 3 §5.2, which leaves the kind to the user agent): a scroll container keeps no scrollbar gutter, and captures draw no scrollbar; the viewport takes the root's or the body's overflow in the box tree's construction (`tree`) |
| `ellipsis` | `TextOverflow`, and `apply`: `text-overflow`'s ellipsis and string markers on the lines that overflow a block container that clips (CSS Overflow 4 §5.1), the characters and atomic inlines they would cover hidden |
| `inline` | white space processing (CSS Text 3 §4), shaping in runs of one face, line breaking at UAX #14's opportunities, text-align and justification, UAX #9's reordering of each line (L2), half-leading and vertical-align (CSS 2 §10.8) |
| `table` | table layout (CSS 2 §17): `visual_order`, a table's parts in the order they are laid out and painted, the first header group first and the first footer group last; the grid with row and column spans, automatic and fixed column widths (CSS Tables 3's distribution: the four sizing-guesses with intrinsic percentage widths and constrained columns, and fixed mode's percentages of the assignable width), row heights, captions in the wrapper box, and the separated and collapsing border models |
| `answers` | what a pass of layout keeps of what it has measured: `Answers`, by box, at most `MOST` (4) sizes of an item of a flex or grid container and as many widths of its content, each for another `Question` or `Asked`, which have the heights around the box where something in it reads one (`settle`). Each round of a box begins with no containing block recorded in it, so a definite height comes only from what is around the box now. A box with a percentage of a height in quirks mode is not kept. Placing a box always lays it out |
| `intrinsic` | min-content and max-content widths (CSS Sizing 3 §5), a replaced element's by §5.1: its natural width, or what its min and max heights give through its ratio, or with a ratio and no natural size zero and a length min size's width or the initial containing block's |
| `lists` | list marker and counter text: `counter_text` for CSS Counter Styles 3's `decimal`, `decimal-leading-zero`, `lower-alpha`, `upper-alpha`, `lower-latin`, `upper-latin`, `lower-roman` and `upper-roman`, and the `disc`, `circle`, `square` and `disclosure-open`/`-closed` bullets |
| `frag` | `Layout`: by box, its `Geometry` (border box, margins, borders, paddings, inline fragments, baselines, overflow rectangle, whether it clips its content to its border box), its line boxes, and the page's text runs and collapsed borders; each glyph has its cluster in its paragraph, and its place in the text of its own text box |
| `insertion` | for the text of a control: `point(tree, layout, text, place)`, where an insertion point is, `covered(tree, layout, text, from, to)`, what a selection covers, a rectangle for each run, and `nearest(tree, layout, text, x, y)`, the place nearest to a point |
| `text` | `Fonts`: face selection, metrics, shaping, glyph masks, UAX #14 line breaks and UAX #9 levels, which `flint_font::helper::Helper` implements over the codec and font helper; sizes and positions in 1/64 px. `CssMetrics` gives css the x-height and "0" advance of an element's font for `ex` and `ch` |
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
paragraph's first cluster with a script takes that script. A marked no-break space of Arabic text is so shaped as Arabic. The scripts are
the can unicoil's, and the clusters the can kink's.

Where CSS 2 §10.6.1 leaves an inline box's content area to the user agent (its height "should be based on the font,
but this specification does not specify how"), `inline` takes its first available font's (CSS Fonts 4 §5.2) ascent
above the baseline and descent below it; its background and borders are drawn around that. With `line-height:
normal`, the line's height also encloses the ascent and descent of the faces its fallback glyphs come from (CSS
Inline 3 §4.1).

A host builds the tree with `tree::build`, then lays it out with `block::layout` and gives `flint_css::computed::Used` the
geometry it asks for. Every walk is bounded: the box tree at depth 512 (`tree::MAX_DEPTH`) and 1,048,576 boxes, an SVG
scene at depth 256 (`svg::MAX_DEPTH`), a table at 1,000 columns and 65,535 rows. A tree or a scene past its bound is
`TreeError::TooLarge`. Layout's own calls go 512 deep too, and may be deeper than the tree: `Layout::depth_limited` is then the
first box where layout stopped, and the host shows nothing of that layout. Layout reaches boxes, geometry and per-character text data only through
checked lookups, and the proofs (`crates/layout/proofs/Invariants`) give every loop its measure and every
recursion a size that falls with depth.

Tests: the crate's own, by `rack test` (block widths and auto margins, margin collapsing, line breaking, floats,
inline blocks, positioning, tables, counters, clearance, aspect-ratio, quirks, flex and grid layout, sticky
positioning and text-overflow, laid out with Ahem's metrics), `//tests/wpt_render:wpt_flow_test` and
`//tests/wpt_render:wpt_layout_test`, which render the frozen manifests' flow and layout reftests and
compare their pixels (docs/conformance.md), and `//tests/goldens:golden_test` (below). `//tests/frames:frames_test` counts the layouts of pages
(`View::layouts`): a frame of a page that is only scrolled, or on which nothing but transforms, opacities and what is only painted is animated, makes none, but where a transform begins or ends, or the colors of borders that collapse change. `//tests/live:live_test` has what is drawn for the user
alone (`view::live_picture`, `float::picture`): the insertion point, the selection, open lists and the messages of fields, and the pointer's shape.

## The `flint_paint` crate

`crates/paint` is `#![total]` and [proved](trust-register.md#what-proved-means): a laid-out page becomes a display list, and a display list becomes
premultiplied RGBA8 pixels (F11, §6's paint contract). The can scrawl draws ([cans.md](cans.md)): paths, strokes, gradients and scaled images, in
doubles, composited as 8-bit premultiplied source-over, exact to the byte. The display list, its boxes, tiles and transforms are whole numbers.

| Module | Public interface |
|---|---|
| `build` | `display_list(tree, layout, fonts, images, shown)`: the display list, without what is sure to draw nothing in the part of the page that is `Shown {area, reaches, edited, scale}`, if one is given, and with the selection and the insertion point of its `Edited {text, selected, point}`, in CSS 2 Appendix E's painting order (stacking contexts by z-index, block backgrounds and borders, floats, inline content line by line and element by element in tree order, flex and grid items painted atomically in order-modified document order and stacking with a z-index, positioned descendants, outlines), with overflow clips and opacity layers, transforms, replaced elements' images and SVG scenes, and the canvas color (CSS Backgrounds 3 §2.11.2); `images` are the decoded images the tree's image numbers name |
| `marks` | `along(outer, radii, widths, sides)`: the dots and dashes of a border with rounded corners, along the middle of it, as one path (conformance.md, "Borders and outlines") |
| `decoration` | `Line {side, style, color, top, thickness, origin}`, a text decoration line over one text run: `band()`, the pixel rows that it may draw on, and `draw(list, run)`, the strokes, dashes, dots or waves of the run's part of it, whose pattern begins at `origin` (conformance.md, "Text decoration lines") |
| `display` | `DisplayList {new, rect, path, fill, masked_fill, image, mask, push_clip, pop_clip, push_layer, push_path_clip, pop_layer, push_transform, pop_transform, push_veil, pop_veil, mark, split_from}`, `Item`; `Transforms {new, current, inverse, depth, push, pop, map_point, map_rect}`, the transforms in force while a list renders, which every drawing item maps its geometry through; `render(list, target, scroll_x, scroll_y)`, which fails with `RenderError` on a malformed list (an unmatched pop, a missing path, mask or shader), nesting over 256, or layers over a surface's pixel limit. `push_path_clip` is a layer shown only where a path covers it, a rounded clip. `push_veil` starts a mask layer of the layer whose contents are drawn, the bottom one first: the alpha or the luminance of what is drawn up to `pop_veil`, combined with the mask layers before it, is what the layer shows through once it is popped. One is drawn at a time, on a picture as large as the layer, which does not count for the limit. Under a transform a rectangle snaps to device pixels before it is mapped, and one that stays axis-aligned maps exactly, others fill as antialiased quadrilaterals; paths map their points, glyph masks and shaders (a shaded fill's, a text-clipped background's) sample through the inverse, and clips and layers take their mapped bounds; `hit(list, x, y)`, the topmost box at a point, in a list of `Item::Hit`s that `build::hit_list` makes in paint order; `hits(list, x, y)`, what of a list that `build::hit_list` made is at a point, the topmost last: a `Target`, which is a box of the tree or an element of an SVG scene, by its fill and stroke as `pointer-events` says (SVG 2) |
| `background` | a box's background color and image layers (CSS Backgrounds 3 §3: positioned, sized, repeated, clipped to their box areas, or through `Masks`, coverage masks that `build` gives: the text, what the border paints (`border-area`, its widths and styles drawn offscreen), and their union), the canvas's layers taken from the root or the body (`canvas`), its corner radii (`radii`, scaled where they overlap, `inner` and `outer` edges), its outer and inset box shadows (blurred by three box blurs, their radii outset-adjusted, and for a fragment of a box broken across lines sliced at its break edges, `sliced`), rounded borders (`ring_side`), a replaced element's image by `object-fit` and `object-position`, cut to the content box along the axes its overflow clips, and a mask layer (`mask`), laid as an image layer is on each `Masked` part of a box, an SVG file drawn as it is or, where it repeats, as an image |
| `gradient` | `gradient(image, w, h, current)`: a linear, radial or conic gradient value in a tile as the can's `Gradient`, its stops placed (CSS Images 4 §3.5.3), its color space, hue method and hints given to it, and along which axes it `Varies` |
| `border_image` | `paint`: a box's border image in place of its border styles (CSS Backgrounds 3 §6): sliced in nine, the edges and middle stretched, repeated, rounded or spaced, drawn over the border image area; `outsets`, how far that reaches beyond the border box |
| `scale` | `Scale`, how many device pixels a CSS pixel is, from 1 to 4. A `DisplayList` has one: its items are in CSS pixels, and its masks, of glyphs and shadows, are made in device pixels and not stretched. Edges on whole CSS pixels go to whole device pixels |
| `shade` | `Shader`: a `Shading` (a gradient), an image or a cross-fade in a `Tile` that repeats or not, by each axis, showing the whole source or a `Crop` of it. `fill(images, onto, clip, stand, path, rule)` and `lay(images, onto, clip, stand, cover, x, y)` draw it through a path or a mask, where `Stand` places the page on the picture. A path in one tile is filled with the can's own paint; any other has its colors worked out 64 rows at a time, once a column or a row where the shader varies along one axis alone and is seen through no transform. `at`, its color at a point of the page. An image may have any sides that a decoded one has, longer ones than a picture that is drawn too |
| `shapes` | layout units and the can's doubles: `px`, `rect`, `rounded_rect` (radii that do not fit their box bound the box cut by each corner's curve), `polygon`, `opened` (closed subpaths as open ones that go back to their beginning, whose dashes the can does not join), `matrix_of`, `matrix_from`, `to_pixels`, `bounds`, `coverage` (of an area with sides beyond the can's too), and `picture`, one of at most 16,777,216 pixels, each side 1 to 16,384, or a `SizeError` |
| `svg` | `paint(list, scene, content)`: an SVG scene in its `svg` element's content box: viewports by `viewBox` and `preserveAspectRatio`, transforms, opacity groups, each shape filled by its rule and stroked, with a color, a gradient or a pattern, whose tile is drawn offscreen at its device size and repeated |
| `canvas` | `Canvas`: Canvas 2D drawing onto a bitmap: `fill_rect`, `stroke_rect`, `clear_rect`, paths (`move_to`, `line_to`, curves, `arc`, `arc_to`, `ellipse`, `rect`), `fill`, `fill_glyph`, `stroke`, `clip`, `draw_image`, `get_image_data`, `put_image_data`, `save` and `restore`, transforms, global alpha and line styles. What draws takes the most work that may be done, and gives what was: the can's `Drawn::work`, one for each step of the path, each line that it becomes, each pixel that those cross, and each 16 pixels of its rectangle. A drawing of more is `Spent`: it is refused before anything is drawn. A path keeps at most 1,048,576 steps of 56 bytes, 56 MiB, as many as a drawing may have lines; one with more draws nothing until another begins |
| `color` | `of_css`, a css color as the can's `Pixel`; `mul255`, what two masks cover together: every product of two 8-bit values is divided by 255 rounded to nearest, a half up, and an alpha, opacity or coverage becomes 8-bit (`round(255·v)`, a half up) before it multiplies, so a group at opacity 0.5 (alpha 128) of green over yellow composites to red 127 |

Borders draw as trapezoids meeting on the corner diagonals, with the solid, double, groove, ridge, inset, outset,
dashed and dotted styles, and around rounded corners as the ring between the border and padding edges, cut into
each side's wedge; text draws as the glyph masks `Fonts` gives, each on its baseline rounded to a whole
pixel, which its mask is grid-fitted to vertically, and across at its pen's position, its mask made for the pen's
fraction of a pixel; with its underline, overline and line-through. Every pixel is written by the can, whose proof
says that it stays in bounds, so nothing is drawn outside of the picture it is given (T08).

Tests: the crate's own, by `rack test` (pictures and their limits, compositing, snapping, path coverage and fill rules,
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

## The `flint_font` crate

`crates/font` gives layout and paint their fonts and text (F10, F11): `flint_layout::text::Fonts` over the codec and font
helper, and CSS's line-break opportunities. It is a [proved](trust-register.md#what-proved-means) build, so a proved crate can depend on it: no function
of it panics, whatever the helper answers, and every function ends but those that wait for the helper, whose reads
and writes may block. A caller of those is `#[unconfined]` and not `#[total]`.

| Module | Public interface |
|---|---|
| `helper` | `Helper {new(jobs, replies), install_face, add_face, alias_face, end_page, failure}`, which implements `flint_layout::text::Fonts` over the codec helper's descriptors: CSS Fonts 4's face matching over the bundled faces (fontIds 0 to 17: sans-serif, serif and monospace, regular and bold, italic but for monospace, each with faces for the letters of Arabic and Hebrew, which are asked only for those), installed faces and a page's @font-face faces, with fallback through the bundled families for a character the chosen face lacks; metrics, shaping, glyph masks and bidi levels from the helper's jobs, each checked by `flint_wire::ipc`'s codec channel. Layout's `Fonts` has no failure of its own: a helper that breaks the protocol or fails a job leaves every later answer empty and `failure` saying why, which the host checks before it uses a page |
| `linebreak` | `opportunities(text, word_break)`: a `flint_layout::text::Break` before each code point, one for each and `Break::None` before the first, as its contract says: UAX #14's, by the can kink ([cans.md](cans.md)), with CSS Text 3's rules: `word_break` gives each code point's `word-break`; a small kana may start a line (`line-break: normal`); a line may break between the letter units of Thai and its like, and before and after U+FFFC, which stands for an atomic inline, beside any character but a line's end and those of class GL, WJ and ZWJ other than U+00A0; none breaks inside an extended grapheme cluster, but between a space and a mark or a joiner after it |

The host gives the helper's descriptors: the WPT runner (`tests/wpt_render`) starts the codec helper itself and
passes its pipes as descriptors 3 and 4, with Ahem installed as WPT requires of a browser under test.

Tests: the crate's own, by `rack test` (face matching's ranks), `//tests/font:client_test` (selection, metrics, shaping, masks, levels and breaks against Ahem's design),
`//tests/linebreak:linebreak_test` (CSS Text 3's rules), and `//tests/wpt_render:wpt_text_test`, the text gate.
