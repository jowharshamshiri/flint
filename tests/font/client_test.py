"""font::helper::Helper against the codec helper (docs/specification.md F10, F11): face selection, metrics, shaping,
glyph coverage, bidi levels and line breaks as layout gets them, in layout units (1/64 px, y down).

    client_test.py CLIENT CODEC FONT AHEM

CLIENT is tests/font's font_client; CODEC the codec helper, started with the folder of FONT (one of the bundled
fonts); AHEM is WPT's Ahem.ttf. The expectations are Ahem's design (every glyph a square of 1 em, 0.8 em above the
baseline, the space blank), CSS Fonts 4's matching, UAX #9 and UAX #14, not what the libraries happen to give.
"""

import os
import subprocess
import sys

FAILURES = []


def check(condition, what):
    print(("ok   " if condition else "FAIL ") + what)
    if not condition:
        FAILURES.append(what)


def main():
    client, codec, font, ahem = sys.argv[1:5]
    jobs_read, jobs_write = os.pipe()
    replies_read, replies_write = os.pipe()
    helper = subprocess.Popen([codec, os.path.dirname(os.path.abspath(font))], stdin=jobs_read,
                              stdout=replies_write, env={})
    os.close(jobs_read)
    os.close(replies_write)

    def descriptors():
        os.dup2(jobs_write, 100)
        os.dup2(replies_read, 101)
        os.dup2(100, 3)
        os.dup2(101, 4)
        os.close(100)
        os.close(101)

    run = subprocess.run([client, ahem], stdout=subprocess.PIPE, pass_fds=(3, 4), preexec_fn=descriptors)
    os.close(jobs_write)
    os.close(replies_read)
    check(run.returncode == 0, "the client ends with 0")
    check(helper.wait(timeout=10) == 0, "the helper ends with 0 when the client is done")
    got = {}
    for line in run.stdout.decode().splitlines():
        name, *values = line.split()
        got[name] = [int(v) if v.lstrip("-").isdigit() else v for v in values]
    print(run.stdout.decode())

    check(got.get("added") == [10], "Ahem is the first face after the 10 bundled ones")
    check(got.get("select-ahem") == [10], "a family that has the character is selected")
    check(got.get("select-hebrew") == [10], "with no face that has U+05D0, the first family's face")
    check(got.get("select-sans-bold-italic") == [3], "sans-serif at 700 italic is Noto Sans Bold Italic")
    check(got.get("ranged-faces") == [11, 12], "two faces of one family, each with its unicode-range")
    check(got.get("select-ranged") == [11, 12, 4],
          "a composite family gives A and B from the face whose range holds each, C from the next family (serif)")
    check(got.get("huge") == [419430, 104858, 1, 524288],
          "Ahem at 8192px, past the helper's 4096px: ascent 0.8em, descent 0.2em, advance 1em, and the helper lives")
    m = got.get("metrics", [])
    check(m[:7] == [819, 205, 0, 819, 819, 1024, 1024],
          "Ahem at 16px: ascent 12.8px, descent 3.2px, no gap, x-height and cap height 0.8em, '0' and ' ' 1em")
    check(len(m) == 9 and m[7] > 0 and m[8] > 0, "an underline below the baseline, of some thickness")
    check(got.get("shape-ltr") == [0, 1024, 0, 0, 1, 1024, 0, 0, 2, 1024, 0, 0], "one 1em glyph a code point")
    check(got.get("shape-rtl") == [2, 1, 0], "right to left, in visual order")
    g = got.get("glyph", [])
    check(g[:4] == [16, 17, 0, -13], "X's mask: 16x17 px, its top 13px above the pen")
    if g[:2] == [16, 17]:
        rows = [g[4 + r * 16:4 + (r + 1) * 16] for r in range(17)]
        check(all(abs(v - 204) <= 1 for v in rows[0]) and all(v == 255 for r in rows[1:16] for v in r) and
              all(abs(v - 51) <= 1 for v in rows[16]), "X's coverage: 0.8, then full, then 0.2")
    check("space-none" in got, "the space has no mask")
    k = got.get("kerning", [])
    check(len(k) == 5 and k[0] < k[4] and k[2] == k[4],
          "Noto Sans kerns AV, and A keeps its own advance with the kern feature off")
    check(got.get("levels") == [0, 0, 0, 1, 1], "an LTR paragraph is level 0: Latin 0 and Hebrew 1 in it")
    check(got.get("levels-auto") == [1, 1, 1, 2],
          "a paragraph whose first strong character is Hebrew is RTL: Hebrew and the space 1, Latin 2")
    check(got.get("breaks") == [0, 0, 1, 0, 2], "a break after a space, none before LF, a mandatory one after it")
    check("no-failure" in got, "the helper did not fail")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
