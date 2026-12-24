"""The page gate: WPT's cases that need a page in Flint, run through `flint run` against WPT's own test server
(docs/conformance.md; docs/specification.md §14).

    wpt_test.py FLINT LOCALPATHS [MANIFEST RULES]...

FLINT is a flint_runtime whose network helper knows WPT's names (wpt_names.c); all else of it is what Flint ships. LOCALPATHS is
the snapshot's tools/localpaths.py, which locates the snapshot. Each MANIFEST is a frozen manifest of tests/profiles/wpt, whose cases
with the run `page` this runs, and RULES the rules file beside it, whose `absent` names judge its partial cases. Each case has a
session of its own, which starts empty.
tests/webapi's gate.py says where a case loads from and judges what testharness.js says; a crash test passes when its page loads
and is drawn; a reftest is judged as tests/wpt_render/wpt_render_test.py says, by the pictures that `screenshot` gives.

tests/profiles/wpt/open.json names the included cases that are open, each with its reason: each run tells of them by name, and
accepts of them a failure by their time limit, and no other (gate.py's `settle`).

A page of testharness.js reports to its window, which this asks for with `evaluate`. What testdriver.js asks of a browser this does
with Flint's commands, as far as they reach (§8.2): a click, keys, simple pointer and key actions (Shift with Tab alone), the cookies that a document has
(read from `exportState`; the test server expires them, as `importState` is refused while there is a page) and the console's entries.
A wheel, a button that is held down and a pointer that only moves are in no command, and an action that needs one is refused (VENDOR's
comment has the one move that is taken).

    WPT_ONLY   runs only the cases whose id starts with one of these prefixes, separated by spaces: for development, and never a
               pass of the gate
    WPT_LIST   a file of case ids, a line each: runs only those, likewise
    WPT_LIMIT  the most seconds that a case has, for development
    WPT_JOBS   how many cases run at a time (2)
    WPT_OUT    a file for the whole report, as JSON; beside it, the same name with .lines has each verdict as it comes, a line each
"""

import base64
import concurrent.futures
import importlib.util
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
HOSTS = ["web-platform.test", "not-web-platform.test"]
# WPT's subdomains (tools/serve/serve.py), as they are in URLs.
SUBDOMAINS = ["", "www.", "www1.", "www2.", "xn--n8j6ds53lwwkrqhv28a.", "xn--lve-6lad."]

