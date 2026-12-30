# isolated_child

A compatibility probe: started by `crates/flint/native/probe_launcher`, it reports in one frame what it sees of its own isolation.

It has no tests of its own: `//tests/probes:isolated_child_test` runs the program that rack built, and checks its answer
([docs/probes.md](../../../docs/probes.md)). rack builds and verifies it ([docs/rack.md](../../../docs/rack.md)).
