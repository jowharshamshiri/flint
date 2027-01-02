"""What a page is drawn with for the user who sees it live, and never in a screenshot (docs/specification.md F12): the insertion point, the
selection of a field, the open list of a drop-down box and the message of a field that is not valid; and the shape of the pointer.

    live_test.py CASES CODEC FONT [NAME...]

CASES is the runner (tests/live/src), which does the events that it is given and writes the pixels after each step; CODEC the codec helper
(crates/flint/native/codec), and FONT a font of the folder that it has its fonts from. With NAMEs only those cases run. LIVE_OUT, a folder, gets
each picture as a PNG.
"""

import json
import os
import struct
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor

# Descriptors 3 and 4 are for what is started: were they free, Python would put the pipe there that it learns of a failed start by.
while os.open(os.devnull, os.O_RDONLY) < 5:
    pass

W, H = 400, 300
SELECTED = (0xB4, 0xD5, 0xFE)
AT = (0x19, 0x67, 0xD2)
STYLE = "<!doctype html><style>body { margin: 0; font: 20px/30px monospace } input, textarea, select { position: absolute; left: 10px; font: inherit; margin: 0; padding: 0; border: 0; outline: 0; background: #fff; color: #f00 } %s</style>"
FAILURES = []


def check(good, what, seen=None):
    if not good:
        FAILURES.append(what)
        print(f"FAIL {what}: {seen}")


class Picture:
    def __init__(self, width, height, data):
        self.width, self.height, self.data = width, height, data

    def at(self, x, y):
        start = (y * self.width + x) * 4
        return tuple(self.data[start:start + 3])

    def box(self, wanted):
        """The smallest box around the pixels of a color: left, top, and past its right and bottom; None without one."""
        found = [(x, y) for y in range(self.height) for x in range(self.width) if self.at(x, y) == wanted]
        return (min(x for x, _ in found), min(y for _, y in found), max(x for x, _ in found) + 1, max(y for _, y in found) + 1) if found else None

    def differs(self, other):
        found = [(x, y) for y in range(self.height) for x in range(self.width) if self.at(x, y) != other.at(x, y)]
        return (min(x for x, _ in found), min(y for _, y in found), max(x for x, _ in found) + 1, max(y for _, y in found) + 1) if found else None

    def save(self, name):
        folder = os.environ.get("LIVE_OUT")
        if folder:
            rows = b"".join(b"\0" + self.data[y * self.width * 4:(y + 1) * self.width * 4] for y in range(self.height))
            chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
            with open(os.path.join(folder, name + ".png"), "wb") as out:
                out.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.width, self.height, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def shown(name, html, steps, scale=100, view=(W, H)):
    """What the user sees after the page has loaded, and after each step: what it says, the still picture, the live one, and what floats."""
    cases, codec, font = sys.argv[1:4]
    jobs, answers = os.pipe(), os.pipe()
    helper = subprocess.Popen([codec, os.path.dirname(font)], stdin=jobs[0], stdout=answers[1], stderr=subprocess.DEVNULL)
    place = lambda: (os.dup2(jobs[1], 3), os.dup2(answers[0], 4))
    page = subprocess.Popen([cases], stdin=subprocess.PIPE, stdout=subprocess.PIPE, preexec_fn=place, pass_fds=(3, 4, *jobs, *answers))
    for end in (*jobs, *answers):
        os.close(end)
    data, _ = page.communicate(json.dumps({"view": [*view, scale], "html": html, "steps": steps}).encode(), timeout=60)
    helper.wait(timeout=10)
    out = []
    while data:
        line, data = data.split(b"\n", 1)
        said = json.loads(line)
        sizes = [view, tuple(said["size"])] + ([tuple(said["float"][2:])] if said["float"] else [])
        pictures = []
        for index, (width, height) in enumerate(sizes):
            pictures.append(Picture(width, height, data[:width * height * 4]))
            pictures[-1].save(f"{name}-{len(out)}-{['still', 'live', 'float'][index]}")
            data = data[width * height * 4:]
        out.append((said, *pictures, *([None] if len(pictures) == 2 else [])))
    check(page.returncode == 0 and len(out) == len(steps) + 1, f"{name}: every step is shown", (page.returncode, len(out)))
    return out


