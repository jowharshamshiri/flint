# memory_accounting

A compatibility probe: it touches 64 MiB, and reports in one frame its peak resident memory before and after.

It has no tests of its own: `//tests/probes:memory_accounting_test` runs the program that rack built, and checks its answer
([docs/probes.md](../../../docs/probes.md)). rack builds and verifies it ([docs/rack.md](../../../docs/rack.md)).
