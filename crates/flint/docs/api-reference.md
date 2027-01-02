# API reference

An application starts `flint run --config PATH` and drives it over standard input and output. One process is one session: a browser with one
page, its history, cookies and storage. Start several processes for several sessions; they share nothing.

What pages may use is in [supported-profile.md](supported-profile.md), and how to run flint safely in [operator-guide.md](operator-guide.md).

## Commands

| Command | What it does |
|---|---|
| `flint --version` | Prints `flint 0.1490.78672 protocol=1` |
| `flint --self-test` | Checks the programs and their isolation on this host, without the network. Prints one line of JSON; exits 0 only if every check holds |
| `flint run --config PATH` | Starts a session with a configuration file |
| `flint run --config PATH --view` | The same, and shows the page to a host: see [The view](#the-view) |

| Exit status | Meaning |
|---|---|
| 0 | The session was closed, by `close` or by the end of standard input |
| 2 | The arguments or the configuration are invalid |
| 3 | flint could not start, the host lacks AVX2, Linux 6.8 or what isolation needs, or the hard limit of the stack is under 16 MiB. Standard error says which |
| 4 | flint could not go on |
| 128 + n | flint was ended by signal n |

Standard error has diagnostics, one JSON object a line: `{"level","code","message"}`, with `field` for an invalid configuration. None holds a
path of the host, a cookie or a page's content.

## Configuration

A JSON file of at most 64 KiB. A member that is not listed here is refused.

| Member | Value | Default |
|---|---|---|
| `version` | `1` | required |
| `allowOrigins` | 1 to 64 origins that the session may load from, each exactly `https://host` or `https://host:port`. `http://` is accepted for loopback addresses only | required |
| `viewport` | `{"width","height"}` in CSS pixels, at most 1920 by 1080 | 1280 by 720 |
| `timeoutMs` | How long a command may take, 100 to 60000 | 30000 |
| `maxParallelRequests` | How many requests the page may have open at once, 1 to 8 | 8 |
| `limits` | An object that raises some of the [limits](#limits) for the whole session: `memoryMiB` 512 to 2048, `heapMiB` 128 to 512, `scriptMiB` 16 to 64, `decodedMiB` 64 to 256, `timers` 256 to 4096, `taskSteps` 10000000 to 100000000, `requests` 512 to 4096 and `styleSheets` 100 to 1000. Each is an integer, and may be left out | the least of each |
| `events` | Whether flint writes [events](#events) unasked, `true` or `false` | `false` |
| `caBundle` | A PEM file of the certificate authorities to trust in place of the packaged ones, at most 4 MiB. A relative path starts at the configuration's folder | the packaged public authorities |
| `timeZone` | The time zone of the page's `Date`: a name of the IANA Time Zone Database, such as `Europe/Berlin`, in any case of letters. flint does not read the computer's | `UTC` |
| `locale` | The language that the page prefers, which `navigator.language` and `Accept-Language` name: a language with a region, such as `fa-IR`, `de-AT` or `zh-TW`. The languages are Arabic, Chinese, Czech, Danish, Dutch, English, French, German, Hebrew, Hindi, Indonesian, Italian, Japanese, Korean, Persian, Polish, Portuguese, Russian, Spanish, Swedish, Thai, Turkish, Ukrainian and Vietnamese | `en-US` |

## The protocol

Each line is one JSON object in UTF-8, at most 16 MiB. flint first writes the ready line, and others unasked only as [events](#events), if you asked for them. Then send one request, wait for its response, and
send the next.

```jsonl
{"event":"ready","version":1,"session":"0123456789abcdef0123456789abcdef"}
{"id":"1","method":"navigate","params":{"url":"https://127.0.0.1:8443/"}}
{"id":"1","ok":true,"result":{"url":"https://127.0.0.1:8443/","generation":"1","status":200}}
{"id":"2","method":"query","params":{"selector":"#"}}
{"id":"2","ok":false,"error":{"code":"INVALID_SELECTOR","message":"..."}}
```

- `id` is 1 to 64 letters, digits, hyphens or underscores. Never use one twice in a session.
- `params` is always there, `{}` if a method takes none.
- Programs decide by `code`. `message` is for people and may change.
- A line that is no request gets `INVALID_REQUEST` with `"id":null`, and the next line is read. After a line over 16 MiB flint answers so
  and closes the session.

The JSON Schemas in `schemas/` are exact: `wire-v1.json` for this protocol, `snapshot-v1.json` for snapshots.

## States

| State | When | What it accepts |
|---|---|---|
| Idle | From the start | `info`, `navigate`, `viewport`, `collect`, `take`, `exportState`, `importState`, `close` |
| Loading | A navigation is under way | `collect`, `take`, `close`; other commands wait for it |
| Ready | There is a document | Every method but `importState` |
| Failed | The page ended, or a navigation failed | As Idle |

In Idle and Failed, methods that need a document answer `NO_DOCUMENT`, and `back` and `forward` answer `NO_HISTORY`. From Failed, a
`navigate` goes on in the same session, with its cookies, storage and history.

Each document has a new `generation`. A node handle, `{"generation","nodeId"}`, is good for as long as its document is: after that it is
`STALE_NODE`.

## Methods

An optional parameter has a question mark.

| Method | Parameters | Result |
|---|---|---|
| `info` | | `version`, `protocol`, `session`, `state`, `url`, `generation`, `viewport`, `refused`; `url` and `generation` are null without a document. [`refused`](operator-guide.md#see-what-a-page-lacks) lists the origins that the pages asked for and that `allowOrigins` does not have |
| `navigate` | `url`, `wait`? (`domcontentloaded` or `load`, the default) | `url`, `generation`, `status` |
| `back`, `forward`, `reload` | | As `navigate` |
| `viewport` | `width`, `height` | `width`, `height` |
| `query` | `selector`, `within`? | `node`: the first match in document order, or null |
| `queryAll` | `selector`, `within`? | `nodes`: every match, at most 1000 |
| `text` | `node` | `text`: its textContent |
| `attribute` | `node`, `name` | `value`: a string, or null |
| `rect` | `node` | `rect`: `x`, `y`, `width`, `height` in the viewport, or null without a box |
| `click` | `node` | `{}` |
| `type` | `text` | `{}` |
| `key` | `key`: `Tab`, `Shift+Tab`, `Enter`, `Escape`, `Backspace`, `Delete`, `ArrowLeft`, `ArrowRight`, `ArrowUp`, `ArrowDown`, `Home` or `End` | `{}` |
| `input` | `events`: 1 to 256 of the [events of a hand](#input-events) | `copied`: the text that they copied or cut, or null |
| `scroll` | `x`, `y` | `x`, `y`: where the page is then; `x` is 0 or less in a page that runs from right to left |
| `evaluate` | `source`, `args`? | `value` |
| `wait` | `selector`, `within`?, `state` (`attached`, `visible` or `hidden`), `timeoutMs`? | `node`, or null for `hidden` where nothing matches |
| `collect` | `filters`: each `name`, `url`?, `kinds`?, `methods`?, `requestBody`? | `{}` |
| `take` | `timeoutMs`? | `lost`, `item`: the next response, or null. See [Responses](#responses) |
| `screenshot` | `fullPage`? | `mime` (`image/png`), `width`, `height`, `base64` |
| `console` | | `entries`: `sequence`, `generation`, `severity`, `message`. What the scripts of an [opened page](#opened-pages) log is not among them, and what flint says of one is |
| `exportState` | | `snapshot` |
| `importState` | `snapshot` | `{}` |
| `handOver` | | `{}`: the page is the host's user's alone ([Handing the page over](#handing-the-page-over)) |
| `takeBack` | | `{}`: that is over, if it was so |
| `close` | | `{}`, and flint exits |

**Shadow trees.** A selector sees one tree. Without `within` it is the document's, which shadow trees are no part of. With `within`, the node handle
of an element that has a shadow root, it is that root's tree, whether the root is open or closed. For a host in another shadow tree, go in step by step:
`query` the outer host, then the inner one `within` it. A node without a shadow root in the document is `INVALID_REQUEST`; for `wait` its tree has nothing in it
yet, so that a program can wait for a component to make its own. `text`, `attribute`, `rect` and `click` take the handles of any tree.

**Navigation.** `navigate` follows up to 10 redirects, each checked against `allowOrigins` before it is requested. An HTTP error such as 404
is a success with that `status`, and its page is loaded. Unless it waits for `domcontentloaded` alone, the answer comes once the page is laid
out too, so that a picture or a click finds it ready. A response that has no document to show leaves the page, its generation and the history as they are:
status 204 or 205 is `NO_DOCUMENT`, and a download, which has `Content-Disposition: attachment`, is `UNSUPPORTED`. `back` and `forward` load the entry's document again and scroll it to where it was.

**Input.** `click` scrolls the element into view and clicks its center as a user would. It fails with `NOT_INTERACTABLE` if the element
is hidden, disabled, or covered there. What has `pointer-events: none` covers nothing, and is not clicked itself.
`type` puts text into the field that has the focus, so click the field first. When
an action makes the page navigate, the answer comes once the new document has loaded. If the response is 204 or 205 the action has succeeded, and the
page stays. If it is a download, the page stays and the answer is `UNSUPPORTED`.

**`input`** gives the page what a person's hand does: see [Input events](#input-events). Use it where `click`, `type` and `key` do not reach: a hover,
a drag, the wheel, or a page that listens to each key.

**`evaluate`** takes a JavaScript function expression, calls it with `args`, and awaits a promise. The value is what `JSON.stringify` would
write: undefined is null, and a function, a cycle or a number that is not finite is `SERIALIZATION`.

**`wait`** looks again as the document changes. Its `TIMEOUT` leaves the page as it is, also in the middle of a script that runs for long. Only a page that then answers
nothing for 60 seconds is ended.

**`console`** has the last 128 messages of the session, errors of scripts and of flint's own limits among them. After a limit has ended a page,
it has what the page logged until then, and after that a line that names the limit: ask for it once the next `navigate` has left Failed. What a page logged since `console` was asked last is lost if
its process ends before it can tell: when a command or a navigation runs out of time and the page does not answer, when the session's memory is
used up, of which the console says only that, and when a process crashes.

## Input events

`input` takes a list of these, and does them in order. The page hears of each as it would of a person's.

```json
{"id":"7","method":"input","params":{"events":[
  {"type":"down","x":40,"y":20,"button":"left"},
  {"type":"move","x":160,"y":20},
  {"type":"up","x":160,"y":20,"button":"left"},
  {"type":"keyDown","key":"a","code":"KeyA","text":"a"},
  {"type":"keyUp","key":"a","code":"KeyA"},
  {"type":"keyDown","key":"v","code":"KeyV","modifiers":["Control"],"command":"paste","text":"from the clipboard"}]}}
```

| `type` | Members | What it is |
|---|---|---|
| `move` | `x`, `y` | The pointer moves |
| `down`, `up` | `x`, `y`, `button`: `left`, `middle`, `right`, `back` or `forward` | A button goes down or up. The pointer moves there first if it is elsewhere |
| `out` | | The pointer leaves the view |
| `wheel` | `x`, `y`, `dx`, `dy` | The wheel turns over a place, by so many CSS pixels to the right and down |
| `keyDown` | `key`, `code`?, `text`?, `repeat`?, `command`? | A key goes down. `key` and `code` are those of UI Events; `text` is what it types |
| `keyUp` | `key`, `code`? | It goes up |
| `text` | `text` | Text without a key, as an input method gives it |
| `edit` | `command`, `text`? | An editing command without a key, as from a menu |

Each but `text` and `edit` may have `modifiers`: a list of `Shift`, `Control`, `Alt`, `Meta`, `AltGraph`, `CapsLock` and `NumLock`, those that are down.

- **Places** are in CSS pixels from the top left corner of the viewport. What is held down stays so in the next `input`, until its `up`. A move with a
  button held may leave the viewport, and the page goes on hearing of it.
- **Arrows**: `ArrowLeft` and `ArrowRight` go the way they point in text of either direction. So does a `command` that moves or selects by
  characters, by words or to an end of the line with one of them as its `key`: send the one of a field from left to right, such as
  `moveWordBackward` or `moveLineStart` with `ArrowLeft`, and flint turns it in a field from right to left. With another key, or as an `edit`,
  each command goes by the order of the text.
- **Commands** say what a key does to a field, since systems have different keys for it: `copy`, `cut`, `paste`, which needs the pasted `text`, and
  `selectAll`; `move` or `select`, with `Backward`, `Forward`, `WordBackward`, `WordForward`, `LineStart`, `LineEnd`, `Start`, `End`, `Up` or `Down` after
  it, as in `selectWordForward`; `delete` with one of the first six. Without a command a key does what `key` has it do, an arrow with Shift selects,
  the space bar clicks a button or a checkbox as it goes up, and `PageUp` and `PageDown` scroll.
- **Text** goes to the field that has the focus. Without one it is lost, and that is no error.
- **`copied`** is never a password, unless the page's own script gives it. A text over 1 MiB is neither copied nor cut: the answer is `RESOURCE_LIMIT`, with the
  events before it done and those after it not.
- One event that is not as the table says makes the whole `INVALID_REQUEST`, and nothing of it is done.

## Responses

The data that a page's scripts fetch is often what a program wants, and not its drawing. Say with `collect` which responses to keep, let the
page ask for them, and `take` them one by one:

```jsonl
{"id":"5","method":"collect","params":{"filters":[{"name":"items","url":"https://app.example/graphql","methods":["POST"],"requestBody":"\"ItemList\""}]}}
{"id":"5","ok":true,"result":{}}
{"id":"6","method":"click","params":{"node":{"generation":"1","nodeId":"18"}}}
{"id":"6","ok":true,"result":{}}
{"id":"7","method":"take","params":{"timeoutMs":5000}}
{"id":"7","ok":true,"result":{"lost":0,"item":{"type":"response","filter":"items","generation":"1","kind":"fetch","request":{"method":"POST","url":"https://app.example/graphql","type":"application/json","size":24,"base64":"eyJvcGVyYXRpb24iOiJJdGVtTGlzdCJ9"},"status":200,"headers":[{"name":"Content-Type","value":"application/json"}],"error":null,"size":11,"base64":"eyJkYXRhIjp7fX0=","more":false}}}
```

**`collect` comes first.** A request that the page made before it is not kept. To have everything that a page loads, call `collect` before the
first `navigate`: what the page has in its memory cache does not come again, and a response with status 304 comes as it is, without the body.
The filters stay over navigations, until the next `collect` replaces them. What was kept by then is still there to take.

A filter takes a request that all its members match; of several filters, the first that does.

| Member | Matches |
|---|---|
| `name` | Nothing: the response says it as its `filter`. 1 to 64 letters, digits, hyphens or underscores. Several filters may have the same |
| `url` | The whole address, without its fragment. `*` stands for any characters or none, every other character for itself |
| `kinds` | `document` (the session's or a frame's), `script`, `style`, `image`, `font`, or `fetch`: what scripts ask for, and all that is none of the others. `["fetch"]` by default |
| `methods` | The method as it is sent, such as `POST` |
| `requestBody` | A text that is somewhere in the body that is sent, such as the name of a GraphQL operation |

**`take`** gives what is kept in the order in which the responses ended. If nothing is kept, it waits for `timeoutMs`, 0 to 60000 and the session's by default,
and then `item` is null. So it is at once if nothing can come: without filters, or without a page. It does not say that the page's scripts have seen the
response: use `wait` for what they make of it.

| Member of `item` | Value |
|---|---|
| `type` | `response`, or `rest` for more of the body of the one before |
| `filter` | The name of the filter that took it |
| `generation` | The document that asked; null for the session's own document |
| `kind` | One of the filters' kinds |
| `request` | `method`, `url`, and of its body the `type` (its Content-Type, or null), the `size` in bytes and the `base64` |
| `status`, `headers` | The response's; null and empty if none came. Each header has `name` and `value`, in the order they came, each byte of them as one code point |
| `error` | null, or why it is not whole: `TLS_ERROR`, `NETWORK_ERROR`, `TIMEOUT`, `RESOURCE_LIMIT`, `POLICY_DENIED`, or `CANCELED` if the page gave it up or was left |
| `size`, `base64` | The body as far as it came, without its content coding: its length in bytes, and the bytes |
| `more` | true if the next `take` has more of this body, as `{"type":"rest","base64","more"}`. Decode each part by itself, and put the bytes together |

- `base64` is null for a body that there was no room for, and for a redirect's. `lost` counts the responses that had no room at all, between the item before and this one.
- A redirect is a response by itself, and where it leads is another request, which a filter has to match too.
- A response that scripts may not read by CORS comes too. A CORS preflight does not.
- A response whose body goes on and on comes when it ends.
- What the page sends while it is [handed over](#handing-the-page-over) does not come.
- What an [opened page](#opened-pages) sends does not come, nor where it sends your session's page, by a form or a URL, as a sign-in does at its end.
  `info` and the events say where the page is then.

**Taking slowly holds up neither the page nor a command**, but what is kept counts toward the session's memory. `collect` with no filters, `[]`, drops it all.

**No cookie and none of the browser's credentials come out.** A request has no header here but its body's Content-Type, its address has no name or password, and a
response comes without `Set-Cookie`, `Set-Cookie2`, `Cookie`, `Cookie2`, `Authorization`, `Authentication-Info` and headers that start with `Proxy-`. **Bodies and addresses are as they were
sent.** A password that the page posts, or a token that a site puts in a body, an address or a header of its own, is there: keep what you take as you would keep a password.

## Events

With `"events": true` in the configuration flint writes a line whenever the session is other than it last said, the first one after the ready
line:

```json
{"event":"session","shown":true,"holder":"both","pages":[{"page":"0","opener":null,"url":"https://app.example/","refused":null}]}
```

| Member | What it says |
|---|---|
| `shown` | A host shows the page ([The view](#the-view)) |
| `holder` | `host` while the page is [handed over](#handing-the-page-over), and else `both` |
| `url` | The page's address, null without a document |
| `refused` | The origin that the page asked to go to, or that a redirect of its navigation or yours went to, and that `allowOrigins` does not have; until the next document. Where a sign-in goes by way of another site, this names it, while the page is handed over too |

`pages` has the session's own page first, `"0"`, and then those that were [opened](#opened-pages), at most three. Each has its `opener`'s number, or null
where it does not know it. An event may come before the answer to the command that made it, and never within one: a
line with `event` is no answer. It says how things are and not each step to there. A program that does not read holds up nothing, and finds the
newest.

## Opened pages

A page may open others, as a sign-in by another service does: by `window.open`, or by a link or a form that names a window that is not there. That
takes a host that shows them, which says `pages` with `show`, and a press of a button or a key in the page in the last 5 seconds, by the view
or by `click`, `type`, `key` or `input`; each such press opens one. There are four pages at the most, the session's own among them. Otherwise `window.open` gives
script null, the console says why, and a link goes to its own page.

- Each origin that such a page goes to has to be in `allowOrigins`, as for the session's own.
- The commands are the session's own page's. An opened page is its user's, and your program sees of it what [events](#events) tell: its address and
  its opener, and the origin that it was refused. What its scripts log is not in `console`, and [`refused`](operator-guide.md#see-what-a-page-lacks) of `info` has what it lacks
  only until its user presses or types something in it.
- The pages share the session's memory, 512 MiB or what `limits` says. Where they run out the largest opened page ends first, and the host is told by `page`'s `failed`.
- `handOver` is of the session's own page alone.

## The view

An application can show a session's page in a place of its own window. It starts `flint run --config PATH --view` with two more descriptors: flint
reads descriptor 3 and writes descriptor 4. The application, or the process that it gives them to, is the *host*. The protocol goes on beside
them on standard input and output.

Each stream carries frames: 4 bytes of length, big-endian, of what follows, at most 16 MiB; a byte that says the kind; and the frame. Kind 1 is a
JSON object with one member. Kind 2, which only flint sends, is a part of a picture. `schemas/view-v1.json` has them all. Page 0 is the
session's page.

| The host says | With | What it does |
|---|---|---|
| `show` | `page`, `width` and `height` in CSS pixels, `scale` from 1 to 4, `dialogs` if the host can show them, and with page 0 `pages` if it shows the [pages that are opened](#opened-pages) | Shows the page in a place of this size. The picture has at most 3840 by 2160 pixels. `devicePixelRatio` is the scale, taken to the nearest 120th |
| `hide` | `page` | Paints it no more. The page has the size again that the program gives it |
| `end` | `page`, not 0 | The user closed an opened page: it ends |
| `input` | `page`, `number`, `generation`, `events` | Does [input events](#input-events). `number` is the host's own count, which rises, and `generation` the one that `page` told: input for another document is dropped. Both are strings of digits |
| `focus` | `page`, `has`, `from`: `start` or `end` | Says whether the user's keys go to the page, which is so until this says otherwise. The page hears `focus` and `blur`, and shows an insertion point only while it has them. With `from` the Tab key came in from before the page or from after it, and its first or last element gets the focus |
| `done` | `page` | The user has done with a page that was handed over: it is the program's too again |
| `answer` | `page`, `dialog`, `accept`, `text` for a `prompt` | Says what the user said to the dialog of this number |

| flint says | With | When |
|---|---|---|
| `page` | `page`, `generation`, `url`, `origin`, `secure`, `loaded`, `title`, `failed` | Before the first picture of a document, and as one of them changes. `failed` is null, or the [code](#errors) by which the page could not be loaded or ended; `url` is that page's then. Show that there is none, and not the last picture |
| `cursor` | `page`, `shape` | The pointer has another shape: a name of CSS's `cursor` |
| `caret` | `page`, `at`: `x`, `y`, `width` and `height` in CSS pixels, or null | The place where the next letter goes is another: the insertion point, or the end of what is selected. Null where no field takes one, as at the start of each document. An input method shows its window there |
| `float` | `page`, `at`: `x` and `y` in CSS pixels, or null | Something lies over the page at this place, such as an open list, whose picture follows; or nothing does any more |
| `opens` | `page`, `by`, `popup`, `width`, `height` | The page `by` opened this one. Make a place for it and `show` it, or `end` it. The rest is what script wishes for |
| `closes` | `page` | An opened page is no more |
| `raise` | `page` | Script wants the page brought to the front, and its user just did something in the page that asks. The host may |
| `unused` | `page`, `number`, `event` | A key went down, by this event of this input, and neither script nor the page did anything with it. The host may take it for a shortcut of its own |
| `leave` | `page`, `back` | Tab went past the last thing in the page, or before the first. Move the focus to what the host has there, and say so by `focus` |
| `holder` | `page`, `host` | `host` is true once the page is the user's alone, and false once it is the program's too again |
| `copied` | `page`, `text` | The user copied or cut this in a field |
| `dialog` | `page`, `open`: `number`, `kind`, `origin`, `text`, `offered`, or null | Script of the page waits in `alert`, `confirm` or `prompt`. Show the origin with the text, which is the page's own. Of the kind `leave` the page asked that its user be asked before it is left: ask that in your own words, since `text` is empty; `accept` leaves it. Input is dropped while it is open. Null if the dialog was dismissed without the host, as happens before a command that waits for the page runs out of time |
| `ended` | `reason` | The host said what is none of the view's, or ended its stream. It is the last frame, and the session goes on |

A picture's frame has a head of 54 bytes and then pixels. The head's numbers are unsigned and big-endian:

| Bytes | What |
|---|---|
| 4 | the page |
| 8 | the generation of the document that is in it |
| 1 | the layer: 0 for the page, 1 for what floats over it |
| 1 | 1 if the picture is whole with this part |
| 8 | the number of the last input that the page had done with |
| 4, 4 | width and height of the whole picture |
| 4, 4, 4, 4 | the rectangle that this is: its left, top, width and height |
| 8 | zeros |

The pixels are the rectangle's, row by row, 4 bytes each: red, green, blue, alpha. Keep a copy of each layer, put every part into it, and show it
after the last. The first part of a picture of another size than before begins the whole.

A host that does not read holds up neither the page nor the commands: it gets fewer pictures. While a host shows the page, `viewport` is
`INVALID_REQUEST`. The insertion point, a field's selection, open lists and the message of a field that is not valid are in the view and never in
a `screenshot`.

### Handing the page over

A program that needs a person to sign in gives the page to the host's user with `handOver`. Until it is over, every method that acts in the page or
could bring what the user types answers `HANDED_OVER` and does nothing: `navigate`, `back`, `forward`, `reload`, `click`, `type`, `key`, `input`,
`scroll`, `importState`, `evaluate`, `screenshot`, `text`, `attribute` and `console`. `info`, `query`, `queryAll`, `rect`, `wait`, `exportState`,
`collect`, `take`, `takeBack` and `close` go on, so wait with `wait` for an element that only a signed-in user's page has.

A selector may then ask of an attribute whether it is there, as in `[data-user]`, or its whole value, as in `[name="pin"]`. Parts of a value
(`^=`, `*=` and the like), a flag for its case, and the attribute `value` are `HANDED_OVER`, since many pages copy what is typed there.

`take` gives no response to what the page sends meanwhile, now or later, nor where a redirect sends it on, since what is typed may be in it. Filters that `collect`
gives meanwhile hold for what is sent after. What was kept before can still be taken, and what was sent before may still come. What the page's script sends of
itself later does come: by a timer, once an answer has come, or for a message from another page.

flint gives the program nothing of what is typed. A page's own script still can: where it copies what is typed into an attribute, its address
(`info`, and the events), the name of a host that it goes to and may not (`refused` of the events), its storage (`exportState`) or a text that is shown (`rect` has its size), a program that looks for it finds it, by guesses of a whole
value too. A page that does none of this tells nothing. So hand over a page only where its site is trusted with what the user types there.

It ends with `takeBack`, when the host says `done` or `hide`, and with the view. After it the page is as the user left it, and a program can read
it: what is still in a field, too, and by `console` what the page logged meanwhile. For a user who must type what the program is not to see, run the host as a process of its own.

## Errors

| Code | Meaning | What to do |
|---|---|---|
| `INVALID_REQUEST` | The request does not fit the protocol. Nothing changed | Mend the request |
| `DUPLICATE_ID` | The id was used among the last 1024 requests. Nothing changed | Use a new id |
| `UNSUPPORTED` | The document is not UTF-8 HTML or text, or has a security policy that flint does not implement, from its start or by a script; or the response is a download, and the page stays | |
| `POLICY_DENIED` | The origin is not allowed, or its name resolves to a private address. Nothing was sent | Check `allowOrigins`, and `refused` of `info` where a page went on by itself |
| `TLS_ERROR` | The certificate or the TLS connection was refused | Check `caBundle` |
| `NETWORK_ERROR` | The connection or the response failed | Navigate again if that is safe |
| `TIMEOUT` | The command did not end in time | See below |
| `RESOURCE_LIMIT` | A limit was reached | See [Limits](#limits) |
| `NO_DOCUMENT` | There is no page; or the response to `navigate`, `back`, `forward` or `reload` is 204 or 205, and the page stays | Navigate |
| `NO_HISTORY` | There is no entry that way | |
| `INVALID_SELECTOR` | The selector does not parse | |
| `STALE_NODE` | The node's document is gone, or the node is | Query again |
| `NOT_INTERACTABLE` | A user could not click the element, or no field takes the text | |
| `JS_EXCEPTION` | The evaluated function threw. The message says what | |
| `SERIALIZATION` | The value has no JSON | |
| `PROCESS_CRASH` | A process of the session ended unexpectedly | Navigate again; report it |
| `NO_HOST` | `handOver` of a page that no host shows | Have a host `show` it first |
| `HANDED_OVER` | The page is the host's user's alone, and the method would act in it, or could bring what the user types | Wait with `wait`, or take the page back with `takeBack` |
| `INTERNAL` | A defect in flint | Report it |

**After an error the page may be gone.** `TIMEOUT` of anything but `wait`, `PROCESS_CRASH`, a navigation that failed otherwise than by
`POLICY_DENIED` or a response without a document to show, and a `RESOURCE_LIMIT` that ends
the page leave the session Failed; `info` tells. The session goes on with the next `navigate`.

**flint never repeats a command, or a request that may change something at a server.** A GET, or another request whose method is without such
effects, may reach the server twice, and at most twice: once more on a fresh connection, if the one that it reused closed before any answer. A
command that failed may have had effects at a server. Send it again only if that is safe.

## Limits

flint enforces each of these. Where a row names a member, the configuration's `limits` may raise it, for the whole session. `timers`, `heapMiB`, `scriptMiB` and
`decodedMiB` are of a page with its frames, and each opened page has as much; `requests` and `styleSheets` are of a document, and each frame's has as many. "Ends the page" means `RESOURCE_LIMIT`, the state Failed, and a line in the console that names the limit.

| Limit | Value | Past it |
|---|---|---|
| Memory of all the session's processes | 512 MiB, or `memoryMiB` | Ends the page |
| DOM nodes of a document | 100,000 | Ends the page |
| DOM depth | 256 | Ends the page |
| Elements that markup has open at once, those within `template` elements counted together | 512 | Ends the page |
| Attributes of an element in markup, those that a tag repeats among them | 1024 | Ends the page |
| Copies of formatting elements that markup does not nest right, such as `b` in `<b><p></b>` | 16,777,216 characters of their attributes' names and values, and 32 for each attribute, for one document or one piece of markup that script sets | Ends the page |
| Nodes looked at for the places that `<template for>` fills | 16,777,216 for one document or one piece of markup that script sets | Ends the page |
| Style sheets that apply | 100 to a document, or `styleSheets`, and 1000 that differ to its shadow trees. Those of shadow trees with the same text, or that are one object, count as one | Ends the page |
| CSS rules in the lists of sheets of shadow trees | 200,000 together: each list that differs from the others counts with all of its rules, though its sheets may be in others too | Ends the page |
| CSS rules | 100,000, with 2,000,000 declarations and parts of their values together. Each 25 characters of a custom property's name, and of the value of a custom property or a declaration with `var()` or `attr()`, count as one part: 50,000,000 characters are too many | Ends the page |
| Custom properties of `style` attributes, and values that `var()` puts together | The memory of the session. A value that `var()` makes longer than 1,048,576 characters is invalid | As for memory |
| Steps to find what one selector of a style sheet matches in the document | 268,435,456, some seconds: with 100,000 elements 2,684 for each, which a selector of thousands of parts passes | Ends the page |
| JavaScript heap | 128 MiB, or `heapMiB` | Ends the page |
| Scripts and modules that a page with its frames has at one time. Those of a frame's document go with it, once the page keeps nothing of it | 16 MiB, or `scriptMiB` | Ends the page |
| Steps of one task | 10,000,000, or `taskSteps` | Stops the task, and says so in the console; ends the page if a command waits for it |
| Nested calls | 1024 | The script gets a RangeError |
| Pending timers | 256, or `timers` | The script gets a QuotaExceededError |
| Messages of a page and its frames that nobody has heard yet, with a value that is being copied (`structuredClone`, `history.pushState`) | 64 MiB | The script gets a DataCloneError |
| Open `BroadcastChannel`s of a page and its frames | 1024 | The script gets a QuotaExceededError |
| Requests of a document, but those for `data:` and `blob:` URLs, which send nothing | 512 at a stretch, or `requests`. One comes back every quarter of a second, so four a second go on without an end | The request fails, and the console says so once, until all have come back |
| Requests at once | 8, or `maxParallelRequests` | The request waits |
| A document or resource, decoded | 16 MiB | A document: `RESOURCE_LIMIT` alone, without a line in the console. A resource fails |
| All resources that a page with its frames has at one time, decoded, with the pixels of pictures | 64 MiB, or `decodedMiB`. What the page let go of counts until it measures again, at the latest after half of this has come | The resource fails, and the console says so |
| Headers of a response | 64 KiB | As for a resource |
| A canvas; all canvases | 32 MiB; 64 MiB | The canvas has no bitmap, and the console says so |
| Memory cache: the responses that may be used again, and the decoded pictures that the page no longer shows | 16 MiB | The pictures go first, then the responses, the oldest of each first |
| The URL of a navigation and what a form posts, together, here or in another window | 10 MiB | Nothing is sent, the page stays, and the console says so |
| The URL and the state of an entry of the history, the state as JSON in which a quote or a backslash counts twice | 10 MiB | `pushState` and `replaceState` throw a DataCloneError |
| `localStorage` and `sessionStorage` | 5 MiB each for an origin, 16 MiB in all, with the `sessionStorage` of every window | The script gets a QuotaExceededError. A window that is opened begins with a copy of its opener's `sessionStorage`; where there is no room for that it begins with nothing, and the console says so |
| Cookies | 300, each of 4096 bytes of name and value and 1024 of path | The cookie is not kept, and the console says so |
| Redirects of a navigation | 10 | `NETWORK_ERROR` |
| History entries | 100 | The oldest goes |
| Matches of `queryAll` | 1000 | `RESOURCE_LIMIT`; the page stays |
| Screenshot | 1920 by 4096 pixels, and 11 MiB of PNG | `RESOURCE_LIMIT`; the page stays |
| Boxes within boxes | 512 levels of layout: most elements take one or two, a table cell without a table three | Ends the page as it loads; later `RESOURCE_LIMIT` for what needs the layout, and the page stays |
| Boxes that clip or are translucent within one another | 255, a translucent one counting as two; and 16,777,216 pixels in the translucent ones together: 18 as large as a viewport of 1280 by 720 | `RESOURCE_LIMIT` for a screenshot; the page stays |
| Elements within an SVG picture, the patterns that paint each other counted together | 256 | In a page: as for boxes within boxes. A file: the picture is not shown |
| A line of text from right to left | 262,144 characters | Ends the page as it loads; later `RESOURCE_LIMIT` for what needs the layout, and the page stays |
| Request line | 16 MiB | The session closes |
| `url` | 8192 bytes | `INVALID_REQUEST` |
| `selector`, `name` | 4096 bytes | `INVALID_REQUEST` |
| `text` of `type` and of `input` | 65,536 bytes; 64 as what a key types | `INVALID_REQUEST` |
| `events` of `input` | 256 | `INVALID_REQUEST` |
| `copied` of `input` | 1 MiB | `RESOURCE_LIMIT`; the page stays, and nothing is cut |
| `source`; `args` | 262,144 bytes; 1 MiB | `INVALID_REQUEST` |
| Filters of `collect`; `methods` of one | 16; 16 | `INVALID_REQUEST` |
| A filter's `url`; its `requestBody` | 4096 bytes; 256 bytes | `INVALID_REQUEST` |
| Responses that are kept | 64 MiB with what is still arriving, each with 256 bytes for itself and 32 for each header | The response comes without its body, or is counted in `lost` |
| Body of a request that is kept; its address | 1 MiB; 65,536 bytes | The body is left out; the response is counted in `lost` |
| Body in one answer of `take` | 9 MiB | The next `take` has more |
| Value of `evaluate` | 1 MiB | `RESOURCE_LIMIT`; the page stays |
| Console message; messages kept | 4096 bytes; 128 | Cut short; the oldest goes |

**The first limit that a page reaches ends it.** For large pages that is often memory. Measured on this release's code on 2027-01-02 with
pages that `tests/budgets/large_pages.py` in flint's repository makes, as a guide and not a promise:

| Page | Memory of the session |
|---|---|
| 5,000 short `div` elements, shown | 45 MiB, and 96 with a picture |
| 10,000 shown | 76 MiB, and 121 with a picture |
| 20,000 shown | 136 MiB, and 168 with a picture |
| 49,990 shown, as many as a document may have with their texts | 289 MiB, and 313 with a picture |
| 99,800 nodes within an element that is not displayed | 83 MiB |
| 3,200 shown, each with a style of its own and 200 custom properties that it inherits | 71 MiB, and 120 with a picture |
| 58,000 CSS rules that differ by their selectors alone, 17 declarations each | 389 MiB |
| 100,000 of those, 7 declarations each | 331 MiB |
| 100,000 that all differ, 5 declarations each | 425 MiB |
| One script of 9.1 MB, TypeScript's compiler 5.9.3 | 165 MiB while it is compiled and runs, 114 after |

**A page too large to be laid out does not load.** `navigate` lays the page out, also for a caller that only reads its text. `navigate` with
`wait` `domcontentloaded` leaves the layout to the first command that needs it.

**Flex and grid containers deep in one another are laid out in a time that grows with them, but for two shapes.** 240 take a third of a
second at most. Rows in a page in quirks mode around a box with a percentage in `height`, `min-height` or `max-height` take twice as long for
each, and pass a second at 17. Wrapping columns in one another pass a second at 135.

Drawing on a canvas counts toward the steps of its task: one for each 1,024 pixels that it could touch, and through a clip the whole canvas
counts.

**A task of many steps takes long.** A plain loop takes 0.7 to 3.1 seconds for each 10,000,000 steps on one processor, depending on what it does, measured on 2027-01-02, and so 7 to 29 for
the 100,000,000 that `taskSteps` may allow. Other steps may take longer. The page answers nothing in that time, and a command that waits for it ends at its
`timeoutMs`, 30 seconds if you say nothing.

What a page compiles with `eval` counts toward its steps, its heap and its memory, not toward the limit of scripts. It stays as long as the document that
compiled it, so a page that stays open and compiles new source without an end uses up its memory. In a frame that it renews it does not.

## Snapshots

`exportState` gives the session's cookies and `localStorage` as JSON, and `importState` puts them into another session, in Idle or Failed.
An import is whole or not at all: cookies or origins that the configuration does not allow make it `INVALID_REQUEST`.

**A snapshot holds secrets.** It has every cookie, those that scripts cannot see too, and whoever has it can act as the signed-in user. flint
does not encrypt it, writes it nowhere, and logs none of it. Keep it as you would keep a password. It leaves out `sessionStorage`,
history, pages and the memory cache.
