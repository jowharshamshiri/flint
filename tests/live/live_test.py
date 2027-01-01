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


def shown(name, html, steps):
    """What the user sees after the page has loaded, and after each step: what it says, the still picture, the live one, and what floats."""
    cases, codec, font = sys.argv[1:4]
    jobs, answers = os.pipe(), os.pipe()
    helper = subprocess.Popen([codec, os.path.dirname(font)], stdin=jobs[0], stdout=answers[1], stderr=subprocess.DEVNULL)
    place = lambda: (os.dup2(jobs[1], 13), os.dup2(answers[0], 14), os.dup2(13, 3), os.dup2(14, 4))
    page = subprocess.Popen([cases], stdin=subprocess.PIPE, stdout=subprocess.PIPE, preexec_fn=place, pass_fds=(3, 4, *jobs, *answers))
    for end in (*jobs, *answers):
        os.close(end)
    data, _ = page.communicate(json.dumps({"html": html, "steps": steps}).encode(), timeout=60)
    helper.wait(timeout=10)
    out = []
    while data:
        line, data = data.split(b"\n", 1)
        said = json.loads(line)
        sizes = [(W, H), (W, H)] + ([tuple(said["float"][2:])] if said["float"] else [])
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


def message(name):
    seen = shown(name, STYLE % "" + "<form><input required style='top: 10px; width: 200px; height: 30px'><button style='position: absolute; top: 100px'>go</button></form>",
                 [press(20, 110), key("a", "a")])
    place = seen[1][0]["float"]
    check(place and place[:2] == [10, 40] and place[2] > 60 and seen[1][3].box((0, 0, 0)), "a field that is not valid says why", place)
    check(seen[1][1].differs(seen[1][2]), "and has the focus", None)
    check(seen[2][0]["float"] is None, "until the user types", seen[2][0])


def cursors(name):
    places = [(20, 20), (20, 70), (20, 120), (20, 170), (20, 220), (390, 290)]
    seen = shown(name, STYLE % "div, a { display: block; height: 50px }" + "<div>text</div><a href='#'>link</a><div style='cursor: url(none.png), grab'>g</div><div><input style='top: 150px; height: 50px'></div>"
                 "<iframe style='border: 0; display: block; height: 50px' srcdoc='<body style=\"cursor: wait\">w'></iframe>", [[{"type": "move", "x": x, "y": y}] for x, y in places])
    found = [step[0]["cursor"] for step in seen[1:]]
    check(found == ["default", "pointer", "grab", "text", "wait", "default"], "the pointer has the shape of what it is over", found)


CASES = {"field": field, "lines": lines, "choices": choices, "closing": closing, "framed": framed, "long": long, "message": message, "cursors": cursors}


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