def press(x, y, **more):
    return [{"type": "down", "x": x, "y": y, "button": "left", **more}, {"type": "up", "x": x, "y": y, "button": "left", **more}]


def key(name, text="", **more):
    return [{"type": "keyDown", "key": name, **({"text": text} if text else {}), **more}, {"type": "keyUp", "key": name}]


def edit(command):
    return [{"type": "edit", "command": command}]


def field(name):
    steps = [press(50, 25), edit("selectWordForward"), edit("moveEnd"), edit("selectAll") + edit("deleteForward"), [{"type": "down", "x": 300, "y": 200, "button": "left"}]]
    seen = shown(name, STYLE % "input { top: 10px; width: 120px; height: 30px; overflow: hidden }" + "<input value='one two three four' placeholder=hint>", steps)
    at = lambda step: seen[step][1].differs(seen[step][2])
    check(at(0) is None, "a field without the focus has no insertion point", at(0))
    x = at(1)
    check(x and x[2] - x[0] == 1 and x[0] == 46 and 20 <= x[3] - x[1] <= 30 and seen[1][2].at(x[0], x[1]) == (255, 0, 0), "a click shows one, a pixel wide, in the field's color", x)
    check(seen[2][2].box(SELECTED) and seen[2][2].box(SELECTED)[0] == 46 and seen[2][2].box(SELECTED)[2] <= 46 + 48, "what is selected is lit", seen[2][2].box(SELECTED))
    check(at(3) and at(3)[2] <= 131 and at(3)[0] >= 120 and seen[3][2].box(SELECTED) is None, "at the end of a long text it is in view", at(3))
    check(at(4) and at(4)[0] == 10 and seen[4][2].at(*at(4)[:2]) == (255, 0, 0), "in an empty field it is at the start, over the hint and not in its gray", at(4))
    check(at(5) is None, "and it is gone with the focus", at(5))


def letters(name):
    """A word of Persian before one of Latin, in a field from the left: where the insertion point is at each place, and what a selection over both covers."""
    word, rest = "\u06af\u0646\u062c\u200c\u0647\u0627", " abc"
    moves = [edit("moveStart")] + [edit("moveForward")] * len(word + rest)
    select = edit("moveStart") + edit("moveForward") + edit("selectWordForward") + edit("selectForward") + edit("selectForward")
    html = STYLE % "input { top: 10px; width: 300px; height: 30px; font: 20px/30px sans-serif }" + f"<meta charset=utf-8><input value='{word}{rest}'>"
    seen = shown(name, html, [press(200, 25)] + moves + [select, edit("moveEnd") + [{"type": "text", "text": "\u06cc"}]])
    at = [step[1].differs(step[2]) for step in seen[2:3 + len(word)]]
    across = [place[0] for place in at if place]
    # The word is read from the right, and its non-joiner has no width: the places go left. At its end the Latin text goes on, to the right of it.
    check(len(across) == len(at) and across[:-1] == sorted(across[:-1], reverse=True) and len(set(across)) == len(word) - 1 and across[-2] > 10 and across[-1] == across[0],
          "in a word from the right the insertion point goes left from letter to letter", across)
    check(all(place[2] - place[0] == 1 and place[3] - place[1] >= 20 and 10 <= place[1] and place[3] <= 40 for place in at if place), "a pixel wide and within the field", at)
    end = seen[3 + len(word)][1].differs(seen[3 + len(word)][2])
    check(end and end[0] > across[0], "and then right, past the word, in Latin text", (end, across[0]))
    lit = seen[3 + len(word + rest)][2].box(SELECTED)
    check(lit and lit[0] <= 10 and lit[2] > across[0] + 5, "a selection from within the word into the Latin one covers both", lit)
    gap = {seen[3 + len(word + rest)][2].at(x, 12) for x in range(across[1] + 1, across[0])}
    check(SELECTED not in gap, "but not the first letter, which is between them", gap)
    last = seen[4 + len(word + rest)]
    check(last[1].differs(seen[0][1]) is not None and last[1].differs(last[2]) is not None, "a letter that is typed at the end is shown, with the insertion point", last[1].differs(seen[0][1]))


