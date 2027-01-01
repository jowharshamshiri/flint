"""Input as a person's hand gives it, by the command `input`, through `flint run` (docs/specification.md §8.2, F12, F15).

    hand_test.py FLINT

The pointer as it moves, its buttons and its wheel, each key as it goes down and up, text without a key, and the editing commands: the
events that a page hears, and what they do. The pages are served by this driver on loopback. FLINT is the launcher of a flint_runtime folder.
"""

import http.server
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402
from input_test import Page  # noqa: E402

LOG = """window.seen = []; const $ = id => document.getElementById(id);
const hear = (target, types, tell) => { for (const type of types.split(' ')) target.addEventListener(type, e => seen.push(tell(e))); };"""
# 20 px of Noto Sans Mono is 12 px a character.
MONO = "font: 20px/30px monospace; padding: 0; border: 0; margin: 0;"
PAGES = {
    "/pointer": f"""<!doctype html><title>Pointer</title><style>body {{ margin: 0 }} div {{ position: absolute; top: 0; width: 100px; height: 100px }} #b {{ left: 200px }}
#a:hover {{ color: rgb(1, 2, 3) }} #a:active {{ color: rgb(4, 5, 6) }}</style><div id=a>a</div><div id=b>b</div><script>{LOG}
hear(document, 'pointermove mousemove pointerdown mousedown pointerup mouseup click auxclick dblclick contextmenu',
  e => [e.type, e.target.id, e.button, e.buttons, e.detail]);</script>""",
    "/wheel": f"""<!doctype html><title>Wheel</title><style>body {{ margin: 0; height: 5000px }} #box {{ width: 200px; height: 200px; overflow: auto }} #box div {{ height: 300px }}
iframe {{ position: absolute; left: 300px; top: 0; width: 200px; height: 200px; border: 0 }}</style><div id=box><div></div></div>
<iframe id=f srcdoc="<!doctype html><body style='margin: 0; height: 260px'>"></iframe><script>{LOG}
hear(document, 'wheel', e => [e.target.id, e.deltaX, e.deltaY, e.deltaMode, e.constructor.name, e instanceof MouseEvent, e.isTrusted]);</script>""",
    "/keys": f"""<!doctype html><title>Keys</title><body style="height: 5000px"><input id=t><input id=c type=checkbox><button id=b>b</button><a id=l href="#x">l</a>
<select id=s><option>alpha<option>beta<option disabled>bravo<option>bingo</select><input id=n type=number value=5>
<script>{LOG}hear(document, 'keydown keypress keyup beforeinput input change click', e => [e.type, e.key ?? e.data ?? null, e.code ?? e.inputType ?? null]);
document.addEventListener('keydown', e => {{ window.last = [e.keyCode, e.which, e.location, e.repeat, e.shiftKey, e.ctrlKey, e.altKey, e.metaKey, e.getModifierState('AltGraph'), e.isTrusted]; }});</script>""",
    "/text": f"""<!doctype html><title>Text</title><style>* {{ {MONO} }} input, textarea {{ position: absolute; left: 0; width: 600px; height: 30px }} #t {{ top: 0 }} #p {{ top: 50px }} #m {{ top: 100px; height: 90px; resize: none }}</style>
<input id=t value="one two  three.four"><input id=p type=password value="secret words"><textarea id=m>first line
x
third</textarea><script>{LOG}
hear(document, 'beforeinput input', e => [e.type, e.inputType, e.data]); hear(document, 'select', e => ['select', e.target.id]);
hear(document, 'copy cut paste', e => [e.type, e.target.id, e.clipboardData.getData('text'), [...e.clipboardData.types], e.constructor.name, e.isTrusted]);
const at = (id = 't') => [$(id).selectionStart, $(id).selectionEnd, $(id).selectionDirection];</script>""",
    "/code": f"""<!doctype html><title>Code</title><form id=form action="/done" method=get>{"".join(f'<input class=digit id=d{n} name=d{n} maxlength=1 inputmode=numeric>' for n in range(6))}</form>
<script>{LOG}const digits = [...document.querySelectorAll('.digit')];
digits.forEach((digit, n) => {{
  digit.addEventListener('input', () => {{ if (digit.value && digits[n + 1]) digits[n + 1].focus(); if (digits.every(d => d.value)) $('form').requestSubmit(); }});
  digit.addEventListener('keydown', e => {{ if (e.key === 'Backspace' && !digit.value && n) digits[n - 1].focus(); }});
  digit.addEventListener('paste', e => {{ e.preventDefault(); [...e.clipboardData.getData('text/plain').trim()].forEach((c, i) => {{ if (digits[n + i]) {{ digits[n + i].value = c; }} }});
    if (digits.every(d => d.value)) $('form').requestSubmit(); }});
}});
digits[0].focus();</script>""",
    "/done": "<!doctype html><title>Done</title><p id=done>done",
    "/frame": f"""<!doctype html><title>Frame</title><style>body {{ margin: 0 }} iframe {{ position: absolute; left: 100px; top: 100px; width: 400px; height: 100px; border: 0 }}</style>
<iframe id=f srcdoc="<!doctype html><style>* {{ {MONO} }}</style><input id=t value='inner words'>"></iframe><script>{LOG}
const inner = () => $('f').contentDocument.getElementById('t');</script>""",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path.split("?")[0], "")
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body.encode())))
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


