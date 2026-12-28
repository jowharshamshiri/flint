# Using a rattle can

A rattle can is a Rattle library in a repository of its own, listed in the index github.com/rattlerack/cans. flint takes each one from
the registry that rack uses, and `rack.lock` says its version and its archive's SHA-256.

## Add a can to a crate

1. In the crate's folder, run `rack add NAME@VERSION`. For a can that only the crate's tests use, write it under `[test-dependencies]` of its
   `rack.toml` instead. Then run `rack lock`.
2. For each can that is new in `rack.lock`, add to `MODULE.bazel`, beside the others:

   ```python
   bazel_dep(name = "can.NAME", repo_name = "NAME")
   local_path_override(
       module_name = "can.NAME",
       path = ".flint/cans/NAME",
   )
   ```

3. Add its row to the inputs in `THIRD-PARTY-NOTICES.md`: ``| `NAME` | can | LICENCE |``.
4. Run `scripts/bootstrap.sh`, which links the can's folder for flint's Bazel.

Its code is then `NAME::...` in the crate. A program of `tests/` that Bazel builds takes the can as `@NAME//:NAME`.

If the crate proves limits of itself, as flint's do in `specs/Allows.antt`, the can has to state its own in a file of that name.
Without it, each call to the can leaves a goal `...-effects : DoesNoOther (...)` that nothing proves. The can's author adds the file.

For another version, run `rack update NAME@VERSION` in the crate's folder, and `scripts/bootstrap.sh`.

## What a build takes from a can

rack fetches a can's archive, checks it against `rack.lock`, and builds the can from source. It takes the results of the can's proofs that the
registry publishes, unless you run `rack verify` ([rack.md](rack.md)).

flint's Bazel, which builds the programs of `tests/`, takes the same archive: `scripts/bootstrap.sh` checks it against `rack.lock`'s SHA-256,
unpacks it in `FLINT_CACHE/cans`, and links it at `.flint/cans/NAME`. Each of flint's scripts that starts Bazel, `scripts/bazel` among them,
refuses to if a link is not that of `rack.lock`; `tests/deps/rack_cans_test.sh` shows what is refused.
