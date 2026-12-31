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
| Check every proof from scratch | `rack verify` |

For every crate, at flint's root:

```sh
rack test --all
```

`rack build --all` proves and builds the same crates without their tests. rack stops at the first build that fails, with the crate's name and
those that it did not get to; the crates of the builds before it stay built.

After a change to a `rack.toml` or to `rack-workspace.toml`, run `rack lock`, and commit `rack.lock` with the `MODULE.bazel` and
`BUILD.bazel` that it writes in the crate. These two are never edited by hand.

## The large crates

`crates/css`, `crates/layout`, `crates/font`, `crates/paint`, `crates/js/compiler`, `crates/js`, `crates/webapi` and `crates/flint` have `large = true` in their
`rack.toml`. It changes nothing of what is proved, but rack then proves the crate

- in a build of its own, after the crates that it uses, whose results it takes. rack gives a build at most 16 GiB of scratch, and all crates
  together do not fit there;
- with 4 threads for its theorem in place of 12, and no other theorem beside it: with 12 it runs out of memory.

So `rack build --all` proves the other crates in its first build, and then the large ones, one build after another. From no kept result, on 2 processors, with
`crates/js/compiler` in the first build, and `crates/paint` and `crates/font` together in one:

| Build | Time | Memory, with the scratch | Scratch |
|---|---|---|---|
| The crates that use no large one, and the probes | 24 min | 9.9 GiB | 7.2 GiB |
| `crates/js` | 16 min | 13.9 GiB | 6.9 GiB |
| `crates/css` | 11 min | 12.2 GiB | 6.7 GiB |
| `crates/layout` | 17 min | 13.5 GiB | 7.3 GiB |
| `crates/paint` and `crates/font` | 13 min | 16.7 GiB | 7.0 GiB |
| `crates/webapi` | 35 min | 21.9 GiB | 12.6 GiB |
| `crates/flint/src/bin/flint_worker` | 11 min | 16.1 GiB | 8.0 GiB |

`rack test --all` takes the most for `crates/webapi` too, whose tests are proved with it: 26.0 GiB of memory, 13.7 GiB of it scratch. When a build fills its
scratch, rack says so, and names the crate that takes the most. A crate that alone takes too much has to be split, or its tests.

`rack verify` makes the same builds. It takes no published result, so it proves the cans that they use too, and needs more than the table says; how much has
not been measured. With `--proof-files DIR` it leaves in DIR what AnTT checked at each step, for a recheck ([probes.md](probes.md#recheck-a-program)). It then
makes one build more, the first, which proves Rattle's logic and library and has 22 GiB of scratch.

## Add a crate

What it uses is Rattle's library, a published can or another member. For the crate NAME in `crates/FOLDER`:

1. Write `crates/FOLDER/rack.toml`, as `crates/wire` has it, with what only its tests use under `[test-dependencies]`, and a README. All of
   RattleRack has one list of names, so the name of a library that only flint uses begins with `flint_`; a library of general use has a
   plain name that the registry does not have yet. Then run `scripts/crate-notices.sh`, which
   writes its `LICENSE`; if `THIRD-PARTY-NOTICES.md` lists files of it, also a `NOTICE`, a `LICENSE-ID` for each further licence, and
   `license` in its `rack.toml`, which names them all.
2. Add the folder to `rack-workspace.toml` and to the ignored folders of `REPO.bazel`, and run `rack lock`. For a can that is new in
   `rack.lock`, see [cans.md](cans.md).
3. If a `BUILD.bazel` of `tests/` uses the crate, by itself or through another, name it in `MODULE.bazel` beside the others:

   ```python
   bazel_dep(name = "can.NAME", repo_name = "NAME")
   local_path_override(
       module_name = "can.NAME",
       path = "crates/FOLDER",
   )
   ```

   A `BUILD.bazel` then names it `@NAME//:NAME`, and so do its rows in [trust-register.md](trust-register.md), as `@NAME`.
4. Run `rack test` and `rack verify` in its folder, then `tests/deps/members_test.sh`, and build what uses the crate.

`tests/deps/members_test.sh` holds the lists to one another. It also refuses a use of the crates below `crates/js` by any but
`crates/js` and `tests/fuzz`, since the `BUILD.bazel` that rack writes lets every crate use them.

## The programs that rack builds

The supervisor and the worker of flint's runtime, and the compatibility probes, are the executables that rack builds: each proved as a whole and
optimised (`o3`). The supervisor and the worker are the programs of one package, `crates/flint`, in its `src/bin/`; each has specifications and proofs of its
own, and takes in only the crates that its own files name.

The package's `build.rt` builds the native programs too, for `rack install --path crates/flint`, and rack runs it before it builds or checks a program of the package.
The first time that downloads 200 MB and takes minutes; after that it runs only when `native/`, `resources/` or itself has changed. After a change to a crate, before you build or test a runtime or run the probes' tests:

```sh
scripts/programs.sh
```

It has rack build each program of the members of kind `bin`, which proves what has changed, and puts them in `.flint/programs`, where flint's Bazel takes them as
`@programs//:NAME`. Bazel refuses them once a source of a crate, or `rack.lock`, is another than they were built from; `tests/deps/programs_test.sh` shows that.

## The tables that a crate is made with

Some crates have a source file that a program makes from outside data. The programs are in `tables/`, a folder for each such crate, and
not in the crate, since rack takes nothing but Rattle and AnTT into a can. `scripts/bazel test //tables/...` checks that each file is what
its program makes from the data that `deps.lock` pins; its `crate_file` rule gives a check a source file of a crate.