class Hand(Page):
    """A page, and the hand on it."""

    def open(self, path):
        self.flint.ask("navigate", url=self.origin + path)

    def do(self, *events):
        return self.flint.ask("input", events=list(events))

    def same_after(self, events, source, wanted, what):
        self.run("() => { seen.length = 0; }")
        done = self.do(*events)
        seen = self.run(source) if isinstance(done, dict) else done
        check(seen == wanted, what, seen)

    def tap(self, key, code="", text="", **more):
        """A key that goes down and up."""
        down = {"type": "keyDown", "key": key, "code": code, **({"text": text} if text else {}), **more}
        up = {"type": "keyUp", "key": key, "code": code, **{name: value for name, value in more.items() if name == "modifiers"}}
        return [down, up]


def move(x, y, **more):
    return {"type": "move", "x": x, "y": y, **more}


def down(x, y, button="left", **more):
    return {"type": "down", "x": x, "y": y, "button": button, **more}


def up(x, y, button="left", **more):
    return {"type": "up", "x": x, "y": y, "button": button, **more}


def press(x, y, button="left", **more):
    return [down(x, y, button, **more), up(x, y, button, **more)]


def edit(command, **more):
    return {"type": "edit", "command": command, **more}


def pointer(page):
    page.open("/pointer")
    check(page.do(move(10, 10)) == {"copied": None}, "input answers what was copied, which is nothing")
    page.same("() => [seen, $('a').matches(':hover'), getComputedStyle($('a')).color]",
              [[["pointermove", "a", -1, 0, 0], ["mousemove", "a", 0, 0, 0]], True, "rgb(1, 2, 3)"], "a move alone is told, and hovers")
    page.same_after([down(10, 10)], "() => [seen, $('a').matches(':active')]",
                    [[["pointerdown", "a", 0, 1, 0], ["mousedown", "a", 0, 1, 1]], True], "a button goes down where the pointer is, and stays so")
    page.same_after([move(210, 10)], "() => seen", [["pointermove", "b", -1, 1, 0], ["mousemove", "b", 0, 1, 0]], "a move with it held says so")
    page.same_after([up(210, 10)], "() => [seen.filter(s => !s[0].endsWith('move')), $('a').matches(':active')]",
                    [[["pointerup", "b", 0, 0, 0], ["mouseup", "b", 0, 0, 1], ["click", "", 0, 0, 1]], False], "released on another element it clicks what both are in")
    page.same_after(press(10, 10, "right"), "() => seen.filter(s => !s[0].endsWith('move'))",
                    [["pointerdown", "a", 2, 2, 0], ["mousedown", "a", 2, 2, 1], ["contextmenu", "a", 2, 2, 0], ["pointerup", "a", 2, 0, 0], ["mouseup", "a", 2, 0, 1], ["auxclick", "a", 2, 0, 1]],
                    "the right button asks for a menu and is no click")
    page.same_after([down(10, 10), down(10, 10, "right"), up(10, 10, "right"), up(10, 10)], "() => seen.filter(s => s[0].startsWith('pointer') && (s[2] !== -1))",
                    [["pointerdown", "a", 0, 1, 0], ["pointermove", "a", 2, 3, 0], ["pointermove", "a", 2, 1, 0], ["pointerup", "a", 0, 0, 0]],
                    "a second button while one is down is a move of the pointer")
    page.same_after(press(700, 500), "() => seen.map(s => [s[0], s[1]])", [[t, ""] for t in ["pointermove", "mousemove", "pointerdown", "mousedown", "pointerup", "mouseup", "click"]],
                    "where the page has no box its root is told")
    time.sleep(0.6)
    page.same_after(press(10, 10) + press(11, 11) + press(11, 10), "() => seen.filter(s => s[0].endsWith('click')).map(s => [s[0], s[4]])",
                    [["click", 1], ["click", 2], ["dblclick", 2], ["click", 3]], "clicks near one another are counted in a row")
    time.sleep(0.6)
    page.run("() => { document.addEventListener('pointerdown', e => e.preventDefault()); }")
    page.same_after([move(5, 5), down(10, 10), move(12, 12), up(12, 12), move(5, 5)], "() => seen.map(s => s[0])",
                    ["pointermove", "mousemove", "pointermove", "mousemove", "pointerdown", "pointermove", "pointerup", "click", "pointermove", "mousemove"],
                    "a canceled pointerdown silences the mouse until the button is up, but not the click")
    page.open("/pointer")
    page.same_after([down(210, 10), move(-50, 900), up(-50, 900)], "() => seen.filter(s => s[0] !== 'pointermove').map(s => s.slice(0, 2))",
                    [["mousemove", "b"], ["pointerdown", "b"], ["mousedown", "b"], ["mousemove", ""], ["pointerup", ""], ["mouseup", ""], ["click", ""]], "with a button held the page hears of the pointer out of the view too")
    page.do(move(10, 10), {"type": "out"})
    page.same("() => $('a').matches(':hover')", False, "out of the view nothing is hovered")
    page.same_after([up(10, 10)], "() => seen", [], "a release of a button that is not down is nothing")
    page.open("/pointer")
    page.run("() => { addEventListener('mousedown', e => { window.mods = [e.shiftKey, e.ctrlKey, e.altKey, e.metaKey, e.getModifierState('CapsLock')]; }); }")
    page.do(*press(10, 10, modifiers=["Shift", "Alt", "CapsLock"]))
    page.same("() => mods", [True, False, True, False, True], "a mouse event has the modifiers")


