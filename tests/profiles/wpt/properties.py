"""Lists the CSS properties the css crate supports, for the manifests' properties-outside-profile rule: its
longhands (crates/css/src/props.rt, PROPS), shorthands (crates/css/src/shorthand.rt, SHORTHANDS) and aliases
(props.rt, ALIASES).

    properties.py PROPS_RT SHORTHAND_RT OUT            writes the list to OUT
    properties.py --check PROPS_RT SHORTHAND_RT FILE   fails unless FILE is the list it would write
"""

import json
import re
import sys


def names(props_rt, shorthand_rt):
    with open(props_rt, encoding="utf-8") as f:
        props = f.read()
    with open(shorthand_rt, encoding="utf-8") as f:
        shorthands = f.read()
    longhands = re.findall(r'Prop \{ name: b"([a-z-]+)"', props)
    short = re.findall(r'Shorthand \{ name: b"([a-z-]+)"', shorthands)
    aliases_block = re.search(r"pub const ALIASES: \[\(&\[u8\], &\[u8\]\); \d+\] = \[(.*?)\];", props, re.S)
    if not longhands or not short or aliases_block is None:
        sys.exit("properties.py: the property tables were not found")
    aliases = re.findall(r'\(b"([a-z-]+)", b"[a-z-]+"\)', aliases_block.group(1))
    return {"longhands": sorted(set(longhands)), "shorthands": sorted(set(short)), "aliases": sorted(set(aliases))}


def main(argv):
    check = argv[:1] == ["--check"]
    args = argv[1:] if check else argv
    if len(args) != 3:
        sys.exit("usage: properties.py [--check] PROPS_RT SHORTHAND_RT OUT")
    text = json.dumps(names(args[0], args[1]), indent=1) + "\n"
    if check:
        with open(args[2], encoding="utf-8") as f:
            if f.read() != text:
                sys.exit("properties.py: %s is not the css crate's properties; regenerate it" % args[2])
        return
    with open(args[2], "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    main(sys.argv[1:])
