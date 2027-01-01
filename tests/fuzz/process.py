"""Running a fuzz target's program: isolated, bounded, one input at a time, and which of its code has run.

Rattle's compiler has no instrument for coverage, so `Blocks` makes one: every basic block that can be reached from a function of the
program's symbol table gets a breakpoint, in a copy of the program, and the first time that a block runs its breakpoint is taken out.
That costs a stop for each block once in a campaign, and then nothing. It sees which blocks have run, not how often nor in what order.
A program that GCC instrumented (tests/fuzz/codec/coverage.c) has a map in shared memory instead, `Shared`.
"""

import ctypes
import fcntl
import mmap
import os
import re
import resource
import select
import signal
import struct
import subprocess
import time

LIBC = ctypes.CDLL(None, use_errno=True)
LIBC.ptrace.restype = ctypes.c_long
LIBC.ptrace.argtypes = [ctypes.c_long, ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p]
TRACEME, PEEKDATA, POKEDATA, CONT, KILL, GETREGS, SETREGS, SETOPTIONS = 0, 2, 5, 7, 8, 12, 13, 0x4200
EXITKILL = 0x100000
RIP = 16  # the place of rip in struct user_regs_struct, of 27 words

FRAME = struct.Struct(">I")
MAX_FRAME = 16 * 1024 * 1024
# A session that waits longer than this on the wall's clock is a hang, though its program takes no time of the processor: a deadlock.
WALL_SECONDS = 120


def ptrace(request, pid, address=0, data=0):
    ctypes.set_errno(0)
    result = LIBC.ptrace(request, pid, address, data)
    if result == -1 and ctypes.get_errno() != 0:
        raise OSError(ctypes.get_errno(), "ptrace %d: %s" % (request, os.strerror(ctypes.get_errno())))
    return result


def isolate():
    """Goes on in a child that has its own user, process, network, mount, IPC and host name namespaces, and gives up this process to it."""
    uid, gid = os.getuid(), os.getgid()
    os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWPID | os.CLONE_NEWNET | os.CLONE_NEWNS | os.CLONE_NEWIPC | os.CLONE_NEWUTS)
    for name, text in (("setgroups", "deny"), ("uid_map", "%d %d 1" % (uid, uid)), ("gid_map", "%d %d 1" % (gid, gid))):
        with open("/proc/self/" + name, "w") as file:
            file.write(text)
    child = os.fork()
    if child == 0:
        LIBC.prctl(1, signal.SIGKILL)
        # The first process of a namespace gets no signal that it does not ask for, and the others end with it.
        signal.signal(signal.SIGTERM, lambda *_: os._exit(2))
        # Nothing that is mounted here is seen outside, and /proc is of the processes here, where a sanitizer looks for its own.
        for source, at, kind, flags in ((None, b"/", None, 0x40000 | 0x4000), (b"proc", b"/proc", b"proc", 0xE)):
            if LIBC.mount(source, at, kind, ctypes.c_ulong(flags), None) != 0:
                raise OSError(ctypes.get_errno(), "mounting %s: %s" % (at.decode(), os.strerror(ctypes.get_errno())))
        return
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: os.kill(child, signal.SIGTERM))
    while True:
        try:
            _, status = os.waitpid(child, 0)
        except InterruptedError:
            continue
        os._exit(os.waitstatus_to_exitcode(status) & 255)


