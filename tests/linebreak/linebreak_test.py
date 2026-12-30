"""flint_font::linebreak, which has UAX #14's rules from the can kink, whose own repository runs LineBreakTest.txt, by CSS Text 3's: its resolution
of CJ for `line-break: normal`, its breaks between Southeast Asian letters where no dictionary finds words (§5.1), its breaks beside
atomic inlines, and its `word-break` values, by the mixed-script example of §5.2.

    linebreak_test.py RUNNER

RUNNER is tests/linebreak's linebreak_cases.
"""

import struct
import subprocess
import sys
import time

# word-break, as the runner's mode byte carries it in bits 1 and 2, for every code point of a request.
NORMAL, BREAK_ALL, KEEP_ALL = 0, 1, 2


def ask(process, text, word_break=NORMAL):
    body = bytes([word_break << 1]) + b"".join(struct.pack(">I", c) for c in text)
    process.stdin.write(struct.pack(">I", len(body)) + body)
    process.stdin.flush()
    (length,) = struct.unpack(">I", process.stdout.read(4))
    return list(process.stdout.read(length))


def main():
    (runner,) = sys.argv[1:2]
    process = subprocess.Popen([runner], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    failures = 0

    # CSS Text 3, line-break: normal: a break before a small kana (CJ) is allowed, as before an ideograph; UAX #14
    # resolves CJ to NS, which forbids it.
    small = [0x3042, 0x3041]  # HIRAGANA LETTER A, SMALL A
    css = ask(process, small)
    if css != [0, 1]:
        failures += 1
        print(f"FAIL CJ: CSS normal gave {css}")
    else:
        print("ok   CJ breaks for CSS's line-break: normal")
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
        got = ask(process, text, mode)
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
        if ask(process, [0xFFFC, c, 0xFFFC]) != [0, 1, 1]:
            failures += 1
            print(f"FAIL no wrap opportunity between an atomic inline and U+{c:04X}")
    for c in (0x202F, 0x2007, 0x2011, 0x180E, 0x035C, 0x0F08, 0x2060, 0xFEFF, 0x200D):
        if ask(process, [0xFFFC, c, 0xFFFC]) != [0, 0, 0]:
            failures += 1
            print(f"FAIL a wrap opportunity between an atomic inline and U+{c:04X}")
    # A mark on the atomic inline stays with it, and the line may wrap after it.
    if ask(process, [0xFFFC, 0x0301, 0x61]) != [0, 0, 1]:
        failures += 1
        print("FAIL a mark does not stay with the atomic inline before it")
    # No line ends between an atomic inline and the line feed after it (UAX #14 LB6), which would leave an empty line.
    if ask(process, [0xFFFC, 0x0A, 0x61]) != [0, 0, 2]:
        failures += 1
        print("FAIL a wrap opportunity between an atomic inline and a line feed")
    # A line breaks between typographic letter units, and so not inside an extended grapheme cluster (§5.1, §5.2): Thai SARA AM belongs to
    # the consonant before, also past a tone mark, and a Devanagari conjunct is one unit.
    for text, mode, want in (([0x0E17, 0x0E33, 0x0E17], NORMAL, [0, 0, 1]), ([0x0E19, 0x0E49, 0x0E33], NORMAL, [0, 0, 0]),
                             ([0x0915, 0x094D, 0x0937, 0x0915], BREAK_ALL, [0, 0, 0, 1])):
        got = ask(process, text, mode)
        if got != want:
            failures += 1
            print(f"FAIL a break inside a cluster of {[f'{c:04X}' for c in text]}: got {got}, want {want}")
    # After a space a mark or a joiner stands alone (UAX #14 LB10), and a line may end there (LB18), though the two are one cluster. After a
    # letter it stays.
    for c in (0x200D, 0x0301):
        got = ask(process, [0x61, 0x20, c, 0x62]), ask(process, [0x61, c, 0x62])
        if got[0][2] != 1 or got[1][1] != 0:
            failures += 1
            print(f"FAIL a line does not end between a space and U+{c:04X}, or ends between a letter and it: got {got}")
    # Many regional indicators, of which each two are a flag: counting all before each took 8 s.
    start = time.monotonic()
    got = ask(process, [0x1F1E6] * 100000)
    took = time.monotonic() - start
    if got != [0] + [1 - i % 2 for i in range(1, 100000)] or took > 3:
        failures += 1
        print(f"FAIL 100,000 regional indicators took {took:.1f} s, or do not break into pairs")
    # A newline's break is mandatory.
    if ask(process, [0x61, 0x0A, 0x62]) != [0, 0, 2]:
        failures += 1
        print("FAIL a break after LF is not mandatory")
    process.stdin.close()
    if process.wait() != 0:
        failures += 1
        print("FAIL the runner did not end with 0")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
