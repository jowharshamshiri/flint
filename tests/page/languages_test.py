"""The languages of Intl, which a page's engine reads when a script first needs one (docs/specification.md §9 F20, §11).

    languages_test.py FLINT

The page worker reads the file of them as a page opens, and needs nothing of the disk after. `cold` has Linux let go of all files of flint, as after
a start of the computer: the self-test passes, and a page in Persian has the same answers and the same picture. `spoiled` writes over the file once
a page is open, which then answers as before. So no page depends on what Linux keeps in memory, as it opens or later.
FLINT is the launcher of a flint_runtime folder.
"""

import ctypes
import http.server
import mmap
import os
import shutil
import subprocess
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


PAGE = "<!doctype html><meta charset=utf-8><html lang=fa dir=rtl><p>\u0632\u0628\u0627\u0646 \u0641\u0627\u0631\u0633\u06cc</p>".encode()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", "15")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *_):
        pass


def resident(path):
    """How many bytes of a file Linux holds in memory, by whole pages."""
    size = os.path.getsize(path)
    if size == 0:
        return 0
    libc = ctypes.CDLL(None, use_errno=True)
    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
    libc.mincore.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p]
    libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    pages = ctypes.create_string_buffer((size + mmap.PAGESIZE - 1) // mmap.PAGESIZE)
    with open(path, "rb") as file:
        at = libc.mmap(None, size, mmap.PROT_READ, mmap.MAP_SHARED, file.fileno(), 0)
    if at == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_errno(), "mmap", path)
    told = libc.mincore(at, size, pages)
    libc.munmap(at, size)
    if told != 0:
        raise OSError(ctypes.get_errno(), "mincore", path)
    return sum(page & 1 for page in pages.raw) * mmap.PAGESIZE


def cool(folder):
    """Has Linux let go of every file of a folder, as after a start of the computer, and gives how many bytes it holds of them all the same."""
    held = 0
    for place, _, names in os.walk(folder):
        for name in names:
            path = os.path.join(place, name)
            with open(path, "rb") as file:
                os.fsync(file.fileno())
                os.posix_fadvise(file.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            held += resident(path)
    return held


def session(folder, origin, work, run):
    """What `run` gives of an open page, and the page's picture."""
    flint = Flint(os.path.join(folder, "flint"), [origin], work, timeout=20000, more={"locale": "fa-IR", "timeZone": "Asia/Tehran"})
    opened = flint.ask("navigate", url=origin + "/")
    check(isinstance(opened, dict), "the page opens", opened)
    out = run(flint)
    searched = value(flint, SEARCH)
    check(searched == SEARCHED, "a search goes by its own rules", searched)
    picture = flint.ask("screenshot")
    check(flint.close() == 0, "flint ends with 0")
    return out, picture


def copied(launcher, work):
    """A copy of flint in a folder whose files Linux can let go of, which it cannot on a tmpfs."""
    for place in (work, "/var/tmp"):
        folder = tempfile.mkdtemp(dir=place, prefix="flint-languages.")
        shutil.copytree(os.path.dirname(launcher), folder, dirs_exist_ok=True)
        if cool(folder) == 0:
            return folder
        shutil.rmtree(folder)
    raise OSError("no folder whose files Linux lets go of")


def value(flint, source):
    answer = flint.ask("evaluate", source=source)
    return answer["value"] if isinstance(answer, dict) else answer


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    folder = None
    with tempfile.TemporaryDirectory() as work:
        try:
            folder = copied(launcher_of(sys.argv[1]), work)
            told = session(folder, origin, work, lambda flint: value(flint, ASKED))
            answer = told[0]
            check(len(set(answer)) == len(LANGUAGES) and answer[4].startswith("Thursday, January 1, 1970 1,234.5 other Japan 10/22/1389 AH "), "each language its own", answer)
            orders = {language: answer[LANGUAGES.index(language)].split(" ")[-1] for language in SORTED}
            check(orders == SORTED, "each language has its own order", orders)
            # cold
            check(cool(folder) == 0, "Linux has let go of flint's files")
            tested = subprocess.run([os.path.join(folder, "flint"), "--self-test"], capture_output=True, env={}, check=False)
            check(tested.returncode == 0, "the self-test passes from a cold disk", tested.stdout[-600:])
            check(cool(folder) == 0, "Linux has let go of them again")
            check(session(folder, origin, work, lambda flint: value(flint, ASKED)) == told, "a page from a cold disk is the same")
            # spoiled
            data = os.path.join(folder, "resources", "intl.dat")

            def spoiled(flint):
                os.chmod(data, 0o600)
                size = os.path.getsize(data)
                with open(data, "r+b") as file:
                    file.write(bytes(size))
                return value(flint, ASKED)

            check(session(folder, origin, work, spoiled) == told, "an open page needs nothing of the file")
        except (AssertionError, KeyError, OSError, StopIteration, TypeError, ValueError) as error:
            check(False, "the test went to its end", repr(error))
        finally:
            if folder is not None:
                shutil.rmtree(folder)
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
