"""Persian, Arabic and Hebrew as a page, its fields and its canvas draw them in the bundled faces, through `flint run` (docs/specification.md F10 to F12).

    letters_test.py FLINT

letters.html is the page, and letters.png its picture, which was looked at: each letter in its joined form, each line in its order. With
LETTERS_OUT, a folder, the picture that flint draws now is written there, to be looked at where the page or a face changes. FLINT is the
launcher of a flint_runtime folder.
"""

import base64
import http.server
import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402
from images_test import pixels  # noqa: E402

with open(os.path.join(HERE, "letters.html"), "rb") as file:
    PAGE = file.read()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def differing(a, b):
    """The box around the pixels that differ: left, top, right and bottom; None without one, and the sizes where those differ."""
    if len(a) != len(b) or len(a[0]) != len(b[0]):
        return [(len(rows[0]) // 4, len(rows)) for rows in (a, b)]
    found = [(x, y) for y, (one, other) in enumerate(zip(a, b)) if one != other for x in range(len(one) // 4) if one[4 * x:4 * x + 4] != other[4 * x:4 * x + 4]]
    return (min(x for x, _ in found), min(y for _, y in found), max(x for x, _ in found) + 1, max(y for _, y in found) + 1) if found else None


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher_of(sys.argv[1]), [origin], folder, 30000, {"viewport": {"width": 800, "height": 600}})
        flint.ask("navigate", url=origin + "/")
        shot = base64.b64decode(flint.ask("screenshot")["base64"])
        if os.environ.get("LETTERS_OUT"):
            with open(os.path.join(os.environ["LETTERS_OUT"], "letters.png"), "wb") as out:
                out.write(shot)
        first = pixels(shot)
        with open(os.path.join(HERE, "letters.png"), "rb") as known:
            found = differing(first, pixels(known.read()))
        check(found is None, "the page is drawn as in the picture that was looked at", found)

        # A field is as high without a letter of a taller face as with them, and what is typed into it is drawn as what it began with.
        height = "() => ['sans', 'serif'].map(id => document.getElementById(id).getBoundingClientRect().height)"
        filled = flint.ask("evaluate", source=height)["value"]
        typed = flint.ask("evaluate", source="() => ['sans', 'serif'].map(id => { const e = document.getElementById(id), was = e.value; e.value = ''; return was; })")["value"]
        check(differing(first, pixels(base64.b64decode(flint.ask("screenshot")["base64"]))) is not None, "a field without its text is drawn otherwise")
        empty = flint.ask("evaluate", source=height)["value"]
        for name, text in zip(["sans", "serif"], typed):
            flint.ask("evaluate", source="id => document.getElementById(id).focus()", args=[name])
            check(flint.ask("type", text=text) == {}, f"the {name} field takes the text")
        check(flint.ask("evaluate", source="() => ['sans', 'serif'].map(id => document.getElementById(id).value)")["value"] == typed, "a field has the text as it was typed")
        latin = flint.ask("evaluate", source="() => { const e = document.getElementById('sans'), was = e.value; e.value = 'Flint'; const high = e.getBoundingClientRect().height; e.value = was; return high; }")["value"]
        check(filled == empty == flint.ask("evaluate", source=height)["value"] and latin == filled[0], "a field is as high whatever is in it", (filled, empty, latin))
        flint.ask("evaluate", source="() => document.activeElement.blur()")
        found = differing(first, pixels(base64.b64decode(flint.ask("screenshot")["base64"])))
        check(found is None, "what is typed is drawn as what a field began with", found)
        check(flint.close() == 0, "flint ends well")
    print("FAIL: " + "; ".join(FAILURES) if FAILURES else "PASS")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
