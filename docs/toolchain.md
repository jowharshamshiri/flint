# Changing the toolchain

flint's Rattle toolchain is the fork github.com/rattlerack/rattle, pinned as the submodule `rattle` at
`toolchain/rattle` (docs/specification.md §3 D10, §16). Its branch `rattlerack` is upstream's commit 3237c149 with the fork's
changes on top. A capability that Rattle lacks is added there, never worked around in flint or by switching language.

flint's crates are proved with the Rattle toolchain that their `rack.toml` names, which rack installs ([rack.md](rack.md)). flint's
Bazel builds the programs of `tests/` with the submodule, whose AnTT also checks the proofs of a recheck ([probes.md](probes.md)). flint pins the commit that this toolchain is made of, so both have the same compiler, logic and library.

## Rules

- Every change to Rattle is a commit on the fork's branch `rattlerack`, pushed there. The fork's `main` stays upstream's.
- Make the commit in a plain clone of the fork of its own, never in flint's submodule checkout.
- The fork's commit messages describe Rattle's behaviour.
- flint pins exactly the commit that the plain clone pushed: the submodule, `RATTLE_COMMIT` in `MODULE.bazel`, and the
  `rattle` entry of `deps.lock` (its commit, tree and snapshot SHA-256) name the same commit, which
  `scripts/bootstrap.sh` checks.

## Make a change

1. Clone the fork on its own, outside flint:

   ```sh
   git clone --branch rattlerack https://github.com/rattlerack/rattle rattle-fork
   ```

2. Commit the change there, test it against the toolchain it changes, and push the branch:

   ```sh
   git -C rattle-fork push origin rattlerack
   ```

3. In flint, move the submodule to that commit and record it:

   ```sh
   git -C toolchain/rattle fetch origin rattlerack
   git -C toolchain/rattle checkout <commit>
   ```

   Set `RATTLE_COMMIT` in `MODULE.bazel` to the commit, and the `rattle` entry of `deps.lock` to the commit, its tree
   (`git -C toolchain/rattle rev-parse HEAD^{tree}`) and the SHA-256 of
   `git -C toolchain/rattle archive --format=tar --mtime='1970-01-01 00:00:00 +0000' --prefix=rattle/ <tree>`.
   If the change alters what the toolchain fetches, run `scripts/lock-toolchain.sh`.

4. Have the fork's GitHub workflow build the commit: it bootstraps the compiler, from nothing or from the compiler of a
   published release, and checks that its stages 4 and 5 match. The fork then publishes it in a release named by the
   commit and the platform. Record that release's `rattle-linux-x86_64` asset as the
   `rattle-compiler` entry of `deps.lock`: its URL, its SHA-256, and the commit it was built from.

5. Run `scripts/bootstrap.sh`. It installs the compiler from the release, and fails if its SHA-256 or commit is not
   the one `deps.lock` records. A change to the logic needs a new release, since the compiler refuses any logic but
   the one it was built with.

6. Move the crates that rack builds to the Rattle toolchain that is made of the same commit, whose release names it: at flint's root,
   `rack toolchain use ID`, then `rack lock`.

## The fork's changes

Branch `rattlerack` has upstream's commit 3237c149 and, on top of it, changes of the fork's own. These are the ones that flint builds with or
that its proofs rest on:

| Commit | Change |
|---|---|
| a17782709 | Total claims assume that `clock_gettime` of the real clock (0) or the monotonic one (1) returns |
| cbfef62fc | Total code reads either clock: `std::os::linux::read_clock` (generated beside `clock_gettime`), `Reading::now` total and giving `None` on a refused call, `Instant::checked_now` and `SystemTime::checked_now`; `tests/programs/clocks` reads both from `#![total]` code |
| 467f091b9 | Total claims assume that every call Linux answers at once returns (`answers_at_once`, `prompt_calls_return`; the logic's `PromptCallsReturn`, proved for every executable's outside and given to every crate's proof beside `ReportsAreFree`): a read of the real or the monotonic clock, `getrandom` with `GRND_NONBLOCK`, `poll` with a timeout of at least 0 and below 2 ^ 31 ms, and `preadv2` or `pwritev2` with `RWF_NOWAIT`. Total code makes them by `std::os::linux::read_random` and `wait_ready`, `std::io::read_ready` and `write_ready`, and `std::random::fill_ready`; `tests/programs/at_once` makes each from `#![total]` code |

The others take a prebuilt AnTT and kept proof results into the Bazel rules, run build scripts, start programs by the crate `process`, build Rattle for macOS, and make the fork's releases. flint has one build script, `crates/flint/build.rt`, and uses the crate `process` in that alone. The backend
recheck is upstream's, which reads claims from Rattle's own tree: `scripts/recheck.sh` runs it in a copy that has flint's.
