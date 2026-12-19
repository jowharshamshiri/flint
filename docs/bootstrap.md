# Bootstrapping the toolchain

flint is built with its own Rattle toolchain, which `scripts/bootstrap.sh` builds from source in a checkout
(docs/specification.md §13). Run it once per checkout; every later build uses its compiler.

## Before you start

You need x86-64 Linux with AVX2, Bash 4.4 or later, GNU coreutils 8.31 or later, Git 2.42 or later, gcc, curl, jq,
and QuickRust (`qrust`), which installs the Rust toolchain that AnTT names and builds its Cargo parts. The script
checks each of these and says which one is missing.

It needs the network only while it acquires the files of `deps.lock`. Everything it acquires and builds outside the
checkout goes under `FLINT_CACHE`, by default `~/.cache/flint`; point it at a disk with room.

## Run it

```sh
scripts/bootstrap.sh
```

To keep a shared machine responsive, and to measure what the run takes, run it in a scope of its own:

```sh
systemd-run --user --scope -p MemoryMax=11G -p MemorySwapMax=2G -p CPUWeight=20 -p IOWeight=20 -- \
  nice -n 10 taskset -c 0-7 env CARGO_BUILD_JOBS=2 FLINT_CPUS=6 JOBS=2 scripts/bootstrap.sh
```

| Setting | What it limits |
|---|---|
| `CARGO_BUILD_JOBS` | Cargo's jobs, while it builds AnTT and the compiler's image |
| `FLINT_CPUS` | The processors that Bazel uses |
| `JOBS` | The AnTT processes of the bootstrap's first stage, each up to 4 GiB; upstream sizes it from the available memory when unset |
| `taskset` | The processors that the compiler's own stages see, which run as many jobs as they see processors |

The log, under `FLINT_CACHE/logs`, records each phase: the host, the validated `deps.lock`, the toolchain's commit
and tree, the acquired files, the Rust toolchain's versions, the bootstrap, the compiler's SHA-256, the toolchain's
checks (`echo hello | bazel run //tests/programs/cat` and `//tests/runner/stack:stack_test`), the refusal of an
unrecorded dependency, the build of flint's crates, the compatibility probes, and the run's wall time, peak memory
and disk.

A second run in the same checkout keeps the compiler when the toolchain's inputs are the same, and repeats every
other phase.

## What it does

1. Validates `deps.lock`, and that the submodule, `MODULE.bazel` and `deps.lock` name the same commit of
   `toolchain/rattle`, whose tracked files are unchanged.
2. Acquires every file of `deps.lock` into the repository cache, checked by SHA-256, and removes any other file from
   it. A Git snapshot is fetched by its commit, checked by its tree, and written with `git archive`.
3. Installs the pinned Bazelisk, which fetches the Bazel of `.bazelversion` and checks it by its SHA-256.
4. Has QuickRust install the Rust toolchain of AnTT's `rust-toolchain.toml` with its musl target, checks its
   versions against `deps.lock`, and fetches AnTT's locked crates; Cargo then works offline.
5. Runs upstream's `toolchain/rattle/rattle/bootstrap.sh` with Cargo through QuickRust (`toolchain/cargo/cargo`):
   AnTT, a first compiler that AnTT runs, and the compiler rebuilt by itself until two builds match byte for byte.
6. Runs the toolchain's checks, `tests/deps/unrecorded_test.sh`, flint's crates and its probes, with every download
   blocked.

## What a run needed

Upstream asks 12 cores, 32 GiB of memory and 100 GiB of workspace (§13), and four to six hours. The host
measured has 12 cores and 15.7 GiB; the run was capped as above.
