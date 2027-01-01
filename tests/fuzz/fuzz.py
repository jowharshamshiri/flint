"""Runs a fuzz target (docs/fuzzing.md): makes inputs, runs each isolated and bounded, and keeps what it finds, cut down to its smallest.

    fuzz.py NAME=PATH... -- TARGET --seed N (--seconds S | --inputs N) --out FOLDER
    fuzz.py NAME=PATH... -- --replay FILE

`--seconds` counts the processor's time, the programs' and this one's together; the report says how many inputs that was, and
`--inputs` with that number and the same seed repeats the run: the report's `digest`, over every input and answer, is the same again.
It ends with status 0 if it found nothing, 1 if it found something, and 2 if it could not run.
"""

import argparse
import base64
import hashlib
import json
import os
import random
import re
import resource
import shutil
import signal
import sys
import tempfile
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import mutate  # noqa: E402
import process  # noqa: E402
import targets  # noqa: E402
from process import Blocks, Fault, Program, Shared  # noqa: E402

# How many inputs a program is given before it is started again. Few show what only a fresh program does, and many what is left behind.
LIVES = (1, 10, 100, 1000, 5000)
# One in so many is given many times to one program, whose memory is not to grow, and has a part of it repeated, whose time is not to.
GROWTH_EVERY = 2000
GROWTH_KIB = 64 * 1024
# The most of the processor's time, about, that the repeats of one input take.
GROWTH_SECONDS = 20
# How much less fuel the program of `Target.less` has.
LESS = 100


class Long(Fault):
    """An input that takes more than its time, but as much less as it is given less fuel: the fuel ends it, only late."""

    def __init__(self, seconds):
        super().__init__("slow", "a task is long, and its fuel ends it", "%.3f s with %d times less fuel" % (seconds, LESS))
        self.seconds = seconds


def encoded(parts):
    return [base64.b64encode(part).decode() for part in parts]


