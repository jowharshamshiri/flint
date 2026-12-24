"""What a session leaves behind, through `flint run` (docs/specification.md §7, F13, S03, T06): no file, and no secret in a log.

    traces_test.py FLINT CA [PART...]

A session signs in to a site, stores what it may, shows pictures and text, has a request fail, and has each of its processes crash.
`files` runs it in a room: a root of its own where flint may write everywhere, so that whatever it wrote would be seen, a file that it
removed again too. Every file and folder there is compared before, during and after sessions that are closed, killed, or lose their
supervisor. `secrets` looks through standard error for what the session was told and what it was shown. The site is served by this driver on
loopback. FLINT is the launcher of a flint_runtime folder and CA a CA bundle; with PARTs, only those run.
"""

import base64
import ctypes
import hashlib
import http.server
import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402
from ends_test import children_of, png  # noqa: E402

# What no log may hold.
SECRETS = {
    "the password": "correct-horse-battery",
    "the user's name": "ada.lovelace",
    "a cookie of a response": "c00kie-of-the-server",
    "a cookie of a script": "c00kie-of-the-script",
    "a stored value": "st0red-by-the-page",
    "a body that was sent": "b0dy-that-was-sent",
    "a page's text": "Balance-of-the-account",
    "a console message": "c0nsole-of-the-page",
    "an exception's text": "thr0wn-by-the-page",
    "a URL's path": "private-area",
    "a URL's query": "t0ken-in-the-query",
    "a file's name": "family-papers",
}
S = SECRETS
THROWN, PAPERS = S["an exception's text"], S["a file's name"]
AREA = "/" + S["a URL's path"]
LOGIN = f"""<!doctype html><title>Sign in</title><form method=post action={AREA}/login?key={S["a URL's query"]}>
<input id=user name=user><input id=pass name=pass type=password><button id=go>Sign in</button></form>"""
ACCOUNT = f"""<!doctype html><title>Account</title><p id=p>{S["a page's text"]}</p><img src={AREA}/picture.png>
<script>document.cookie = 'script={S["a cookie of a script"]}'; localStorage.setItem('kept', '{S["a stored value"]}');
sessionStorage.setItem('kept', '{S["a stored value"]}'); console.log('{S["a console message"]}');</script>"""
HANGS = threading.Event()
RELEASED = threading.Event()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == AREA + "/drop":
            self.close_connection = True
            return
        if path == AREA + "/hang":
            HANGS.set()
            RELEASED.wait()
            return
        kind, body = "text/html; charset=utf-8", (LOGIN if path == "/" else ACCOUNT).encode()
        if path == AREA + "/picture.png":
            kind, body = "image/png", png(40)
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "max-age=600")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        SENT.append(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
        self.send_response(303)
        self.send_header("Location", AREA + "/account")
        self.send_header("Set-Cookie", f"server={S['a cookie of a response']}; HttpOnly; Path=/; Max-Age=600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


SENT = []


# ---- The room

CLONE_NEWNS, CLONE_NEWUSER = 0x20000, 0x10000000
MS_BIND, MS_REC, MS_PRIVATE, MNT_DETACH, SYS_PIVOT_ROOT = 0x1000, 0x4000, 0x40000, 2, 155
HOME = "/home/user"
ROOM = ["tmp", "var/tmp", "run/user", "etc", "package", HOME[1:] + "/" + PAPERS, HOME[1:] + "/work", HOME[1:] + "/.config", HOME[1:] + "/.cache"]


def make_room(root, runtime):
    """Goes into a root of its own, whose /proc and /dev are the host's, and stays until its input ends."""
    libc = ctypes.CDLL(None, use_errno=True)

    def must(result, what):
        if result != 0:
            raise OSError(ctypes.get_errno(), what)

    def mount(source, at, kind, flags):
        must(libc.mount(source, at.encode(), kind, flags, None), at)

    user, group = os.getuid(), os.getgid()
    must(libc.unshare(CLONE_NEWNS | CLONE_NEWUSER), "unshare")
    for name, text in [("setgroups", "deny"), ("uid_map", f"{user} {user} 1\n"), ("gid_map", f"{group} {group} 1\n")]:
        with open("/proc/self/" + name, "w", encoding="ascii") as out:
            out.write(text)
    mount(None, "/", None, MS_REC | MS_PRIVATE)
    mount(b"room", root, b"tmpfs", 0)
    for folder in ROOM + ["proc", "dev"]:
        os.makedirs(os.path.join(root, folder))
    for name in ["proc", "dev"]:
        mount(b"/" + name.encode(), os.path.join(root, name), None, MS_BIND | MS_REC)
    mount(b"room", os.path.join(root, "dev/shm"), b"tmpfs", 0)
    for folder, _, files in os.walk(runtime):
        inside = os.path.join(root, "package", os.path.relpath(folder, runtime))
        os.makedirs(inside, exist_ok=True)
        for name in files:
            with open(os.path.join(folder, name), "rb") as given, open(os.path.join(inside, name), "wb") as out:
                out.write(given.read())
            os.chmod(os.path.join(inside, name), 0o755)
    os.chdir(root)
    must(libc.syscall(SYS_PIVOT_ROOT, b".", b"."), "pivot_root")
    must(libc.umount2(b".", MNT_DETACH), "umount2")
    os.write(1, b"ready\n")
    os.read(0, 1)


class Room:
    def __init__(self, launcher):
        self.at = tempfile.TemporaryDirectory()
        self.holder = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "--room", self.at.name, os.path.dirname(launcher)],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        if self.holder.stdout.readline() != b"ready\n":
            raise ValueError("there is no room: the host refuses user namespaces")
        self.root = f"/proc/{self.holder.pid}/root"

    def enter(self):
        for name in ["user", "mnt"]:
            fd = os.open(f"/proc/{self.holder.pid}/ns/{name}", os.O_RDONLY | os.O_CLOEXEC)
            os.setns(fd)
            os.close(fd)
        os.chdir(HOME + "/work")

    def files(self):
        """All that is there but /proc and the devices: what each is, whose, its size, when it was changed, and its bytes' hash."""
        found = {}
        for folder, folders, names in os.walk(self.root):
            inside = folder[len(self.root):] or "/"
            if inside == "/":
                folders.remove("proc")
            if inside == "/dev":
                folders[:] = ["shm"]
                continue
            for name in ["."] + names:
                path = os.path.join(folder, name)
                seen = os.lstat(path)
                digest = None
                if stat.S_ISREG(seen.st_mode):
                    with open(path, "rb") as file:
                        digest = hashlib.sha256(file.read()).hexdigest()
                found[os.path.normpath(os.path.join(inside, name))] = (seen.st_mode, seen.st_uid, seen.st_size, seen.st_mtime_ns, seen.st_ctime_ns, digest)
        return found

    def end(self):
        self.holder.stdin.close()
        self.holder.wait(timeout=10)
        self.at.cleanup()


def differences(before, after):
    return sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))


