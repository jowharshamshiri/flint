# The workloads

docs/specification.md §11 bounds the time and memory of workloads N01 to N09. `tests/budgets/workloads.py` runs them through `flint run`, as an
application would, and keeps every measurement.

## Measure

Unpack a release, let the host do nothing else, and name the workloads:

```sh
python3 tests/budgets/workloads.py flint-1.0.0-linux-x86_64/flint measured N04
```

The folder `measured` gets the host and the build (`host.json`), a line for every run (`N04.jsonl`), and the figures with their bounds (`N04.json`). The
command fails if a figure is over its bound. `--runs 1` tries a workload; the number that §11 asks for is the default.

The memory is `memory.peak` of a systemd scope that holds one session and nothing else: the most that all of its processes had together, as the
kernel counts it. The fixture's server and the measuring program are outside of it.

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
