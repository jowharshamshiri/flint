# Setting up the toolchain

This page is for working on flint. To use it, [install it with rack](../crates/flint/docs/operator-guide.md#install), which needs none of this.

flint is built with its own Rattle toolchain, which `scripts/bootstrap.sh` sets up in a checkout
(docs/specification.md §13). Its compiler is the fork's release of the pinned commit, which the fork's GitHub
release workflow bootstraps from source (docs/toolchain.md); the script installs it, checked by its SHA-256. Run it
once per checkout; every later build uses that compiler.

## Before you start

You need x86-64 Linux with AVX2, Bash 4.4 or later, GNU coreutils 8.31 or later, Git 2.42 or later, gcc, curl, jq,
[rack](https://rattlerack.com/install) 0.439 or later, which builds the crates of `rack-workspace.toml` ([rack.md](rack.md)),
and [QuickRust](https://github.com/machinefabric/quickrust) (`qrust`), which installs the Rust toolchain that AnTT names, for the recheck's `antt-core`. The
script checks each of these and says which one is missing. The host's gcc builds only the C parts of AnTT's crates:
flint's native programs (the launcher, the network and codec helpers and their libraries, the probe launcher and the
test children) are built with `deps.lock`'s C toolchain, `c-toolchain`, which the run acquires with the other locked
files. That build needs further tools of the host, such as `make` and `cmake`: [native.md](native.md#before-you-start) says which to install.

It needs the network only while it acquires the files of `deps.lock`, and the Rattle toolchain and cans of `rack.lock`. Everything it acquires and builds outside the
checkout goes under `FLINT_CACHE`, by default `~/.cache/flint`, but for rack's, which it keeps in folders of its own; point it at a disk with room. Several checkouts may share it.

## Run it

```sh
scripts/bootstrap.sh
```

To keep the run within a machine's memory, limit your systemd user session's `app.slice`, and run it in a scope there:

```sh
systemctl --user set-property --runtime app.slice MemoryMax=28G MemorySwapMax=2G
systemd-run --user --scope -- scripts/bootstrap.sh
systemctl --user set-property --runtime app.slice MemoryMax=infinity MemorySwapMax=infinity
```

A limit on the script's own scope is not enough: rack starts itself in a scope of its own, beside the script's, so that limit does not hold the
builds of the crates, which take the most ([What a run takes](#what-a-run-takes)). The limit of `app.slice` also holds the other programs that
your session runs there, such as a desktop's.

| Setting | What it limits |
|---|---|
| `MemoryMax` | The memory of the run and of all else in the slice; leave the rest of the machine what its other work needs |
| `FLINT_CPUS` | The processors that flint's Bazel uses, and not rack; by default all, within the memory that Bazel hands out |
| `FLINT_MEMORY_MB` | That Bazel's memory, by default two thirds of the machine's: how much the steps of a build may reserve together. A step that reserves more, as a large crate's theorem does, runs alone. On a machine that does other work, set it with `MemoryMax` |
| `taskset` | The processors that the compiler and rack see. The compiler runs as many jobs as it sees processors |

The log, under `FLINT_CACHE/logs`, records each phase: the host, the validated `deps.lock`, the toolchain's commit
and tree, the acquired files, the Rust toolchain's versions, the compiler's SHA-256 and commit, the toolchain's
checks (`echo hello | bazel run //tests/programs/cat` and `//tests/runner/stack:stack_test`), the refusal of an
unrecorded dependency, the files that checkouts share, the crates that rack builds, the check of the third-party notices, the build of flint's crates and programs, the tests of the compatibility probes (docs/probes.md), and the run's wall
time, the peak anon memory of each phase (its processes' own memory, sampled every 5 s in the run's cgroup, which rack's builds are not in), the
cgroup's peak with page cache, and disk.

A second run installs the compiler again from `FLINT_CACHE`, and repeats every other phase. rack then takes the proof results that it kept.

## What it does

1. Validates `deps.lock`, and that the submodule, `MODULE.bazel` and `deps.lock` name the same commit of
   `toolchain/rattle`, whose tracked files are unchanged.
2. Has `rack fetch` install and check the Rattle toolchain and the cans that `rack.lock` names, unpacks the cans in `FLINT_CACHE/cans`
   and links them in `.flint/cans` for flint's Bazel ([cans.md](cans.md)).
3. Acquires every file of `deps.lock` into `FLINT_CACHE/repository`, checked by SHA-256. A Git snapshot is fetched by its
   commit, checked by its tree, and written with `git archive`. Then it makes the checkout's own repository cache, which is what
   its builds read ("What it removes").
4. Installs the pinned Bazelisk, which fetches the Bazel of `.bazelversion` and checks it by its SHA-256.
5. Has QuickRust install the Rust toolchain of AnTT's `rust-toolchain.toml`, checks its versions against `deps.lock`,
   and fetches AnTT's locked crates; Cargo then works offline.
6. Installs `deps.lock`'s `rattle-compiler`, the release of the pinned commit, as
   `toolchain/rattle/rattle/build/rattle`, and fails unless its SHA-256 is the recorded one and it was built from
   the `rattle` entry's commit.
7. Runs the toolchain's checks, the tests in `tests/deps`, `tests/notices/notices_test.sh`, flint's crates, which rack builds and proves, each large one in a build of its own
   ([rack.md](rack.md#the-large-crates)), and the tests of its probes, whose programs are among those crates. Bazel has every download blocked.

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

§13 asks 12 cores, 32 GiB of memory and a 100 GB workspace. The first run on a machine proves flint's crates; a later one, in another checkout
too, takes the results that rack kept of them. The two differ much, and were measured differently:

- **Kept results**: a whole run of the script in a new checkout, on 4 processors, with `FLINT_MEMORY_MB=20000`, the files of `deps.lock` and
  rack's kept proof results there already. It is of commit 9878ed90 (2026-12-29), where flint's Bazel proved the probes, and not rack, and where
  rack was run for each crate by itself, and not once for all.
- **From nothing**: each crate and program built by itself with `rack build`, one after another on 4 processors, of commit ce833135 (2026-12-31), with the memory of
  the large ones limited to 26 GiB. rack had no kept result of flint's, and took those of the cans that its registry publishes. The rest of a run from nothing
  has not been measured, nor `rack build --all`, which builds the small crates together, nor a build on more processors, which may take more memory at once.

| Need | Kept results | From nothing |
|---|---|---|
| Wall time | 76 min (4,584 s): the toolchain's checks 401 s, the crates and the two programs 3,517 s, the probes 624 s, all else 42 s | the crates and the two programs 41 min (2,422 s), and the native programs 3 min; the probes with their tests 4 min |
| Peak memory of flint's Bazel, its processes' own (anon) | 9.4 GiB, in the probes, which proved the library; 9.2 GiB in the toolchain's checks | not measured |
| Peak memory of rack's builds | 18.6 GiB (`crates/flint/src/bin/flint_worker`); 13.2 GiB (`crates/webapi`) | 18.1 GiB (`crates/webapi`); [each build](rack.md#the-large-crates) |
| Disk, `FLINT_CACHE` | 22 GB: Bazel's output bases for Rattle and flint 20 GB, the files of `deps.lock` 2.6 GB | |
| Disk, rack's own folders | 12 GB: its toolchain 3.7 GB, the kept proof results 6.1 GB, its archives and what it prepares 2.1 GB. `rack check` keeps up to 10 GiB more | |

The memory of rack's builds has their scratch in it, which rack keeps in memory: 6.9 GiB of `crates/webapi`'s 18.1. `rack test --all`, which
`scripts/test.sh` runs, proves the same and runs the crates' tests, which take about two minutes together. Its memory for `crates/webapi` has not been measured.

So 16 GiB are not enough to prove flint's crates. Give the run 28 GiB, which leaves room for what has not been measured.

They are not enough for upstream's recheck of the compiler itself (33 GB, `toolchain/rattle/rattle/bootstrap/recheck`).