def wheel(page):
    page.open("/wheel")
    turn = {"type": "wheel", "x": 50, "y": 50, "dx": 0, "dy": 60}
    page.same_after([turn], "() => [seen, $('box').scrollTop, scrollY]", [[["", 0, 60, 0, "WheelEvent", True, True]], 60, 0], "the wheel scrolls the box under the pointer, and is told")
    page.same_after([turn, turn], "() => [$('box').scrollTop, scrollY]", [100, 60], "and what is around it once that is at its end")
    page.do({**turn, "dy": -500}, {**turn, "dy": -500})
    page.same("() => [$('box').scrollTop, scrollY]", [0, 0], "and back")
    page.do({**turn, "x": 350, "dy": 50}, {**turn, "x": 350, "dy": 50}, {**turn, "x": 350, "dy": 50})
    page.same("() => [$('f').contentWindow.scrollY, scrollY]", [60, 50], "a frame's document comes before the one around it")
    page.run("() => { $('box').addEventListener('wheel', e => e.preventDefault(), {passive: false}); scrollTo(0, 0); }")
    page.do(turn)
    page.same("() => [$('box').scrollTop, scrollY]", [0, 0], "a canceled wheel scrolls nothing")


def keys(page):
    page.open("/keys")
    page.run("() => { $('t').focus(); }")
    page.same_after(page.tap("a", "KeyA", "a"), "() => [seen, $('t').value]",
                    [[["keydown", "a", "KeyA"], ["keypress", "a", "KeyA"], ["beforeinput", "a", "insertText"], ["input", "a", "insertText"], ["keyup", "a", "KeyA"]], "a"],
                    "a letter is a key with its text")
    page.same("() => last", [65, 65, 0, False, False, False, False, False, False, True], "with the number that older scripts know it by")
    page.do(*page.tap("É", "KeyE", "É", modifiers=["Shift", "AltGraph"], repeat=True))
    page.same("() => [last, $('t').value]", [[69, 69, 0, True, True, False, False, False, True, True], "aÉ"], "modifiers and repetition are told")
    numbers = [("1", "Digit1", 49), ("!", "Digit1", 49), ("é", "Digit2", 50), ("ф", "KeyA", 65), ("a", "KeyQ", 65), ("1", "Numpad1", 97), ("End", "Numpad1", 35), (" ", "", 32), ("F5", "F5", 116),
               ("F", "KeyF", 70), ("Ö", "Semicolon", 186), ("Dead", "", 0)]
    for key, code, number in numbers:
        page.do(*page.tap(key, code))
        page.same("() => last.slice(0, 2)", [number, number], f"the number of {key!r} at {code or 'no place'} is {number}")
    page.do(*page.tap(";", "Semicolon", ";"), *page.tap("Shift", "ShiftRight"))
    page.same("() => last.slice(0, 3)", [16, 16, 2], "and on which side a key is")
    page.same_after(page.tap("c", "KeyC", modifiers=["Control"]), "() => [seen, $('t').value]", [[["keydown", "c", "KeyC"], ["keyup", "c", "KeyC"]], "aÉ;"], "a key without text types nothing")
    page.run("() => { $('t').addEventListener('keydown', e => e.preventDefault(), {once: true}); }")
    page.same_after(page.tap("b", "KeyB", "b"), "() => [seen.map(s => s[0]), $('t').value]", [["keydown", "keyup"], "aÉ;"], "a canceled keydown types nothing")
    page.same_after([{"type": "text", "text": "日本"}], "() => [seen, $('t').value]", [[["beforeinput", "日本", "insertText"], ["input", "日本", "insertText"]], "aÉ;日本"], "text without a key has no key's events")
    space = page.tap(" ", "Space", " ")
    page.run("() => { $('c').focus(); }")
    page.same_after(space[:1], "() => [seen.map(s => s[0]), $('c').checked]", [["keydown", "keypress"], False], "the space bar on a checkbox does nothing as it goes down")
    page.same_after(space[1:], "() => [seen.map(s => s[0]), $('c').checked]", [["keyup", "click", "input", "change"], True], "and clicks it as it goes up")
    page.run("() => { $('b').focus(); $('b').addEventListener('keyup', e => e.preventDefault(), {once: true}); }")
    page.same_after(space, "() => seen.map(s => s[0])", ["keydown", "keypress", "keyup"], "a canceled keyup clicks no button")
    page.same_after(space, "() => seen.map(s => s[0])", ["keydown", "keypress", "keyup", "click"], "another does")
    page.do(space[0])
    page.same("() => $('b').matches(':active')", True, "a button is active while the space bar is down on it")
    page.do(*page.tap("Tab", "Tab"), space[1])
    page.same("() => [$('b').matches(':active'), document.activeElement.id]", [False, "l"], "and no more once the focus went on")
    page.run("() => { $('t').focus(); $('t').addEventListener('keydown', () => $('b').focus(), {once: true}); }")
    page.same_after(page.tap("Enter", "Enter"), "() => seen.map(s => s[0])", ["keydown", "keypress", "keyup"], "a key that moves the focus to a button does not press it")
    page.run("() => { $('l').focus(); }")
    page.same_after(space, "() => [seen.map(s => s[0]), location.hash, scrollY > 300]", [["keydown", "keypress", "keyup"], "", True], "a link it does not follow: the page scrolls")
    page.run("() => { scrollTo(0, 0); $('s').focus(); }")
    page.do(*page.tap("b", "KeyB", "b"))
    first = page.run("() => $('s').value")
    page.do(*page.tap("b", "KeyB", "b"))
    check([first, page.run("() => $('s').value")] == ["beta", "bingo"], "a letter chooses the next option that begins with it", first)
    page.run("() => { $('n').focus(); }")
    page.do(*page.tap("ArrowUp", "ArrowUp", command="moveUp"), *page.tap("ArrowUp", "ArrowUp"))
    page.same("() => $('n').value", "7", "an arrow steps a number, whatever its command")
    page.run("() => { document.activeElement.blur(); scrollTo(0, 0); }")
    page.do(*page.tap("PageDown", "PageDown"))
    page.same("() => scrollY", 680, "PageDown scrolls by a page")
    page.do(*page.tap("PageUp", "PageUp"), *page.tap("Tab", "Tab", modifiers=["Shift"]))
    page.same("() => [scrollY, document.activeElement.id]", [0, "s"], "PageUp goes back, and Shift with Tab to the element before the last that had the focus")