# ---- The session

class Traced(Flint):
    """flint in a room, or as it is, whose standard error is kept."""

    def __init__(self, launcher, config, errors, room=None):
        places = {"HOME": HOME, "TMPDIR": "/tmp", "XDG_CACHE_HOME": HOME + "/.cache", "XDG_CONFIG_HOME": HOME + "/.config", "XDG_RUNTIME_DIR": "/run/user"}
        self.process = subprocess.Popen([launcher, "run", "--config", config], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
                                        env=places if room else {}, preexec_fn=room.enter if room else None)
        self.ready = json.loads(self.process.stdout.readline())
        self.next = 0

    def child(self, name):
        return next(pid for pid, command in children_of(self.process.pid).items() if command == name[:15])


def configuration(folder, origin, ca):
    """Writes a configuration beside its CA bundle, and gives its text."""
    with open(ca, "rb") as given, open(os.path.join(folder, "roots.pem"), "wb") as out:
        out.write(given.read())
    with open(os.path.join(folder, "flint.json"), "w", encoding="utf-8") as out:
        json.dump({"version": 1, "allowOrigins": [origin], "timeoutMs": 5000, "caBundle": "roots.pem"}, out)


def signs_in(flint, origin):
    SENT.clear()
    flint.ask("navigate", url=origin + "/")
    for field, text in [("#user", S["the user's name"]), ("#pass", S["the password"])]:
        flint.ask("click", node=flint.ask("query", selector=field)["node"])
        flint.ask("type", text=text)
    flint.ask("click", node=flint.ask("query", selector="#go")["node"])
    at = flint.ask("info")
    check(at["url"] == origin + AREA + "/account" and S["the password"] in "".join(SENT), "the session signs in", at)


def goes_on(flint, origin):
    """What a page may do that a browser might keep: requests, pictures, storage and snapshots."""
    post = f"() => fetch('{AREA}/login', {{method: 'POST', body: '{S['a body that was sent']}'}}).then(r => r.status)"
    answers = [flint.ask("evaluate", source=post), flint.ask("screenshot"), flint.ask("console"), flint.ask("exportState")]
    check(all(isinstance(answer, dict) for answer in answers) and S["a cookie of a response"] in json.dumps(answers[-1]), "it sends, shows and stores", answers[0])
    thrown = flint.ask("evaluate", source=f"() => {{ throw new Error('{THROWN}'); }}")
    check(thrown == "JS_EXCEPTION", "a script of it throws", thrown)


