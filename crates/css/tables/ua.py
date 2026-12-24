"""Writes crates/css/src/ua.rt, the style sheets of the HTML Standard's "Rendering" section, from deps.lock's
snapshot of the HTML Standard's source.

    ua.py source > crates/css/src/ua.rt

Every `<pre><code class="css">` block of the Rendering section (from its <h2> to the next) is taken in order,
classified by the sentence that introduces it (the last sentence of the text between the previous block, or the
last heading, and this block, when that sentence ends in a colon):

- "... as presentational hints:": HINTS, rules of the author presentational hint origin;
- "... quirks mode ...:": QUIRKS, user agent rules for documents in quirks mode;
- "... rendered as a drop-down box ...:" (without base appearance): DROP_DOWN, user agent rules for select elements
  rendered as a drop-down box;
- "... base appearance:": left out, since base appearance needs `appearance: base-select`, which the profile does
  not have;
- "When the document's character encoding is ISO-8859-8, ...:": left out, since documents are UTF-8 (§9 F03);
- the block for the shadow tree of `details` (it starts with `:host`): left out, as it matches nothing in a
  document;
- anything else: SHEET, the user agent style sheet.

The presentational hints marked "only if border is not equivalent to zero" (a CSS comment in the rule or after it
on its line) go to BORDERED instead: the cascade applies them, as presentational hints, only where the table's
border attribute is not equivalent to zero, which no selector can say. The hints that follow the first of them are
LATER_HINTS, as rules as specific as one another go by their order. Between the first of them and the second are
rules of tables alone and the second is of cells, so that it may come before those.

The spec's markup is removed from each block (HTML comments, then tags) and its character references are
decoded. //crates/css:ua_sheet_test runs this on the locked file and compares the output with the file in the tree.
"""

import html
import re
import sys

BLOCK = re.compile(r'<pre><code class="css">(.*?)</code></pre>', re.S)


def intro(section, previous_end, at):
    """The sentence that introduces the block at `at`: the last sentence of the text since the previous block or
    the last heading, if it ends in a colon; "" otherwise."""
    between = section[previous_end:at]
    h = max(between.rfind("<h3"), between.rfind("<h4"), between.rfind("<h5"))
    if h >= 0:
        between = between[between.find(">", h) + 1:]
        close = re.search(r"</h[345]>", between)
        if close:
            between = between[close.end():]
    words = " ".join(re.sub(r"<[^>]+>", "", between).split())
    # A reference to a standard (such as ENCODING) after the colon is markup of the spec, not text.
    words = re.sub(r"(: )[A-Z][A-Z0-9-]*$", ":", words)
    if not words.endswith(":"):
        return ""
    cut = max(words.rfind(". "), words.rfind(": ", 0, len(words) - 1))
    return words[cut + 2:] if cut >= 0 else words


def classify(sentence):
    if "ISO-8859-8" in sentence or "base appearance" in sentence:
        return None
    if "presentational" in sentence and "hints" in sentence:
        return "HINTS"
    if "quirks mode" in sentence:
        return "QUIRKS"
    if "drop-down box" in sentence:
        return "DROP_DOWN"
    return "SHEET"


MARKER = "only if border is not equivalent to zero"


def split_bordered(text):
    """The block's text before its first BORDERED rule, those rules, and the rest of its text."""
    kept = []
    later = []
    bordered = []
    i = 0
    while i < len(text):
        open_at = text.find("{", i)
        if open_at < 0:
            (later if bordered else kept).append(text[i:])
            break
        close_at = text.find("}", open_at)
        line_end = text.find("\n", close_at)
        if line_end < 0:
            line_end = len(text)
        # The rule runs from the end of the previous rule's line to the end of its own closing line.
        start = i
        rule = text[start:line_end + 1]
        if MARKER in rule:
            bordered.append(rule.strip("\n"))
        else:
            (later if bordered else kept).append(rule)
        i = line_end + 1
    return "".join(kept), bordered, "".join(later)