def selecting(page):
    page.open("/text")
    page.do(*press(50, 15))
    page.same("() => [document.activeElement.id, at()]", ["t", [4, 4, "none"]], "a click puts the insertion point at the nearest edge of a character")
    page.same_after([down(0, 15), move(30, 15), move(85, 200)], "() => [at(), seen.filter(s => s[0] === 'select')]", [[0, 7, "forward"], [["select", "t"]]],
                    "a button that is held selects, though the pointer leaves the field")
    page.do(move(0, 15), up(0, 15), move(200, 15))
    page.same("() => at()", [0, 0, "none"], "back to its beginning, and no further once the button is up")
    page.do(*press(84, 15), *press(24, 15, modifiers=["Shift"]))
    page.same("() => at()", [2, 7, "backward"], "a click with Shift selects up to it")
    time.sleep(0.6)
    page.do(*press(60, 15), *press(60, 15))
    page.same("() => at()", [4, 7, "none"], "a double click selects a word")
    page.do(*press(60, 15))
    page.same("() => at()", [0, 19, "none"], "a third one the line")
    time.sleep(0.6)
    page.do(*press(60, 15), down(60, 15), move(130, 15), up(130, 15))
    page.same("() => at()", [4, 14, "forward"], "a double click that is dragged selects by words")
    page.do(*press(14, 145))
    page.same("() => [document.activeElement.id, at('m')]", ["m", [12, 12, "none"]], "a click finds its line")
    time.sleep(0.6)
    page.do(*press(30, 65), *press(30, 65))
    page.same("() => at('p')", [0, 12, "none"], "a double click tells no word of a password")
    steps = [("moveEnd", [19, 19, "none"]), ("moveWordBackward", [15, 15, "none"]), ("selectWordBackward", [14, 15, "backward"]), ("selectBackward", [13, 15, "backward"]),
             ("moveForward", [15, 15, "none"]), ("selectStart", [0, 15, "backward"]), ("selectEnd", [15, 19, "forward"]), ("moveBackward", [15, 15, "none"]),
             ("moveLineStart", [0, 0, "none"]), ("moveWordForward", [3, 3, "none"]), ("selectLineEnd", [3, 19, "forward"]), ("selectAll", [0, 19, "none"])]
    page.run("() => { $('t').focus(); }")
    for command, wanted in steps:
        page.do(edit(command))
        page.same("() => at()", wanted, command)
    page.run("() => { $('m').focus(); $('m').setSelectionRange(3, 3); }")
    page.do(edit("moveDown"), edit("selectDown"))
    page.same("() => at('m')", [12, 14, "forward"], "by lines, as far into each as it may be")
    page.do(*page.tap("ArrowLeft", "ArrowLeft"), *page.tap("ArrowRight", "ArrowRight", modifiers=["Shift"]))
    page.same("() => at('m')", [12, 13, "forward"], "an arrow with Shift selects where no command is named")


