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
with Flint's commands (§8.2): a click; keys, and the pointer's, the wheel's and the keyboard's actions, by `input`; the cookies that a document has
(read from `exportState`; the test server expires them, as `importState` is refused while there is a page) and the console's entries.
An action of a touch or a pen is refused.

    WPT_ONLY   runs only the cases whose id starts with one of these prefixes, separated by spaces: for development, and never a
               pass of the gate
    WPT_LIST   a file of case ids, a line each: runs only those, likewise
    WPT_LIMIT  the most seconds that a case has, for development
    WPT_JOBS   how many cases run at a time (2)
    WPT_OUT    a file for the whole report, as JSON; beside it, the same name with .lines has each verdict as it comes, a line each
"""

import base64
import concurrent.futures
import fcntl
import importlib.util
import itertools
import json
import os
import re
import shutil
import struct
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
  const own = (what, element, given) => new Promise((resolve, reject) => {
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
  // `query` finds no element of a frame, so one there is clicked at its center.
  internal.click = async element => {
    if (element.ownerDocument.defaultView === window.top) return ask("click", element, null);
    element.scrollIntoView({ block: "nearest", inline: "nearest" });
    return internal.action_sequence([{ type: "pointer", id: "click", actions: [{ type: "pointerMove", x: 0, y: 0, origin: element }, { type: "pointerDown" }, { type: "pointerUp" }] }]);
  };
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
  // Where the top window's viewport has a point of a window's.
  const outward = (from, x, y) => {
    for (let at = from; at !== at.top; at = at.parent) {
      const frame = at.frameElement, box = frame.getBoundingClientRect();
      x += box.left + frame.clientLeft;
      y += box.top + frame.clientTop;
    }
    return [x, y];
  };
  const center = element => {
    const box = element.getClientRects()[0] || element.getBoundingClientRect();
    const { innerWidth, innerHeight } = element.ownerDocument.defaultView;
    const middle = (from, to, most) => (Math.max(0, from) + Math.min(most, to)) / 2;
    return [middle(box.left, box.right, innerWidth), middle(box.top, box.bottom, innerHeight)];
  };
  const wait = duration => new Promise(done => setTimeout(done, duration));
  const pointers = window.top.__flint_pointers ||= {};
  // WebDriver's "dispatch actions": the sources go on together, a tick at a time. A place is worked out when its tick comes.
  internal.action_sequence = async actions => {
    const ticks = Math.max(0, ...actions.map(source => source.actions.length));
    for (const source of actions) {
      const kind = source.parameters && source.parameters.pointerType;
      if (source.type === "pointer" && kind && kind !== "mouse") throw new Error("the driver has no " + kind);
    }
    for (let tick = 0; tick < ticks; tick++) {
      const given = [];
      let duration = 0;
      for (const source of actions) {
        const action = source.actions[tick];
        if (!action) continue;
        duration = Math.max(duration, action.duration || 0);
        const at = pointers[source.id] ||= [0, 0];
        const place = () => {
          if (action.origin === "pointer") return [at[0] + action.x, at[1] + action.y];
          // The element may be of a frame.
          const element = action.origin && action.origin.nodeType ? action.origin : null;
          const from = element ? center(element) : [0, 0];
          return outward(element ? element.ownerDocument.defaultView : window, from[0] + action.x, from[1] + action.y);
        };
        if (action.type === "pointerMove") {
          const to = place(), steps = Math.ceil((action.duration || 0) / 20);
          for (let step = 1; step < steps; step++) {
            await ask("actions", null, [{ type: "move", at: at.map((from, axis) => from + (to[axis] - from) * step / steps) }]);
            await wait(20);
          }
          duration = Math.max(0, duration - steps * 20);
          pointers[source.id] = to;
          given.push({ type: "move", at: to });
        } else if (action.type === "pointerDown" || action.type === "pointerUp") {
          given.push({ type: action.type === "pointerDown" ? "down" : "up", at, button: ["left", "middle", "right", "back", "forward"][action.button || 0] });
        } else if (action.type === "scroll") {
          given.push({ type: "wheel", at: place(), by: [action.deltaX, action.deltaY] });
        } else if (action.type === "keyDown" || action.type === "keyUp") {
          given.push({ type: action.type, value: action.value });
        } else if (action.type !== "pause") {
          throw new Error("the driver has no " + action.type);
        }
      }
      if (given.length) await ask("actions", null, given);
      if (duration) await wait(duration);
    }
  };
})();
"""
LOOK = """() => {
  if (window.__flint_report) return { report: window.__flint_report.length };
  const next = window.__flint_asked && window.__flint_asked.find(a => !a.taken);
  if (!next) return null;
  next.taken = true;
  return { id: next.id, what: next.what, given: next.given };
}"""
# A part of the report from a place on, which cuts no character in two: `evaluate` gives a MiB at the most, and a unit may take six bytes of it.
PART = """at => {
  const report = window.__flint_report;
  let end = at + 150000;
  if ((report.charCodeAt(end - 1) & 0xfc00) === 0xd800) end++;
  return report.slice(at, end);
}"""
# WebDriver's code points for keys (WebDriver §17.4.2): each key's `key` and `code`. Of a modifier those from U+E050 on are its right one.
KEYS = {
    "\ue003": ("Backspace", "Backspace"), "\ue004": ("Tab", "Tab"), "\ue006": ("Enter", "Enter"), "\ue007": ("Enter", "NumpadEnter"), "\ue008": ("Shift", "ShiftLeft"),
    "\ue009": ("Control", "ControlLeft"), "\ue00a": ("Alt", "AltLeft"), "\ue00c": ("Escape", "Escape"), "\ue00d": (" ", "Space"), "\ue00e": ("PageUp", "PageUp"),
    "\ue00f": ("PageDown", "PageDown"), "\ue010": ("End", "End"), "\ue011": ("Home", "Home"), "\ue012": ("ArrowLeft", "ArrowLeft"), "\ue013": ("ArrowUp", "ArrowUp"),
    "\ue014": ("ArrowRight", "ArrowRight"), "\ue015": ("ArrowDown", "ArrowDown"), "\ue016": ("Insert", "Insert"), "\ue017": ("Delete", "Delete"),
    "\ue03d": ("Meta", "MetaLeft"), "\ue050": ("Shift", "ShiftRight"), "\ue051": ("Control", "ControlRight"), "\ue052": ("Alt", "AltRight"), "\ue053": ("Meta", "MetaRight"),
    **{chr(0xe030 + n): ("F%d" % n, "F%d" % n) for n in range(1, 13)},
}
# The keys of a US keyboard that give a sign, without and with Shift.
SIGNS = {"Space": "  ", "Minus": "-_", "Equal": "=+", "BracketLeft": "[{", "BracketRight": "]}", "Backslash": "\\|", "Semicolon": ";:", "Quote": "'\"", "Backquote": "`~",
         "Comma": ",<", "Period": ".>", "Slash": "/?", **{"Digit%d" % n: str(n) + sign for n, sign in enumerate(")!@#$%^&*(")}}
