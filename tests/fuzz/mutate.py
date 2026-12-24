"""Making inputs from inputs: bytes, words and grammars. Every choice comes from the `random.Random` that is given."""

import re

NUMBERS = [b"0", b"1", b"-1", b"2", b"16", b"63", b"64", b"127", b"128", b"255", b"256", b"1000", b"32767", b"32768", b"65535", b"65536",
           b"2147483647", b"2147483648", b"-2147483648", b"4294967295", b"4294967296", b"9007199254740991", b"9223372036854775807",
           b"18446744073709551615", b"18446744073709551616", b"1e9", b"1e308", b"1e-400", b"0.1", b"-0", b"99999999999999999999999999"]
BYTES = [0, 1, 9, 10, 13, 32, 34, 39, 47, 48, 60, 62, 92, 127, 128, 0xBF, 0xC0, 0xE2, 0xED, 0xEF, 0xF0, 0xF4, 0xFF]
UNITS = [b"\xef\xbb\xbf", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xe2\x80\xa8", b"\xf0\x9f\x98\x80", b"\xcc\x81" * 9, b"\xef\xbf\xbd", b"\0", b"\r\n", b"\xc2\xa0"]
WORD = re.compile(rb"[A-Za-z_$][\w$-]*|\d+(?:\.\d+)?|\s+|[\x80-\xff]+|.", re.DOTALL)
OPEN = {b"(": b")", b"[": b"]", b"{": b"}"}

LONGEST = 1 << 16


def some(rng, data):
    """A piece of `data`: most are short."""
    if not data:
        return b""
    length = min(len(data), 1 + int(rng.expovariate(1 / rng.choice((2, 16, 256)))))
    start = rng.randrange(len(data) - length + 1)
    return data[start:start + length]


def bytes_of(rng, data, other):
    """`data` with one change of its bytes."""
    data = bytearray(data)
    at = rng.randrange(len(data) + 1)
    way = rng.randrange(9)
    if way == 0 and data:
        data[at - 1] ^= 1 << rng.randrange(8)
    elif way == 1 and data:
        data[at - 1] = rng.choice(BYTES)
    elif way == 2:
        data[at:at] = bytes([rng.choice(BYTES)]) * rng.choice((1, 1, 2, 4))
    elif way == 3:
        del data[at:at + len(some(rng, data))]
    elif way == 4:
        data[at:at] = some(rng, data)
    elif way == 5:
        data[at:at] = some(rng, other)
    elif way == 6:
        width = rng.choice((1, 2, 4, 8))
        value = rng.choice((0, 1, -1, 0x7F, 0x80, 0x7FFF, 0x8000, 0x7FFFFFFF, 0x80000000, len(data), rng.getrandbits(8)))
        data[at:at + width] = (value & ((1 << 8 * width) - 1)).to_bytes(width, rng.choice(("big", "little")))
    elif way == 7:
        data[at:] = other[min(at, len(other)):] if rng.random() < 0.5 else other[rng.randrange(len(other) + 1):]
    else:
        data = data[:at]
    return bytes(data[:LONGEST])


def closed(words, start):
    """The end of what a bracket at `start` opens, or None."""
    want = [OPEN[words[start]]]
    for i in range(start + 1, min(len(words), start + 2000)):
        if words[i] in OPEN:
            want.append(OPEN[words[i]])
        elif words[i] == want[-1]:
            want.pop()
            if not want:
                return i + 1
    return None


def words_of(rng, data, other, special=()):
    """`data` with one change of its words: swapped, dropped, doubled, nested, taken from `other` or from `special`."""
    words = WORD.findall(data[:LONGEST])
    if not words:
        return bytes(some(rng, other)) or b"a"
    at = rng.randrange(len(words))
    way = rng.randrange(11)
    if way == 0:
        i = rng.randrange(len(words))
        words[at], words[i] = words[i], words[at]
    elif way == 1:
        del words[at:at + rng.choice((1, 1, 2, 5, 30))]
    elif way == 2:
        length = rng.choice((1, 3, 10, 40))
        words[at:at] = words[at:at + length] * rng.choice((1, 1, 2, 8))
    elif way in (3, 4):
        others = WORD.findall(other[:LONGEST]) or [b" "]
        i = rng.randrange(len(others))
        words[at:at + rng.randrange(3)] = others[i:i + rng.choice((1, 1, 3, 10, 40))]
    elif way in (5, 6) and special:
        words[at:at + rng.randrange(2)] = [rng.choice(special)]
    elif way == 7:
        numbers = [i for i, word in enumerate(words) if word[:1].isdigit()]
        words[rng.choice(numbers) if numbers else at] = rng.choice(NUMBERS)
    elif way == 8:
        words.insert(at, rng.choice(UNITS))
    else:
        brackets = [i for i, word in enumerate(words) if word in OPEN]
        if brackets:
            start = rng.choice(brackets)
            end = closed(words, start)
            if end is not None:
                group = words[start:end]
                if way == 9:
                    # The group within itself, which makes depth.
                    inner = start + 1 + rng.randrange(len(group) - 1)
                    words[inner:inner] = group * rng.choice((1, 1, 1, 6))
                else:
                    words[start:end] = []
    return b"".join(words)[:LONGEST]


def mixed(rng, data, other, special=()):
    """A few changes, most of them of words."""
    for _ in range(rng.choice((1, 1, 1, 2, 2, 4, 8))):
        if rng.random() < 0.75:
            data = words_of(rng, data, other, special)
        else:
            data = bytes_of(rng, data, other)
    return data


class Grammar:
    """Text from rules: a rule is a list of alternatives, each a string in which <name> is another rule's text. Past the depth given, each
    rule's first alternative is taken, which has to end."""

    PART = re.compile(r"<(\w+)>")

    def __init__(self, rules):
        self.rules = {name: [self.PART.split(alternative) for alternative in alternatives] for name, alternatives in rules.items()}
        for alternatives in self.rules.values():
            for parts in alternatives:
                for name in parts[1::2]:
                    if name not in self.rules:
                        raise ValueError("the grammar has no rule " + name)

    def make(self, rng, name, depth=12):
        out = []
        work = [(name, depth)]
        while work and len(out) < 4000:
            item = work.pop()
            if isinstance(item, str):
                out.append(item)
                continue
            rule, left = item
            alternatives = self.rules[rule]
            parts = alternatives[0] if left <= 0 else rng.choice(alternatives)
            for i in range(len(parts) - 1, -1, -1):
                work.append((parts[i], left - 1) if i % 2 else parts[i])
        return "".join(out).encode()
