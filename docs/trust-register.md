# Proof and trust register

What flint's proofs cover, and what they trust without proof (docs/specification.md §5, §12 S05, §17 "Proof and
trust report"). Each entry names where the trust lies and how it is checked instead. A release may add no entry that
this register does not hold.

## The toolchain

| Trusted | Where | Checked by |
|---|---|---|
| Rattle and AnTT at the pinned commit | `toolchain/rattle`, the submodule of github.com/jowharshamshiri/rattle at `deps.lock`'s `rattle` commit (upstream anthropics/rattle 3237c149 and the fork's commits on branch `flint`) | `scripts/bootstrap.sh` refuses a checkout whose submodule, `MODULE.bazel` and `deps.lock` disagree, or whose submodule has uncommitted changes |
| Upstream's own trusted base and known holes | `toolchain/rattle/rattle/docs/THREAT_MODEL.md` ("What is trusted", "Known holes") and `toolchain/rattle/antt/README.md` ("Trusted base") | Read with each change of the pinned commit (§12 S05) |
| The compiler executable | `toolchain/rattle/rattle/build/rattle`, which statically links AnTT and musl and has no theorem of its own | The bootstrap's stages 4 and 5 match byte for byte; each probe's verdict is rechecked with AnTT alone and its proved MIR compiled by the bootstrap backend, whose executable then passes the probe's test (`scripts/recheck.sh`, docs/probes.md) |
| AnTT's Rust implementation and the Rust toolchain that builds it | antt's `rust-toolchain.toml` (nightly-2026-08-15), installed by QuickRust in compat mode for Cargo, and by rules_rust from SHA-256-pinned archives for Bazel | `deps.lock` records each archive's SHA-256; `scripts/bootstrap.sh` checks the installed `rustc` and `cargo` versions |
| Every other input of the build | `deps.lock` | Each file is checked by its SHA-256 into the repository cache, and every Bazel build runs with downloads blocked (`bazel/downloads.cfg`); `tests/deps/unrecorded_test.sh` shows the refusal |

## What the proof model leaves out

Rattle's proofs are about one process that runs one program. Its model of Linux leaves these system calls out, so
no proved Rattle program makes them, and `std` has no wrapper for them
(`toolchain/rattle/rattle/logic/linux/calls/src/Calls.antt`, `left_out`, lines 531–596;
`toolchain/rattle/rattle/docs/GUIDE.md` line 278: the library "can't start a process"):

| Calls | Line | Upstream's reason |
|---|---|---|
| `fork`, `vfork`, `execve`, `execveat` | 552 | "The theorem is about one process that runs one program." |
| `wait4`, `waitid` | 554 | "A program starts no child." |
| `clone3`, `futex_waitv`, `set_tid_address`, `set_robust_list`, `get_robust_list`, `rseq`, `arch_prctl` | 547 | "The runtime owns each thread's state." |
| `kill`, `tkill`, `tgkill`, `rt_sigqueueinfo`, `rt_tgsigqueueinfo`, `pidfd_send_signal`, `vhangup`, `setpgid`, `mq_notify` | 556 | "These can send the process a signal, or put it where a terminal will." |
| `setuid`, `setgid`, `setreuid`, `setregid`, `setresuid`, `setresgid`, `setfsuid`, `setfsgid`, `setgroups` | 576 | "A security module may kill the process for any of these." |
| `seccomp` | 585 | "A filter could refuse a call that the program needs." |
| `mount`, `umount2`, `pivot_root`, `open_tree`, `open_tree_attr`, `move_mount`, `mount_setattr`, `fsopen`, `fspick`, `fsconfig`, `fsmount` | 587 | "These could take away the executable's file system." |
| `unshare`, `setns` | 591 | "These change what the process's threads share, and whether it can start more." |

## The launcher boundary

Starting and isolating processes is therefore the native launcher's (`native/launcher`, §4, §5 "narrow launcher
adapter", §6 "bounded OS adapter", §3 D08). It is minimal C, outside the proofs: it creates the namespaces, sets
`no_new_privs`, installs the seccomp filter, sets the resource limits, makes the pipes, and executes a proved Rattle
program as the isolated child. No Rattle program calls into it: the supervisor asks it for a fresh worker over a
framed pipe (§3 D07), so no proved build takes a foreign contract as an axiom.

| Trusted | Checked by |
|---|---|
| The launcher creates the namespaces, `no_new_privs`, the seccomp filter and the limits that it claims, before it executes the child | Tested, not proved: the isolated-child probe (`tests/probes`) confirms each from inside the proved child, and the launcher's own tests check that it fails closed when a mechanism is missing (§12 S01) |
| The kernel enforces namespaces, seccomp and `no_new_privs` as documented | The kernel of §2 D02, and the independent review of §12 S06 |

## Foreign libraries

libcurl, OpenSSL, nghttp2, zlib, libpng, libjpeg-turbo, FreeType, HarfBuzz, FriBidi, woff2 and brotli (`deps.lock`)
run only inside the network and codec helpers, outside the proofs and isolated from the supervisor (§3 D08). Their
outputs are untrusted input to the supervisor and worker (§4, §12).

## The probe launcher

The isolated-child probe (`tests/probes/isolated_child`) is started by `native/probe_launcher`, minimal C
outside the proofs that runs one proved Rattle program as an isolated child: it creates new user, PID, network,
mount, IPC, UTS and cgroup namespaces, sets `no_new_privs`, the resource limits and a seccomp filter, closes every
descriptor but 0, 1 and 2, and executes the program. Its filter allows the calls that Rattle's runtime and `std` make
for the probes, among them `sysinfo` and `getrlimit`, which Rattle's model reserves for the runtime (`left_out`,
above); it answers the network and process calls with EPERM and kills the process for any other.

| Trusted | Checked by |
|---|---|
| The probe launcher creates the namespaces, `no_new_privs` and the seccomp filter before it executes the child | Tested, not proved: the isolated-child probe reports, from inside the proved child, process id 1, user id 0, `no_new_privs` set and `socket` refused (`tests/probes/check.sh`) |
| It fails closed: if a mechanism is missing it runs nothing and exits 3 | Read in its source (`failed`), not yet tested |
