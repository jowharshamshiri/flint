"""Writes crates/flint/resources/intl.dat, what flint has of time zones and languages, from deps.lock's Time Zone Database and CLDR.

    generate.py languages.txt ZONES cldr-json.zip > crates/flint/resources/intl.dat

ZONES is the folder that zones.sh makes. //tables/intl:intl_data_test makes the file anew and compares it with the one in the tree.

The file has records, each with a name; crates/wire/src/records.rt reads it. Every number has 4 bytes, the lowest first:

    FLINTDAT
    the file's size
    the size of its first part, which ends after the record `locales`
    where the index begins: after a line on where the data is from
    how many records there are
    the index: for each, in the order of the names' bytes: a byte for the name's length, the name, the record's place and its size
    the records

| Record | What it has |
|---|---|
| `locales` | the locales that a session may have, a line each, sorted: a language of languages.txt and a region that CLDR has for it |
| `zone/NAME` | a time zone by a name of the Time Zone Database, compiled (RFC 9636) |
"""

import json
import os
import struct
import sys
import zipfile

MAGIC = b"FLINTDAT"
NOTICE = b"\nDerived from Unicode CLDR (Unicode-3.0): licenses/unicode.txt. The time zones are of IANA's Time Zone Database, in the public domain.\n"


def locales(languages, archive):
    """LANGUAGE-REGION for each locale of CLDR that has a region, whatever script or variant it names beside it."""
    with zipfile.ZipFile(archive) as cldr:
        available = json.loads(cldr.read("cldr-core/availableLocales.json"))["availableLocales"]["full"]
        default = json.loads(cldr.read("cldr-core/defaultContent.json"))["defaultContent"]
    found = set()
    for tag in available + default:
        language, *rest = tag.split("-")
        for part in rest:
            is_region = len(part) == 2 and part.isalpha() or len(part) == 3 and part.isdigit()
            if language in languages and is_region:
                found.add(f"{language}-{part}")
    for language in languages:
        if not any(tag.startswith(language + "-") for tag in found):
            sys.exit(f"CLDR has no region for {language}")
    return "".join(tag + "\n" for tag in sorted(found)).encode("ascii")


def zones(folder):
    found = {}
    for parent, _, names in os.walk(folder):
        for name in names:
            path = os.path.join(parent, name)
            with open(path, "rb") as file:
                content = file.read()
            if not content.startswith(b"TZif"):
                sys.exit(f"{path} is no compiled time zone")
            found["zone/" + os.path.relpath(path, folder)] = content
    if "zone/UTC" not in found:
        sys.exit(f"{folder} has no time zones")
    return found


def main():
    languages_file, zones_folder, cldr = sys.argv[1:]
    with open(languages_file, encoding="ascii") as file:
        languages = file.read().split()
    records = {name.encode("ascii"): content for name, content in zones(zones_folder).items()}
    records[b"locales"] = locales(languages, cldr)
    names = sorted(records)
    index_start = len(MAGIC) + 16 + len(NOTICE)
    start = index_start + sum(1 + len(name) + 8 for name in names)
    # The supervisor reads `locales` with the index. Names that are the same zone have one copy.
    places, body = {}, b""
    for name in [b"locales"] + names:
        content = records[name]
        if content not in places:
            places[content] = start + len(body)
            body += content
    first = start + len(records[b"locales"])
    index = b"".join(bytes([len(name)]) + name + struct.pack("<II", places[records[name]], len(records[name])) for name in names)
    sys.stdout.buffer.write(MAGIC + struct.pack("<IIII", start + len(body), first, index_start, len(names)) + NOTICE + index + body)


if __name__ == "__main__":
    main()