REPORT = """
setup({ output: false });
add_completion_callback((tests, status) => {
  window.__flint_report = JSON.stringify({
    harness: { status: ["OK", "ERROR", "TIMEOUT", "PRECONDITION_FAILED"][status.status], message: status.message },
    subtests: tests.map(t => ({ name: t.name, status: ["PASS", "FAIL", "TIMEOUT", "NOTRUN", "PRECONDITION_FAILED"][t.status],
                                message: t.message })),
  });
});
"""
# What the page asks of its driver: each entry waits in __flint_asked until __flint_answer settles it. A frame asks through its top
# window, where the driver looks, and says which document it asks for.
VENDOR = """
(() => {
  const asked = window.__flint_asked = [], waiting = new Map();
  let last = 0;
  // No command only moves the pointer, so a sequence that does nothing else is refused, with one exception. Before the first click Flint's
  // pointer is nowhere. A page may first put it somewhere for the click that follows to come from there: that click, on an element neither in
  // the first nor around it, enters its element from nowhere just as it would from there. So the first such move is taken, and the page may be
  // judged only once that click has come: what is drawn or reported with the pointer still where no command put it is a failure. What the
  // first element would have seen is not told either way; a page that waits for it or asserts it fails by itself.
  let clicked = false, parked = null;
  window.__flint_parked = () => parked !== null;
  const own = (what, element, given) => new Promise((resolve, reject) => {
    if (what === "move") {
      if (clicked || parked || !element) return reject(new Error("the driver has no pointer that only moves"));
      parked = element;
      return resolve();
    }
    if (what === "click") {
      clicked = true;
      if (parked && !parked.contains(element) && !element.contains(parked)) parked = null;
    }
    const id = ++last;
    waiting.set(id, [resolve, reject]);
    asked.push({ id, what, element, given });
  });
  window.__flint_ask = own;
  const ask = window.top.__flint_ask || own;
  window.__flint_answer = (id, error, value) => {
    const [resolve, reject] = waiting.get(id);
    waiting.delete(id);
    // What was asked is an object of its frame, whose window would live as long as this keeps it.
    asked.splice(asked.findIndex(a => a.id === id), 1);
    error === null ? resolve(value) : reject(new Error(error));
  };
  window.__flint_mark = (id, on) => {
    const element = asked.find(a => a.id === id).element;
    on ? element.setAttribute("data-flint-asked", id) : element.removeAttribute("data-flint-asked");
  };
  const internal = window.test_driver_internal;
  internal.in_automation = true;
  internal.click = element => ask("click", element, null);
  internal.send_keys = (element, keys) => ask("keys", element, keys);
  internal.get_all_cookies = () => ask("cookies", null, { host: location.hostname, path: location.pathname, secure: isSecureContext });
  internal.get_named_cookie = async name => {
    const found = (await internal.get_all_cookies()).find(cookie => cookie.name === name);
    if (!found) throw new Error("no such cookie");
    return found;
  };
  internal.delete_all_cookies = async () => {
    for (const { name, path, domain, hostOnly, secure } of await internal.get_all_cookies()) {
      // A set-cookie string with neither a name nor a value is ignored, so a nameless cookie needs a value to be named.
      const cookie = name + (name ? "=" : "=x") + "; Max-Age=0; Path=" + path + (hostOnly ? "" : "; Domain=" + domain) + (secure ? "; Secure" : "");
      await fetch("/cookies/resources/cookie.py?set=" + encodeURIComponent(JSON.stringify(cookie)));
    }
    const left = await internal.get_all_cookies();
    if (left.length) throw new Error("the cookie " + left[0].name + " was not deleted");
  };
  // The console's entries are Flint's own. After each call of a method a mark is written too, so the entries before it are that call's.
  const calls = [], listeners = new Set();
  let logging = false;
  const described = value => {
    const type = value === null ? "null" : typeof value;
    return ["string", "number", "boolean"].includes(type) ? { type, value } : { type };
  };
  window.__flint_logged = entries => {
    for (const { text, call } of entries) {
      for (const listener of [...listeners]) listener({ type: "console", text, method: calls[call].method, args: calls[call].args });
    }
  };
  internal.bidi = { log: { entry_added: {
    subscribe: async () => {
      await ask("log", null, null);
      if (!logging) {
        logging = true;
        const mark = console.debug;
        for (const method of Object.keys(console).filter(name => typeof console[name] === "function")) {
          const own = console[method];
          console[method] = (...given) => {
            own(...given);
            mark("__flint_call " + (calls.push({ method, args: given.map(described) }) - 1));
          };
        }
      }
      return async () => {};
    },
    on: listener => {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
  } } };
  internal.action_sequence = actions => {
    // A press and release over an element is a click; keys go one by one. Others are not Flint's to do.
    let over = null, moved = false, down = false, shift = null;
    const steps = [], keys = value => steps.push(() => ["keys", document.activeElement, value]);
    for (const source of actions) {
      for (const action of source.actions) {
        if (action.type === "pointerMove") {
          over = action.origin instanceof Element ? action.origin : document.elementFromPoint(action.x, action.y);
          moved = true;
        } else if (action.type === "pointerDown") {
          down = true;
        } else if (action.type === "pointerUp") {
          if (down && over) { const element = over; steps.push(() => ["click", element, null]); }
          down = false;
        } else if (action.type === "keyDown" && action.value === "\ue008") {
          shift = "alone";
        } else if (action.type === "keyUp" && action.value === "\ue008") {
          // Shift by itself is asked for too, and refused: no command has it.
          if (shift === "alone") keys("\ue008");
          shift = null;
        } else if (action.type === "keyDown") {
          keys((shift ? "\ue008" : "") + action.value);
          shift = shift && "used";
        } else if (action.type !== "keyUp" && action.type !== "pause") {
          return Promise.reject(new Error("the driver has no " + action.type));
        }
      }
    }
    if (down) return Promise.reject(new Error("the driver holds no button down"));
    if (shift) return Promise.reject(new Error("the driver holds no key down"));
    if (moved && !steps.length) return ask("move", over, null);
    return steps.reduce((before, step) => before.then(() => ask(...step())), Promise.resolve());
  };
})();
"""
LOOK = """() => {
  if (window.__flint_report) return { report: window.__flint_report, parked: !!window.__flint_parked && window.__flint_parked() };
  const next = window.__flint_asked && window.__flint_asked.find(a => !a.taken);
  if (!next) return null;
  next.taken = true;
  return { id: next.id, what: next.what, given: next.given };
}"""
PARKED = "the page only moved the pointer before it was judged, and the driver has no such move"
# WebDriver's code points for the keys that `key` has (testdriver's send_keys).
KEYS = {"\ue008\ue004": "Shift+Tab", "\ue003": "Backspace", "\ue004": "Tab", "\ue006": "Enter", "\ue007": "Enter", "\ue00c": "Escape", "\ue010": "End", "\ue011": "Home",
        "\ue012": "ArrowLeft", "\ue013": "ArrowUp", "\ue014": "ArrowRight", "\ue015": "ArrowDown", "\ue017": "Delete"}
