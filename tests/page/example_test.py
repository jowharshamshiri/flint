"""The example that Flint ships, as its user runs it (docs/specification.md §10).

    example_test.py FLINT EXAMPLE

EXAMPLE is examples/greeting.py, beside its server, configuration and certificates. It takes port 8443 of loopback.
"""

import os
import struct
import subprocess
import sys
import tempfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, check, launcher_of  # noqa: E402


def whole(png):
    """Whether a PNG has every chunk, each with its checksum, and as many bytes of pixels as its size says."""
    at, data, size = 8, b"", None
    while at < len(png):
        length, kind = struct.unpack(">I4s", png[at:at + 8])
        body = png[at + 8:at + 8 + length]
        if struct.unpack(">I", png[at + 8 + length:at + 12 + length])[0] != zlib.crc32(kind + body):
            return False
        if kind == b"IHDR":
            size = struct.unpack(">IIBB", body[:10])
        data += body if kind == b"IDAT" else b""
        at += 12 + length
        if kind == b"IEND":
            width, height, depth, color = size
            channels = {2: 3, 6: 4}[color]
            return at == len(png) and depth == 8 and len(zlib.decompress(data)) == height * (1 + width * channels)
    return False


def main():
    launcher, example = launcher_of(sys.argv[1]), os.path.abspath(sys.argv[2])
    with tempfile.TemporaryDirectory() as folder:
        done = subprocess.run([sys.executable, example, launcher], cwd=folder, capture_output=True, text=True, timeout=60)
        check(done.returncode == 0 and done.stdout == "success: Hello, Ada, in result.png of 1280 x 720\n", "the example succeeds", (done.stdout, done.stderr))
        path = os.path.join(folder, "result.png")
        check(os.path.exists(path) and whole(open(path, "rb").read()), "its picture is a whole PNG")
        os.path.exists(path) and os.remove(path)
        done = subprocess.run([sys.executable, example, "/bin/false"], cwd=folder, capture_output=True, text=True, timeout=60)
        check(done.returncode == 1 and done.stdout.startswith("failure: ") and not os.path.exists(path), "without Flint it says that it failed", done.stdout)
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
