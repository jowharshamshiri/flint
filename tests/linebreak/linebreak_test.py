"""font::linebreak against Unicode 18.0.0's LineBreakTest.txt (UAX #14's conformance test), and CSS Text 3's
resolution of CJ for `line-break: normal`.

    linebreak_test.py RUNNER LINE_BREAK_TEST

RUNNER is tests/linebreak's linebreak_cases. Every case of the test file must give exactly its breaks (÷) and
non-breaks (×) between its code points; the file's breaks are allowed and mandatory ones alike, and a mandatory one
must follow a hard line break.
"""

import struct
import subprocess
import sys

HARD = {0x0A, 0x0B, 0x0C, 0x0D, 0x85, 0x2028, 0x2029}


def ask(process, text, cj_as_ns):
    body = bytes([1 if cj_as_ns else 0]) + b"".join(struct.pack(">I", c) for c in text)
    process.stdin.write(struct.pack(">I", len(body)) + body)
    process.stdin.flush()
    (length,) = struct.unpack(">I", process.stdout.read(4))
    return list(process.stdout.read(length))


def main():
    runner, cases = sys.argv[1:3]
    process = subprocess.Popen([runner], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    failures, total = 0, 0
    with open(cases, encoding="utf-8") as source:
        for line in source:
            data = line.split("#", 1)[0].strip()
            if not data:
                continue
            total += 1
            text, marks = [], []
            for token in data.split()[1:]:
                if token in ("×", "÷"):
                    marks.append(token)
                else:
                    text.append(int(token, 16))
            want = [0] + [1 if mark == "÷" else 0 for mark in marks[:-1]]
            got = ask(process, text, True)
            seen = [0 if g == 0 else 1 for g in got]
            mandatory_ok = all(g != 2 or (i > 0 and text[i - 1] in HARD) for i, g in enumerate(got))
            if seen != want or not mandatory_ok:
                failures += 1
                if failures <= 20:
                    print(f"FAIL {line.strip()[:200]}\n     got {got}")
    print(f"{total - failures} of {total} LineBreakTest.txt cases pass")

    # CSS Text 3, line-break: normal: a break before a small kana (CJ) is allowed, as before an ideograph; UAX #14
    # resolves CJ to NS, which forbids it.
    small = [0x3042, 0x3041]  # HIRAGANA LETTER A, SMALL A
    css = ask(process, small, False)
    uax = ask(process, small, True)
    if css != [0, 1] or uax != [0, 0]:
        failures += 1
        print(f"FAIL CJ: CSS normal gave {css}, UAX #14 gave {uax}")
    else:
        print("ok   CJ breaks for CSS's line-break: normal, not for UAX #14")
    # A newline's break is mandatory.
    if ask(process, [0x61, 0x0A, 0x62], False) != [0, 0, 2]:
        failures += 1
        print("FAIL a break after LF is not mandatory")
    process.stdin.close()
    if process.wait() != 0:
        failures += 1
        print("FAIL the runner did not end with 0")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
