"""A page worker whose lines to the helpers hung up waits without using the processor, and ends with its requests all the same.

    hung_up_test.py FLINT

It is started alone, from the runtime folder that FLINT is in, with the far sides of its lines closed.
"""

import ctypes
import os
import signal
import subprocess
import sys
import time

FAILURES = []
LINES, PR_SET_PDEATHSIG = 5, 1

# The worker gets its descriptors by their numbers: none of this driver's own may be one of those.
while os.open(os.devnull, os.O_RDONLY) < 64:
    pass


def check(good, what, seen=None):
    print(("ok   " if good else "FAIL ") + what + ("" if good else f": {seen}"))
    if not good:
        FAILURES.append(what)


def used(pid):
    """The processor time of a process, in seconds."""
    with open(f"/proc/{pid}/stat", encoding="utf-8") as stat:
        fields = stat.read().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def main():
    worker = os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), "flint_worker")
    languages = os.path.join(os.path.dirname(worker), "resources", "intl.dat")
    prctl = ctypes.CDLL(None).prctl
    # The lines in the order of their descriptors, 3 to 6 and 8: the worker reads the second and the fourth, and writes the others. Its 7 is the file
    # of languages.
    for what, gone in [("with every line there", []), ("when the network's replies hang up", [1]), ("when every line hangs up", range(LINES))]:
        requests, answers = os.pipe(), os.pipe()
        pipes = [os.pipe() for _ in range(LINES)]
        own = [pipe[i not in (1, 3)] for i, pipe in enumerate(pipes)]
        far = [pipe[i in (1, 3)] for i, pipe in enumerate(pipes)]
        given = [requests[0], answers[1], os.open(os.devnull, os.O_WRONLY), *own[:4], os.open(languages, os.O_RDONLY), own[4]]

        def place():
            prctl(PR_SET_PDEATHSIG, signal.SIGKILL)
            moved = [os.dup(descriptor) for descriptor in given]
            for number, descriptor in enumerate(moved):
                os.dup2(descriptor, number)
            os.closerange(64, os.sysconf("SC_OPEN_MAX"))

        process = subprocess.Popen([worker], preexec_fn=place, close_fds=False, env={})
        try:
            for descriptor in given:
                os.close(descriptor)
            time.sleep(0.5)
            for line in gone:
                os.close(far[line])
            time.sleep(0.5)
            check(process.poll() is None, f"a worker goes on {what}", process.returncode)
            before = used(process.pid)
            time.sleep(2)
            spent = used(process.pid) - before
            check(spent < 0.5, "  and uses no processor while it waits", f"{spent} s in 2 s")
            os.close(requests[1])
            try:
                check(process.wait(10) == 0, "  and ends with its requests", process.returncode)
            except subprocess.TimeoutExpired:
                check(False, "  and ends with its requests", "it goes on")
        finally:
            process.kill()
            process.wait()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