class Campaign:
    def __init__(self, name, paths, folder):
        self.name = name
        self.target = targets.TARGETS[name](paths)
        self.folder = folder
        program = self.target.program
        codec = name == "codec"
        arguments = [paths[name] for name in self.target.arguments]
        common = {"cpu_seconds": self.target.cpu_seconds, "statuses": self.target.statuses}
        checked = [paths["checked." + program]]
        if codec:
            # The sanitized helper finds the toolchain's own loader and libraries from its folder (codec/build.sh).
            common["folder"] = checked[0]
            checked = [os.path.join(checked[0], "bin/flint_codec")]
        for path in (checked[0], paths["plain." + program]):
            if not os.access(path, os.X_OK):
                raise FileNotFoundError(path)
        if codec:
            self.coverage = Shared(checked[0])
        else:
            self.coverage = Blocks(paths["checked." + program], paths["objdump"], folder)
        environment = {
            "ASAN_OPTIONS": "abort_on_error=0:exitcode=99:detect_leaks=1:fast_unwind_on_malloc=0:allocator_may_return_null=1:hard_rss_limit_mb=2048:max_allocation_size_mb=1024:handle_abort=1:detect_stack_use_after_return=1",
            "UBSAN_OPTIONS": "print_stacktrace=1:halt_on_error=1",
        } if codec else {}
        self.checked = Program(checked + arguments, self.coverage, memory=self.target.memory, environment=environment, **common)
        self.plain = Program([paths["plain." + program]] + arguments, memory=2 << 30, **common)
        # A loop of 64 KiB, which is as long as an input gets, takes half a minute with that fuel.
        self.less = Program([paths["less." + self.target.less]] + arguments, memory=2 << 30, **dict(common, cpu_seconds=60.0)) if self.target.less else None
        self.collects = Program([paths["collects." + self.target.collects]] + arguments, memory=2 << 30, **dict(common, cpu_seconds=60.0)) if self.target.collects else None
        self.found = {}
        self.slow = []
        self.count = 0
        self.unseen = []
        self.kept = []
        self.digest = hashlib.sha256()

    # --- One input ---------------------------------------------------------------------------------------------------------------

    def give(self, program, parts):
        """Runs an input in a program. The answers."""
        try:
            return program.converse(self.target.session(parts, program))
        except Fault as fault:
            if fault.kind == "hang" and self.less is not None:
                self.is_long(parts, fault)
            raise

    def is_long(self, parts, fault):
        """Raises Long in place of a hang if the fuel ends the input. A straight run of code is not charged, so that a task takes as long as its
        fuel times what it does for a step. With a hundredth of the fuel it then takes about a hundredth of the time. One that ends far sooner
        than that spent its time where nothing is charged, which only the fuller fuel reached, and one that does not end has no need of fuel."""
        try:
            answers, took = self.less.converse(self.target.session(parts, self.less)), self.less.took
        except Fault:
            return
        finally:
            self.less.stop()
        if self.target.is_out_of_fuel(answers) and 2 * LESS * took >= self.target.cpu_seconds:
            raise Long(took) from fault

    def both(self, parts, plain):
        """Runs an input in the checked program, and in the product's if `plain`. The answers."""
        answers = self.give(self.checked, parts)
        if plain:
            others = self.give(self.plain, parts)
            timely = self.target.timely
            if not (timely and any(timely.search(part) for part in parts)):
                if [self.target.plain(answer) for answer in answers] != [self.target.plain(answer) for answer in others]:
                    raise Fault("broken", "the checked program and the product's answer otherwise", repr((answers, others))[:4000])
            if self.collects is not None and not any(pattern and pattern.search(part) for pattern in (timely, self.target.weak) for part in parts):
                self.collecting(parts)
        return answers

    def collecting(self, parts):
        """Raises a fault if an engine that collects before each op does not answer as the one that has the same fuel does."""
        usual = self.less.converse(self.target.session(parts, self.less))
        try:
            answers = self.collects.converse(self.target.session(parts, self.collects))
        except Fault as fault:
            raise Fault("broken", "an engine that collects before each op answers otherwise", "%s\n%s\n%s" % (fault, fault.detail, repr(usual)[:2000])) from fault
        if [self.target.plain(answer) for answer in answers] != [self.target.plain(answer) for answer in usual]:
            raise Fault("broken", "an engine that collects before each op answers otherwise", repr((answers, usual))[:4000])

    def stop(self):
        for program in (self.checked, self.plain, self.less, self.collects):
            if program is not None:
                program.stop()

    def alone(self, parts):
        """The fault that an input has in programs that ran nothing before it, or None."""
        self.stop()
        try:
            self.both(parts, True)
            # What a sanitizer finds as the program ends, a leak among it.
            if self.name == "codec" and self.checked.pid is not None:
                self.checked.finish()
        except Fault as fault:
            return fault
        return None

    def smallest(self, parts, key, tries=1500):
        """The parts with as much taken out of each as leaves the fault."""
        begun = self.spent()
        # What takes the processor's whole time for an input takes it at each try.
        most = 40 * self.target.cpu_seconds if key.startswith("over ") else 300

        def same(changed):
            nonlocal tries
            tries -= 1
            fault = self.alone(changed)
            return fault is not None and fault.key == key

        def cut(items, build):
            size = max(1, len(items) // 2)
            while tries > 0 and self.spent() - begun < most:
                at, smaller = 0, False
                while at < len(items) and tries > 0 and self.spent() - begun < most:
                    changed = items[:at] + items[at + size:]
                    if same(build(changed)):
                        items, smaller = changed, True
                    else:
                        at += size
                if size == 1 and not smaller:
                    break
                size = max(1, size // 2)
            return items

        parts = list(parts)
        if self.target.steps:
            parts[1:] = cut(parts[1:], lambda rest: parts[:1] + rest)
        for i in range(len(parts)):
            if parts[i] and i not in self.target.fixed:
                parts[i] = cut(parts[i], lambda part: parts[:i] + [part] + parts[i + 1:])
        return parts

    def note(self, fault, parts, history):
        """Keeps a fault, by its key: its smallest input, or, if it needs what ran before it, those inputs too. `history` has each input since
        both programs began, this one the last, and whether the product's program ran it."""
        if isinstance(fault, Long):
            self.slow.append({"seconds": [fault.seconds], "less_fuel": LESS, "parts": encoded(parts), "shown": repr(parts[-1][:200])})
            return
        # A hang says nothing of its cause, so each input that hangs is kept. Only the first is cut down, which takes long.
        key, is_first = fault.key, not any(entry["kind"] == "hang" for entry in self.found.values())
        if fault.kind == "hang":
            key += ", input " + hashlib.sha256(repr(parts).encode()).hexdigest()[:10]
        known = self.found.get(key)
        if known is not None:
            known["times"] += 1
            return
        self.found[key] = entry = {"target": self.name, "kind": fault.kind, "key": key, "times": 1, "input": self.count, "detail": fault.detail[:20000]}
        again = self.alone(parts)
        if again is not None:
            entry["alone"] = True
            if again.key != fault.key:
                entry["alone_key"] = again.key
            if again.kind != "hang" or is_first:
                parts = self.smallest(parts, again.key)
            # The words of the smallest input's own run.
            last = self.alone(parts)
            entry["detail"] = last.detail[:20000] if last else entry["detail"]
        else:
            entry["alone"] = False
            entry["before"] = [{"parts": encoded(before), "plain": plain} for before, plain in history]
        entry["parts"] = encoded(parts)
        entry["shown"] = [repr(part[:2000]) for part in parts]
        name = "%s-%s.json" % (self.name, hashlib.sha256(key.encode()).hexdigest()[:10])
        with open(os.path.join(self.folder, name), "w") as file:
            json.dump(entry, file, indent=1)
        print("FOUND %s\n  %s\n  %s" % (fault, " | ".join(entry["shown"])[:600], os.path.join(self.folder, name)), flush=True)

    # --- What more than one run shows ----------------------------------------------------------------------------------------------

    def growth(self, rng):
        """Memory that one program keeps from an input that it is given again and again, and time that grows faster than an input does."""
        parts = rng.choice(self.kept)
        many = max(20, min(400, 200000 // (1 + sum(map(len, parts)))))
        try:
            self.give(self.plain, parts)
        except Fault as fault:
            self.note(fault, parts, [(parts, True)])
            return
        many = max(20, min(many, int(GROWTH_SECONDS / max(self.plain.took, 0.001))))
        peaks = []
        for count in (many // 10, many):
            self.plain.stop()
            for _ in range(count):
                try:
                    self.give(self.plain, parts)
                except Fault as fault:
                    self.note(fault, parts, [(parts, True)])
                    return
                if self.plain.pid is None:
                    return
            self.plain.stop()
            peaks.append(self.plain.last_peak)
        if peaks[1] > peaks[0] + GROWTH_KIB:
            self.note(Fault("growth", "memory grows with each run of one input", "%d KiB after %d runs, %d KiB after %d" % (peaks[0], many // 10, peaks[1], many)), parts, [(parts, True)] * many)
        at = max((i for i in range(len(parts)) if i not in self.target.fixed), key=lambda i: len(parts[i]))
        start = rng.randrange(1 + len(parts[at]))
        unit = parts[at][start:start + rng.choice((1, 2, 4, 9, 30))] or b"a"
        times = []
        for count in (500, 2000):
            longer = parts[:at] + [parts[at][:start] + unit * count + parts[at][start:]] + parts[at + 1:]
            try:
                self.give(self.plain, longer)
            except Fault as fault:
                self.note(fault, longer, [(longer, True)])
                return
            if self.plain.pid is None:
                return
            times.append(self.plain.took)
        if times[1] > 0.2 and times[1] > times[0] * 8:
            self.slow.append({"seconds": times, "repeats": [500, 2000], "unit": repr(unit), "at": [at, start], "parts": encoded(parts), "shown": repr(parts[at][:200])})

    # --- The campaign ---------------------------------------------------------------------------------------------------------------

    def spent(self):
        """The processor's time so far."""
        own, others = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
        now = own.ru_utime + own.ru_stime + others.ru_utime + others.ru_stime
        for program in (self.checked, self.plain, self.less, self.collects):
            if program is not None and program.pid is not None:
                now += program.used()
        return now

    def next(self, rng):
        if self.unseen and (not self.kept or self.count <= self.target.first or rng.random() < 0.2):
            return self.unseen.pop()
        if rng.random() < 0.25:
            made = self.target.make(rng)
            if made is not None:
                return made
        way = rng.random()
        if way < 0.45:
            parts = rng.choice(self.kept[-64:])
        elif way < 0.8:
            parts = rng.choice(self.kept)
        else:
            parts = rng.choice(self.seeds)
        return self.target.change(rng, parts, rng.choice(self.seeds if rng.random() < 0.5 else self.kept))

    def run(self, seed, seconds, inputs):
        rng = random.Random(seed)
        self.seeds = self.target.corpus()
        # They are taken from the end.
        first = self.target.first
        self.unseen = self.seeds[first:]
        rng.shuffle(self.unseen)
        self.unseen += reversed(self.seeds[:first])
        begun, wall = self.spent(), time.monotonic()
        said = wall
        history, life = [], rng.choice(LIVES)
        while (self.count < inputs) if inputs is not None else (self.spent() - begun < seconds):
            self.count += 1
            parts = self.next(rng)
            # A program may end by itself and begin anew while the other goes on, which has seen what came before.
            if len(history) >= life:
                self.stop()
                history = []
                life = rng.choice(LIVES)
            plain = self.count % self.target.plain_every == 0 or self.count <= first
            history.append((parts, plain))
            before = self.coverage.count()
            self.digest.update(repr(parts).encode())
            try:
                answers = self.both(parts, plain)
                if self.coverage.count() > before:
                    self.kept.append(parts)
                    if not plain:
                        history.append((parts, True))
                        answers = self.both(parts, True)
                if not self.target.timely:
                    self.digest.update(repr([self.target.plain(answer) for answer in answers]).encode())
            except Fault as fault:
                self.digest.update(fault.key.encode())
                self.note(fault, parts, history)
                self.stop()
                history = []
                if not self.kept:
                    self.kept.append(parts)
            if self.count % GROWTH_EVERY == 0:
                self.growth(random.Random("%s %d" % (seed, self.count)))
                self.stop()
                history = []
            if time.monotonic() - said > 60:
                said = time.monotonic()
                print(json.dumps(self.report(seed, begun, wall)), flush=True)
        self.stop()
        return self.report(seed, begun, wall)

    def report(self, seed, begun, wall):
        spent = self.spent() - begun
        return {
            "target": self.name, "seed": seed, "inputs": self.count, "processor_seconds": round(spent, 1), "wall_seconds": round(time.monotonic() - wall, 1),
            "inputs_per_processor_second": round(self.count / max(spent, 0.001), 1), "seeds": len(self.seeds), "seeds_not_run": len(self.unseen), "kept": len(self.kept),
            "places_reached": self.coverage.count(), "places": getattr(self.coverage, "total", None), "places_by_crate": self.coverage.by_crate(),
            "peak_mib": {"checked": self.checked.peak // 1024, "product": self.plain.peak // 1024}, "starts": self.checked.starts,
            "found": [{"kind": entry["kind"], "key": entry["key"], "times": entry["times"]} for entry in self.found.values()], "slow": len(self.slow),
            "digest": self.digest.hexdigest()[:16],
        }


def replay(path, paths, folder):
    with open(path) as file:
        entry = json.load(file)
    campaign = Campaign(entry["target"], paths, folder)
    for before in entry.get("before", [])[:-1]:
        campaign.both([base64.b64decode(part) for part in before["parts"]], before["plain"])
    parts = [base64.b64decode(part) for part in entry["parts"]]
    print("input: " + " | ".join(repr(part) for part in parts))
    if entry.get("alone", True):
        fault = campaign.alone(parts)
    else:
        try:
            campaign.both(parts, True)
            fault = None
        except Fault as why:
            fault = why
    campaign.stop()
    print("%s\n%s" % (fault, fault.detail) if fault else "nothing is found")
    return 1 if fault and not isinstance(fault, Long) else 0


def main(arguments):
    split = arguments.index("--")
    paths = dict(argument.split("=", 1) for argument in arguments[:split])
    reader = argparse.ArgumentParser(prog="fuzz", description="Runs a fuzz target.")
    reader.add_argument("target", nargs="?", choices=sorted(targets.TARGETS))
    reader.add_argument("--seed", type=int, default=1)
    reader.add_argument("--seconds", type=float)
    reader.add_argument("--inputs", type=int)
    reader.add_argument("--out", help="the folder that findings, the report and what was slow go to")
    reader.add_argument("--replay", metavar="FILE", help="runs a finding's input again")
    options = reader.parse_args(arguments[split + 1:])
    if options.replay is None and (options.target is None or options.out is None or (options.seconds is None) == (options.inputs is None)):
        reader.error("give a target, --out, and one of --seconds and --inputs, or --replay")
    work = tempfile.mkdtemp(prefix="flint-fuzz.")
    code = 2
    try:
        child = os.fork()
        if child:
            _, status = os.waitpid(child, 0)
            code = os.waitstatus_to_exitcode(status)
            return code if code >= 0 else 2
        try:
            process.LIBC.prctl(1, signal.SIGKILL)
            process.isolate()
            process.watch()
            if options.replay is not None:
                code = replay(options.replay, paths, work)
            else:
                os.makedirs(options.out, exist_ok=True)
                campaign = Campaign(options.target, paths, work)
                campaign.folder = options.out
                report = campaign.run(options.seed, options.seconds, options.inputs)
                with open(os.path.join(options.out, "%s-%d.report.json" % (options.target, options.seed)), "w") as file:
                    json.dump(dict(report, slow=campaign.slow), file, indent=1)
                print(json.dumps(report), flush=True)
                code = 1 if campaign.found else 0
        except BaseException:
            import traceback
            traceback.print_exc()
            code = 2
        finally:
            sys.stdout.flush()
            os._exit(code)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