# testharness.js's own limits are 10 s and, for a case that says it is long, 60 s; a page has that and some more.
LIMIT = {False: 15, True: 60}
VIEWPORT = (800, 600)


def module_at(name, *folders):
    """A module of another folder of tests: Python runs isolated, without them on its path."""
    path = os.path.join(HERE, *folders, name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def is_long(root, case_id):
    path = root + re.sub(r"\.(any|window)\.html$", r".\1.js", re.split(r"[?#]", case_id)[0])
    with open(path, "rb") as source:
        text = source.read(65536)
    return re.search(rb"""(name=["']?timeout["']?\s+content=["']?long|META:\s*timeout=long)""", text) is not None


class Gone(Exception):
    """The page or its session ended, and why; `code` is the error that Flint answered with, if it did."""

    def __init__(self, why, code=None):
        super().__init__(why)
        self.code = code


class Session:
    def __init__(self, launcher, folder, origins, ca, env, timeout, viewport=VIEWPORT):
        path = os.path.join(folder, "flint-%d.json" % threading.get_ident())
        with open(path, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": origins, "caBundle": ca, "timeoutMs": int(timeout * 1000),
                       "viewport": {"width": viewport[0], "height": viewport[1]}}, out)
        self.process = subprocess.Popen([launcher, "run", "--config", path], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, env=env)
        self.last = 0
        # The last console entry that the page was told of, once it listens, and those whose call is not known yet.
        self.heard, self.unmarked = None, []
        self.read()

    def read(self):
        line = self.process.stdout.readline()
        if not line:
            raise Gone("flint ended with %d" % self.process.wait())
        return json.loads(line)

    def ask(self, method, **params):
        """The method's result, or its error as (code, message)."""
        self.last += 1
        self.process.stdin.write(json.dumps({"id": str(self.last), "method": method, "params": params}).encode() + b"\n")
        self.process.stdin.flush()
        answer = self.read()
        return answer["result"] if answer["ok"] else (answer["error"]["code"], answer["error"]["message"])

    def need(self, method, **params):
        result = self.ask(method, **params)
        if isinstance(result, tuple):
            raise Gone("%s: %s: %s" % ((method,) + result), result[0])
        return result

    def errors(self):
        entries = self.ask("console")
        return [] if isinstance(entries, tuple) else [e["message"][:400] for e in entries["entries"] if e["severity"] == "error"][:20]

    def picture(self):
        shot = self.need("screenshot")
        return base64.b64decode(shot["base64"])

    def end(self):
        self.process.kill()
        self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()


def cookies_of(session, at):
    """The cookies of the document at `at` (WebDriver, "serialized cookie"; RFC 6265 §5.1.3 and §5.1.4 say which match)."""
    found = []
    for cookie in session.need("exportState")["snapshot"]["cookies"]:
        host = at["host"] == cookie["domain"] or (not cookie["hostOnly"] and at["host"].endswith("." + cookie["domain"]))
        path = at["path"] == cookie["path"] or at["path"].startswith(cookie["path"].rstrip("/") + "/")
        if host and path and (at["secure"] or not cookie["secure"]):
            found.append({name: cookie[name] for name in ("name", "value", "path", "domain", "hostOnly", "secure", "httpOnly", "sameSite")})
            if cookie["expiresAt"] is not None:
                found[-1]["expiry"] = cookie["expiresAt"]
    return found


def tell_entries(session):
    """Tells a page that listens of the console's new entries, each with the call that the mark after it names."""
    known = []
    for entry in session.need("console")["entries"]:
        if int(entry["sequence"]) <= session.heard:
            continue
        session.heard = int(entry["sequence"])
        mark = re.fullmatch(r"\s*__flint_call (\d+)", entry["message"])
        if mark:
            known += [{"text": text, "call": int(mark[1])} for text in session.unmarked]
            session.unmarked = []
        else:
            session.unmarked.append(entry["message"])
    if known:
        session.need("evaluate", source="entries => __flint_logged(entries)", args=[known])