def spots(name):
    """Place 4 of a text that turns at it, which is shown after the space before it where an arrow key led there, and else where its Hebrew begins."""
    script = "onkeydown=\"if (key == 'F2') setSelectionRange(4, 4); if (key == 'F3') style.width = '310px'\"".replace("key ==", "event.key ==")
    html = STYLE % "input { top: 10px; width: 300px; height: 30px }" + f"<meta charset=utf-8><input value='abc \u05d0\u05d1\u05d2 de' {script}>"
    right = key("ArrowRight")
    there = edit("moveStart") + right * 4
    seen = shown(name, html, [press(200, 25) + edit("moveStart") + right * 3, right, right, there + key("F2"), there, key("F3"), there, edit("moveForward") + edit("moveBackward"), key("ArrowLeft")])
    at = [step[1].differs(step[2]) for step in seen[1:]]
    check(all(at), "the insertion point is shown after each step", at)
    if not all(at):
        return
    x = [place[0] for place in at]
    check(x[0] == 46 and x[1] == 58, "the right arrow passes the space, 12px wide, and is beside it", x)
    check(x[2] > 58 and x[2] < x[3], "and then goes on into the Hebrew word", x)
    far = x[3]
    check(far > 58 + 20 and x[4] == 58, "a script that selects the same place has it shown where the Hebrew begins, and an arrow key again beside the space", x)
    check(x[5] == far and x[6] == 58 and x[7] == far, "as it is once the field is as wide no more, and where a command led there", x)
    check(x[8] < far, "from there the left arrow goes into the Hebrew word", x)


def lines(name):
    seen = shown(name, STYLE % "textarea { top: 10px; width: 200px; height: 120px; resize: none }" + "<textarea>ab\n\n\ncd</textarea>",
                 [press(15, 20) + edit("moveStart") + edit("moveDown"), edit("moveDown"), edit("selectAll")])
    tops = [seen[step][1].differs(seen[step][2]) for step in (1, 2)]
    check(tops[0] and tops[1] and tops[0][0] == tops[1][0] == 10 and tops[1][1] - tops[0][1] == 30, "lines without a character have their insertion points", tops)
    both = seen[3][2].box(SELECTED)
    check(both and both[1] < 40 and both[3] > 100, "a selection goes over several lines", both)


LIST = """<select style="top: %s; width: 150px; height: 30px" onchange="said = (said || []).concat('change ' + value)" onkeydown="said = (said || []).concat(event.key)"><option>alpha<optgroup label=Greek><option selected>beta<option disabled>gamma</optgroup><option>delta</select><script>var said = null;</script>"""


def choices(name):
    opens = press(50, 25)
    seen = shown(name, STYLE % "" + LIST % "10px", [opens, [{"type": "move", "x": 50, "y": 60}], press(50, 60), opens, key("ArrowDown") + key("Enter"), opens, opens, opens, press(350, 250)])
    place, menu = seen[1][0]["float"], seen[1][3]
    check(seen[0][0]["float"] is None and place and place[:2] == [10, 40] and place[2] >= 150, "a press on a drop-down box opens its list under it", place)
    check(menu and menu.at(0, 0) == menu.at(menu.width - 1, menu.height - 1) == (0x76, 0x76, 0x76) and menu.box(AT), "with a border all around, and the option that it has lit", menu and menu.box(AT))
    was, now = menu.box(AT), seen[2][3].box(AT)
    check(was and now and now[1] < was[1], "the pointer lights the option under it", (was, now))
    check(seen[3][0]["float"] is None and seen[3][0]["said"] == ["change alpha"], "and a click chooses it", seen[3][0])
    check(seen[4][0]["float"] and seen[4][3].box(AT) and seen[4][3].box(AT)[1] < 20, "it opens at the new one", seen[4][0])
    check(seen[5][0]["said"] == ["change alpha", "ArrowDown", "Enter", "change beta"], "the keys go on, past a group's label, and choose", seen[5][0]["said"])
    check([step[0]["float"] is not None for step in seen[6:9]] == [True, False, True], "another press on the box closes the list", [step[0]["float"] for step in seen[6:9]])
    check(seen[9][0]["float"] is None and len(seen[9][0]["said"]) == 4, "and so does one elsewhere, which chooses nothing", seen[9][0])


