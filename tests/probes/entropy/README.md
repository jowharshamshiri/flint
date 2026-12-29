# entropy

A compatibility probe: it reads two blocks of 32 bytes from the kernel's entropy, and reports them in one frame.

It has no tests of its own: `//tests/probes:entropy_test` runs the program that rack built, and checks its answer
([docs/probes.md](../../../docs/probes.md)). rack builds and verifies it ([docs/rack.md](../../../docs/rack.md)).
