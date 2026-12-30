# The compatibility probes

The compatibility probes show that Rattle can do what flint needs of a host: each is a proved
Rattle program under `tests/probes`, and its test runs it and checks what it reports. rack builds and proves the programs, as it does
flint's crates ([rack.md](rack.md)). `scripts/bootstrap.sh` runs their tests as its last check.

```sh
scripts/programs.sh                      # has rack build the programs, where a crate has changed
scripts/bazel test //tests/probes:all    # or one: //tests/probes:entropy_test
```

## What each claims and checks

Every probe's verdict claims the same of its run: it never panics, and each of its system calls is one that its
`specs/Lib.antt` names, or a write to standard output (`main`'s `always io { specs.io.Own (specs.Only specs.names)
io.log }`). `proofs/Guarantee.antt` states that claim, and fails to check if `main` loses a mark or a clause. A
probe answers with one frame (§8.3: a 4-byte big-endian length, then that much UTF-8 JSON), which
`tests/probes/check.sh` reads.

| Probe | The calls it names | What its test checks |
|---|---|---|
| `isolated_child` | `getpid`, `getuid`, `prctl_get_no_new_privs`, `socket` | Run by `crates/flint/native/probe_launcher`, it reports process id 1, user id 0, `no_new_privs` set, and `socket` refused with -1 |
| `framed_io` | `read` | Frames of 0 bytes, 1 byte and 1 MiB come back unchanged; a length over 16 MiB ends it with status 2 before anything is allocated, and input that ends inside a frame with status 3 |
| `monotonic_clock` | `clock_gettime`, `nanosleep` | Two readings of the monotonic clock, 50 ms of sleep apart, differ by at least 50 ms |
| `entropy` | `getrandom` | Two 32-byte blocks from the kernel's entropy are both whole, and differ |
| `memory_accounting` | `getrusage`, `prlimit64` | The peak resident memory grows by at least 60 MiB once it has touched 64 MiB |
| `file_io` | `openat`, `write`, `pread64`, `unlinkat` | 1 MiB written to a new file reads back the same, and the file is removed |

`tests/probes/frame` is the library that they share: the frame's header, and `write_all` and `Body::send`, which
keep a probe's claim for the names that the probe gives them.

## Recheck a program

A verdict is checked by the compiler that made it. `scripts/recheck.sh` checks it again without that compiler:
Rattle's `bootstrap/recheck/recheck.sh` rechecks the program's proofs with AnTT alone, and has the bootstrap backend
compile the MIR that was proved. The script then runs that executable: a probe by its own test, the supervisor and the worker by
`flint --self-test` in a runtime that has them.

```sh
scripts/recheck.sh tests/probes/{entropy,file_io,framed_io,isolated_child,memory_accounting,monotonic_clock}
KERNEL=both scripts/recheck.sh crates/flint/src/bin/flint_supervisor crates/flint/src/bin/flint_worker    # the programs that ship, for a release
```

It needs the installed toolchain, takes antt from the toolchain's own Bazel build, builds `antt-core` with Cargo the
first time, and writes under `FLINT_CACHE/recheck`: each program's executable, its log, the recheck's
work, and a copy of Rattle's sources with flint's claims in it, since a recheck reads them there. With `--from BIN` it reads the proofs of another build of the same sources, and proves nothing itself.

A program's claim for the recheck is `tests/recheck/NAME.antt`, the same as its `Guarantee.antt`; `NAME.same` names the proof of
it, and `NAME.crates` the crates whose specs the claim cites. The claims of the supervisor and the worker are small: no undefined behaviour, no
panic, and no system call but those that they name. A library has no verdict of its own: what the two programs use of it is in theirs. `toolchain/rattle/rattle/bootstrap/recheck/README.md`
says what a recheck shows and what it still trusts.

A recheck reads the proofs that AnTT writes at each step, and rack keeps only the results of its own. So `scripts/recheck.sh` has flint's
Bazel prove each program for it, from the same sources and with the same Rattle, whatever rack has proved before.
