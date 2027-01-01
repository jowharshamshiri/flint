"""Makes the files of the languages from deps.lock's CLDR, by the own programs of the cans polyglot and collate for that:

    languages.py texts MAKE languages.txt cldr-json.zip cldr-common.zip OUT.tar
    languages.py orders MAKE languages.txt cldr-common.zip OUT.tar

MAKE is conformance/make of a can's source. OUT.tar gets for the texts a file for each language, one with its names in the folder `names`, and `shared`, in polyglot's form; and for the
orders `root` and a file for each order that differs from it, as `da` and `de-phonebk`, in collate's.
"""

import os
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile

# What MAKE reads of the two archives, as polyglot's conformance/fetch.sh has it. The JSON has the signs of a language's own numbering systems
# alone, and the XML those of others too.
JSON = (r"cldr-core/.*|cldr-bcp47/bcp47/.*|cldr-(numbers|units|dates|misc|cal-persian|cal-buddhist|cal-roc|cal-japanese|cal-islamic|localenames)-full/main/({})(-[A-Za-z0-9]+)*/"
        r"(numbers|currencies|units|dateFields|listPatterns|ca-[a-z]+|timeZoneNames|territories|languages|scripts|variants|localeDisplayNames)\.json")
XML = r"common/main/(root|({})(_[A-Za-z0-9]+)*)\.xml"
# And as collate's has it.
ORDERS = r"common/collation/.*\.xml|common/uca/FractionalUCA\.txt"


def main():
    kind, make, languages, *archives, out = sys.argv[1:]
    patterns = {"texts": [JSON, XML], "orders": [ORDERS]}[kind]
    with open(languages, encoding="utf-8") as lines:
        names = "|".join(lines.read().split())
    with tempfile.TemporaryDirectory() as work:
        data, files = os.path.join(work, "data"), os.path.join(work, "files")
        for path, pattern in zip(archives, patterns, strict=True):
            with zipfile.ZipFile(path) as archive:
                wanted = [name for name in archive.namelist() if re.fullmatch(pattern.format(names), name) and not name.endswith("/")]
                if not wanted:
                    sys.exit(f"languages.py: {path} has nothing of what the languages are made from")
                archive.extractall(data, wanted)
        made = subprocess.run([make, data, languages, files], stdout=subprocess.DEVNULL, check=False)
        if made.returncode != 0:
            sys.exit(f"languages.py: {make} ended with {made.returncode}")
        with tarfile.open(out, "w", format=tarfile.USTAR_FORMAT) as archive:
            for name in sorted(os.path.relpath(os.path.join(parent, name), files) for parent, _, names in os.walk(files) for name in names):
                member = tarfile.TarInfo(name)
                member.size = os.path.getsize(os.path.join(files, name))
                with open(os.path.join(files, name), "rb") as content:
                    archive.addfile(member, content)


if __name__ == "__main__":
    main()