def literal(name, sheet):
    out = ["pub const %s: &[u8] = b\"\\" % name]
    line = ""
    # A line continuation skips the next line's leading whitespace, so leading spaces are written escaped.
    at_start = True
    for b in sheet.encode("utf-8"):
        if b == 0x0A:
            piece = "\\n"
        elif b == 0x22:
            piece = '\\"'
        elif b == 0x5C:
            piece = "\\\\"
        elif b == 0x20 and at_start:
            piece = "\\x20"
        elif 0x20 <= b < 0x7F:
            piece = chr(b)
        else:
            piece = "\\x%02x" % b
        line += piece
        at_start = b == 0x0A or (at_start and b == 0x20)
        if b == 0x0A:
            out.append(line + "\\")
            line = ""
    if line:
        out.append(line + "\\")
    out.append("\";")
    return out


def main(argv):
    if len(argv) != 1:
        sys.exit("usage: ua.py source")
    with open(argv[0], encoding="utf-8") as f:
        source = f.read()
    start = source.find('<h2 split-filename="rendering" id="rendering">')
    end = source.find("<h2", start + 1)
    if start < 0 or end < 0:
        sys.exit("ua.py: no Rendering section in %s" % argv[0])
    section = source[start:end]
    sheets = {"SHEET": [], "HINTS": [], "QUIRKS": [], "DROP_DOWN": [], "BORDERED": [], "LATER_HINTS": []}
    previous_end = 0
    for m in BLOCK.finditer(section):
        sentence = intro(section, previous_end, m.start())
        previous_end = m.end()
        text = re.sub(r"<!--.*?-->", "", m.group(1), flags=re.S)
        text = re.sub(r"<[^>]+>", "", text)
        text = html.unescape(text)
        if text.lstrip().startswith(":host"):
            continue
        if not text.lstrip().startswith("@namespace"):
            sys.exit("ua.py: a block does not start with @namespace: %r" % text[:40])
        kind = classify(sentence)
        if kind is None:
            continue
        if kind == "HINTS" and MARKER in text:
            text, bordered, later = split_bordered(text)
            namespace = '@namespace "http://www.w3.org/1999/xhtml";\n\n'
            sheets["BORDERED"].append(namespace + "\n".join(bordered))
            sheets["LATER_HINTS"].append(namespace + later.strip("\n"))
        elif kind == "HINTS" and sheets["LATER_HINTS"]:
            kind = "LATER_HINTS"
        sheets[kind].append(text.strip("\n"))
    counts = {k: len(v) for k, v in sheets.items()}
    if counts != {"SHEET": 18, "HINTS": 4, "QUIRKS": 5, "DROP_DOWN": 2, "BORDERED": 1, "LATER_HINTS": 3} or sheets["BORDERED"][0].count(MARKER) != 2:
        sys.exit("ua.py: unexpected blocks: %r" % counts)
    out = []
    out.append("// Derived from the WHATWG standards (BSD-3-Clause): licenses/whatwg.txt.")
    out.append("")
    out.append("//! The style sheets of the HTML Standard's \"Rendering\" section, generated by crates/css/tables/ua.py from")
    out.append("//! deps.lock's whatwg-html snapshot (source). Do not edit.")
    out.append("//!")
    out.append("//! SHEET is the user agent style sheet; QUIRKS applies with it in quirks mode; DROP_DOWN applies to select")
    out.append("//! elements rendered as a drop-down box; HINTS are presentational hints (the author presentational hint origin),")
    out.append("//! BORDERED those that apply where the table's border attribute is not equivalent to zero, and LATER_HINTS those after them.")
    for name in ["SHEET", "QUIRKS", "DROP_DOWN", "HINTS", "BORDERED", "LATER_HINTS"]:
        out.append("")
        out.extend(literal(name, "\n\n".join(sheets[name]) + "\n"))
    sys.stdout.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
