"""Compares Flint's rendering with the independent golden PNGs of tests/goldens (docs/specification.md §14, T04):
each page of PAGE_FOLDERS, rendered by the WPT runner at its golden's size, against NAME.png, which generate.py
drew from the case's expected rectangles.

    golden_test.py RUNNER CODEC FONT AHEM GOLDENS

RUNNER is tests/wpt_render:wpt_render_cases, and CODEC the codec and font helper it is given, with the folder of
FONT, a bundled font; AHEM is the snapshot's Ahem, which the runner installs from its root's fonts/Ahem.ttf;
GOLDENS is this folder. The runner's root is a temporary folder holding Ahem and the page folders.

§14's tolerances: a pixel whose golden 3×3 neighbourhood is one flat color (an interior) must match exactly; a
pixel on an edge may differ by at most 16 in each channel; and at most 2% of the pixels may differ. Since every
box of a flow page has a flat color of its own, an edge out of place by a pixel or more leaves an interior pixel
or a whole channel wrong, so these also hold each expected rectangle's geometry to within §14's ±1 CSS px.
"""

import os
import shutil
import struct
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import png  # noqa: E402

# The folders whose NAME.html pages the runner renders.
PAGE_FOLDERS = ("flow", "text")


def fail(message):
    sys.stderr.write("golden_test.py: " + message + "\n")
    sys.exit(2)


def compare(name, rgb, width, height, golden):
    """The §14 verdict of an RGB rendering against a golden PNG: None if it holds, else why not."""
    gw, gh, channels, rows = png.read(golden)
    if (gw, gh) != (width, height):
        return "%s: the golden is %dx%d, the rendering %dx%d" % (name, gw, gh, width, height)
    expected = [bytes(b for i, b in enumerate(r) if channels == 3 or i % 4 != 3) for r in rows]

    def at(x, y):
        x, y = min(max(x, 0), width - 1), min(max(y, 0), height - 1)
        return expected[y][x * 3:x * 3 + 3]

    differing, worst, interior = 0, (0, None), None
    for y in range(height):
        for x in range(width):
            ours = rgb[(y * width + x) * 3:(y * width + x) * 3 + 3]
            theirs = at(x, y)
            d = max(abs(ours[k] - theirs[k]) for k in range(3))
            if d == 0:
                continue
            differing += 1
            if d > worst[0]:
                worst = (d, (x, y, tuple(ours), tuple(theirs)))
            flat = all(at(x + i, y + j) == theirs for i in (-1, 0, 1) for j in (-1, 0, 1))
            if flat and interior is None:
                interior = (x, y, tuple(ours), tuple(theirs))
    if interior is not None:
        return "%s: the interior pixel (%d, %d) is %s, the golden's %s" % ((name,) + interior)
    if worst[0] > 16:
        return "%s: the edge pixel (%d, %d) is %s, the golden's %s: more than 16 apart in a channel" % (
            (name,) + worst[1])
    if differing * 50 > width * height:
        return "%s: %d of %d pixels differ (at most 2%%)" % (name, differing, width * height)
    return None


class Pages:
    """The WPT runner over a root folder, rendering its pages to RGB pixels."""

    def __init__(self, runner, codec, font, root):
        jobs_read, jobs_write = os.pipe()
        replies_read, replies_write = os.pipe()
        self.codec = subprocess.Popen([codec, os.path.dirname(font)], stdin=jobs_read, stdout=replies_write, env={})
        os.close(jobs_read)
        os.close(replies_write)

        def descriptors():
            # Through numbers above both, so that neither end is overwritten if it already is 3 or 4.
            os.dup2(jobs_write, 100)
            os.dup2(replies_read, 101)
            os.dup2(100, 3)
            os.dup2(101, 4)
            os.close(100)
            os.close(101)

        self.runner = subprocess.Popen([runner, root], stdin=subprocess.PIPE, stdout=subprocess.PIPE, pass_fds=(3, 4),
                                       preexec_fn=descriptors)
        os.close(jobs_write)
        os.close(replies_read)

    def render(self, path, width, height):
        """The RGB pixels of the page at `path` (from the root) in a width×height viewport."""
        data = path.encode("utf-8")
        body = b"\x01" + struct.pack(">II", width, height) + struct.pack(">I", len(data)) + data
        self.runner.stdin.write(struct.pack(">I", len(body)) + body)
        self.runner.stdin.flush()
        header = self.runner.stdout.read(4)
        if len(header) != 4:
            fail("the runner stopped (exit %s) rendering %s" % (self.runner.poll(), path))
        (length,) = struct.unpack(">I", header)
        reply = self.runner.stdout.read(length)
        if reply[:1] != b"\x01":
            fail("the runner could not render %s: %s" % (path, reply[1:].decode("utf-8", "replace")))
        return reply[1:]

    def close(self):
        self.runner.stdin.close()
        code = self.runner.wait()
        if code != 0:
            fail("the runner exited with %d" % code)
        helper = self.codec.wait()
        if helper != 0:
            fail("the codec helper exited with %d" % helper)


def main():
    if len(sys.argv) != 6:
        fail("usage: golden_test.py RUNNER CODEC FONT AHEM GOLDENS")
    runner, codec, font, ahem, goldens = sys.argv[1:]
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, "fonts"))
        shutil.copy(ahem, os.path.join(root, "fonts", "Ahem.ttf"))
        for folder in PAGE_FOLDERS:
            shutil.copytree(os.path.join(goldens, folder), os.path.join(root, folder))
        pages = Pages(runner, codec, font, root + "/")
        failures, count = render_all(pages, goldens)
        pages.close()
    for why in failures:
        print("FAIL " + why)
    print("%d of %d golden cases match" % (count - len(failures), count))
    sys.exit(1 if failures else 0)


def render_all(pages, goldens):
    """The failures among the pages of PAGE_FOLDERS, and how many there are."""
    failures, count = [], 0
    for folder in PAGE_FOLDERS:
        for entry in sorted(os.listdir(os.path.join(goldens, folder))):
            if not entry.endswith(".html"):
                continue
            count += 1
            name = folder + "/" + entry
            golden = os.path.join(goldens, folder, entry[:-5] + ".png")
            if not os.path.exists(golden):
                failures.append(name + ": it has no golden PNG")
                continue
            width, height, _, _ = png.read(golden)
            why = compare(name, pages.render("/" + name, width, height), width, height, golden)
            if why:
                failures.append(why)
    return failures, count


if __name__ == "__main__":
    main()