class Elf:
    """What a program's file says of its code: where each function is, and where the file has it."""

    def __init__(self, path):
        with open(path, "rb") as file:
            self.bytes = file.read()
        if self.bytes[:6] != b"\x7fELF\x02\x01":
            raise ValueError("%s is not a 64-bit little-endian ELF program" % path)
        (self.entry, _, headers) = struct.unpack_from("<QQQ", self.bytes, 24)
        (size, count, names) = struct.unpack_from("<HHH", self.bytes, 58)
        sections = [struct.unpack_from("<IIQQQQIIQQ", self.bytes, headers + i * size) for i in range(count)]
        named = {self._name(sections[names], section[0]): section for section in sections}
        if ".text" not in named or ".symtab" not in named:
            raise ValueError("%s has no .text or no symbol table" % path)
        text = named[".text"]
        self.text, self.text_at, self.text_size = text[3], text[4], text[5]
        table, strings = named[".symtab"], named[".strtab"]
        functions = {}
        for at in range(table[4], table[4] + table[5], 24):
            name, info, _, _, value, length = struct.unpack_from("<IBBHQQ", self.bytes, at)
            if info & 15 == 2 and self.text <= value < self.text + self.text_size:
                functions.setdefault(value, (self._name(strings, name), length))
        self.functions = dict(sorted(functions.items()))
        self.starts = list(self.functions)

    def _name(self, section, at):
        start = section[4] + at
        return self.bytes[start:self.bytes.index(b"\0", start)].decode("utf-8", "replace")

    def function_at(self, address):
        import bisect
        i = bisect.bisect_right(self.starts, address) - 1
        return self.functions[self.starts[i]][0] if i >= 0 else "?"

    def crate_at(self, address):
        """The crate that the function's name begins with."""
        return re.match(r"\W*(\w*)", self.function_at(address)).group(1) or "?"


LINE = re.compile(r"^ *([0-9a-f]+):\t(?:(?:notrack|bnd|rep|repz|lock|data16|cs) )*([a-z0-9.]+|\(bad\)) *([^ <]*)")
ENDS = {"ret", "int3", "ud2", "hlt", "(bad)"}


def blocks_of(elf, path, objdump):
    """The starts of the basic blocks that direct jumps and falling through reach from each function's start. The constants that the
    compiler puts after a function's code are never reached, so no breakpoint is put among them."""
    listing = subprocess.run([objdump, "--disassemble", "--disassemble-zeroes", "--no-show-raw-insn", "--section=.text", path],
                             stdout=subprocess.PIPE, check=True, text=True, errors="replace", env={}).stdout
    code, order = {}, []
    for line in listing.splitlines():
        found = LINE.match(line)
        if found:
            address = int(found.group(1), 16)
            code[address] = (len(order), found.group(2), found.group(3))
            order.append(address)
    blocks, seen = set(), set()
    work = [start for start in elf.starts if start in code]
    while work:
        address = work.pop()
        if address in blocks:
            continue
        blocks.add(address)
        while address in code and address not in seen:
            seen.add(address)
            place, name, operand = code[address]
            after = order[place + 1] if place + 1 < len(order) else None
            if name in ENDS:
                break
            if name.startswith("j"):
                if operand.startswith("*"):
                    # A match's table: the jumps right after this one.
                    while after is not None and code[after][1] == "jmp" and not code[after][2].startswith("*"):
                        work.append(after)
                        after = order[code[after][0] + 1] if code[after][0] + 1 < len(order) else None
                    break
                target = int(operand, 16)
                if target in code:
                    work.append(target)
                if name == "jmp":
                    break
                if after is not None:
                    work.append(after)
                break
            address = after
    return sorted(blocks)


class Blocks:
    """The coverage of a program without an instrument, by breakpoints."""

    def __init__(self, path, objdump, folder):
        self.elf = Elf(path)
        self.offset = self.elf.text_at - self.elf.text
        self.left = {address: self.elf.bytes[address + self.offset] for address in blocks_of(self.elf, path, objdump)}
        self.total = len(self.left)
        self.crates = {address: self.elf.crate_at(address) for address in self.left}
        self.path = os.path.join(folder, "traced")
        patched = bytearray(self.elf.bytes)
        for address in self.left:
            patched[address + self.offset] = 0xCC
        with open(self.path, "wb") as file:
            file.write(patched)
        os.chmod(self.path, 0o700)
        self.pending = []

    def begin(self, pid):
        """The program has just begun: takes out of the file's copy what ran since the last one began, and gives where it was loaded."""
        registers = (ctypes.c_ulonglong * 27)()
        ptrace(GETREGS, pid, 0, ctypes.addressof(registers))
        return registers[RIP] - self.elf.entry

    def before(self):
        if self.pending:
            with open(self.path, "r+b") as file:
                for address, byte in self.pending:
                    file.seek(address + self.offset)
                    file.write(bytes([byte]))
            self.pending = []

    def trap(self, pid, base):
        """Whether the program stopped at a breakpoint of ours. It is then taken out."""
        registers = (ctypes.c_ulonglong * 27)()
        ptrace(GETREGS, pid, 0, ctypes.addressof(registers))
        address = registers[RIP] - 1 - base
        byte = self.left.pop(address, None)
        if byte is None:
            return False
        self.pending.append((address, byte))
        whole = base + address
        word = ptrace(PEEKDATA, pid, whole) & 0xFFFFFFFFFFFFFFFF
        ptrace(POKEDATA, pid, whole, (word & ~0xFF) | byte)
        registers[RIP] = whole
        ptrace(SETREGS, pid, 0, ctypes.addressof(registers))
        return True

    def where(self, pid, base):
        registers = (ctypes.c_ulonglong * 27)()
        ptrace(GETREGS, pid, 0, ctypes.addressof(registers))
        return self.elf.function_at(registers[RIP] - base)

    def count(self):
        return self.total - len(self.left)

    def by_crate(self):
        """Of each crate, how many of its blocks have run and how many it has."""
        out = {}
        for address, crate in self.crates.items():
            counts = out.setdefault(crate, [0, 0])
            counts[0] += address not in self.left
            counts[1] += 1
        return dict(sorted(out.items()))


