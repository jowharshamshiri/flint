"""Measures N03 and N05 (docs/specification.md §11) on the static fixture n03/: the page loaded, styled, laid out,
painted and encoded as a PNG by the codec helper at 1280×720, by the WPT runner's timed screenshot, 20 times.

    budgets.py RUNNER CODEC FONT AHEM FIXTURES DEPS_LOCK

N03 is the load through the PNG (ready and first screenshot), at most 1.5 s at the 95th percentile, with the
runner's and the codec helper's peak resident memory together at most 160 MiB. N05 is the screenshot of the ready
page (paint and PNG encoding), at most 300 ms at the 95th percentile, its PNG valid. The run prints its
measurements with the host's processor, kernel and the compiler (the Rattle commit deps.lock pins), and fails if a
budget is not met.

This times Flint's pipeline in one process, not through the worker and session: the ready and first-screenshot
path of §8 is not wired to paint yet, so its process boundaries and protocol are not in these numbers.
"""

import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import tempfile

RUNS = 20
VIEWPORT = (1280, 720)


def fail(message):
    sys.stderr.write("budgets.py: " + message + "\n")
    sys.exit(1)


def peak_kib(pid):
    with open("/proc/%d/status" % pid) as f:
        for line in f:
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    return 0


def percentile(values, p):
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, -(-len(ordered) * p // 100) - 1))
    return ordered[k]


def processor():
    with open("/proc/cpuinfo") as f:
        for line in f:
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.machine()


def main():
    if len(sys.argv) != 7:
        fail("usage: budgets.py RUNNER CODEC FONT AHEM FIXTURES DEPS_LOCK")
    runner, codec, font, ahem, fixtures, deps_lock = sys.argv[1:]
    with open(deps_lock) as f:
        rattle = [e for e in json.load(f)["entries"] if e["name"] == "rattle"][0]["commit"]
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, "fonts"))
        shutil.copy(ahem, os.path.join(root, "fonts", "Ahem.ttf"))
        shutil.copytree(fixtures, os.path.join(root, "n03"))
        jobs_read, jobs_write = os.pipe()
        replies_read, replies_write = os.pipe()
        helper = subprocess.Popen([codec, os.path.dirname(font)], stdin=jobs_read, stdout=replies_write, env={})
        os.close(jobs_read)
        os.close(replies_write)

        def descriptors():
            os.dup2(jobs_write, 100)
            os.dup2(replies_read, 101)
            os.dup2(100, 3)
            os.dup2(101, 4)
            os.close(100)
            os.close(101)

        proc = subprocess.Popen([runner, root + "/"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, pass_fds=(3, 4),
                                preexec_fn=descriptors)
        os.close(jobs_write)
        os.close(replies_read)
        totals, screenshots, stages = [], [], []
        path = b"/n03/index.html"
        for _ in range(RUNS):
            body = b"\x03" + struct.pack(">II", VIEWPORT[0], VIEWPORT[1]) + struct.pack(">I", len(path)) + path
            proc.stdin.write(struct.pack(">I", len(body)) + body)
            proc.stdin.flush()
            (length,) = struct.unpack(">I", proc.stdout.read(4))
            reply = proc.stdout.read(length)
            if reply[:1] != b"\x01":
                fail("the runner could not take the screenshot: " + reply[1:].decode(errors="replace"))
            micros = struct.unpack(">QQQQ", reply[1:33])
            png = reply[33:]
            if png[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II", png[16:24]) != VIEWPORT:
                fail("the screenshot is not a valid %dx%d PNG" % VIEWPORT)
            stages.append(micros)
            totals.append(sum(micros))
            screenshots.append(micros[2] + micros[3])
        peak = peak_kib(proc.pid) + peak_kib(helper.pid)
        proc.stdin.close()
        proc.wait()
        helper.wait()
    n03 = percentile(totals, 95)
    n05 = percentile(screenshots, 95)
    mean = [sum(s[k] for s in stages) // RUNS for k in range(4)]
    print("host: %s, %d processors; kernel %s; compiler: Rattle %s" % (processor(), os.cpu_count(), platform.release(), rattle))
    print("fixture: %s, %d runs at %dx%d" % (fixtures, RUNS, VIEWPORT[0], VIEWPORT[1]))
    print("mean stages: load %d ms, layout %d ms, paint %d ms, PNG %d ms" % tuple(m // 1000 for m in mean))
    print("N03: ready and first screenshot %d ms at p95 (budget 1500 ms); peak memory %d MiB (budget 160 MiB)" % (n03 // 1000, peak // 1024))
    print("N05: screenshot of the ready page %d ms at p95 (budget 300 ms); the PNG is valid" % (n05 // 1000))
    over = []
    if n03 > 1500000:
        over.append("N03's time")
    if peak > 160 * 1024:
        over.append("N03's memory")
    if n05 > 300000:
        over.append("N05's time")
    if over:
        fail("over budget: " + ", ".join(over))


if __name__ == "__main__":
    main()
