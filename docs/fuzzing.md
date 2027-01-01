# Fuzzing

`tests/fuzz` has the eight fuzz targets of docs/specification.md §14. A target gives inputs, one at a time, to a program
that hands them to Flint's own code, and checks what comes back. `tests/fuzz/fuzz.py` drives it: it makes the inputs,
keeps each program isolated and bounded, and cuts what it finds down to its smallest input.

## Running a target

```sh
scripts/bazel run //tests/fuzz -- css --seed 1 --seconds 7200 --out /abs/FOLDER
```

runs the target `css` for two hours of processor time, and exits with 0 if it found nothing, 1 if it found something and
2 if it could not run. `--seconds` counts the programs' and the driver's time on the processor together. In place of it,
`--inputs N` ends after N inputs.

A run uses one processor. Several targets, or several seeds of one, may run side by side.

### Repeating a run

The seed decides every input. A run of `--seconds` says in its report how many inputs it ran; `--seed` and `--inputs`
with those numbers repeat it, and the report's `digest`, over every input and answer, is the same again. The `js` target's
digest is of the inputs alone, since `Date` reads the real clock. An input that ends at its limit of time may end elsewhere
on a machine that is slower.

### Repeating a finding

Each finding is a JSON file in the folder of `--out`, with its input, what was wrong and how often it came.

```sh
scripts/bazel run //tests/fuzz -- --replay /abs/FOLDER/css-52b3b7b64e.json
```

runs its input again in fresh programs, says what is found, and exits with 1 if anything is. A finding that needs the
inputs before it (`"alone": false`) runs those first.

### The report

`FOLDER/TARGET-SEED.report.json` has the count of inputs, their rate, the processor's and the wall clock's seconds, the
places of the code that were reached, in all and of each crate, the peak of each program's memory in MiB, and the findings. `slow` lists inputs of
which a repeated part took far more time when it was repeated four times as often, and scripts whose fuel ends them late. Those are to be looked at: they are no
findings by themselves.

## The targets

| Target | What it runs | What has to hold, beside that it answers |
|---|---|---|
| `parser` | The HTML parser, through `tests/html5lib`'s program | A document in pieces gives the tree that it gives whole, and no tree is found corrupt |
| `js` | The lexer, compiler and virtual machine, through `tests/test262`'s program | The engine never finds itself broken (`defect`), and one that collects before each op answers as the usual one does |
| `css` | Style sheets, declarations, selectors and media queries, the styles of a small page, and the values of SVG's attributes | The text of what is parsed parses to what gives the same text, but for the order of a block's declarations, which CSSOM's shorthands may change, and a space before `!important`; a path's too |
| `dom` | HTML or XML, then up to 256 operations on its nodes | After each operation links agree, no node is its own ancestor, and each has its tree's document |
| `url` | The URL parser and the setters, through `tests/url`'s program | A URL's text parses to the same URL, after a setter too |
| `wire` | JSON, request lines, frames and the configuration | JSON is accepted and read as Python's strict reader does, and a stream gives the same however it is cut |
| `ipc` | A channel's frames of both sides, and the launcher's replies | Each verdict is that of a model of §8.3 in the driver |
| `view` | The view's frames of a host's and of a worker's | Each says what a model of `schemas/view-v1.json` in the driver says, or is refused by both, and a part of a picture is written as it was read |
| `codec` | The codec helper, with its images, fonts, shaping and bidi | Replies are the protocol's, and sizes agree with what is sent |

The rattle cans whose code a target runs, beside Flint's crates:

| Target | Cans |
|---|---|
| `parser` | hatch, ampersnake, nest |
| `js` | diamondback, strike, mathcan, almanac, sundial, unicoil, polyglot, collate, kink |
| `css` | snip, forage, coral, squiggle, nest, hatch |
| `dom` | nest, hatch, ampersnake, vertebra |
| `url` | slither, forktongue, unicoil |
| `wire`, `ipc`, `view` | jaws |

`codec` runs none. The cans of other parts, such as those of HTTP's headers, cookies, Content Security Policy and drawing, are reached by no
target.

Inputs come from the WPT and Test262 snapshots, the schemas, and grammars for HTML, CSS, JavaScript and URLs
(`grammars.py`), and are changed by bytes and by words (`mutate.py`).

## What makes a fault show

- **Checked programs.** An unproved build of Rattle checks nothing when it runs. `tests/fuzz/checked` therefore builds
  copies of the crates, and of the cans above, in Rattle's Rust dialect, where a bad index, an overflow, a division by zero and a shift out of
  range end the program with the file and line. The copies differ from the crates in the dialect's line and in bounds that
  the dialect refuses to have written (`checked.bzl`).
- **The product's programs.** One input in 16, all of `codec`, and each that reaches new code, also runs in a plain build, whose answers have
  to be the same bytes.
- **An engine that collects before each op.** A cell that native code still holds, and that no root of the collector reaches, is lost only
  if a collection falls in the script that this code calls, which hardly any input brings about. `tests/fuzz/collects` builds the `flint_js` crate
  so that it collects at every safepoint. Each input of `js` that the product's program gets also runs there and in an engine with the same
  4,000 steps that collects as the product does, and the two have to answer alike. A run of `js` begins with the scripts of
  `callbacks.txt`, in each of which an op or a builtin holds something while script runs; whoever adds a builtin that calls script adds
  one for it. Scripts with a `WeakRef` or a `FinalizationRegistry`, which tell what was collected, are left out.
- **Sanitizers.** `tests/fuzz/codec` builds the codec helper and its libraries with the address and undefined-behaviour
  sanitizers. The product's own libraries are built apart from these.
- **Limits.** An input that takes more than its target's processor time, 10 seconds for most, is a hang; so is one that
  has no answer for two minutes. Memory is bounded, and one input in 2000 is given to one program up to 400 times, whose
  memory may not grow by 64 MiB.
- **Fresh programs.** A program is started again after 1, 10, 100, 1000 or 5000 inputs, as the seed has it, and a finding
  is run again alone.

The `js` programs have 400,000 steps of fuel for a task in place of 10,000,000, so that a script without an end costs a
second and not forty. The ops between two charges are free, so that a task may take as long as its fuel times the longest run of them
([interfaces.md](interfaces.md#limits)): in the product the command's deadline bounds its time. So a script that runs over the target's
20 seconds is run again with 4,000 steps. If the fuel ends it then, and in no less than half of a hundredth of those 20 seconds, its time
goes with its fuel: it is no finding, and `slow` lists it. Any other is a hang. Each input that hangs is a finding of its own, since a
hang does not say where it comes from, and the first of them is cut down to its smallest.

Each program runs in user, process, network, mount, IPC and host name namespaces of its own, with an empty environment, and
can write no file.

## Coverage

Rattle's compiler has no instrument for coverage. The driver puts a breakpoint at each basic block that can be reached from
a function's start, and takes it out when it is hit: each block costs one stop in a run, and nothing after it. This shows
which blocks have run, not how often or in which order. The codec helper is compiled with GCC's `trace-pc` instead.

## What stays unseen

- A cast that loses bits (`as`) is silent in both builds. The proofs exclude it in a proved crate.
- A broken `requires` that leads to no bad index or overflow.
- A fault inside Rattle's own library, which is the plain one in both builds.
- A read of memory that was never written, in the codec helper's libraries.
- Layout, painting, the bindings of Web APIs, and a page as a whole, which no target reaches.
