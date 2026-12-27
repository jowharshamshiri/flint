# Setting up the toolchain

flint is built with its own Rattle toolchain, which `scripts/bootstrap.sh` sets up in a checkout
(docs/specification.md §13). Its compiler is the fork's release of the pinned commit, which the fork's GitHub
release workflow bootstraps from source (docs/toolchain.md); the script installs it, checked by its SHA-256. Run it
once per checkout; every later build uses that compiler.

## Before you start

You need x86-64 Linux with AVX2, Bash 4.4 or later, GNU coreutils 8.31 or later, Git 2.42 or later, gcc, curl, jq,
[rack](https://rattlerack.com/install) 0.172 or later, which builds the crates of `rack-workspace.toml` ([rack.md](rack.md)),
and [QuickRust](https://github.com/machinefabric/quickrust) (`qrust`), which installs the Rust toolchain that AnTT names, for the recheck's `antt-core`. The
script checks each of these and says which one is missing. The host's gcc builds only the C parts of AnTT's crates:
flint's native programs (the launcher, the network and codec helpers and their libraries, the probe launcher and the
test children) are built with `deps.lock`'s C toolchain, `c-toolchain`, which the run acquires with the other locked
files. CMake builds libjpeg-turbo's static library, so the host needs `cmake` as it needs `make`.

It needs the network only while it acquires the files of `deps.lock`, and the Rattle toolchain and cans of `rack.lock`. Everything it acquires and builds outside the
checkout goes under `FLINT_CACHE`, by default `~/.cache/flint`, but for rack's, which it keeps in folders of its own; point it at a disk with room. Several checkouts may share it.

## Run it

```sh
scripts/bootstrap.sh
```

To measure what the run takes, and to keep it within a machine's memory, run it in a scope of its own:

```sh
systemd-run --user --scope -p MemoryMax=13G -p MemorySwapMax=2G -- scripts/bootstrap.sh
```

| Setting | What it limits |
|---|---|
| `MemoryMax` | The run's memory; leave the rest of the machine what its other work needs |
| `FLINT_CPUS` | The processors that Bazel uses; by default all, within the memory that Bazel hands out |
| `FLINT_MEMORY_MB` | That memory, by default two thirds of the machine's: how much the steps of a build may reserve together. A step that reserves more, as a large crate's theorem does, runs alone. On a machine that does other work, set it with `MemoryMax` |
| `taskset` | The processors that the compiler sees, which runs as many jobs as it sees processors |

The log, under `FLINT_CACHE/logs`, records each phase: the host, the validated `deps.lock`, the toolchain's commit
and tree, the acquired files, the Rust toolchain's versions, the compiler's SHA-256 and commit, the toolchain's
checks (`echo hello | bazel run //tests/programs/cat` and `//tests/runner/stack:stack_test`), the refusal of an
unrecorded dependency, the files that checkouts share, the crates that rack builds, the check of the third-party notices, the build of flint's crates, the compatibility probes (docs/probes.md), and the run's wall
time, the peak anon memory of each phase (its processes' own memory, sampled every 5 s in the run's cgroup), the
cgroup's peak with page cache, and disk.

A second run installs the compiler again from `FLINT_CACHE`, and repeats every other phase.

## What it does

1. Validates `deps.lock`, and that the submodule, `MODULE.bazel` and `deps.lock` name the same commit of
   `toolchain/rattle`, whose tracked files are unchanged.
2. Acquires every file of `deps.lock` into `FLINT_CACHE/repository`, checked by SHA-256. A Git snapshot is fetched by its
   commit, checked by its tree, and written with `git archive`. Then it makes the checkout's own repository cache, which is what
   its builds read ("What it removes").
3. Installs the pinned Bazelisk, which fetches the Bazel of `.bazelversion` and checks it by its SHA-256.
4. Has QuickRust install the Rust toolchain of AnTT's `rust-toolchain.toml`, checks its versions against `deps.lock`,
   and fetches AnTT's locked crates; Cargo then works offline.
5. Installs `deps.lock`'s `rattle-compiler`, the release of the pinned commit, as
   `toolchain/rattle/rattle/build/rattle`, and fails unless its SHA-256 is the recorded one and it was built from
   the `rattle` entry's commit.
6. Runs the toolchain's checks, `tests/deps/unrecorded_test.sh`, `tests/deps/shared_files_test.sh` and `tests/deps/cans_test.sh`,
   with every download blocked.
7. Has `rack fetch` install and check the Rattle toolchain and the cans that `rack.lock` names, and runs
   `tests/deps/members_test.sh`.
8. Runs `tests/notices/notices_test.sh`, flint's crates and its probes, with every download blocked.

## What it removes

From `FLINT_CACHE/repository`, nothing: each checkout that shares it has a `deps.lock` of its own, and one may record a file that another
does not. Files that no `deps.lock` records any more stay there too. To have their room back, delete the folder, and run the script again in each checkout that
uses it; until then those checkouts have no files to build with.

The checkout's repository cache, `.flint/repository`, is made anew by each run, with links to the files that its `deps.lock` records and to no others. Bazel
takes whatever its repository cache has by its SHA-256, so this is what keeps a build from a file that only another checkout records. After a
change to `deps.lock`, run the script again.

`tests/deps/shared_files_test.sh` shows both, and `tests/deps/unrecorded_test.sh` that a build is refused a file which the machine has for another
checkout.

## What a run takes

§13 asks 12 cores, 32 GiB of memory and a 100 GB workspace. A host with 12 cores and 15.3 GiB (Debian 13,
Linux 7.0.14) ran every phase from an empty `FLINT_CACHE`.

| Need | §13 | 12 cores, 15.3 GiB, measured |
|---|---|---|
| Wall time, from an empty `FLINT_CACHE` | | 29 min (1,724 s): acquiring `deps.lock`'s files 258 s, the toolchain's checks 702 s, the refusal of an unrecorded dependency 27 s, flint's crates 697 s, the probes 39 s |
| Peak memory | 32 GiB | 9.5 GiB of the processes' own (anon), while flint's crates prove the library: its `core` theorem is one process of 8.5 GB; the toolchain's checks peak at 8.6 GiB |
| Disk | 100 GB | `FLINT_CACHE` after a run, 19 GB (Bazel's output bases for Rattle and flint 17 GB, the files of `deps.lock` 1.9 GB) |

So 15.3 GiB is enough at Bazel's default memory budget, since no phase needs more than 9.5 GiB of its own.
It is not enough for upstream's recheck of the compiler itself (33 GB, `toolchain/rattle/rattle/bootstrap/recheck`).

A probe's own build, with the library's proofs already cached, takes 0.5 s unproved and 8 s proved (`entropy`, after
a change to its code); the library's proofs add 9 minutes to the first build in an output base.