def serve_request(session, asked):
    """Does what the page asked of testdriver.js, and tells it."""
    if asked.get("parked"):
        raise Gone(PARKED)
    if asked["what"] in ("cookies", "log"):
        value = None
        if asked["what"] == "cookies":
            value = cookies_of(session, asked["given"])
        elif session.heard is None:
            session.heard = max([int(entry["sequence"]) for entry in session.need("console")["entries"]], default=-1)
        session.need("evaluate", source="(id, value) => __flint_answer(id, null, value)", args=[asked["id"], value])
        return
    error = None
    session.need("evaluate", source="id => __flint_mark(id, true)", args=[asked["id"]])
    node = session.need("query", selector='[data-flint-asked="%d"]' % asked["id"])["node"]
    session.need("evaluate", source="id => __flint_mark(id, false)", args=[asked["id"]])
    done = {}
    if asked["what"] == "click":
        done = ("INTERNAL", "the element is in no document") if node is None else session.ask("click", node=node)
        if isinstance(done, tuple) and done[0] == "NOT_INTERACTABLE":
            # WebDriver clicks a disabled control, on which that fires nothing; Flint's own command refuses to.
            disabled = session.need("evaluate", source="id => __flint_asked.find(a => a.id === id).element.matches(':disabled')", args=[asked["id"]])["value"]
            done = {} if disabled else done
    else:
        session.need("evaluate", source="id => { __flint_asked.find(a => a.id === id).element.focus(); }", args=[asked["id"]])
        for part in re.findall("\ue008\ue004|[\ue000-\uf8ff]|[^\ue000-\uf8ff]+", asked["given"]):
            if part in KEYS:
                done = session.ask("key", key=KEYS[part])
            elif "\ue000" <= part <= "\uf8ff":
                done = ("UNSUPPORTED", "the driver has no key %04x" % ord(part))
            else:
                done = session.ask("type", text=part)
            if isinstance(done, tuple):
                break
    if isinstance(done, tuple):
        error = "%s: %s" % done
    session.need("evaluate", source="(id, error) => __flint_answer(id, error)", args=[asked["id"], error])


def report_of(session, url, limit):
    """What testharness.js said of the page, or None once the time is over."""
    ends = time.monotonic() + limit
    session.need("navigate", url=url, wait="domcontentloaded")
    pause = 0.01
    while time.monotonic() < ends:
        seen = session.ask("evaluate", source=LOOK)
        if isinstance(seen, tuple):
            if session.need("info")["state"] != "Ready":
                raise Gone("%s: %s" % seen, seen[0])
            seen = {"value": None}
        seen = seen["value"]
        if session.heard is not None:
            tell_entries(session)
        if seen is None:
            time.sleep(pause)
            pause = min(pause * 1.5, 0.2)
        elif "report" in seen:
            if seen["parked"]:
                raise Gone(PARKED)
            return json.loads(seen["report"])
        else:
            serve_request(session, seen)
            # The page goes on at once, and may soon ask again.
            pause = 0.01
    return None