class Shared:
    """The coverage of a program that tests/fuzz/codec/coverage.c is linked into: a byte for each place that ran, in a map that it shares."""

    SIZE = 1 << 18
    left = None

    def __init__(self, path):
        self.path = path
        self.file = os.memfd_create("coverage", 0)
        os.ftruncate(self.file, self.SIZE)
        self.map = mmap.mmap(self.file, self.SIZE)

    def count(self):
        return self.SIZE - self.map[:].count(0)

    def by_crate(self):
        """Not known: a place in the map does not say where it is."""
        return None


class Ended(Exception):
    """The program ended by itself with a status that its protocol gives."""


class Fault(Exception):
    """What a session found: `kind` is crash, hang, memory or broken, and `key` tells one fault from another."""

    def __init__(self, kind, key, detail=""):
        super().__init__(kind, key, detail)
        self.kind, self.key, self.detail = kind, key, detail

    def __str__(self):
        return "%s: %s" % (self.kind, self.key)


class Program:
    """A program that answers frames, started again when it ends."""

    def __init__(self, arguments, coverage=None, memory=2 << 30, cpu_seconds=10.0, environment=None, statuses=(), folder="/"):
        self.arguments = arguments
        self.coverage = coverage
        self.traced = isinstance(coverage, Blocks)
        self.memory, self.cpu_seconds = memory, cpu_seconds
        self.environment = environment or {}
        self.statuses = statuses
        self.folder = folder
        self.pid = None
        self.sessions = 0
        self.peak = 0
        self.starts = 0

    # --- Starting and ending ---------------------------------------------------------------------------------------------------

    def start(self):
        self.starts += 1
        if self.traced:
            self.coverage.before()
        path = self.coverage.path if self.coverage else self.arguments[0]
        inner_in, outer_in = os.pipe()
        outer_out, inner_out = os.pipe()
        self.errors = os.memfd_create("errors")
        shared = self.coverage.file if isinstance(self.coverage, Shared) else None
        environment = dict(self.environment)
        pid = os.fork()
        if pid == 0:
            try:
                os.dup2(inner_in, 0)
                os.dup2(inner_out, 1)
                os.dup2(self.errors, 2)
                if shared is not None:
                    os.dup2(shared, 3)
                os.closerange(4 if shared is not None else 3, 1024)
                os.chdir(self.folder)
                if self.memory:
                    resource.setrlimit(resource.RLIMIT_AS, (self.memory, self.memory))
                # Nothing that it writes goes to a file, but for what it says on standard error, of which this is the most.
                resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 20, 1 << 20))
                resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
                resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
                resource.setrlimit(resource.RLIMIT_STACK, (8 << 20, 8 << 20))
                LIBC.prctl(1, signal.SIGKILL)
                LIBC.prctl(38, 1, 0, 0, 0)
                # The same addresses at each start (ADDR_NO_RANDOMIZE): what an allocator does depends on them, and so what is reached.
                LIBC.personality(0x0040000)
                signal.set_wakeup_fd(-1)
                signal.signal(signal.SIGCHLD, signal.SIG_DFL)
                signal.signal(signal.SIGPIPE, signal.SIG_DFL)
                if self.traced:
                    ptrace(TRACEME, 0)
                os.execve(path, self.arguments, environment)
            finally:
                os._exit(127)
        os.close(inner_in)
        os.close(inner_out)
        self.pid, self.into, self.out = pid, outer_in, outer_out
        os.set_blocking(self.into, False)
        os.set_blocking(self.out, False)
        self.buffer = bytearray()
        self.sessions = 0
        self.next_id = 1
        # The clock of the process's time on the processor (linux/posix-timers.h).
        self.clock = (~pid << 3) | 2
        if self.traced:
            _, status = os.waitpid(pid, 0)
            if not os.WIFSTOPPED(status):
                raise RuntimeError("%s does not start" % path)
            ptrace(SETOPTIONS, pid, 0, EXITKILL)
            self.base = self.coverage.begin(pid)
            ptrace(CONT, pid)

    def stop(self):
        if self.pid is None:
            return
        os.kill(self.pid, signal.SIGKILL)
        while True:
            _, status, used = os.wait4(self.pid, 0)
            if not os.WIFSTOPPED(status):
                break
        self._gone(used)

    def finish(self):
        """Ends the input, as a supervisor that goes away does, and gives the status that the program ends with."""
        os.close(self.into)
        self.into = None
        end = time.monotonic() + 30
        while time.monotonic() < end:
            status = self._look()
            if status is not None:
                return status
            time.sleep(0.001)
        self.stop()
        raise Fault("hang", "the program does not end with its input")

    def _gone(self, used):
        self.peak = max(self.peak, used.ru_maxrss)
        self.last_peak = used.ru_maxrss
        for descriptor in (self.into, self.out):
            if descriptor is not None:
                os.close(descriptor)
        self.said = os.pread(self.errors, 1 << 20, 0).decode("utf-8", "replace")
        os.close(self.errors)
        self.pid = None

    # --- Watching --------------------------------------------------------------------------------------------------------------

    def _look(self):
        """Lets the program go on from each breakpoint. Its status if it has ended, and a Fault if by a signal."""
        while self.pid is not None:
            pid, status, used = os.wait4(self.pid, os.WNOHANG)
            if pid == 0:
                return None
            if os.WIFSTOPPED(status):
                number = os.WSTOPSIG(status)
                if number == signal.SIGTRAP and self.coverage.trap(pid, self.base):
                    ptrace(CONT, pid)
                    continue
                if number in (signal.SIGTRAP, signal.SIGSEGV, signal.SIGILL, signal.SIGBUS, signal.SIGFPE, signal.SIGABRT):
                    where = self.coverage.where(pid, self.base)
                    os.kill(pid, signal.SIGKILL)
                    self.stop()
                    self._crashed(number, where)
                ptrace(CONT, pid, 0, number)
                continue
            self._gone(used)
            if os.WIFSIGNALED(status):
                self._crashed(os.WTERMSIG(status), "?")
            self.status = status = os.WEXITSTATUS(status)
            if self.said and status not in self.statuses and status != 0:
                self._crashed(None, "status %d" % status)
            return status
        return None

    def _crashed(self, number, where):
        """Raises what a crash is: by the line that the program says it at, else by the function that it was in."""
        name = signal.Signals(number).name if number else where
        said = self.said.strip()
        if "LeakSanitizer" in said and "ERROR: AddressSanitizer" not in said:
            # What main holds when its input ends, and the loader, is no leak that grows.
            leaks = [re.findall(r"#\d+ \S+ in (\w+)", leak) for leak in re.split(r"\n(?=(?:Direct|Indirect) leak)", said)[1:]]
            leaks = [[name for name in names if not re.match(r"(m|c|re)alloc", name)] for names in leaks]
            leaks = [names for names in leaks if names[:2] != ["put", "main"] and names[:1] != ["allocate_dtv"]]
            if not leaks:
                return
            raise Fault("memory", "a leak from " + " < ".join(leaks[0][:4]), said)
        place = re.search(r"(?:SUMMARY: |runtime error: ).*|[^\n]*\b[\w/]+\.rt:\d+:\d+[^\n]*", said)
        if place:
            key = re.sub(r"0x[0-9a-f]+|(?<=pc )\S+", "_", place.group(0))
        elif said:
            key = "%s, %s" % (name, said.splitlines()[0])
        elif number == signal.SIGTRAP:
            key = "SIGTRAP in %s: out of stack" % where
        else:
            key = "%s in %s" % (name, where)
        kind = "memory" if re.search(r"out of memory|allocation|rss limit", said, re.I) else "crash"
        raise Fault(kind, key, said)

    def used(self):
        return time.clock_gettime(self.clock)

    def _wait(self, wants_out):
        """Until the program has something to read or, if `wants_out`, room to be written to, or has stopped."""
        if self._look() is not None:
            raise Ended()
        ready = select.select([self.out, WAKE[0]], [self.into] if wants_out else [], [], 0.2)
        if WAKE[0] in ready[0]:
            try:
                while os.read(WAKE[0], 512):
                    pass
            except BlockingIOError:
                pass
        if self._look() is not None:
            # What it wrote before it ended is still to be read.
            raise Ended()
        if self.used() - self.began > self.cpu_seconds:
            where = "?"
            if self.traced:
                os.kill(self.pid, signal.SIGSTOP)
                _, status = os.waitpid(self.pid, 0)
                where = self.coverage.where(self.pid, self.base) if os.WIFSTOPPED(status) else "?"
            self.stop()
            raise Fault("hang", "over %g s of the processor for an input" % self.cpu_seconds, "it was in " + where)
        if time.monotonic() - self.began_wall > WALL_SECONDS:
            self.stop()
            raise Fault("hang", "no answer for %d s" % WALL_SECONDS)

    # --- Frames ----------------------------------------------------------------------------------------------------------------

    def write(self, data):
        view = memoryview(data)
        while view:
            try:
                view = view[os.write(self.into, view[:65536]):]
            except BlockingIOError:
                self._wait(True)
                self._drain()
            except BrokenPipeError:
                self._end()

    def _end(self):
        """The other end of a pipe is gone, so the program is ending."""
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if self._look() is not None:
                raise Ended()
            time.sleep(0.0005)
        self.stop()
        raise Fault("hang", "the program closed its output and does not end")

    def _drain(self):
        try:
            data = os.read(self.out, 1 << 20)
        except BlockingIOError:
            return
        if not data:
            self._end()
        self.buffer += data

    def read(self):
        """The next frame's body."""
        while True:
            if len(self.buffer) >= 4:
                (length,) = FRAME.unpack_from(self.buffer)
                if length > MAX_FRAME:
                    raise Fault("broken", "an answer is longer than a frame")
                if len(self.buffer) >= 4 + length:
                    body = bytes(self.buffer[4:4 + length])
                    del self.buffer[:4 + length]
                    return body
            before = len(self.buffer)
            self._drain()
            if len(self.buffer) == before:
                self._wait(False)

    def converse(self, session):
        """Runs a target's session, a generator that yields what to send, a body or None, and gets the next answer. The answers."""
        if self.pid is None:
            self.start()
        self.sessions += 1
        self.began, self.began_wall = self.used(), time.monotonic()
        answers = []
        try:
            sent = next(session)
            while True:
                if sent is not None:
                    self.write(FRAME.pack(len(sent)) + sent)
                answer = self.read()
                answers.append(answer)
                sent = session.send(answer)
        except StopIteration:
            pass
        except Ended as ended:
            # An end is an answer too, where the session says that it may be.
            answers.append(b"ended with status %d" % self.status)
            try:
                session.throw(ended)
            except (StopIteration, Ended) as after:
                if isinstance(after, Ended):
                    raise Fault("broken", "the program ends with status %d and an input unanswered" % self.status, self.said) from None
        except Fault:
            session.close()
            raise
        self.took = self.used() - self.began if self.pid is not None else 0.0
        return answers


def _wake():
    out, into = os.pipe()
    for descriptor in (out, into):
        os.set_blocking(descriptor, False)
        fcntl.fcntl(descriptor, fcntl.F_SETFD, fcntl.FD_CLOEXEC)
    return out, into


WAKE = _wake()


def watch():
    """A stop of a program's wakes the wait for its answer."""
    signal.signal(signal.SIGCHLD, lambda *_: None)
    signal.set_wakeup_fd(WAKE[1], warn_on_full_buffer=False)
