# flint_wire

JSON, framing, value schemas and error enums of the external and internal protocols (docs/specification.md §7, §8; `schemas/`).

Its module `pipe` is where a process waits for another, and has a limit of its own ([docs/trust-register.md](../../docs/trust-register.md)).
Its property tests make their inputs from a seed, with the member `seeded_random`.

rack builds, tests and verifies it ([docs/rack.md](../../docs/rack.md)).
