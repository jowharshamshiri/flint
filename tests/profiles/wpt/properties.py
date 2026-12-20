"""Lists the CSS properties, units and layout keywords the css crate supports, for the manifests'
properties-outside-profile and values-outside-profile rules: its longhands (crates/css/src/props.rt, PROPS),
shorthands (crates/css/src/shorthand.rt, SHORTHANDS), aliases (props.rt, ALIASES), units (crates/css/src/values.rt,
UNITS), and the keywords the grammars of `display`, of the grid track lists and of `justify-self` and `align-self`
parse (props.rt's `display`, crates/css/src/grammar.rt's track list and self-alignment functions, shorthand.rt's
`grid-template` and `grid`).

    properties.py PROPS_RT SHORTHAND_RT VALUES_RT GRAMMAR_RT OUT            writes the list to OUT
    properties.py --check PROPS_RT SHORTHAND_RT VALUES_RT GRAMMAR_RT FILE   fails unless FILE is the list it would write
"""

import json
import re
import sys


LITERAL = re.compile(r'b"([a-z][a-z0-9-]*)"')

# Where each property's keywords are parsed: (file, the line that starts the block) for each block, which ends at
# the first line closing it at the same indentation.
KEYWORD_BLOCKS = {
    "display": [("props", "fn display(")],
    "track-list": [("props", "        G::TrackList => {"), ("grammar", "fn track_breadth("), ("grammar", "pub fn track_size("),
                   ("grammar", "fn track_repeat("), ("grammar", "pub fn track_list(")],
    "track-sizes": [("grammar", "pub fn track_sizes("), ("grammar", "fn track_breadth("), ("grammar", "pub fn track_size(")],
    "grid-template": [("shorthand", "fn grid_template("), ("shorthand", "fn areas_form(")],
    "grid": [("shorthand", "fn grid("), ("shorthand", "fn auto_flow(")],
    "self-alignment": [("grammar", "pub fn item_alignment("), ("grammar", "fn positioned("), ("grammar", "fn baseline("),
                       ("grammar", "const SELF_POSITION:")],
}

# The keywords of each property: its own blocks' and those of the parts it is made of.
KEYWORD_PARTS = {
    "display": ["display"],
    "grid-template-columns": ["track-list"],
    "grid-template-rows": ["track-list"],
    "grid-template": ["grid-template", "track-list"],
    "grid": ["grid", "grid-template", "track-list", "track-sizes"],
    "justify-self": ["self-alignment"],
    "align-self": ["self-alignment"],
}


def block(text, start):
    """The text of the block that starts at the line `start`, up to the line that closes it; a line that ends its
    statement (a constant) is its own block."""
    at = text.find("\n" + start)
    if at < 0:
        sys.exit("properties.py: %r was not found" % start)
    line_end = text.find("\n", at + 1)
    if text[at:line_end].rstrip().endswith(";"):
        return text[at:line_end]
    indent = start[:len(start) - len(start.lstrip(" "))]
    end = text.find("\n" + indent + "}", at + 1)
    if end < 0:
        sys.exit("properties.py: the block of %r does not close" % start)
    return text[at:end]


def keywords(sources):
    """The keywords each property's grammar parses: the byte-string literals of the blocks that parse it."""
    found = {}
    for part, blocks in KEYWORD_BLOCKS.items():
        words = set()
        for file, start in blocks:
            words |= set(LITERAL.findall(block(sources[file], start)))
        found[part] = words
    return {prop: sorted(set().union(*(found[p] for p in parts))) for prop, parts in KEYWORD_PARTS.items()}


def names(props_rt, shorthand_rt, values_rt, grammar_rt):
    with open(props_rt, encoding="utf-8") as f:
        props = f.read()
    with open(shorthand_rt, encoding="utf-8") as f:
        shorthands = f.read()
    with open(values_rt, encoding="utf-8") as f:
        values = f.read()
    with open(grammar_rt, encoding="utf-8") as f:
        grammar = f.read()
    longhands = re.findall(r'Prop \{ name: b"([a-z-]+)"', props)
    short = re.findall(r'Shorthand \{ name: b"([a-z-]+)"', shorthands)
    aliases_block = re.search(r"pub const ALIASES: \[\(&\[u8\], &\[u8\]\); \d+\] = \[(.*?)\];", props, re.S)
    if not longhands or not short or aliases_block is None:
        sys.exit("properties.py: the property tables were not found")
    aliases = re.findall(r'\(b"([a-z-]+)", b"[a-z-]+"\)', aliases_block.group(1))
    units_block = re.search(r"const UNITS: \[\(&\[u8\], Unit\); \d+\] = \[(.*?)\];", values, re.S)
    if units_block is None:
        sys.exit("properties.py: the unit table was not found")
    units = re.findall(r'\(b"([a-z]+)", Unit::', units_block.group(1))
    return {"longhands": sorted(set(longhands)), "shorthands": sorted(set(short)), "aliases": sorted(set(aliases)),
            "units": sorted(set(units)),
            "keywords": keywords({"props": props, "shorthand": shorthands, "grammar": grammar})}


def main(argv):
    check = argv[:1] == ["--check"]
    args = argv[1:] if check else argv
    if len(args) != 5:
        sys.exit("usage: properties.py [--check] PROPS_RT SHORTHAND_RT VALUES_RT GRAMMAR_RT OUT")
    text = json.dumps(names(args[0], args[1], args[2], args[3]), indent=1) + "\n"
    if check:
        with open(args[4], encoding="utf-8") as f:
            if f.read() != text:
                sys.exit("properties.py: %s is not the css crate's properties, units and keywords; regenerate it" % args[4])
        return
    with open(args[4], "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    main(sys.argv[1:])
