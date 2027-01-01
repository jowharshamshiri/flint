"""Runs the F05 profile's Test262 cases on flint's JavaScript engine (docs/specification.md §14).

  run.py RUNNER DATA FEATURES MANIFEST RESULTS [--jobs N] [--timeout SECONDS] [PREFIX ...]

RUNNER is the test262 runner (tests/test262, src/main.rt describes its frames), DATA the packaged languages and time zones
(crates/flint/resources/intl.dat), FEATURES the features.txt at the root
of deps.lock's Test262, MANIFEST the profile's manifest.tsv and RESULTS the file the results go to, one line per case:
its path, its case, `pass` or `fail`, and what happened. With PREFIXes, only the tests whose paths start with one of
them run.

Each case runs as Test262's INTERPRETING.md says, in a new agent with the host's `print` and `$262`: the harness
(assert.js and sta.js, with doneprintHandle.js for an async test) and the test's includes run as scripts first, then
the test, as a script with "use strict"; before it for the strict case, as a module for a module test, or alone for
a raw one. A case passes when it completes normally, or, for a negative test, when it throws the error the test
names in the phase it names; an async test passes only once it prints Test262:AsyncTestComplete. A case that takes
longer than its timeout fails, and its runner is replaced. It exits with 0 only when every case passes.
"""

import os
import posixpath
import queue
import re
import select
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "profiles", "test262"))
from manifest import frontmatter  # noqa: E402

NEGATIVE = re.compile(r"^negative:\s*\n((?:[ \t]+.*\n?)+)", re.MULTILINE)
FRONTMATTER = re.compile(r"/\*---\n(.*?)\n---\*/", re.DOTALL)
COMPLETE = "Test262:AsyncTestComplete"
FAILURE = "Test262:AsyncTestFailure:"


class RunnerFailed(Exception):
    pass


def negative(text):
    """The phase and type of a negative test's expected error, or None."""
    found = FRONTMATTER.search(text)
    if found is None:
        return None
    block = NEGATIVE.search(found.group(1) + "\n")
    if block is None:
        return None
    fields = {}
    for line in block.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    if "phase" not in fields or "type" not in fields:
        raise ValueError("a negative block without its phase and type")
    return fields["phase"], fields["type"]


def encode(fields):
    body = b"".join(len(field).to_bytes(4, "big") + field for field in fields)
    return len(body).to_bytes(4, "big") + body


def decode(body):
    fields = []
    at = 0
    while at < len(body):
        length = int.from_bytes(body[at:at + 4], "big")
        fields.append(body[at + 4:at + 4 + length])
        at += 4 + length
    return fields


class Runner:
    """A runner process, which runs one case at a time."""

    def __init__(self, command):
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def send(self, fields):
        self.process.stdin.write(encode(fields))
        self.process.stdin.flush()

    def read(self, count, deadline):
        out = b""
        while len(out) < count:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            ready, _, _ = select.select([self.process.stdout], [], [], left)
            if not ready:
                raise TimeoutError
            chunk = os.read(self.process.stdout.fileno(), count - len(out))
            if not chunk:
                raise RunnerFailed(f"the runner ended with status {self.process.wait()}")
            out += chunk
        return out

    def frame(self, deadline):
        length = int.from_bytes(self.read(4, deadline), "big")
        return decode(self.read(length, deadline))

    def stop(self):
        self.process.kill()
        self.process.wait()


