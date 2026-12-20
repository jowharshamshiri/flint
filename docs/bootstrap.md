# Bootstrapping the toolchain

flint is built with its own Rattle toolchain, which `scripts/bootstrap.sh` builds from source in a checkout
(docs/specification.md §13). Run it once per checkout; every later build uses its compiler.

## Before you start

You need x86-64 Linux with AVX2, Bash 4.4 or later, GNU coreutils 8.31 or later, Git 2.42 or later, gcc, curl, jq,
and QuickRust (`qrust`), which installs the Rust toolchain that AnTT names and builds its Cargo parts. The script
checks each of these and says which one is missing. The host's gcc builds only the Rattle toolchain: flint's native
programs (the launcher, the network and codec helpers and their libraries, the probe launcher and the test
children) are built with `deps.lock`'s C toolchain, `c-toolchain`, which the run acquires with the other locked
files. CMake builds libjpeg-turbo's static library, so the host needs `cmake` as it needs `make`.

It needs the network only while it acquires the files of `deps.lock`. Everything it acquires and builds outside the
checkout goes under `FLINT_CACHE`, by default `~/.cache/flint`; point it at a disk with room.

## Run it

```sh
scripts/bootstrap.sh
```

To measure what the run takes, and to keep it within a machine's memory, run it in a scope of its own:

```sh
systemd-run --user --scope -p MemoryMax=13G -p MemorySwapMax=2G -- env CARGO_BUILD_JOBS=2 scripts/bootstrap.sh
```

| Setting | What it limits |
|---|---|
| `MemoryMax` | The run's memory; leave the rest of the machine what its other work needs |
| `CARGO_BUILD_JOBS` | Cargo's jobs, while it builds AnTT and the compiler's image |
| `FLINT_CPUS` | The processors that Bazel uses; by default all, within the memory that Bazel hands out (two thirds of the machine's) |
| `JOBS` | The AnTT processes of the bootstrap's first stage, each up to 4 GiB; upstream sizes it from the available memory when unset |
| `taskset` | The processors that the compiler's own stages see, which run as many jobs as they see processors |

The log, under `FLINT_CACHE/logs`, records each phase: the host, the validated `deps.lock`, the toolchain's commit
and tree, the acquired files, the Rust toolchain's versions, the bootstrap, the compiler's SHA-256, the toolchain's
checks (`echo hello | bazel run //tests/programs/cat` and `//tests/runner/stack:stack_test`), the refusal of an
unrecorded dependency, the build of flint's crates, the compatibility probes (docs/probes.md), and the run's wall
time, the peak anon memory of each phase (its processes' own memory, sampled every 5 s in the run's cgroup), the
cgroup's peak with page cache, and disk.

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

§13 asks 12 cores, 32 GiB of memory and a 100 GB workspace, and upstream four to six hours. A host with 12 cores and
15.3 GiB (Debian 13, Linux 7.0.14) bootstrapped the toolchain from source with a scope of 11 GiB and later
13 GiB, and then ran every other phase from an empty `FLINT_CACHE` with the compiler kept.

| Need | §13 | 12 cores, 15.3 GiB, measured |
|---|---|---|
| Wall time to bootstrap the toolchain | 4 to 6 hours, on 12 cores with 32 GiB | 12 h 31 min (45,041 s): stage 0, AnTT, 47 min with 2 Cargo jobs; stage 1 9 h 42 min, with 2 AnTT jobs on 8 processors for its first 8 h 40 min and 3 jobs on 12 after; stages 2 to 5, 1 h 29 min, 17 min, 7 min and 5 min |
| Wall time of the other phases, from an empty `FLINT_CACHE` | | 29 min (1,724 s): acquiring `deps.lock`'s files 258 s, the toolchain's checks 702 s, the refusal of an unrecorded dependency 27 s, flint's crates 697 s, the probes 39 s |
| Peak memory | 32 GiB | 9.5 GiB of the processes' own (anon), while flint's crates prove the library: its `core` theorem is one process of 8.5 GB; the toolchain's checks peak at 8.6 GiB. Stages 2 to 5 peak at 7.2 GiB (a `rustc` of AnTT at 6 GB). Stage 1's anon memory was not sampled; its cgroup peaked at 9.7 GiB with page cache under an 11 GiB limit |
| Disk | 100 GB | The toolchain's build, 6.1 GB; `FLINT_CACHE` after a run, 19 GB (Bazel's output bases for Rattle and flint 17 GB, the repository cache 1.9 GB); QuickRust's build of AnTT, 0.7 GB |

So 15.3 GiB is enough at Bazel's default memory budget, since no phase needs more than 9.5 GiB of its own.
It is not enough for upstream's recheck of the compiler itself (33 GB, `toolchain/rattle/rattle/bootstrap/recheck`).
A host with 16 cores and 47 GB, which meets §13's memory, bootstrapped the same compiler, by its SHA-256, from an
empty cache in 5 h 19 min.

A probe's own build, with the library's proofs already cached, takes 0.5 s unproved and 8 s proved (`entropy`, after
a change to its code); the library's proofs add 9 minutes to the first build in an output base.
