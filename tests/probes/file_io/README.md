# file_io

A compatibility probe: it writes 1 MiB to a new file, reads it back and removes the file, and reports what it saw in one frame.

It has no tests of its own: `//tests/probes:file_io_test` runs the program that rack built, and checks its answer
([docs/probes.md](../../../docs/probes.md)). rack builds and verifies it ([docs/rack.md](../../../docs/rack.md)).
