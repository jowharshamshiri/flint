# Using a rattle can

A rattle can is a Rattle library in a repository of its own, listed in the index github.com/rattlerack/cans. flint pins each
one it uses by its commit in `deps.lock`, and builds it from source with flint's own Rattle, proofs included.

## Add a can

This adds the can NAME to one of flint's crates.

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

## Move to another version

Change `version`, `released`, `sha256`, `commit` and `tree` in the entry, and run `scripts/bootstrap.sh`. The build refuses a can
whose `rack.toml` has another name or version than its entry; `tests/deps/cans_test.sh` shows what is refused.

## What a build takes from a can

`bazel/locked.bzl` makes the Bazel repository `@NAME` from the snapshot. It holds what rack puts in a can: `src/`, `specs/`,
`proofs/`, `lemmas/`, `rack.toml`, `BUILD.bazel`, `README.md`, `LICENSE` and `NOTICE`. The `BUILD.bazel` is the can's own, unchanged: its
`@rattle` is the toolchain that flint pins, and its `@OTHER` the can that `deps.lock` pins under that name.