def crashes(flint, origin):
    """Each process but the supervisor dies during a command, and a request fails."""
    account = origin + AREA + "/account?key=" + S["a URL's query"]
    for name, answer in [("flint-network", {"value": "TypeError"}), ("flint-codec", "PROCESS_CRASH"), ("flint-worker", "PROCESS_CRASH")]:
        HANGS.clear()
        pid = flint.child(name)
        killer = threading.Thread(target=lambda: HANGS.wait(5) and os.kill(pid, signal.SIGKILL))
        killer.start()
        got = flint.ask("evaluate", source=f"() => fetch('{AREA}/hang').then(r => r.status, e => e.name)")
        killer.join()
        check(got == answer, f"{name} dies during a command", got)
        check(isinstance(flint.ask("navigate", url=account), dict), "and the session goes on")
    check(flint.ask("navigate", url=f"{origin}{AREA}/drop") == "NETWORK_ERROR", "a request fails")
    check(isinstance(flint.ask("navigate", url=account), dict), "and the session goes on")


# ---- The parts

def files(launcher, ca, origin):
    room = Room(launcher)
    papers = f"{HOME}/{PAPERS}"
    configuration(room.root + papers, origin, ca)
    before = room.files()
    check(len(before) > 20 and "/dev/shm" in before and "/package/libexec/flint-worker" in before, "the room's files are seen", len(before))
    passing = room.root + "/tmp/passing"
    with open(passing, "w", encoding="ascii"):
        pass
    os.remove(passing)
    check(differences(before, room.files()) == ["/tmp"], "and one that was made and removed again is too")
    before = room.files()

    def unchanged(when):
        changed = differences(before, room.files())
        check(changed == [], f"no file has come, gone or changed {when}", changed)

    for how in ["closed", "at the end of its input", "killed", "with a crash of its supervisor"]:
        flint = Traced("/package/flint", papers + "/flint.json", subprocess.DEVNULL, room)
        signs_in(flint, origin)
        goes_on(flint, origin)
        unchanged("while a session is open")
        if how == "closed":
            crashes(flint, origin)
            unchanged("once its processes have crashed")
            flint.ask("close")
        elif how == "at the end of its input":
            flint.process.stdin.close()
        elif how == "killed":
            flint.process.kill()
        else:
            # The signal of a crash that leaves a dump of the memory, in the working folder on many hosts. The other processes are the
            # first of their own namespaces, where it does nothing.
            os.kill(flint.child("flint-supervisor"), signal.SIGSEGV)
        flint.process.wait(timeout=10)
        unchanged(f"after a session that ended {how}")
    room.end()


def forms(secret):
    """A secret as it is, and as a log might write it."""
    raw = secret.encode()
    return {raw, urllib.parse.quote(secret).encode(), raw.hex().encode()} | {base64.b64encode(b"x" * at + raw)[4 * (at > 0):-4] for at in range(3)}


def secrets(launcher, ca, origin):
    with tempfile.TemporaryDirectory() as folder:
        papers = os.path.join(folder, PAPERS)
        os.mkdir(papers)
        configuration(papers, origin, ca)
        log = os.path.join(folder, "errors")
        with open(log, "wb") as errors:
            flint = Traced(launcher, papers + "/flint.json", errors)
            signs_in(flint, origin)
            goes_on(flint, origin)
            crashes(flint, origin)
            check(flint.close() == 0, "flint ends with 0")
            # A configuration that names files which are not there.
            missing = os.path.join(papers, "missing.json")
            with open(missing, "w", encoding="utf-8") as out:
                json.dump({"version": 1, "allowOrigins": [origin], "caBundle": PAPERS + ".pem"}, out)
            for path in [missing, papers + "/none.json"]:
                status = subprocess.run([launcher, "run", "--config", path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errors, env={}, check=False)
                check(status.returncode == 2, "a file that cannot be read is an invalid configuration", status.returncode)
        with open(log, "rb") as errors:
            lines = errors.read().splitlines()
        codes = [json.loads(line)["code"] for line in lines]
        check(codes.count("CHILD_TERMINATED") >= 2 and codes.count("INVALID_CONFIG") == 2, "standard error tells of the crashes and of the configurations", codes)
        for what, secret in {**S, "the origin": origin, "the folder": folder}.items():
            held = [line for line in lines if any(form in line for form in forms(secret))]
            check(held == [], f"and not {what}", held)


PARTS = [files, secrets]


def main():
    if sys.argv[1] == "--room":
        return make_room(*sys.argv[2:])
    launcher, ca = launcher_of(sys.argv[1]), sys.argv[2]
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in PARTS:
        if sys.argv[3:] and part.__name__ not in sys.argv[3:]:
            continue
        try:
            part(launcher, ca, origin)
        except (AssertionError, KeyError, OSError, TypeError, ValueError, StopIteration) as error:
            check(False, f"{part.__name__} went to its end", repr(error))
    RELEASED.set()
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
