# monotonic_clock

A compatibility probe: it reads the monotonic clock before and after a sleep of 50 ms, and reports both in one frame.

It has no tests of its own: `//tests/probes:monotonic_clock_test` runs the program that rack built, and checks its answer
([docs/probes.md](../../../docs/probes.md)). rack builds and verifies it ([docs/rack.md](../../../docs/rack.md)).
