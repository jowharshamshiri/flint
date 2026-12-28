# supervisor

The supervisor process (docs/specification.md §4, §8): the launcher runs it as `libexec/flint-supervisor`.

Its proof limits the whole program to the system calls that `main` names. The page gate's runtime has a copy of it that takes the
origins of WPT's test server (`tests/page/BUILD.bazel`). It has no tests of its own: those of `tests/` run it.

rack builds and verifies it ([docs/rack.md](../../docs/rack.md)).