MODIFIERS = ("Shift", "Control", "Alt", "Meta")
# What a key does with Control on Linux, where the cases run.
COMMANDS = {"a": "selectAll", "c": "copy", "x": "cut", "ArrowLeft": "moveWordBackward", "ArrowRight": "moveWordForward", "Backspace": "deleteWordBackward", "Delete": "deleteWordForward",
            "Home": "moveStart", "End": "moveEnd"}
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


class Host:
    """Shows a session's page and those that it opens (schemas/view-v1.json), which a page opens no other without, and looks at none of their
    pictures. The window that was opened or raised last has the focus, as on a desktop, and the one before it once that is closed."""

    def __init__(self):
        theirs, self.to = os.pipe()
        self.of, ours = os.pipe()
        self.given = (theirs, ours)
        # The pages in the order of their windows, the one that has the focus last.
        self.pages = [0]

    def place(self):
        """In the process that is started: flint has its ends at 3 and 4, where either may be another's until then."""
        ends = [fcntl.fcntl(end, fcntl.F_DUPFD, 10) for end in self.given]
        os.dup2(ends[0], 3)
        os.dup2(ends[1], 4)
        for end in ends:
            os.close(end)

    def start(self):
        for end in self.given:
            os.close(end)
        self.show(0, *VIEWPORT)
        threading.Thread(target=self.serve, daemon=True).start()

    def say(self, **words):
        body = b"\x01" + json.dumps(words).encode()
        os.write(self.to, struct.pack(">I", len(body)) + body)

    def show(self, page, width, height):
        self.say(show={"page": page, "width": width, "height": height, "scale": 1, "pages": page == 0})

    def order(self, pages):
        """Has the last of `pages` the focus, and tells it and the one that had it."""
        before, self.pages = self.pages[-1], pages
        if before != pages[-1]:
            if before in pages:
                self.say(focus={"page": before, "has": False})
            self.say(focus={"page": pages[-1], "has": True})

    def serve(self):
        with os.fdopen(self.of, "rb") as said, os.fdopen(self.to, "wb", 0):
            while len(head := said.read(4)) == 4:
                body = said.read(struct.unpack(">I", head)[0])
                words = json.loads(body[1:]) if body[:1] == b"\x01" else {}
                try:
                    if opens := words.get("opens"):
                        self.show(opens["page"], min(opens["width"] or VIEWPORT[0], 3840), min(opens["height"] or VIEWPORT[1], 2160))
                    for name in {"opens", "raise", "closes"} & words.keys():
                        page = words[name]["page"]
                        self.order([other for other in self.pages if other != page] + [page] * (name != "closes"))
                except BrokenPipeError:
                    return


