"""Writes crates/flint/resources/intl.dat, what flint has of time zones and languages, from deps.lock's Time Zone Database and CLDR.

    generate.py languages.txt ZONES TZDATA cldr-json.zip LANGUAGES ORDERS > crates/flint/resources/intl.dat

ZONES is the folder that zones.sh makes, TZDATA the archive that it makes it from, and LANGUAGES and ORDERS the
tars that languages.py makes from CLDR by the own programs of the cans polyglot, a file for each language and `shared`, and collate, `root` and a file
for each order that differs from it. //tables/intl:intl_data_test makes the file anew and compares it with the one in the tree.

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
| `calendars` | the calendars in use in each region that has others than the Gregorian, the first the one that is used most, a line each: `JP gregory japanese` |
| `language/NAME` | the texts of a language, and as `language/shared` what all languages have in common, in the form of the can polyglot |
| `names/NAME` | what a language calls languages, regions, scripts and calendars, in the same form |
| `links` | the names of time zones that are others' (ECMA-402 §6.5.1), a line each with the name that is its own: `Asia/Calcutta Asia/Kolkata` |
| `order/NAME` | the order of a language that is not the root's, as `order/da`, and with its kind `order/de-phonebk` and, for search, `order/da-search`; `order/und-eor` and its like, which all languages have; and as `order/root` that of all others, in the form of the can collate |
| `places` | the time zones of each country by their own names, sorted, a line each: `NZ Pacific/Auckland Pacific/Chatham` |
| `scripts` | `rtl` with the scripts that are written from right to left, and `ltr` with those from left to right, a line each |
| `weeks` | the first day of the week of each region and the days of its weekend, from Monday, 1, to Sunday, 7, a line each: `EG 6 56`. The line of `001` is for the others |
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
    # BCP 47 has no longer name than eight letters in a part, so there the Gregorian calendar is `gregory`.
    used = {region: [{"gregorian": "gregory"}.get(name, name) for name in names] for region, names in data.items()}
    return "".join(f"{region} {' '.join(names)}\n" for region, names in sorted(used.items()) if names != ["gregory"]).encode("ascii")


DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def weeks(archive):
    with zipfile.ZipFile(archive) as cldr:
        data = json.loads(cldr.read("cldr-core/supplemental/weekData.json"))["supplemental"]["weekData"]
    first, start, end = data["firstDay"], data["weekendStart"], data["weekendEnd"]
    out = []
    for region in sorted({*first, *start, *end}):
        if "-" in region:
            continue
        number = lambda days: DAYS.index(days.get(region, days["001"])) + 1
        weekend = "".join(str(day) for day in range(number(start), number(end) + 1))
        if not weekend:
            sys.exit(f"the weekend of {region} ends before it begins")
        out.append(f"{region} {number(first)} {weekend}\n")
    return "".join(out).encode("ascii")


def scripts(archive):
    with zipfile.ZipFile(archive) as cldr:
        data = json.loads(cldr.read("cldr-core/scriptMetadata.json"))["scriptMetadata"]
    lines = {"rtl": "YES", "ltr": "NO"}
    return "".join(f"{name} {' '.join(sorted(s for s, about in data.items() if about['rtl'] == value))}\n" for name, value in lines.items()).encode("ascii")


def countries(archive):
    found = {}
    with tarfile.open(archive) as source:
        for line in source.extractfile("zone.tab").read().decode("utf-8").splitlines():
            if not line.startswith("#"):
                country, _, name = line.split("\t")[:3]
                found.setdefault(country, []).append(name)
    return "".join(f"{country} {' '.join(sorted(names))}\n" for country, names in sorted(found.items())).encode("ascii")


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
        found = {os.path.normpath(member.name): source.extractfile(member).read() for member in source if member.isfile()}
    if sorted(found) != sorted([*languages, *("names/" + name for name in languages), "shared"]):
        sys.exit(f"{archive} has {sorted(found)}, which are not the languages of languages.txt")
    return {name if name.startswith("names/") else "language/" + name: content for name, content in found.items()}


def orders(archive, languages):
    with tarfile.open(archive) as source:
        found = {os.path.basename(member.name): source.extractfile(member).read() for member in source if member.isfile()}
    for name in found:
        if name != "root" and name.split("-")[0] not in [*languages, "und"]:
            sys.exit(f"{archive} has an order {name}, which is of no language of languages.txt")
    if "root" not in found:
        sys.exit(f"{archive} has no order of the root")
    return {"order/" + name: content for name, content in found.items()}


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
    languages_file, zones_folder, tzdata, cldr, polyglot, collate = sys.argv[1:]
    with open(languages_file, encoding="ascii") as file:
        languages = file.read().split()
    records = {name.encode("ascii"): content for name, content in zones(zones_folder).items()}
    records |= {name.encode("ascii"): content for name, content in texts(polyglot, languages).items()}
    records |= {name.encode("ascii"): content for name, content in orders(collate, languages).items()}
    records[b"locales"] = locales(languages, cldr)
    records[b"calendars"] = calendars(cldr)
    records[b"links"] = links(tzdata)
    records[b"places"] = countries(tzdata)
    records[b"scripts"] = scripts(cldr)
    records[b"weeks"] = weeks(cldr)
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