def arrows(page):
    """An arrow key goes where it points, in text from either side (docs/specification.md §8.2)."""
    page.open("/text")
    fields = [("input", "rtl", "\u0633\u0644\u0627\u0645"), ("textarea", "rtl", "\u05e9\u05dc\u05d5\u05dd"), ("textarea", "auto", "\u0633\u0644\u0627\u0645"), ("input", "auto", "\u05e9\u05dc\u05d5\u05dd"), ("input", "ltr", "\u0633\u0644\u0627\u0645")]
    make = "(tag, dir, text) => { const e = document.createElement(tag); e.id = 'a'; e.dir = dir; document.body.prepend(e); e.value = text; e.focus(); e.setSelectionRange(0, 0); }"
    for tag, direction, text in fields:
        name = f"{tag} dir={direction}"
        page.flint.ask("evaluate", source=make, args=[tag, direction, text])
        page.do(*page.tap("ArrowLeft", "ArrowLeft"), *page.tap("ArrowLeft", "ArrowLeft"))
        page.same("() => at('a')", [2, 2, "none"], f"{name}: the left arrow goes on in a word from the right")
        page.do(*page.tap("ArrowRight", "ArrowRight", modifiers=["Shift"]))
        page.same("() => at('a')", [1, 2, "backward"], f"{name}: the right one with Shift selects back")
        page.do(*page.tap("ArrowLeft", "ArrowLeft"))
        # What is selected gives way to the end that is on the left in a field from the right, and to the start in the other.
        page.same("() => at('a')", [1, 1, "none"] if direction == "ltr" else [2, 2, "none"], f"{name}: an arrow without Shift leaves the selection")
        check(page.flint.ask("key", key="ArrowRight") == {}, f"{name}: a key of the program's")
        page.same("() => at('a')", [0, 0, "none"] if direction == "ltr" else [1, 1, "none"], f"{name}: goes the same way")
        page.run("() => $('a').remove()")
    words = "\u06cc\u06a9 \u062f\u0648 \u0633\u0647"
    for direction, left, right in [("rtl", "moveWordBackward", "moveWordForward"), ("ltr", "moveWordBackward", "moveWordForward")]:
        page.flint.ask("evaluate", source=make, args=["input", direction, words])
        page.run("() => $('a').setSelectionRange(3, 3)")
        page.do(*page.tap("ArrowLeft", "ArrowLeft", modifiers=["Control"], command=left))
        page.same("() => at('a')", [5, 5, "none"] if direction == "rtl" else [0, 0, "none"], f"dir={direction}: by words with the left arrow, in the field's direction")
        page.run("() => $('a').setSelectionRange(3, 3)")
        page.do(*page.tap("ArrowRight", "ArrowRight", modifiers=["Control", "Shift"], command=right.replace("move", "select")))
        page.same("() => at('a')", [0, 3, "backward"] if direction == "rtl" else [3, 5, "forward"], f"dir={direction}: and with Shift and the right one")
        page.run("() => $('a').setSelectionRange(3, 3)")
        page.do(*page.tap("ArrowLeft", "ArrowLeft", modifiers=["Meta"], command="moveLineStart"))
        page.same("() => at('a')", [8, 8, "none"] if direction == "rtl" else [0, 0, "none"], f"dir={direction}: to the left end of the line, where a system has a key for it")
        page.run("() => $('a').setSelectionRange(3, 3)")
        page.do(*page.tap("ArrowRight", "ArrowRight", modifiers=["Meta", "Shift"], command="selectLineEnd"), edit("moveLineStart"))
        page.same("() => at('a')", [0, 0, "none"], f"dir={direction}: and Home's command without an arrow to its start")
        page.run("() => $('a').setSelectionRange(3, 3)")
        page.do(*page.tap("b", "KeyB", modifiers=["Control"], command="moveBackward"), edit("moveWordForward"))
        page.same("() => at('a')", [5, 5, "none"], f"dir={direction}: a command with another key or none goes by the order of the text")
        page.run("() => $('a').remove()")


