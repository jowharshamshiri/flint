"""font::linebreak against Unicode 18.0.0's LineBreakTest.txt (UAX #14's conformance test), CSS Text 3's
resolution of CJ for `line-break: normal`, its breaks between Southeast Asian letters where no dictionary finds
words (§5.1), and its `word-break` values, by the mixed-script example of §5.2.

    linebreak_test.py RUNNER LINE_BREAK_TEST

RUNNER is tests/linebreak's linebreak_cases. Every case of the test file must give exactly its breaks (÷) and
non-breaks (×) between its code points; the file's breaks are allowed and mandatory ones alike, and a mandatory one
must follow a hard line break.
"""

import struct
import subprocess
import sys

HARD = {0x0A, 0x0B, 0x0C, 0x0D, 0x85, 0x2028, 0x2029}


# word-break, as the runner's mode byte carries it in bits 1 and 2, for every code point of a request.
NORMAL, BREAK_ALL, KEEP_ALL = 0, 1, 2


def ask(process, text, cj_as_ns, word_break=NORMAL):
    body = bytes([(1 if cj_as_ns else 0) | word_break << 1]) + b"".join(struct.pack(">I", c) for c in text)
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
    # CSS Text 3 §5.2's example: where each word-break value allows a break in mixed-script text with spaces
    # between its words (each · of the specification's example; a break after a space comes before the next word).
    example = {
        NORMAL: "这·是·一·些·汉·字 ·and ·some ·Latin ·และ·ตัวอย่าง·การเขียน·ภาษาไทย ·በጽሑፍ፡·ማራዘሙን፡·አንዳንድ፡",
        BREAK_ALL: "这·是·一·些·汉·字 ·a·n·d ·s·o·m·e ·L·a·t·i·n ·แ·ล·ะ·ตั·ว·อ·ย่·า·ง·ก·า·ร·เ·ขี·ย·น·ภ·า·ษ·า·ไ·ท·ย "
                   "·በ·ጽ·ሑ·ፍ፡·ማ·ራ·ዘ·ሙ·ን፡·አ·ን·ዳ·ን·ድ፡",
        KEEP_ALL: "这是一些汉字 ·and ·some ·Latin ·และ·ตัวอย่าง·การเขียน·ภาษาไทย ·በጽሑፍ፡·ማራዘሙን፡·አንዳንድ፡",
    }
    def marks(marked):
        want, at = [0] * sum(c != "·" for c in marked), 0
        for c in marked:
            if c == "·":
                want[at] = 1
            else:
                at += 1
        return want

    letters = marks(example[BREAK_ALL])
    for mode, marked in example.items():
        text = [ord(c) for c in marked if c != "·"]
        want = marks(marked)
        got = ask(process, text, False, mode)
        # Thai has no spaces between its words, and with no dictionary a line may break between any two of its
        # letter units (§5.1), as with break-all: where the example breaks at words, those are its breaks.
        thai = {i for i, c in enumerate(text) if 0x0E00 <= c <= 0x0E7F}
        want = [letters[i] if i in thai and i - 1 in thai else w for i, w in enumerate(want)]
        if got != want:
            failures += 1
            print(f"FAIL word-break {mode}: got {got}\n     want {want}")
        else:
            print(f"ok   word-break {['normal', 'break-all', 'keep-all'][mode]}: CSS Text 3 §5.2's example")
    # CSS Text 3 §5.1: a soft wrap opportunity before and after an atomic inline (U+FFFC), even beside characters that
    # suppress one, U+00A0 among them, but none beside another character of class GL, WJ or ZWJ. UAX #14 has none
    # beside U+00A0.
    for c in (0xA0, 0x3A, 0x29, 0x201D, 0x20, 0x61, 0x5B57):
        if ask(process, [0xFFFC, c, 0xFFFC], False) != [0, 1, 1]:
            failures += 1
            print(f"FAIL no wrap opportunity between an atomic inline and U+{c:04X}")
    for c in (0x202F, 0x2007, 0x2011, 0x180E, 0x035C, 0x0F08, 0x2060, 0xFEFF, 0x200D):
        if ask(process, [0xFFFC, c, 0xFFFC], False) != [0, 0, 0]:
            failures += 1
            print(f"FAIL a wrap opportunity between an atomic inline and U+{c:04X}")
    if ask(process, [0xFFFC, 0xA0, 0xFFFC], True) != [0, 0, 0]:
        failures += 1
        print("FAIL UAX #14 broke between U+FFFC and U+00A0")
    # A mark on the atomic inline stays with it, and the line may wrap after it.
    if ask(process, [0xFFFC, 0x0301, 0x61], False) != [0, 0, 1]:
        failures += 1
        print("FAIL a mark does not stay with the atomic inline before it")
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
