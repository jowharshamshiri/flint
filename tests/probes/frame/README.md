# frame

The frames of internal messages (docs/specification.md §8.3), with which the compatibility probes answer: the header, the JSON body as it is
built, and `write_all` and `Body::send`, which write to standard output. They are for programs of `tests/` alone; flint's own frames are
`flint_wire`'s.

## Proof

The crate is `#![never_panics]`. What it writes keeps the claim of the program that uses it: each system call is one that the program names,
or a write to standard output. `specs/Allows.antt` limits each module. It has no tests of its own: those of the probes run it.

rack builds and verifies it ([docs/rack.md](../../../docs/rack.md)).
