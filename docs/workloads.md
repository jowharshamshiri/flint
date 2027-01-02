# The workloads

docs/specification.md §11 bounds the time and memory of workloads N01 to N09. `scripts/workloads.sh` runs N02 to N09 through `flint run`, as
an application would, and keeps every measurement. `scripts/test.sh --all` runs it last, on the archive that it built, and
`scripts/verify.sh` checks N01.

## Measure

In a checkout that `scripts/bootstrap.sh` has set up ([bootstrap.md](bootstrap.md)), unpack a release, let the host do nothing else, and name
the workloads, or none for all:

```sh
scripts/workloads.sh flint-0.1162.75832-linux-x86_64/flint measured N04
```

The folder `measured` gets the host and the build (`host.json`), a line for every run (`N04.jsonl`), and the figures with their bounds (`N04.json`). The
command fails if a figure is over its bound. `--runs 1` tries a workload; the number that §11 asks for is the default.

The memory is `memory.peak` of a systemd scope that holds one session and nothing else: the most that all of its processes had together, as the
kernel counts it. The fixture's server and the measuring program are outside of it.

## Large pages

The table of large pages in [the API reference](../crates/flint/docs/api-reference.md#limits) is made by `tests/budgets/large_pages.py`, which makes each page too. It bounds
nothing. Give it a `flint` by its whole path, and copy the rows that it prints:

```sh
scripts/bazel run //tests/budgets:large_pages -- /path/to/flint
```

`--script FILE` adds a page of one script, for which the table has TypeScript's compiler.

## N04: the scripted fixture

`tests/budgets/app_page.py` makes an application that shows orders. Its bytes are the same in every run, and each result has their SHA-256. A
result is of one fixture: the fixture is not changed to meet a bound.

| §11 says | The fixture has | Why |
|---|---|---|
| 5,000 nodes | 5,000 nodes once it is ready, counted as the cap of 100,000 live nodes counts them: elements, text, the document and its type. Most are rows that are shown | One word has one meaning in §11 |
| 500 KiB JS | 500 KiB in ten files, every function of which runs as the page starts | Code that is only read costs less than a page's own |
| 20 async requests totaling ≤4 MiB | 20 `fetch` calls made at once, 4 MiB of JSON together, all parsed and all kept | The most that the workload allows |
| | Orders of ten fields: strings, numbers, a date, a flag | What such an application shows. Smaller objects would measure objects alone |
| Navigation ready | From `navigate` until `#app.ready` is visible | It is set when every answer is in and shown, later than `load` |
| Click→result | From `click` until `#result.ready` is visible. The click reads all orders and marks the rows of one region | The answer needs the data and changes what is shown |

## The other workloads

| | What a run does | What is bounded |
|---|---|---|
| N01 | `scripts/verify.sh` counts the bytes of the archive and of its files | 60 MiB and 160 MiB |
| N02 | A fresh process, from its start to its ready line, without the scope, which takes time to make; what its processes have resident after a second; a self-test | 500 ms each at p95, and 80 MiB |
| N03 | A fresh process opens `tests/budgets/n03/` at 1280 × 720 and takes its picture | Both together, and the memory |
| N05 | The same run | The picture alone, which lays the page out if nothing has before |
| N06 | 100 pages in one session, each with a name typed and its form sent | Every answer exact; the memory a second after the last page against the peak of the first ten |
| N07 | Four sessions of N04 at once, each with a cookie and storage of its own | The sum of their peaks, which is at least what they had at one time; what each has stored |
| N08 | Five functions without an end, each in a session whose deadline is a second | The time until each is ended, and from `close` until no process is left |
| N09 | A server that drops, cuts, garbles or never sends an answer; each helper killed; all in one session | The next navigation works, with the same supervisor; no POST comes twice, and no GET more than twice |

A GET may come twice: a client may repeat a request without side effects, once, if the connection that it reused was closing (RFC 9110 §9.2.2).
