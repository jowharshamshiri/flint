# Using a rattle can

A rattle can is a Rattle library in a repository of its own, listed in the index github.com/rattlerack/cans. flint pins each
one it uses, and builds it from source with flint's own Rattle, proofs included. One file says a can's version:

- `rack.lock`, if a [crate that rack builds](rack.md) uses it, or another can does that such a crate uses;
- `deps.lock`, by its commit, if not.

## Add a can to a crate that rack builds

1. In the crate's folder, run `rack add NAME@VERSION`, then `rack lock`.
2. For each can that is new in `rack.lock`: if `deps.lock` has it, take its entry out there, and its name out of
   `use_repo(locked, ...)` in `MODULE.bazel`. Then add to `MODULE.bazel`, beside the others:

   ```python
   bazel_dep(name = "can.NAME", repo_name = "NAME")
   local_path_override(
       module_name = "can.NAME",
       path = ".flint/cans/NAME",
   )
   ```

3. Give it a row in `THIRD-PARTY-NOTICES.md`, as below.
4. Run `scripts/bootstrap.sh`, which links the can's folder. flint's other crates take the can as `@NAME//:NAME` too.

For another version, run `rack update NAME@VERSION` in the crate's folder, and `scripts/bootstrap.sh`.

## Add a can to another crate

This adds the can NAME, which `rack.lock` does not have, to one of flint's crates that Bazel alone builds.

1. Read the version and the commit from `cans/NAME.toml` in the index. Each can that NAME needs, under `[dependencies]` in
   its `rack.toml`, gets steps 2 to 4 as well.

2. Find the commit's tree, and the SHA-256 of its snapshot:

   ```sh
   git clone https://github.com/OWNER/NAME /tmp/NAME
   git -C /tmp/NAME rev-parse 'COMMIT^{tree}'
   git -C /tmp/NAME archive --format=tar --mtime='1970-01-01 00:00:00 +0000' --prefix=NAME/ TREE | sha256sum
   ```

   The second command prints TREE. The third needs Git 2.42 or later.

3. Add an entry to `deps.lock`, after the others of kind `can`:

   ```json
   {
     "name": "NAME",
     "kind": "can",
     "origin": "chosen",
     "version": "VERSION",
     "released": "YYYY-MM-DD",
     "url": "https://github.com/OWNER/NAME.git",
     "sha256": "SHA256",
     "license": "LICENCE",
     "build_flags": [],
     "role": "What flint uses it for.",
     "repository": "https://github.com/OWNER/NAME.git",
     "commit": "COMMIT",
     "tree": "TREE"
   }
   ```

4. Add its row to the inputs in `THIRD-PARTY-NOTICES.md`: ``| `NAME` | can | LICENCE |``.

5. In `MODULE.bazel`, add `"NAME"` to `use_repo(locked, ...)`. A can that only another can needs does without.

6. Add `"@NAME//:NAME"` to the `deps` of the crate that uses it. Its code is then `NAME::...` in that crate.

7. Run `scripts/bootstrap.sh`, which acquires the can, and build the crate.

If the crate proves limits of itself, as flint's do in `specs/Allows.antt`, the can has to state its own in a file of that name.
Without it, each call to the can leaves a goal `...-effects : DoesNoOther (...)` that nothing proves. The can's author adds the file.

## Move a can of deps.lock to another version

Change `version`, `released`, `sha256`, `commit` and `tree` in the entry, and run `scripts/bootstrap.sh`. The build refuses a can
whose `rack.toml` has another name or version than its entry; `tests/deps/cans_test.sh` shows what is refused.

## What a build takes from a can

Of a can of `deps.lock`, `bazel/locked.bzl` makes the Bazel repository `@NAME` from the snapshot. It holds what rack puts in a can: `src/`, `specs/`,
`proofs/`, `lemmas/`, `rack.toml`, `BUILD.bazel`, `README.md`, `LICENSE` and `NOTICE`. The `BUILD.bazel` is the can's own, unchanged: its
`@rattle` is the toolchain that flint pins, and its `@OTHER` the can that `deps.lock` or
`rack.lock` pins under that name.

A can of `rack.lock` is the archive that rack fetched for its own builds. `scripts/bootstrap.sh` checks it against `rack.lock`'s
SHA-256, unpacks it in `FLINT_CACHE/cans`, and links it at `.flint/cans/NAME`. Each of flint's scripts that starts Bazel, `scripts/bazel` among them, refuses to if
a link is not that of `rack.lock`, or if `deps.lock` has the can too; `tests/deps/rack_cans_test.sh` shows what is refused.
