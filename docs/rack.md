# The crates, which rack builds

[rack](https://rattlerack.com/docs) builds, tests and verifies flint's crates, the members of `rack-workspace.toml`, each as a rattle can
with a `rack.toml` of its own. Among them are the compatibility probes ([probes.md](probes.md)) and what the crates' tests share. flint's Bazel
builds the rest: the native programs, the runtime and its archive, and the other programs of `tests/`, which take the crates from the same folders.

## Work on a crate

In the crate's folder:

| To | Run |
|---|---|
| Check an edit | `rack check` |
| Build it, prove it and run its tests | `rack test` |
| Check every proof from scratch | `rack verify`, but for [two crates](#what-does-not-fit-racks-scratch) |

For every crate, in Bash at flint's root:

```sh
(source scripts/lib.sh && each_member build && each_member test)
```

`each_member` has rack do its command for one member after another, those that others use first, and ends at the first that fails, with
its name. Build before you test: a member takes the proof results that rack kept of those below it, and only `rack build` and `rack verify` keep
any. Do not use `rack build --all` or `rack test --all` here: they have all members in one build, which does not fit
([below](#what-does-not-fit-racks-scratch)).

After a change to a `rack.toml` or to `rack-workspace.toml`, run `rack lock`, and commit `rack.lock` with the `MODULE.bazel` and
`BUILD.bazel` that it writes in the crate. These two are never edited by hand.

`large = true` in the `rack.toml` of `crates/css`, `crates/layout`, `crates/js` and `crates/webapi` has rack prove the crate's theorem with
4 threads in place of 12, and no other theorem beside it: with 12 it runs out of memory. It changes nothing of what is proved.

## What does not fit rack's scratch

rack gives a build at most 16 GiB of scratch. The proofs of a crate and, where rack has no kept results of them, of all members below it
have to fit there together:

| From no kept result of a member, with the tests | Scratch |
|---|---|
| `crates/css` | 8.6 GiB |
| `crates/js` | 9.4 GiB |
| `crates/layout` | 11.3 GiB |
| `crates/webapi` | does not fit: the 16 GiB were full before its own theorems began |

These are of `rack test`. `rack verify` takes no kept result of a can either, so expect it to need no less, and not to fit for `crates/webapi`,
nor for `crates/worker`, which uses it. Built after the members below it, `crates/webapi` takes 13.3 GiB, and `crates/worker` 8.8 GiB.

## Add a crate

What it uses is Rattle's library, a published can or another member. For the crate NAME in `crates/FOLDER`:

1. Write `crates/FOLDER/rack.toml`, as `crates/wire` has it, with what only its tests use under `[test-dependencies]`, and a README.
2. Add the folder to `rack-workspace.toml` and to the ignored folders of `REPO.bazel`, and run `rack lock`. For a can that is new in
   `rack.lock`, see [cans.md](cans.md).
3. In `MODULE.bazel`, name the crate beside the others:

   ```python
   bazel_dep(name = "can.NAME", repo_name = "NAME")
   local_path_override(
       module_name = "can.NAME",
       path = "crates/FOLDER",
   )
   ```

   A `BUILD.bazel` of `tests/` then names it `@NAME//:NAME`, and so do its rows in [trust-register.md](trust-register.md), as `@NAME`.
4. Run `rack test` and `rack verify` in its folder, then `tests/deps/members_test.sh`, and build what uses the crate.

`tests/deps/members_test.sh` holds the lists to one another. It also refuses a use of the crates below `crates/js` by any but
`crates/js` and `tests/fuzz`, since the `BUILD.bazel` that rack writes lets every crate use them.

## The programs that rack builds

The supervisor and the worker of flint's runtime, and the compatibility probes, are the executables that rack builds: each proved as a whole and
optimised (`o3`). After a change to a crate, before you build or test a runtime or run the probes' tests:

```sh
scripts/programs.sh
```

It has rack build each member of kind `bin`, which proves what has changed, and puts them in `.flint/programs`, where flint's Bazel takes them as
`@programs//:NAME`. Bazel refuses them once a source of a crate, or `rack.lock`, is another than they were built from; `tests/deps/programs_test.sh` shows that.

## The tables that a crate is made with

Some crates have a source file that a program makes from outside data. The programs are in `tables/`, a folder for each such crate, and
not in the crate, since rack takes nothing but Rattle and AnTT into a can. `scripts/bazel test //tables/...` checks that each file is what
its program makes from the data that `deps.lock` pins; its `crate_file` rule gives a check a source file of a crate.
