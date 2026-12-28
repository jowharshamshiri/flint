# The crates that rack builds

[rack](https://rattlerack.com/docs) builds, tests and verifies the crates that `rack-workspace.toml` lists, each as a rattle can
with a `rack.toml` of its own. flint's Bazel takes them from the same folders for the crates and programs that use them.

## Work on one

In the crate's folder:

| To | Run |
|---|---|
| Check an edit | `rack check` |
| Build it, prove it and run its tests | `rack test` |
| Check every proof from scratch | `rack verify` |

At flint's root, `rack test --all` does so for every member. A crate that uses the member is then built as before, by its
own label: `scripts/bazel build //crates/css`.

After a change to a `rack.toml` or to `rack-workspace.toml`, run `rack lock`, and commit `rack.lock` with the `MODULE.bazel` and
`BUILD.bazel` that it writes in the crate. These two are never edited by hand.

## Give rack another crate

A crate can move once all that it uses, for its tests too, is Rattle's library, a published can or another member. For the crate NAME in `crates/FOLDER`:

1. Write `crates/FOLDER/rack.toml`, as `crates/wire` has it. NAME stays the crate's name in code. What only its tests use goes
   under `[test-dependencies]`.
2. Take what its `BUILD.bazel` says to the crate's README, and delete the file.
3. Add the folder to `rack-workspace.toml` and to the ignored folders of `REPO.bazel`, and run `rack lock`. A can that is new in
   `rack.lock` moves there from `deps.lock` ([cans.md](cans.md)).
4. In `MODULE.bazel`, name the crate beside the others:

   ```python
   bazel_dep(name = "can.NAME", repo_name = "NAME")
   local_path_override(
       module_name = "can.NAME",
       path = "crates/FOLDER",
   )
   ```

5. Write `@NAME//:NAME` wherever a `BUILD.bazel` or a `.bzl` file names the crate, and `@NAME` for its rows in
   [trust-register.md](trust-register.md).
6. Run `rack test` and `rack verify` in its folder, then `tests/deps/members_test.sh`, and build what uses the crate.

## The tables that a crate is made with

Some crates have a source file that a program makes from outside data. The programs are in `tables/`, a folder for each such crate, and
not in the crate, since rack takes nothing but Rattle and AnTT into a can. `scripts/bazel test //tables/...` checks that each file is what
its program makes from the data that `deps.lock` pins; its `crate_file` rule gives a check a source file of a crate.

`tests/deps/members_test.sh` holds the lists to one another. It also refuses a use of the crates below `crates/js` by any but
`crates/js` and `tests/fuzz`, since the `BUILD.bazel` that rack writes lets every crate use them.
