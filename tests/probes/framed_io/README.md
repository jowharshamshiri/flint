# framed_io

A compatibility probe: it echoes each frame of its standard input, and refuses one that is too long or cut short.

It has no tests of its own: `//tests/probes:framed_io_test` runs the program that rack built, and checks its answer
([docs/probes.md](../../../docs/probes.md)). rack builds and verifies it ([docs/rack.md](../../../docs/rack.md)).