class Suite:
    def __init__(self, root, runner, timeout):
        self.root = root
        self.runner = runner
        self.timeout = timeout
        self.harness = {}

    def harness_file(self, name):
        if name not in self.harness:
            with open(os.path.join(self.root, "harness", name), "rb") as file:
                self.harness[name] = file.read()
        return self.harness[name]

    def resolve(self, referrer, specifier):
        """The test262-relative path of a module a test imports, or None."""
        if not specifier.startswith(("./", "../")):
            return None
        path = posixpath.normpath(posixpath.join(posixpath.dirname(referrer), specifier))
        if path.startswith("../") or not os.path.isfile(os.path.join(self.root, path)):
            return None
        return path

    def run(self, runner, path, case):
        """Runs one case: its verdict and what happened."""
        with open(os.path.join(self.root, path), "rb") as file:
            source = file.read()
        # The frontmatter is read as text, as manifest.py reads it: a file may end its lines with CR LF.
        text = source.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        fields = frontmatter(path, text)
        flags = fields["flags"]
        expected = negative(text)
        preludes = []
        if "raw" not in flags:
            preludes = [self.harness_file("assert.js"), self.harness_file("sta.js")]
            if "async" in flags:
                preludes.append(self.harness_file("doneprintHandle.js"))
            preludes += [self.harness_file(name) for name in fields["includes"]]
        if case == "strict":
            source = b'"use strict";\n' + source
        kind = b"module" if case == "module" else b"script"
        runner.send([b"case", kind, path.encode(), source] + preludes)
        deadline = time.monotonic() + self.timeout
        while True:
            reply = runner.frame(deadline)
            if reply[0] == b"load":
                referrer, specifier = reply[1].decode(), reply[2].decode("utf-8", "replace")
                resolved = self.resolve(referrer, specifier)
                if resolved is None:
                    runner.send([b"missing", f"no module {specifier} from {referrer}".encode()])
                else:
                    with open(os.path.join(self.root, resolved), "rb") as file:
                        runner.send([b"file", resolved.encode(), file.read()])
                continue
            if reply[0] != b"done":
                raise RunnerFailed(f"the runner answered {reply[0]!r}")
            outcome = reply[1].decode()
            name = reply[2].decode("utf-16-le", "replace")
            message = reply[3].decode("utf-16-le", "replace")
            printed = [line.decode("utf-16-le", "replace") for line in reply[4:]]
            return judge(outcome, name, message, printed, expected, "async" in flags)


def judge(outcome, name, message, printed, expected, is_async):
    happened = outcome if not name and not message else f"{outcome} {name}: {message}"
    if expected is not None:
        phase, error = expected
        phases = {"parse": ("parse",), "resolution": ("runtime",), "runtime": ("runtime",)}[phase]
        if outcome in phases and name == error:
            return True, happened
        return False, f"expected {phase} {error}; {happened}"
    if outcome != "normal":
        return False, happened
    if is_async:
        failures = [line for line in printed if line.startswith(FAILURE)]
        if failures:
            return False, failures[0]
        if COMPLETE not in printed:
            return False, "the async test never completed"
    return True, happened


def main(arguments):
    jobs, timeout, positional = 4, 60.0, []
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument == "--jobs":
            jobs = int(arguments[index + 1])
            index += 2
        elif argument == "--timeout":
            timeout = float(arguments[index + 1])
            index += 2
        else:
            positional.append(argument)
            index += 1
    if len(positional) < 5 or jobs < 1:
        sys.exit(__doc__)
    runner_path, data, features, manifest, results = positional[:5]
    prefixes = positional[5:]
    suite = Suite(os.path.dirname(os.path.abspath(features)), [os.path.abspath(runner_path), os.path.abspath(data)], timeout)

    work = queue.Queue()
    with open(manifest, encoding="utf-8") as file:
        for line in file:
            if line.startswith("#") or not line.strip():
                continue
            path, cases, exclusions = line.rstrip("\n").split("\t")
            if exclusions != "-":
                continue
            if prefixes and not any(path.startswith(prefix) for prefix in prefixes):
                continue
            for case in cases.split(","):
                work.put((path, case))
    total = work.qsize()
    lines = []
    lock = threading.Lock()
    broken = []

    def worker():
        try:
            serve()
        except BaseException as error:
            # A defect of the driver ends the run: no case is counted that did not run.
            with lock:
                broken.append(error)
            while True:
                try:
                    work.get_nowait()
                except queue.Empty:
                    break

    def serve():
        runner = Runner(suite.runner)
        while True:
            try:
                path, case = work.get_nowait()
            except queue.Empty:
                break
            try:
                passed, detail = suite.run(runner, path, case)
            except TimeoutError:
                passed, detail = False, f"took longer than {timeout:g} s"
                runner.stop()
                runner = Runner(suite.runner)
            except RunnerFailed as failure:
                passed, detail = False, str(failure)
                runner.stop()
                runner = Runner(suite.runner)
            with lock:
                lines.append((path, case, "pass" if passed else "fail", " ".join(detail.split())))
                if len(lines) % 1000 == 0:
                    print(f"{len(lines)} of {total}", file=sys.stderr, flush=True)
        runner.stop()

    threads = [threading.Thread(target=worker) for _ in range(jobs)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if broken:
        raise broken[0]
    lines.sort()
    failed = sum(1 for line in lines if line[2] == "fail")
    with open(results, "w", encoding="utf-8") as file:
        for line in lines:
            file.write("\t".join(line) + "\n")
    print(f"{len(lines) - failed} of {len(lines)} cases pass; {failed} fail ({results})")
    return 0 if failed == 0 and len(lines) == total else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
