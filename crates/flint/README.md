# flint

A headless web browser engine for x86-64 Linux, written from scratch in Rattle: its own HTML parser, DOM, JavaScript engine, CSS, layout and paint. An
application drives it over standard input and output, one JSON object a line. It loads only the origins that you allow.

**flint is for evaluation.** It is built with Rattle, which its authors describe as a research release that has not been audited. Use it with sites that you
control or are authorized to use, not for browsing the open web.

## Documentation

- [Getting started](https://github.com/jowharshamshiri/flint/blob/main/crates/flint/docs/getting-started.md): read a page, take its picture, fill in a form
- [Operator guide](https://github.com/jowharshamshiri/flint/blob/main/crates/flint/docs/operator-guide.md): install flint, decide what it may reach, keep it running
- [API reference](https://github.com/jowharshamshiri/flint/blob/main/crates/flint/docs/api-reference.md): every request, error and limit
- [Supported profile](https://github.com/jowharshamshiri/flint/blob/main/crates/flint/docs/supported-profile.md): what pages may use

## Install it

On Ubuntu 23.10 and later, for the whole computer, since Ubuntu lets only a program installed so isolate its pages:

```sh
sudo rack install --system --allow-user-namespaces flint
```

On any other Linux, for you alone:

```sh
rack install flint
```

Then see that it runs:

```sh
flint --self-test
```

## What it needs

- An x86-64 processor with AVX2, and Linux 6.8 or later.
- [rack](https://rattlerack.com/install) 0.458 or later.
- For the build, about ten minutes on 4 processors, 11 GiB of free memory, 5 GB of disk and 1.6 GB of downloads, beside rack's own toolchain.
- 512 MiB of memory for each session, or what its configuration's `limits` says.

Its build uses some tools, and names those that are missing. On Ubuntu 24.04 this installs them:

```sh
sudo apt-get install --no-install-recommends curl make cmake pkg-config patch perl xz-utils
```

[The operator guide](https://github.com/jowharshamshiri/flint/blob/main/crates/flint/docs/operator-guide.md) has the rest: isolation on other hosts, certificates, limits, updates and removal.

## A first use

```sh
echo '{"version": 1, "allowOrigins": ["https://example.com"]}' > flint.json
flint run --config flint.json << 'END'
{"id": "1", "method": "navigate", "params": {"url": "https://example.com/"}}
{"id": "2", "method": "evaluate", "params": {"source": "() => document.title"}}
{"id": "3", "method": "close", "params": {}}
END
```

flint says that it is ready, and answers each request with a line. The second answer is `{"id":"2","ok":true,"result":{"value":"Example Domain"}}`.

[The example](https://github.com/jowharshamshiri/flint/blob/main/examples/greeting.py) fills in a form and takes a picture, from Python.

## What is in it

| Program | In | What it is |
|---|---|---|
| `flint` | `native/launcher` | The command, in C: it starts and isolates the others, which lie beside it |
| `flint_supervisor` | `src/bin/flint_supervisor` | Rattle: it answers the application, and decides what the others do |
| `flint_worker` | `src/bin/flint_worker` | Rattle: the isolated process that owns a page |
| `flint_network`, `flint_codec` | `native/network`, `native/codec` | C and C++ libraries for HTTP and for images and fonts, each in a process of its own |

The proof of each Rattle program limits it as a whole to the system calls that its `main` names. Neither has tests of its own: flint's `tests/` run them.

`build.rt` builds the C programs on your computer with a compiler that it downloads, and leaves them for `rack install` with `resources/`, the fonts and
the certificate authorities. `native/sources.txt` has the SHA-256 of all that it downloads, and what has another is refused.
