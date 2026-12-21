# The compatibility probes

The compatibility probes show that Rattle can do what flint needs of a host: each is a proved
Rattle program under `tests/probes`, and its test runs it and checks what it reports. `scripts/bootstrap.sh` runs
their tests as its last check.

## What each claims and checks

Every probe's verdict claims the same of its run: it never panics, and each of its system calls is one that its
`specs/Lib.antt` names, or a write to standard output (`main`'s `always io { specs.io.Own (specs.Only specs.names)
io.log }`). `proofs/Guarantee.antt` states that claim, and fails to check if `main` loses a mark or a clause. A
probe answers with one frame (§8.3: a 4-byte big-endian length, then that much UTF-8 JSON), which
`tests/probes/check.sh` reads.

| Probe | The calls it names | What its test checks |
|---|---|---|
| `isolated_child` | `getpid`, `getuid`, `prctl_get_no_new_privs`, `socket` | Run by `native/probe_launcher`, it reports process id 1, user id 0, `no_new_privs` set, and `socket` refused with -1 |
| `framed_io` | `read` | Frames of 0 bytes, 1 byte and 1 MiB come back unchanged; a length over 16 MiB ends it with status 2 before anything is allocated, and input that ends inside a frame with status 3 |
| `monotonic_clock` | `clock_gettime`, `nanosleep` | Two readings of the monotonic clock, 50 ms of sleep apart, differ by at least 50 ms |
| `entropy` | `getrandom` | Two 32-byte blocks from the kernel's entropy are both whole, and differ |
| `memory_accounting` | `getrusage`, `prlimit64` | The peak resident memory grows by at least 60 MiB once it has touched 64 MiB |
| `file_io` | `openat`, `write`, `pread64`, `unlinkat` | 1 MiB written to a new file reads back the same, and the file is removed |

`tests/probes/frame` is the library that they share: the frame's header, and `write_all` and `Body::send`, which
keep a probe's claim for the names that the probe gives them.

## Recheck a probe

A verdict is checked by the compiler that made it. `scripts/recheck.sh` checks it again without that compiler:
Rattle's `bootstrap/recheck/recheck.sh` rechecks the probe's proofs with AnTT alone, has the bootstrap backend
compile the MIR that was proved, and the probe's test then runs against that executable.

```sh
scripts/recheck.sh entropy file_io framed_io isolated_child memory_accounting monotonic_clock
```

It needs the installed toolchain, takes antt from the toolchain's own Bazel build, builds `antt-core` with Cargo the
first time, and writes under `FLINT_CACHE/recheck`: each probe's executable, its claims folder and the recheck's
work. A probe's claim for the recheck is `tests/probes/recheck/PROBE.antt`, the same as its `Guarantee.antt`, and
`PROBE.same` names the proof of it. `toolchain/rattle/rattle/bootstrap/recheck/README.md` says what a recheck shows and what it still trusts.