def editing(page):
    page.open("/text")
    page.run("() => { $('t').focus(); $('t').setSelectionRange(8, 8); }")
    page.same_after([edit("deleteWordForward")], "() => [seen, $('t').value]", [[["beforeinput", "deleteWordForward", None], ["input", "deleteWordForward", None]], "one two .four"], "a word is deleted on")
    page.do(edit("deleteWordBackward"))
    page.same("() => $('t').value", "one .four", "and back")
    page.do(edit("deleteLineEnd"), edit("deleteBackward"))
    page.same("() => $('t').value", "one", "and to the end of the line, and a character")
    page.run("() => { $('t').select(); }")
    check(page.do(edit("copy")) == {"copied": "one"}, "what is selected is copied")
    page.same_after([edit("cut")], "() => [seen, $('t').value]",
                    [[["cut", "t", "", [], "ClipboardEvent", True], ["beforeinput", "deleteByCut", None], ["input", "deleteByCut", None]], ""], "and cut, which is told")
    page.same_after([{"type": "keyDown", "key": "v", "code": "KeyV", "modifiers": ["Control"], "command": "paste", "text": "two\nlines"}], "() => [seen, $('t').value]",
                    [[["paste", "t", "two\nlines", ["text/plain"], "ClipboardEvent", True], ["beforeinput", "insertFromPaste", "twolines"], ["input", "insertFromPaste", "twolines"]], "twolines"],
                    "a paste brings its text, in one line for a field of one")
    page.run("() => { $('t').addEventListener('copy', e => { e.clipboardData.setData('text', 'another'); e.preventDefault(); }); $('t').addEventListener('paste', e => { e.clipboardData.setData('text', 'x'); window.still = e.clipboardData.getData('text'); window.kept = e.clipboardData; e.preventDefault(); }); }")
    check(page.do(edit("copy")) == {"copied": "another"}, "a page may give another text to copy")
    page.do(edit("paste", text="kept out"))
    page.same("() => [still, $('t').value]", ["kept out", "twolines"], "what is pasted it only reads, and may keep out")
    page.run("() => { $('p').focus(); $('p').select(); }")
    check(page.do(edit("copy")) == {"copied": None}, "a password is not copied")
    page.do(edit("deleteWordBackward"), {"type": "text", "text": "new"})
    page.same("() => $('p').value", "new", "but may be replaced")
    page.run("() => { $('m').focus(); window.much = 1 << 19; $('m').addEventListener('copy', e => { e.clipboardData.setData('text', 'é'.repeat(much)); e.preventDefault(); }); }")
    check(len(page.do(edit("copy"))["copied"]) == 1 << 19, "1 MiB is copied")
    page.run("() => { much += 1; }")
    check(page.do({"type": "text", "text": "before"}, edit("copy"), {"type": "text", "text": "after"}) == "RESOURCE_LIMIT", "more than that is RESOURCE_LIMIT")
    page.same("() => $('m').value.includes('before') && !$('m').value.includes('after')", True, "which leaves the page, and ends the list")
    page.run("() => { $('m').blur(); }")
    check(page.do(edit("paste", text="nowhere"), {"type": "text", "text": "nowhere"}) == {"copied": None}, "text without a field goes nowhere, as a person's does")
    page.same("() => { const t = new DataTransfer(); t.setData('Text', 'a'); t.setData('text/html', '<b>'); t.setData('URL', '#c\\r\\nhttps://a.test/\\r\\nhttps://b.test/'); "
              "const before = [t.getData('text/plain'), t.getData('url'), [...t.types]]; t.clearData('text'); return [...before, [...t.types], t.getData('text')]; }",
              ["a", "https://a.test/", ["text/plain", "text/html", "text/uri-list"], ["text/html", "text/uri-list"], ""], "a DataTransfer of script's own keeps texts by format")


