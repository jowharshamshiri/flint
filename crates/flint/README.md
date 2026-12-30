# flint

A headless web browser engine for x86-64 Linux, which an application drives over standard input and output, one JSON object a line.

```sh
rack install --path crates/flint
flint --self-test
```

[The operator guide](https://github.com/jowharshamshiri/flint/blob/main/docs/operator-guide.md) says what the computer needs, and how to let flint
isolate its pages.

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
