# The crates, which rack builds

[rack](https://rattlerack.com/docs) builds, tests and verifies flint's crates, the members of `rack-workspace.toml`, each as a rattle can
with a `rack.toml` of its own. flint's Bazel builds what is no crate of the runtime's: the native programs, the runtime and its archive, and
the programs of `tests/`, which take the crates from the same folders.

## Work on a crate

In the crate's folder:

| To | Run |
|---|---|
| Check an edit | `rack check` |
| Build it, prove it and run its tests | `rack test` |
| Check every proof from scratch | `rack verify` |

At flint's root, `rack test --all` does so for every crate.

After a change to a `rack.toml` or to `rack-workspace.toml`, run `rack lock`, and commit `rack.lock` with the `MODULE.bazel` and
`BUILD.bazel` that it writes in the crate. These two are never edited by hand.

`large = true` in the `rack.toml` of `crates/css`, `crates/layout`, `crates/js` and `crates/webapi` has rack prove the crate's theorem with
4 threads in place of 12, and no other theorem beside it: with 12 it runs out of memory. It changes nothing of what is proved.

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

## The programs of the runtime

The supervisor and the worker of flint's runtime are the executables that rack builds: each proved as a whole and optimised (`o3`).
After a change to a crate, before you build or test a runtime:

```sh
scripts/programs.sh
```

It has rack build both, which proves what has changed, and puts them in `.flint/programs`, where flint's Bazel takes them. Bazel refuses
them once a source of a crate, or `rack.lock`, is another than they were built from; `tests/deps/programs_test.sh` shows that.

## The tables that a crate is made with

Some crates have a source file that a program makes from outside data. The programs are in `tables/`, a folder for each such crate, and
not in the crate, since rack takes nothing but Rattle and AnTT into a can. `scripts/bazel test //tables/...` checks that each file is what
its program makes from the data that `deps.lock` pins; its `crate_file` rule gives a check a source file of a crate.