def code(page):
    """A one-time code in six fields, each of which hands on to the next: typed, mended, and pasted."""
    page.open("/code")
    page.do(*[event for digit in "123" for event in page.tap(digit, f"Digit{digit}", digit)])
    page.same("() => [digits.map(d => d.value).join(), document.activeElement.id]", ["1,2,3,,,", "d3"], "each digit goes on to the next field")
    page.do(*page.tap("Backspace", "Backspace"), *page.tap("Backspace", "Backspace"))
    page.same("() => [digits.map(d => d.value).join(), document.activeElement.id]", ["1,,,,,", "d1"], "and may be taken back")
    page.do(*[event for digit in "23456" for event in page.tap(digit, f"Digit{digit}", digit)])
    check(page.url() == "/done?d0=1&d1=2&d2=3&d3=4&d4=5&d5=6", "the last one sends the form, and input waits for where it goes", page.url())
    page.open("/code")
    page.do(edit("paste", text=" 654321 "))
    check(page.url() == "/done?d0=6&d1=5&d2=4&d3=3&d4=2&d5=1", "a pasted code fills them all", page.url())


def framed(page):
    page.open("/frame")
    page.do(down(100, 115), move(137, 115), up(137, 115), *page.tap("x", "KeyX", "x"))
    page.same("() => [inner().value, inner().selectionStart, $('f').contentDocument.activeElement.id]", ["xer words", 1, "t"], "a frame's field is selected in and typed into")
    page.do(down(100, 115), move(5, 115), up(5, 115))
    page.same("() => [inner().selectionStart, inner().selectionEnd]", [0, 0], "a selection in it follows the pointer out of the frame")
    page.run("() => { $('f').style.cssText = 'transform: scale(2); transform-origin: 0 0'; inner().focus(); }")
    page.do(*press(100 + 2 * 37, 100 + 2 * 15))
    page.same("() => inner().selectionStart", 3, "a frame that is transformed is pressed where it is seen")
    page.run("() => { $('f').style.cssText = ''; }")
    page.run("() => { for (const [name, where] of [['outer', document], ['inner', $('f').contentDocument]]) hear(where, 'mousedown mousemove mouseup', e => [name, e.type, e.clientX]); }")
    page.same_after([down(110, 115), move(20, 20), up(20, 20), move(21, 20)], "() => seen", [["outer", "mousemove", 110], ["inner", "mousemove", 10], ["inner", "mousedown", 10], ["inner", "mousemove", -80], ["inner", "mouseup", -80], ["outer", "mousemove", 21]],
                    "what goes down in a frame is the frame's until it is up")