def closing(name):
    opens = press(50, 285)
    seen = shown(name, STYLE % "" + LIST % "270px", [opens, key("ArrowUp") + key("Escape"), key(" ", " "), key("d", "d") + key("Tab"), key("F4")])
    place = seen[1][0]["float"]
    check(place and place[1] + place[3] == 270, "without room under it a list opens above its box", place)
    check(seen[2][0]["float"] is None and seen[2][0]["said"] == ["ArrowUp", "Escape"], "Escape closes it and chooses nothing", seen[2][0])
    check(seen[3][0]["float"] is not None, "the space bar opens it", seen[3][0])
    check(seen[4][0]["float"] is None and seen[4][0]["said"][-2:] == ["Tab", "change delta"] or seen[4][0]["said"][-1:] == ["change delta"], "a letter finds an option, and Tab takes it", seen[4][0])


def framed(name):
    inner = "<body style='margin: 0'><select style='position: absolute; left: 5px; top: 7px; width: 100px; height: 20px; border: 0'><option>one<option>two</select>"
    seen = shown(name, STYLE % "iframe { position: absolute; left: 40px; top: 30px; border: 3px solid #0f0 }" + f'<iframe srcdoc="{inner}"></iframe>', [press(60, 50), press(60, 65), press(300, 250)])
    check(seen[1][0]["float"] and seen[1][0]["float"][:2] == [48, 60], "the list of a box in a frame is under it on the page", seen[1][0]["float"])
    check(seen[2][0]["float"] is None, "and a press on a row closes it", seen[2][0]["float"])


def long(name):
    options = "".join(f"<option>n{number}" for number in range(50))
    html = STYLE % "" + f"<select style='top: 0; width: 150px; height: 20px; font-size: 10px' onchange='said = value'>{options}</select><script>var said = null;</script>"
    wheel = [{"type": "wheel", "x": 50, "y": 100, "dx": 0, "dy": 120}]
    seen = shown(name, html, [press(50, 10), wheel, key("End"), key("PageUp"), key("Enter")])
    lit = [step[3].box(AT) if step[3] else None for step in seen]
    check(lit[1] and lit[1][1] < 3, "a long list opens at its option", lit[1])
    check(lit[2] is None and seen[2][0]["float"] == seen[1][0]["float"], "the wheel scrolls it, and its place stays", (lit[2], seen[2][0]["float"]))
    check(lit[3] and lit[3][3] >= seen[3][3].height - 3, "End goes to the last, in view at the bottom", lit[3])
    check(seen[5][0]["said"] == "n30" and seen[5][0]["float"] is None, "a page up is 19 rows, and Enter takes the one there", seen[5][0])


def fixed(name):
    """A row that cannot be chosen leaves the list open, by the pointer and by Enter."""
    html = STYLE % "" + LIST % "10px"
    row = lambda y: [{"type": "move", "x": 50, "y": y}]
    # The rows are 31 px high from 41 on: alpha, the group's label, beta, gamma, which is disabled, delta.
    seen = shown(name, html, [press(50, 25), press(50, 85), press(50, 150), row(150) + key("Enter"), press(50, 180)])
    check(all(step[0]["float"] for step in seen[1:5]), "a press on a label or a disabled row, and Enter there, leave the list open", [step[0]["float"] is not None for step in seen])
    check(seen[5][0]["float"] is None and seen[5][0]["said"][-1] == "change delta", "and another row is chosen then", seen[5][0])


