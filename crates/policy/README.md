# flint_policy

URL and origin validation, and the permission model (docs/specification.md §6, §12 S02): what a page, a frame or a request may do.

The crate is `#![total]`, and `specs/Allows.antt` limits it to allocating. Its property tests make their inputs from a seed, with the
member `seeded_random`.

rack builds, tests and verifies it ([docs/rack.md](../../docs/rack.md)).