def refused(page):
    page.open("/pointer")
    for events, what in [([], "no events"), ([{"type": "hover", "x": 1, "y": 1}], "an unknown type"), ([move(1, 1, button="left")], "a member of another type"),
                         ([{"type": "down", "x": 1, "y": 1}], "a missing button"), ([move("1", 1)], "a place that is no number"), ([edit("undo")], "an unknown command"),
                         ([edit("copy", text="a")], "a text that no paste brings"), ([edit("paste")], "a paste without its text"), ([edit("deleteUp")], "a step that deletes nothing"),
                         ([move(1, 1, modifiers=["Shift", "Shift"])], "a modifier twice"), ([{"type": "keyDown", "key": ""}], "a key without a name"),
                         ([move(1, 1)] * 257, "more than 256 events"), ([move(1, 1), {"type": "up"}], "one bad event among good ones")]:
        check(page.do(*events) == "INVALID_REQUEST", f"{what}: INVALID_REQUEST")
    page.same("() => seen", [], "and nothing of it was done")
    check(page.do(*[move(1, 1)] * 256) == {"copied": None}, "256 events are taken")


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    parts = [pointer, wheel, keys, selecting, arrows, editing, code, framed, refused]
    for part in [part for part in parts if len(sys.argv) < 3 or part.__name__ in sys.argv[2:]]:
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launcher_of(sys.argv[1]), [origin], folder)
            try:
                if part is pointer:
                    check(flint.ask("input", events=[move(1, 1)]) == "NO_DOCUMENT", "input without a document is NO_DOCUMENT")
                part(Hand(flint, origin))
            except (AssertionError, KeyError, TypeError, ValueError) as error:
                check(False, f"{part.__name__} went to its end", repr(error))
            check(flint.close() == 0, f"{part.__name__}: flint ends with 0")
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