def huge(name):
    """What floats is no larger than can be sent, at any scale: what is too long is cut."""
    long = "a long label " * 40
    options = "".join(f"<option>{long}{number}" for number in range(40))
    for scale in (100, 400):
        seen = shown(f"{name}{scale}", STYLE % "" + f"<select style='top: 10px; width: 100px'>{options}</select><script>var said = null;</script>", [press(50, 25), key("End"), key("Enter")], scale)
        place = seen[1][0]["float"]
        check(place and place[2] == W * scale // 100 and place[3] <= 2160, "a list is no wider than the view, nor higher than a picture", place)
        lit = seen[2][3].box(AT) if seen[2][3] else None
        check(lit and lit[3] <= seen[2][3].height and lit[3] > seen[2][3].height * 3 // 4, "and its last row comes into view", lit)
    seen = shown(f"{name}wide", STYLE % "" + f"<select style='top: 10px; left: 0; width: 1500px'>{options}</select>", [press(50, 25)], 400)
    check(seen[1][0]["float"] and seen[1][0]["float"][2] == 3840, "one of a wider box is as wide as a picture may be", seen[1][0]["float"])
    seen = shown(f"{name}row", STYLE % "" + "<select style='top: 10px; height: 30px; font-size: 900px'><option>a<option>b</select>", [press(50, 25)], 400)
    check(seen[1][0]["float"] and seen[1][0]["float"][3] == 2160, "a row that is higher than a picture is cut", seen[1][0]["float"])
    html = STYLE % "" + "<form><input id=i style='top: 10px; width: 200px; height: 30px'><button style='position: absolute; top: 100px'>go</button></form><script>i.setCustomValidity('%s')</script>"
    for text in ("words of it " * 500, "x" * 5000):
        seen = shown(f"{name}told", html % text, [press(20, 110)], 400)
        place = seen[1][0]["float"]
        check(place and place[2] <= 320 * 4 and place[3] <= H * 4, "a message is no higher than the view", place)


def message(name):
    seen = shown(name, STYLE % "" + "<form><input required style='top: 10px; width: 200px; height: 30px'><button style='position: absolute; top: 100px'>go</button></form>",
                 [press(20, 110), key("a", "a")])
    place = seen[1][0]["float"]
    check(place and place[:2] == [10, 40] and place[2] > 60 and seen[1][3].box((0, 0, 0)), "a field that is not valid says why", place)
    check(seen[1][1].differs(seen[1][2]), "and has the focus", None)
    check(seen[2][0]["float"] is None, "until the user types", seen[2][0])
    # A custom element says at what in it that is.
    html = STYLE % "" + (
        "<form><x-c tabindex=0 style='position: absolute; top: 10px; left: 10px; width: 200px; height: 30px'></x-c><button style='position: absolute; top: 150px'>go</button></form><script>"
        "customElements.define('x-c', class extends HTMLElement { static formAssociated = true; constructor() { super(); const own = this.attachInternals(); "
        "this.attachShadow({ mode: 'open' }).innerHTML = '<b style=\"position: absolute; top: 40px; left: 40px; width: 90px; height: 20px%s\">b</b>'; "
        "own.setValidity({ customError: true }, 'no', this.shadowRoot.firstChild); } })</script>")
    for hidden, wanted in (("", [50, 70]), ("; display: none", [10, 40])):
        seen = shown(f"{name}custom{len(hidden)}", html % hidden, [press(20, 160)])
        place = seen[1][0]["float"]
        check(place and place[:2] == wanted, "a custom element says it where it wants it, or at itself", place)


def cursors(name):
    places = [(20, 20), (20, 70), (20, 120), (20, 170), (20, 220), (390, 290)]
    seen = shown(name, STYLE % "div, a { display: block; height: 50px }" + "<div>text</div><a href='#'>link</a><div style='cursor: url(none.png), grab'>g</div><div><input style='top: 150px; height: 50px'></div>"
                 "<iframe style='border: 0; display: block; height: 50px' srcdoc='<body style=\"cursor: wait\">w'></iframe>", [[{"type": "move", "x": x, "y": y}] for x, y in places])
    found = [step[0]["cursor"] for step in seen[1:]]
    check(found == ["default", "pointer", "grab", "text", "wait", "default"], "the pointer has the shape of what it is over", found)


def changes(name):
    html = STYLE % "#m { position: absolute; top: 200px; width: 20px; height: 20px; background: #00f } input { top: 10px; width: 200px; height: 30px } #b { position: absolute; top: 100px; width: 50px; height: 20px }" + (
        "<input><div id=m></div><div id=b onclick='m.style.left = `70px`'></div><canvas id=c width=30 height=30 style='position: absolute; left: 300px; top: 20px'></canvas>"
        "<div id=s style='position: absolute; left: 200px; top: 100px; width: 50px; height: 50px; overflow: auto; scrollbar-width: none'><div style='height: 500px; background: linear-gradient(red, blue)'></div></div>"
        "<iframe id=f style='position: absolute; left: 300px; top: 200px; width: 60px; height: 60px; border: 0' srcdoc='<body style=\"margin: 0\"><div onclick=\"style.background = `#0f0`\" style=\"height: 20px\">'></iframe>"
        "<div style='position: absolute; top: 150px; width: 50px; height: 20px' onclick='c.getContext(`2d`).fillRect(5, 6, 7, 8)'></div>")
    seen = shown(name, html, [[{"type": "move", "x": 250, "y": 5}], press(50, 25), key("a", "a"), press(20, 110), [{"type": "wheel", "x": 220, "y": 120, "dx": 0, "dy": 40}], press(310, 210), press(20, 160), [{"type": "move", "x": 21, "y": 161}]])
    at = [step[0]["changed"] for step in seen]
    check(at[0] == [0, 0, W, H], "the first picture is the whole", at[0])
    check(at[1] is None and at[8] is None, "where nothing changed there is none", (at[1], at[8]))
    within = lambda rect, x, y, right, bottom: rect and rect[0] >= x and rect[1] >= y and rect[0] + rect[2] <= right and rect[1] + rect[3] <= bottom
    check(within(at[2], 10, 10, 11, 40), "an insertion point is a pixel wide", at[2])
    check(within(at[3], 10, 10, 30, 40), "a letter changes its own place", at[3])
    check(within(at[4], 0, 10, 211, 220) and at[4][1] + at[4][3] == 220, "what moves changes where it was and where it is", at[4])
    check(at[5] == [200, 100, 50, 50], "what scrolls changes its box", at[5])
    check(at[6] == [300, 200, 60, 20], "a frame's document changes its part", at[6])
    check(at[7] == [305, 26, 7, 8], "a canvas changes where it was drawn on", at[7])


def scales(name):
    html = STYLE % "input { top: 10px; width: 120px; height: 30px; border: 1px solid #00f; border-radius: 6px }" + "<input value=one>" + LIST % "100px" + "<script>said = devicePixelRatio</script>"
    for scale in (125, 200, 400):
        seen = shown(f"{name}{scale}", html, [press(20, 25), press(50, 115), press(50, 138)], scale)
        check(seen[0][0]["said"] == scale / 100 and seen[0][0]["size"] == [W * scale // 100, H * scale // 100], f"at {scale} percent a picture has the pixels for it", seen[0][0])
        border = seen[0][2].box((0, 0, 255))
        check(border == tuple(edge * scale // 100 if edge % 4 == 0 else (edge * scale + 50) // 100 for edge in (10, 10, 132, 42)), "its edges are where they are on the page", border)
        check(seen[2][0]["float"][:2] == [10, 130] and seen[2][3].width == (150 * scale + 50) // 100, "a list has its place in CSS pixels and its picture in the device's", seen[2][0]["float"])
        check(seen[3][0]["said"] == ["change alpha"] or seen[3][0]["float"] is None, "and places of the pointer are the page's", seen[3][0])


def large(name):
    """The time that a repaint takes: of no fixed limit, but told."""
    html = "<!doctype html><style>body { font: 16px/24px sans-serif; background: #f5f5f5 } main { width: 420px; margin: 60px auto; padding: 32px; background: #fff; border-radius: 12px; box-shadow: 0 8px 30px rgba(0, 0, 0, 0.2) } input { display: block; width: 100%; height: 40px; margin: 12px 0; font: inherit }</style><main><h1>Sign in</h1><p>To go on to the application, say who you are.</p><input id=i autofocus><input type=password><button>Go on</button></main>"
    for scale, view in ((100, (1280, 720)), (200, (1280, 720)), (200, (1920, 1080))):
        seen = shown(f"{name}{scale}", html, [key(letter, letter) for letter in "abcdef"], scale, view)
        times = sorted(step[0]["ms"] for step in seen[2:])
        changed = seen[-1][0]["changed"]
        print(f"{view[0]} x {view[1]} at {scale} percent: a letter is painted in {times[len(times) // 2]} ms (from {times[0]} to {times[-1]}), {changed[2]} x {changed[3]} pixels changed; the first picture took {seen[0][0]['ms']} ms")
        check(changed[2] * changed[3] < 40000, "a letter in a large page changes little", changed)


CASES = {"changes": changes, "scales": scales, "large": large, "field": field, "letters": letters, "spots": spots, "lines": lines, "choices": choices, "closing": closing, "framed": framed, "long": long, "message": message, "fixed": fixed, "huge": huge, "cursors": cursors}


def main():
    chosen = sys.argv[4:] or list(CASES)
    with ThreadPoolExecutor(3) as pool:
        for name, done in [(name, pool.submit(CASES[name], name)) for name in chosen]:
            try:
                done.result()
            except Exception as error:
                check(False, f"{name} went to its end", repr(error))
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
