"""Drives Flint through a page: fills in its form, waits for the answer and takes a picture (docs/specification.md §10).

    python3 greeting.py FLINT

FLINT is Flint's launcher, the file `flint` of its package. The page is fixture.py's, which this script starts and ends. The
picture is written to result.png in the current folder. The last line printed says whether all went well, and the exit status is
0 only if it did.
"""

import base64
import json
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


class Flint:
    """A session of Flint: one JSON object a line, a request and then its response."""

    def __init__(self, launcher, config):
        self.process = subprocess.Popen([launcher, "run", "--config", config], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.last = 0
        if self.read().get("event") != "ready":
            raise RuntimeError("Flint did not say that it is ready")

    def read(self):
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("Flint ended, with status %d" % self.process.wait())
        return json.loads(line)

    def ask(self, method, **params):
        self.last += 1
        request = {"id": str(self.last), "method": method, "params": params}
        self.process.stdin.write(json.dumps(request).encode("utf-8") + b"\n")
        self.process.stdin.flush()
        response = self.read()
        if response.get("id") != request["id"]:
            raise RuntimeError("%s got the response to another request" % method)
        if not response["ok"]:
            raise RuntimeError("%s failed: %s: %s" % (method, response["error"]["code"], response["error"]["message"]))
        return response["result"]

    def end(self):
        self.process.stdin.close()
        self.process.wait()


def greet(flint, address):
    flint.ask("navigate", url=address)
    field = flint.ask("query", selector="#name")["node"]
    if field is None:
        raise RuntimeError("the page has no #name")
    flint.ask("click", node=field)
    flint.ask("type", text="Ada")
    flint.ask("key", key="Enter")
    flint.ask("wait", selector="#result.ready", state="visible", timeoutMs=5000)
    value = flint.ask("evaluate", source="() => ({result: document.querySelector('#result').textContent})")["value"]
    if value != {"result": "Hello, Ada"}:
        raise RuntimeError("the page says %r" % (value,))
    shot = flint.ask("screenshot")
    png = base64.b64decode(shot["base64"], validate=True)
    if png[:8] != b"\x89PNG\r\n\x1a\n" or png[12:16] != b"IHDR":
        raise RuntimeError("the picture is not a PNG")
    width, height = struct.unpack(">II", png[16:24])
    if width <= 0 or height <= 0:
        raise RuntimeError("the picture is empty")
    with open("result.png", "wb") as out:
        out.write(png)
    flint.ask("close")
    return "%s, in result.png of %d x %d" % (value["result"], width, height)


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: greeting.py FLINT")
    fixture = subprocess.Popen([sys.executable, os.path.join(HERE, "fixture.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    flint = None
    try:
        address = fixture.stdout.readline().decode("ascii").strip()
        if not address:
            raise RuntimeError("the page's server did not start")
        flint = Flint(os.path.abspath(sys.argv[1]), os.path.join(HERE, "flint.json"))
        print("success: " + greet(flint, address))
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print("failure: %s" % error)
        return 1
    finally:
        if flint is not None:
            flint.end()
        fixture.stdin.close()
        fixture.wait()


if __name__ == "__main__":
    sys.exit(main())
