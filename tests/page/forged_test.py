"""What a host gets of a worker that is not flint's any more, through `flint run --view` (docs/specification.md §8.4, T10): pictures and words that a
page may have sent, and no others.

    forged_test.py FLINT

FLINT is the launcher of a flint_runtime folder whose worker writes to the supervisor what `evaluate` names (tests/children/forging.c).
"""

import http.server
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, check, launcher_of  # noqa: E402
from view_test import Handler, Host  # noqa: E402

# What ends the page: nothing of it comes to the host.
REFUSED = ["picture, another generation", "picture, past the edge", "picture, too few pixels", "picture, a third layer", "picture, something later", "a frame of 4 GiB", "a frame of nothing",
           "a frame of a third kind", "no JSON", "a holder", "two words", "a cursor",
           "that it was given more", "that it has more than it was given", "that it was given less than it said before"]


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_address[1]}"
    with tempfile.TemporaryDirectory() as folder:
        host = Host(launcher_of(sys.argv[1]), origin, folder)
        forge = lambda case: host.ask("evaluate", source=f"case: {case}", args=[])
        host.show(40, 30)

        def enter():
            host.picture, host.page, host.seen, host.shape = None, None, 0, "default"
            host.ask("navigate", url=origin + "/form")
            return host.until(lambda: host.page and host.page["failed"] is None)

        check(enter(), "a page of this worker's", host.page)
        answer = forge("nothing")
        host.quiet()
        check(answer["ok"] and host.page["failed"] is None, "which goes on where it forges nothing", (answer, host.page))
        answer = forge("that it has nothing")
        host.quiet()
        check(answer["ok"] and host.page["failed"] is None, "and where it says that it has nothing of what it was given", (answer, host.page))
        whose = {name: host.page[name] for name in ("url", "origin", "secure", "generation")}
        forge("picture")
        check(host.until(lambda: host.picture) and host.at_pixel(3, 3) == (0x7F,) * 3 and host.seen == 5, "a sound picture comes to the host", host.picture and host.picture[:2])
        # The host's own check is that a picture is of page 0 and of the generation that was told.
        host.seen = 0
        forge("picture, another page")
        check(host.until(lambda: host.seen == 5), "one that says another page is this one's", host.seen)
        host.picture = None
        forge("picture, another size")
        host.quiet()
        check(host.picture is None and host.page["failed"] is None, "one of another size than the host shows is dropped", host.picture and host.picture[:2])
        forge("a title")
        check(host.until(lambda: host.page["title"] == "Forged"), "the title is the page's to say", host.page)
        for case in ["an origin", *REFUSED]:
            check(enter(), "another page", host.page)
            forge(case)
            host.until(lambda: host.page["failed"], 2 if case == "an origin" else 10)
            host.quiet()
            if case == "an origin":
                check(host.page["origin"] == origin and host.page["url"] == origin + "/form", f"{case} is the supervisor's to say, and it says its own", host.page)
                continue
            check(host.page["failed"] == "PROCESS_CRASH" and host.picture is None and host.shape == "default" and host.holder is not True, f"{case} ends the page, and the host gets nothing of it", (host.page, host.shape))
            check(host.page["origin"] == whose["origin"], "whose page it was is as it was", host.page)
        check(host.over is None, "the view goes on", host.over)
        host.close()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
