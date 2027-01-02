"""The languages of Intl, which a page's engine reads when a script first needs one (docs/specification.md §9 F20, §11).

    languages_test.py FLINT

Linux reads a file on a disk without waiting, and refuses to for one on a tmpfs, where the page worker reads all languages as a page opens.
So the same pages run with flint in a folder of each kind: `kinds` finds the two folders, `answers` has the same answers from both, `memory`
that a page which asks for no language holds them only on the tmpfs, and `cold` that a file is read that Linux does not have in memory.
FLINT is the launcher of a flint_runtime folder.
"""

import http.server
import os
import re
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

LANGUAGES = "ar cs da de en es fa fr he hi id it ja ko nl pl pt ru sv th tr uk vi zh".split()
ASKED = f"""() => {LANGUAGES}.map(l => [new Date(0).toLocaleDateString(l, {{dateStyle: 'full', timeZone: 'Asia/Tehran'}}), (1234.5).toLocaleString(l),
    new Intl.PluralRules(l).select(2), new Intl.DisplayNames(l, {{type: 'region'}}).of('JP'), new Date(0).toLocaleDateString(l, {{calendar: 'islamic-umalqura', timeZone: 'UTC'}}), ['\\u00e4', 'ch', '\\u4e00', 'z', '\\u4e01', 'A', 'd', 'a', '\\u00f6', '2', '10', 'i', '\\u0131'].sort(new Intl.Collator(l).compare).join('')].join(' '))"""
# What some languages have for their own, as Node.js sorts it: in Danish capitals come first and ä last, in Czech ch after h, in Turkish the i without a dot
# before the other, and in Chinese characters by their sound before all letters.
SORTED = {"en": "102aA\u00e4chdi\u0131\u00f6z\u4e00\u4e01", "da": "102Aachdi\u0131z\u00e4\u00f6\u4e00\u4e01", "cs": "102aA\u00e4dchi\u0131\u00f6z\u4e00\u4e01", "tr": "102aA\u00e4chd\u0131i\u00f6z\u4e00\u4e01", "zh": "102\u4e01\u4e00aA\u00e4chdi\u0131\u00f6z"}

# A Collator that searches has no kinds of order, so that its tag names none, and no custom of its language, as in Node.js.
SEARCH = """() => ['de-u-co-phonebk', 'da', 'th', 'de-u-kf-upper'].map(l => { const o = new Intl.Collator(l, {usage: 'search', collation: 'phonebk'}).resolvedOptions();
    return [o.locale, o.collation, o.caseFirst, o.ignorePunctuation].join(' ') })"""
SEARCHED = ["de default false false", "da default false false", "th default false false", "de-u-kf-upper default upper false"]


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", "15")
        self.end_headers()
        self.wfile.write(b"<!doctype html>")

    def log_message(self, *_):
        pass


def reads_at_once(folder):
    """Whether Linux reads a file of this folder without waiting: it does on a disk, and makes no such promise on a tmpfs."""
    folder, kind, longest = os.path.realpath(folder), None, -1
    with open("/proc/self/mountinfo", encoding="utf-8") as mounts:
        for line in mounts:
            left, right = line.split(" - ", 1)
            place = re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), left.split()[4])
            # Of two at one place the later one is seen.
            if (folder + "/").startswith(place.rstrip("/") + "/") and len(place) >= longest:
                kind, longest = right.split()[0], len(place)
    return kind not in ("tmpfs", "ramfs")


def kinds(launcher, work, found):
    """Puts a copy of flint in a folder of each kind into `found`, by whether its files are read at once."""
    for place in (work, "/var/tmp", "/dev/shm", "/tmp"):
        if not os.access(place, os.W_OK):
            continue
        at_once = reads_at_once(place)
        if at_once not in found:
            found[at_once] = tempfile.mkdtemp(dir=place, prefix="flint-languages.")
            shutil.copytree(os.path.dirname(launcher), os.path.join(found[at_once], "flint"))


def worker(pid):
    """The page worker below a process: the last that was started."""
    found = None
    for task in os.listdir(f"/proc/{pid}/task"):
        with open(f"/proc/{pid}/task/{task}/children", encoding="ascii") as children:
            for child in children.read().split():
                with open(f"/proc/{child}/comm", encoding="ascii") as name:
                    found = child if name.read().startswith("flint_worker") else found
                found = worker(child) or found
    return found


def private_kb(flint):
    """What the page worker holds that is no file's: the count of `status` comes in steps of some hundred KB, and this does not."""
    total, is_own = 0, False
    with open(f"/proc/{worker(flint.process.pid)}/smaps", encoding="utf-8") as maps:
        for line in maps:
            words = line.split()
            if "-" in words[0]:
                is_own = words[4] == "0"
            elif is_own and words[0] == "Private_Dirty:":
                total += int(words[1])
    return total


def session(folder, origin, work, run):
    flint = Flint(os.path.join(folder, "flint", "flint"), [origin], work)
    flint.ask("navigate", url=origin + "/")
    out = run(flint)
    searched = flint.ask("evaluate", source=SEARCH)["value"]
    check(searched == SEARCHED, "a search goes by its own rules", searched)
    check(flint.close() == 0, "flint ends with 0")
    return out


def value(flint, source):
    answer = flint.ask("evaluate", source=source)
    return answer["value"] if isinstance(answer, dict) else answer


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    folders = {}
    with tempfile.TemporaryDirectory() as work:
        try:
            kinds(launcher_of(sys.argv[1]), work, folders)
            check(sorted(folders) == [False, True], "there is a folder whose files are read at once, and one on a tmpfs", folders)
            # kinds and answers
            told = {kind: session(folder, origin, work, lambda flint: value(flint, ASKED)) for kind, folder in folders.items()}
            check(len(set(map(str, told.values()))) == 1, "both give the same answers", told)
            answer = told[True]
            check(len(set(answer)) == len(LANGUAGES) and answer[4].startswith("Thursday, January 1, 1970 1,234.5 other Japan 10/22/1389 AH "), "each language its own", answer)
            orders = {language: answer[LANGUAGES.index(language)].split(" ")[-1] for language in SORTED}
            check(orders == SORTED, "each language has its own order", orders)
            # memory
            held = {kind: session(folder, origin, work, private_kb) for kind, folder in folders.items()}
            check(held[False] - held[True] > 2000, "a page that asks for no language holds them on the tmpfs alone", held)
            print(f"private memory of an empty page: {held[True]} KB, and on a tmpfs {held[False]} KB")
            # cold
            data = os.path.join(folders[True], "flint", "resources", "intl.dat")

            def cold(flint):
                with open(data, "rb") as file:
                    os.fsync(file.fileno())
                    os.posix_fadvise(file.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                return value(flint, ASKED)

            check(session(folders[True], origin, work, cold) == answer, "what Linux has to bring from the disk is the same")
        except (AssertionError, KeyError, OSError, StopIteration, TypeError, ValueError) as error:
            check(False, "the test went to its end", repr(error))
        finally:
            for folder in folders.values():
                shutil.rmtree(folder)
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