class Session:
    def __init__(self, launcher, folder, origins, ca, env, timeout, viewport=VIEWPORT, hosted=False):
        path = os.path.join(folder, "flint-%d.json" % threading.get_ident())
        with open(path, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": origins, "caBundle": ca, "timeoutMs": int(timeout * 1000),
                       "viewport": {"width": viewport[0], "height": viewport[1]}}, out)
        host = Host() if hosted else None
        self.process = subprocess.Popen([launcher, "run", "--config", path] + ["--view"] * hosted, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, env=env, preexec_fn=host and host.place, pass_fds=(3, 4) if hosted else ())
        if host:
            host.start()
        self.last = 0
        # The last console entry that the page was told of, once it listens, and those whose call is not known yet.
        self.heard, self.unmarked = None, []
        # The modifiers that the page has had pressed.
        self.held = []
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


def key_event(session, value, goes_down):
    """The `input` event of a key of WebDriver's."""
    key, code = KEYS.get(value, (value, ""))
    if value not in KEYS:
        letter = re.fullmatch("[A-Za-z]", value)
        code = "Key" + value.upper() if letter else next((code for code, signs in SIGNS.items() if value in signs), "")
    if key in MODIFIERS:
        session.held = [name for name in session.held if name != key] + [key] * goes_down
    event = {"type": "keyDown" if goes_down else "keyUp", "key": key, "code": code, "modifiers": sorted(session.held)}
    commands = {"Control", "Alt", "Meta"} & set(session.held)
    if goes_down and "Control" in session.held and key in COMMANDS:
        command = COMMANDS[key]
        event["command"] = command.replace("move", "select") if "Shift" in session.held else command
    elif goes_down and key not in MODIFIERS and (value not in KEYS or key == " ") and not commands:
        event["text"] = key
    return event


def actions_of(session, given):
    """The `input` events of one tick of a page's actions."""
    out = []
    for action in given:
        if action["type"] in ("keyDown", "keyUp"):
            out.append(key_event(session, action["value"], action["type"] == "keyDown"))
            continue
        x, y = action["at"]
        event = {"type": action["type"], "x": x, "y": y, "modifiers": sorted(session.held)}
        if "button" in action:
            event["button"] = action["button"]
        if "by" in action:
            event["dx"], event["dy"] = action["by"]
        out.append(event)
    return out


def serve_request(session, asked):
    """Does what the page asked of testdriver.js, and tells it."""
    if asked["what"] in ("cookies", "log"):
        value = None
        if asked["what"] == "cookies":
            value = cookies_of(session, asked["given"])
        elif session.heard is None:
            session.heard = max([int(entry["sequence"]) for entry in session.need("console")["entries"]], default=-1)
        session.need("evaluate", source="(id, value) => __flint_answer(id, null, value)", args=[asked["id"], value])
        return
    if asked["what"] == "actions":
        done = session.ask("input", events=actions_of(session, asked["given"]))
        session.need("evaluate", source="(id, error) => __flint_answer(id, error)", args=[asked["id"], "%s: %s" % done if isinstance(done, tuple) else None])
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
        # WebDriver lets the modifiers of a text go at its end (§12.5.3), and presses each other key and lets it go.
        events = []
        for value in asked["given"]:
            if KEYS.get(value, ("",))[0] in MODIFIERS:
                events.append(key_event(session, value, KEYS[value][0] not in session.held))
            else:
                events += [key_event(session, value, True), key_event(session, value, False)]
        for name in list(session.held):
            events.append(key_event(session, next(value for value, (key, _) in KEYS.items() if key == name), False))
        for start in range(0, len(events), 256):
            done = session.ask("input", events=events[start:start + 256])
            if isinstance(done, tuple):
                break
    if isinstance(done, tuple):
        error = "%s: %s" % done
    session.need("evaluate", source="(id, error) => __flint_answer(id, error)", args=[asked["id"], error])


def whole(session, length):
    """The report of the page, which has this many UTF-16 units."""
    parts, at = [], 0
    while at < length:
        parts.append(session.need("evaluate", source=PART, args=[at])["value"])
        at += len(parts[-1].encode("utf-16-le", "surrogatepass")) // 2
    return "".join(parts)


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
            return json.loads(whole(session, seen["report"]))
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


# Ends when the page is as it is to be drawn, with null, or when it asks for something of its driver, with that.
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
      requestAnimationFrame(() => requestAnimationFrame(() => resolve(null)));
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
                session = Session(launcher, folder, origins, ca, env, limit, hosted=case.get("hosted", False))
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
