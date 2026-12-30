# seeded_random

Numbers from a seed, which the crates' property tests make their inputs of (docs/specification.md T08): the same numbers for the same
seed, on every machine. They are for tests alone, and no secret may come of them. The generator is SplitMix64.

## Proof

The crate is `#![total]`, and `specs/Allows.antt` limits it to computing. It has no tests of its own: the property tests of the crates
that use it run it.

rack builds and verifies it ([docs/rack.md](../../../docs/rack.md)).