def rgb(png):
    """The pixels of an RGBA8 PNG without their alpha, as one string of bytes."""
    at, data, width = 8, b"", 0
    while at < len(png):
        length = int.from_bytes(png[at:at + 4], "big")
        kind = png[at + 4:at + 8]
        if kind == b"IHDR":
            width = int.from_bytes(png[at + 8:at + 12], "big")
        elif kind == b"IDAT":
            data += png[at + 8:at + 8 + length]
        at += 12 + length
    raw, stride, out, before = zlib.decompress(data), width * 4, bytearray(), bytearray(width * 4)
    # A row filtered by what is left of each pixel, as Flint's encoder writes them all, depends on no other row: equal ones are decoded once.
    summed = {}
    for start in range(0, len(raw), stride + 1):
        how, row = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        if how == 1:
            given = bytes(row)
            if given not in summed:
                for channel in range(4):
                    row[channel::4] = bytes(value & 255 for value in itertools.accumulate(row[channel::4]))
                summed[given] = row
            row = summed[given]
        elif how == 2 and any(row):
            row = bytearray((a + b) & 255 for a, b in zip(row, before))
        elif how == 2:
            row = before
        elif how != 0:
            for i in range(stride):
                a, b, c = row[i - 4] if i > 3 else 0, before[i], before[i - 4] if i > 3 else 0
                p = a + b - c
                paeth = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
                row[i] = (row[i] + ((a + b) // 2 if how == 3 else paeth)) & 255
        out += row
        before = row
    del out[3::4]
    return bytes(out)


class Pictures:
    """Compares pages as wpt_render_test.py's runner does, by Flint's own pictures of them."""

    def __init__(self, load):
        self.load, self.known = load, {}

    def compare(self, a, b, viewport):
        try:
            for page in (a, b):
                if page not in self.known:
                    self.known[page] = self.load(page, viewport)
        except Gone as error:
            return None, "%s: %s" % (page, error)
        one, other = self.known[a], self.known[b]
        if one == other:
            return (0, 0), None
        most, count = 0, 0
        for at in range(0, len(one), 3):
            if one[at:at + 3] != other[at:at + 3]:
                count += 1
                most = max([most] + [abs(x - y) for x, y in zip(one[at:at + 3], other[at:at + 3])])
        return (most, count), None


# Ends when the page is as it is to be drawn, with null, or when it asks for something of its driver, with that; with `parked` when it is to be
# drawn with the pointer where no command put it.
SETTLED = """rendered => new Promise(resolve => {
  const root = document.documentElement;
  const waits = () => root && (root.classList.contains("reftest-wait") || root.classList.contains("test-wait"));
  const look = () => {
    const next = window.__flint_asked && window.__flint_asked.find(a => !a.taken);
    if (next) {
      next.taken = true;
      resolve({ id: next.id, what: next.what, given: next.given });
    } else if (waits()) {
      setTimeout(look, 20);
    } else {
      requestAnimationFrame(() => requestAnimationFrame(() => resolve(window.__flint_parked && window.__flint_parked() ? { parked: true } : null)));
    }
  };
  if (root && !rendered) root.dispatchEvent(new Event("TestRendered", { bubbles: true }));
  look();
})"""


def main(argv):
    if len(argv) < 4 or len(argv) % 2:
        sys.exit("usage: wpt_test.py FLINT LOCALPATHS [MANIFEST RULES]...")
    launcher, localpaths, *manifests = (os.path.abspath(p) for p in argv)
    launcher = os.path.join(launcher, "flint") if os.path.isdir(launcher) else launcher
    webapi_test, gate = module_at("webapi_test", "..", "webapi"), module_at("gate", "..", "webapi")
    render = module_at("wpt_render_test", "..", "wpt_render")
    root = os.path.dirname(os.path.dirname(os.path.realpath(localpaths)))
    sourcefile = render.load_sourcefile(root)
    import localpaths as _  # noqa: F401 (puts the snapshot's tools/third_party on the path)
    from manifest import item

    cases, absent = {}, {}
    for path, rules_path in zip(manifests[::2], manifests[1::2]):
        with open(path, encoding="utf-8") as source, open(rules_path, encoding="utf-8") as rules:
            names = json.load(rules)["absent"]
            for case in gate.cases(json.load(source), "page"):
                cases.setdefault(case["id"], case)
                absent.setdefault(case["id"], names)
    with open(os.path.join(HERE, "..", "profiles", "wpt", "open.json"), encoding="utf-8") as source:
        reasons = gate.open_cases(json.load(source), cases)
    cases = [cases[name] for name in sorted(cases)]
    only = os.environ.get("WPT_ONLY", "").split()
    if only:
        cases = [case for case in cases if case["id"].startswith(tuple(only))]
    if os.environ.get("WPT_LIST"):
        with open(os.environ["WPT_LIST"], encoding="utf-8") as source:
            only = source.read().split()
        cases = [case for case in cases if case["id"] in set(only)]
    longest = float(os.environ.get("WPT_LIMIT", "60"))
    if not cases:
        sys.exit("no case was chosen")
    folder = tempfile.mkdtemp(dir=os.environ.get("TEST_TMPDIR"))
    env = webapi_test.sealed_environment(folder)
    reports = os.path.join(folder, "report")
    os.makedirs(reports)
    for name, text in [("testharnessreport.js", REPORT), ("testdriver-vendor.js", VENDOR)]:
        with open(os.path.join(reports, name), "w", encoding="utf-8") as out:
            out.write(text)
    server = webapi_test.Server(os.path.join(HERE, "..", "webapi", "wptserve.py"), root, folder, env,
                                [{"url-path": "/resources/" + name, "local-dir": reports} for name in sorted(os.listdir(reports))])
    ca = os.path.join(root, "tools", "certs", "cacert.pem")
    origins = [f"{'http' if kind == 'http' else 'https'}://{sub}{host}:{port}" for host in HOSTS for sub in SUBDOMAINS
               for kind in ("http", "https", "h2") for port in server.ports[kind]]
    lock = threading.Lock()

    def page_of(url, viewport, limit):
        """A session whose page has loaded and says that it is as it is to be drawn."""
        session = Session(launcher, folder, origins, ca, env, limit, viewport)
        try:
            session.need("navigate", url=url)
            asked = session.need("evaluate", source=SETTLED, args=[False])["value"]
            while asked is not None:
                serve_request(session, asked)
                asked = session.need("evaluate", source=SETTLED, args=[True])["value"]
            return session, session.picture()
        except Gone:
            session.end()
            raise

    def run(case):
        began, session, limit = time.monotonic(), None, min(longest, LIMIT[is_long(root, case["id"])])
        console = []
        try:
            url = gate.url(case["id"], item, server.ports)
            if case["type"] == "reftest":
                source = sourcefile.SourceFile(root, render.path_of(case["id"]).lstrip("/"), "/")
                found = next(it for it in source.manifest_items()[1] if it.id == case["id"])

                def load(page, viewport):
                    drawn, picture = page_of(gate.url(page, item, server.ports), viewport, limit)
                    drawn.end()
                    return rgb(picture)

                size = getattr(found, "viewport_size", None)
                viewport = tuple(int(n) for n in size.split("x")) if size else VIEWPORT
                passed, message = render.run_reftest(Pictures(load), sourcefile, root, case["id"], found.references, {}, viewport)
                harness, subtests = {"status": "OK" if passed else "FAIL", "message": message}, []
            elif case["type"] == "crashtest":
                session, _ = page_of(url, VIEWPORT, limit)
                harness, subtests = {"status": "OK", "message": None}, []
            else:
                session = Session(launcher, folder, origins, ca, env, limit)
                report = report_of(session, url, limit)
                if report is None:
                    harness, subtests = {"status": "TIMEOUT", "message": "testharness.js did not end"}, []
                else:
                    harness, subtests = report["harness"], report["subtests"]
            if session is not None:
                console = session.errors()
        except Gone as error:
            # A page that missed the deadline which its limit gave was ended for its time; any other has crashed.
            harness, subtests = {"status": "TIMEOUT" if error.code == "TIMEOUT" else "CRASH", "message": str(error)}, []
        finally:
            if session is not None:
                session.end()
        server.check()
        verdict = gate.judge(case, harness, subtests, absent[case["id"]])
        verdict["console"] = console
        verdict["seconds"] = round(time.monotonic() - began, 2)
        if lines is not None:
            with lock:
                lines.write(json.dumps(verdict) + "\n")
                lines.flush()
        return verdict

    # Each verdict is written as it comes, so that a run which is cut short has said what it found.
    lines = open(os.environ["WPT_OUT"] + ".lines", "w", encoding="utf-8") if os.environ.get("WPT_OUT") else None
    try:
        with concurrent.futures.ThreadPoolExecutor(int(os.environ.get("WPT_JOBS", "2"))) as pool:
            verdicts = list(pool.map(run, cases))
    finally:
        server.stop()
    if os.environ.get("WPT_OUT"):
        with open(os.environ["WPT_OUT"], "w", encoding="utf-8") as out:
            json.dump(verdicts, out, indent=1)
    passed, failed = 0, 0
    told = {name: f"open, and not in this run: {name}: {reason}" for name, reason in reasons.items()}
    for verdict in verdicts:
        settled, line = gate.settle(verdict, reasons)
        failed += not settled
        if line is not None:
            told[verdict["id"]] = line
            if settled and not verdict["passed"]:
                continue
        for name in verdict["out_of_profile"]:
            print(f"out of profile: {verdict['id']}: {name}")
        if verdict["passed"]:
            passed += 1
            continue
        harness = verdict["harness"]
        print(f"FAIL {verdict['id']}: {harness['status']} {(harness['message'] or '')[:200]}")
        for failure in verdict["failures"][:20]:
            print(f"     {failure['status']} {failure['name']}: {(failure['message'] or '')[:200]}")
    for line in told.values():
        print(line)
    accepted = len(verdicts) - passed - failed
    print(f"{passed} of {len(verdicts)} cases pass" + (f", {accepted} open ones fail by their time limit" if accepted else "") + (" (a selection, not the gate)" if only or longest < 60 else ""))
    shutil.rmtree(folder)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
