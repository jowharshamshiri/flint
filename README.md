# Flint

Flint is a headless web browser engine for x86-64 Linux, written from scratch in
[Rattle](https://github.com/anthropics/rattle). It has its own HTML parser, DOM, JavaScript engine, web platform
bindings, CSS cascade, layout and paint, and no part of an existing browser. An application drives it over standard
input and output, one JSON object a line.

- The browser's own logic is Rattle, whose compiler checks proofs about the code
  ([what "proved" means here](docs/trust-register.md#what-proved-means)).
- Networking, image and font decoding are C and C++ libraries in helper processes. The supervisor, each page and each helper run as
  isolated processes.
- A session loads only the origins that its configuration allows, and keeps cookies and storage in memory unless the
  application exports them.

## Install

With [rack](https://rattlerack.com/install). On Ubuntu 23.10 and later:

```sh
sudo rack install --system --allow-user-namespaces flint
```

On any other Linux:

```sh
rack install flint
```

Then see that it runs:

```sh
flint --self-test
```

Flint isolates each page by user namespaces, and Ubuntu lets only a program use them that is installed for the whole computer with leave for it.
[The operator guide](crates/flint/docs/operator-guide.md#install) says what the computer needs.

## Build it for development

`scripts/bootstrap.sh` sets up the pinned toolchain and acquires every input by its SHA-256. It needs the tools that
[docs/bootstrap.md](docs/bootstrap.md) lists, [rack](https://rattlerack.com/install) among them, which builds the crates
([docs/rack.md](docs/rack.md)). Then:

```sh
git clone --recurse-submodules <this repository>
cd flint
scripts/bootstrap.sh
scripts/programs.sh
scripts/bazel build //runtime:flint
```

`scripts/build.sh --release` builds and proves everything that a release has, `scripts/test.sh --all` runs every test, and
`scripts/package.sh` makes the archives in `dist/` ([docs/release.md](docs/release.md)).

The build leaves the runtime in `bazel-bin/runtime/flint/`, whose `flint` runs `--version`, `--self-test` and
`run --config PATH`. [docs/interfaces.md](docs/interfaces.md) describes the commands, the configuration's schema and
which requests the build answers.

## Example

[examples/greeting.py](examples/greeting.py) opens a page, fills in its form, waits for the answer and takes a picture. It
needs Python's standard library only, and starts the page's server, [examples/fixture.py](examples/fixture.py), itself:

```sh
python3 examples/greeting.py "$(command -v flint)"
```

It prints `success: Hello, Ada, in result.png of 1280 x 720`, and leaves the picture in the current folder.

## Documentation

| Document | What it holds |
|---|---|
| [docs/specification.md](docs/specification.md) | What Flint is to be: features, protocol, limits, security and acceptance |
| [crates/flint/docs/getting-started.md](crates/flint/docs/getting-started.md) | A tutorial: read a page, take its picture, fill in a form |
| [crates/flint/docs/api-reference.md](crates/flint/docs/api-reference.md) | Every command, method, error and limit, for an application that drives Flint |
| [crates/flint/docs/operator-guide.md](crates/flint/docs/operator-guide.md) | Installing Flint, isolation, origins, certificates, recovery, updates |
| [crates/flint/docs/supported-profile.md](crates/flint/docs/supported-profile.md) | What pages may use |
| [docs/interfaces.md](docs/interfaces.md) | The processes, their protocols and the crates' interfaces |
| [docs/trust-register.md](docs/trust-register.md) | What the proofs cover, and what they trust |
| [docs/conformance.md](docs/conformance.md) | The web-platform-tests and Test262 cases in Flint's profile |
| [docs/bootstrap.md](docs/bootstrap.md), [docs/toolchain.md](docs/toolchain.md) | Setting up the toolchain, and changing it |
| [docs/native.md](docs/native.md) | Building the C programs, on a computer without a compiler too |
| [docs/cans.md](docs/cans.md) | Using a rattle can, a published Rattle library, in one of Flint's crates |
| [docs/rack.md](docs/rack.md) | Working on the crates, which rack builds, and adding one |
| [docs/fuzzing.md](docs/fuzzing.md) | Running the fuzz targets, and what they check and cannot see |
| [docs/release.md](docs/release.md) | Making, signing and verifying a release |
| [docs/workloads.md](docs/workloads.md) | How time and memory are measured, and what is measured |
| [docs/probes.md](docs/probes.md) | The checks of what Rattle can do on a host |

## Licence

Flint is licensed under the [Apache License 2.0](LICENSE), except for the files that come from other projects. Those
keep their source's licence, such as `crates/session/src/suffixes.rt` under the Mozilla Public License 2.0.
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) lists each of them with its source and licence, and `licenses/` has
the licence texts.
