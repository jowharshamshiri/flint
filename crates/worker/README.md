# worker

The page worker process (docs/specification.md §4, §8.3): the launcher runs it isolated as `libexec/flint-worker`.

Its proof limits the whole program to the system calls that `main` names. It has no tests of its own: those of `tests/` run it.

rack builds and verifies it ([docs/rack.md](../../docs/rack.md)).
