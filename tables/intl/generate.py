"""Writes crates/flint/resources/intl.dat, what flint has of time zones and languages, from deps.lock's Time Zone Database and CLDR.

    generate.py languages.txt ZONES TZDATA cldr-json.zip LANGUAGES > crates/flint/resources/intl.dat

ZONES is the folder that zones.sh makes, TZDATA the archive that it makes it from, and LANGUAGES the tar that
languages.py makes from CLDR by the can polyglot's own program: a file for each language, and `shared`. //tables/intl:intl_data_test makes the file anew and compares it with the one in the tree.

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
| `calendars` | the first calendar of each region whose first is not the Gregorian, a line each: `IR persian` |
| `language/NAME` | the texts of a language, and as `language/shared` what all languages have in common, in the form of the can polyglot |
| `links` | the names of time zones that are others' (ECMA-402 §6.5.1), a line each with the name that is its own: `Asia/Calcutta Asia/Kolkata` |
| `zone/NAME` | a time zone by a name of the Time Zone Database, compiled (RFC 9636) |
"""

import json
import os
import struct
import re
import sys
import tarfile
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


def calendars(archive):
    with zipfile.ZipFile(archive) as cldr:
        data = json.loads(cldr.read("cldr-core/supplemental/calendarPreferenceData.json"))["supplemental"]["calendarPreferenceData"]
    first = {region: names.split()[0] if isinstance(names, str) else names[0] for region, names in data.items()}
    return "".join(f"{region} {name}\n" for region, name in sorted(first.items()) if name != "gregorian").encode("ascii")


def links(archive):
    """AvailableNamedTimeZoneIdentifiers (ECMA-402 2026 §6.5.1): each name that is no primary one, and that which is.

    A name of zone.tab is primary. Another that links to a zone has that zone's, or, where the database joined two countries' zones, that of its
    own country, which the file backzone keeps.
    """
    with tarfile.open(archive) as source:
        def lines(name):
            return source.extractfile(name).read().decode("utf-8").splitlines()

        own = {line.split("\t")[2] for line in lines("zone.tab") if not line.startswith("#")}
        targets, kept = {}, {}
        for name in ["africa", "antarctica", "asia", "australasia", "europe", "northamerica", "southamerica", "etcetera", "backward"]:
            for line in lines(name):
                if line.startswith("Link"):
                    _, target, link = line.split("#")[0].split()
                    targets[link] = target
        for line in lines("backzone"):
            found = re.match(r"(?:#PACKRATLIST zone\.tab )?Link\s+(\S+)\s+(\S+)", line)
            if found:
                kept[found[2]] = found[1]
    out = {}
    for link in targets:
        if link in own:
            continue
        primary = kept.get(link, targets[link])
        while primary in targets and primary not in own:
            primary = kept.get(primary, targets[primary])
        out[link] = primary
    for name, primary in list(out.items()) + [(name, name) for name in ("Etc/UTC", "Etc/GMT", "GMT")]:
        if primary in ("Etc/UTC", "Etc/GMT", "GMT"):
            out[name] = "UTC"
    out.pop("UTC", None)
    return "".join(f"{link} {primary}\n" for link, primary in sorted(out.items())).encode("ascii")


def texts(archive, languages):
    with tarfile.open(archive) as source:
        found = {os.path.basename(member.name): source.extractfile(member).read() for member in source if member.isfile()}
    if sorted(found) != sorted([*languages, "shared"]):
        sys.exit(f"{archive} has {sorted(found)}, which are not the languages of languages.txt")
    return {"language/" + name: content for name, content in found.items()}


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
    languages_file, zones_folder, tzdata, cldr, polyglot = sys.argv[1:]
    with open(languages_file, encoding="ascii") as file:
        languages = file.read().split()
    records = {name.encode("ascii"): content for name, content in zones(zones_folder).items()}
    records |= {name.encode("ascii"): content for name, content in texts(polyglot, languages).items()}
    records[b"locales"] = locales(languages, cldr)
    records[b"calendars"] = calendars(cldr)
    records[b"links"] = links(tzdata)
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
