"""Forms and their controls, through `flint run` (docs/specification.md F12, T05).

    forms_test.py FLINT

The pages are served by this driver on loopback, which also tells what a form sent. FLINT is the launcher of a flint_runtime folder.
"""

import base64
import http.server
import json
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402
from images_test import pixels  # noqa: E402
from input_test import Page  # noqa: E402

HEAD = "<!doctype html><title>Form</title><style>body{margin:0}</style>"
LOG = """<script>window.seen = []; const $ = id => document.getElementById(id);
const log = (id, ...types) => types.forEach(t => $(id).addEventListener(t, e => seen.push(id + ' ' + t + (e.inputType ? ' ' + e.inputType + ' ' + e.data : ''))));</script>"""
PAGES = {
    "/edit": HEAD + LOG + """<input id=t value=abc><input id=n type=number min=0 max=10 step=2 value=4><textarea id=a>one
two</textarea><input id=ro readonly value=fixed><input id=off disabled><input id=m maxlength=5><input id=p type=password><div id=d tabindex=0>d</div>
<script>log('t', 'beforeinput', 'input', 'change', 'focus', 'blur'); log('n', 'input', 'change');</script>""",
    "/boxes": HEAD + LOG + """<form id=f><label id=l>Yes <input type=checkbox id=c></label><label for=r2 id=l2>two</label>
<input type=radio name=g id=r1 checked value=1><input type=radio name=g id=r2 value=2><input type=radio name=g id=r3 value=3>
<select id=s><option>red<option value=G selected>green<option disabled>grey<option>blue</select>
<select id=ms multiple size=3><option id=o1>x<option id=o2 selected>y<option>z</select></form>
<script>log('c', 'click', 'input', 'change'); log('r2', 'input', 'change'); log('s', 'input', 'change'); log('ms', 'change');
window.stop = 0; $('c').addEventListener('click', e => { if (stop) { seen.push($('c').checked); e.preventDefault(); } });</script>""",
    "/radios": HEAD + LOG + """<input id=start><form><input type=radio name=g id=a><button id=b type=button>b</button><input type=radio name=g id=c>
<input type=radio name=g id=d></form><form><input type=radio name=g id=e checked disabled><input type=radio name=g id=h><input type=radio name=g id=i></form>
<div style="height:3000px"></div><input type=radio name=far id=j><div style="height:3000px"></div><input type=radio name=far id=k>""",
    "/turned": HEAD + LOG + """<input id=t value=a><input id=o><script>log('t', 'change', 'blur'); $('t').addEventListener('change', e => { e.target.type = 'checkbox'; });</script>""",
    "/focus": HEAD + LOG + "<input id=a><input id=b autofocus accesskey=k><div id=i inert><button id=in>in</button></div>",
    "/valid": HEAD + LOG + """<form id=f action=/sent><input id=u name=u required><input id=e type=email name=e><input id=w name=w pattern="[a-z]{3}">
<input id=n type=number name=n min=2 max=8 step=2 value=5><input id=url type=url><input id=len minlength=3><input type=checkbox id=c required>
<select id=s required><option value="">pick<option>one</select><button id=go>Go</button></form>
<script>log('u', 'invalid'); log('f', 'submit');</script>""",
    "/login": HEAD + LOG + """<form id=f method=post action="/sent?q=1"><label>Name <input id=user name=user required></label>
<input id=pass name=pass type=password><input type=hidden name=token value="a&b c"><input type=checkbox name=keep checked>
<input type=checkbox name=not><input name=off value=1 disabled><select name=lang><option>en<option selected>fa</select>
<textarea name=note>x
y</textarea><button id=go name=how value=button>Sign in</button><button id=other formaction=/other formmethod=get name=how value=other>Other</button></form>
<script>window.stop = 0; $('f').addEventListener('submit', e => { seen.push(['submit', e.submitter && e.submitter.id]); if (stop) e.preventDefault(); });
$('f').addEventListener('formdata', e => e.formData.append('added', 'late'));</script>""",
    "/multi": HEAD + LOG + """<form id=f method=post enctype=multipart/form-data action=/sent><input name="a&quot;b" value="1"><input name=c value="é"></form>
<form id=g action=/sent?old=1#frag><input name=q id=q></form>
<form id=h action=/sent><input name=x id=x><input name=y></form>""",
}
SENT = []


class Handler(http.server.BaseHTTPRequestHandler):
    def answer(self, body):
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path not in PAGES and path != "/favicon.ico":
            SENT.append(("GET", self.path, None, None, None))
        self.answer(PAGES.get(path, "<!doctype html><p id=done>done"))

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        SENT.append(("POST", self.path, self.headers.get("Content-Type"), body, self.headers.get("Origin")))
        self.answer("<!doctype html><p id=done>done")

    def log_message(self, *args):
        pass


def editing(page):
    flint = page.flint
    check(flint.ask("type", text="x") == "NO_DOCUMENT", "type without a document is NO_DOCUMENT")
    flint.ask("navigate", url=page.origin + "/edit")
    check(flint.ask("type", text="x") == "NOT_INTERACTABLE", "type without the focus is NOT_INTERACTABLE")
    page.click("#t")
    flint.ask("key", key="End")
    check(flint.ask("type", text="de") == {}, "type answers an empty object")
    page.same("() => [$('t').value, $('t').getAttribute('value'), $('t').selectionStart, seen]",
              ["abcde", "abc", 5, ["t focus", "t beforeinput insertText de", "t input insertText de"]], "text goes in at the insertion point, with its events")
    for key in ["ArrowLeft", "Backspace", "Home", "Delete"]:
        flint.ask("key", key=key)
    page.same("() => [$('t').value, seen.slice(-1)]", ["bce", ["t input deleteContentForward null"]], "keys move it and delete")
    page.run("() => { seen.length = 0; }")
    flint.ask("key", key="Tab")
    page.same("() => [seen, document.activeElement.id]", [["t change", "t blur"], "n"], "the value is told as changed once the field is left")
    page.run("() => { $('t').select(); $('t').focus(); }")
    flint.ask("type", text="new\nline")
    page.same("() => $('t').value", "newline", "a selection is replaced, and a line end left out")
    page.run("() => { $('t').addEventListener('beforeinput', e => e.preventDefault()); }")
    flint.ask("type", text="zzz")
    page.same("() => $('t').value", "newline", "a beforeinput that is canceled changes nothing")

    page.run("() => { $('n').focus(); seen.length = 0; }")
    flint.ask("key", key="ArrowUp")
    page.same("() => [$('n').value, $('n').valueAsNumber, seen]", ["6", 6, ["n input insertReplacementText 6", "n change"]], "an arrow steps a number")
    page.same("() => { $('n').stepUp(5); return $('n').value; }", "10", "as stepUp does, up to its limit")
    page.run("() => { $('a').focus(); $('a').setSelectionRange(3, 3); }")
    flint.ask("key", key="Enter")
    flint.ask("type", text="1\r\n2")
    page.same("() => [$('a').value, $('a').textLength, $('a').defaultValue]", ["one\n1\n2\ntwo", 11, "one\ntwo"], "a textarea takes lines")
    flint.ask("key", key="ArrowDown")
    page.same("() => $('a').selectionStart", 9, "and an arrow goes to the next")
    for name, why in [("ro", "read-only"), ("d", "no field")]:
        page.run("() => $('%s').focus()" % name)
        check(flint.ask("type", text="x") == "NOT_INTERACTABLE", f"an element that is {why} is NOT_INTERACTABLE")
    check(page.click("#off") == "NOT_INTERACTABLE", "a disabled field is not clicked")
    page.click("#m")
    flint.ask("type", text="1234567")
    page.same("() => $('m').value", "12345", "maxlength stops the typing")
    page.same("() => { $('m').value = '123456789'; return [$('m').value.length, $('m').validity.tooLong]; }", [9, False], "but not script")
    page.same("() => { $('t').setRangeText('X', 0, 3, 'select'); return [$('t').value, $('t').selectionStart, $('t').selectionEnd, $('n').selectionStart]; }",
              ["Xline", 0, 1, None], "setRangeText puts text in place of a range")


def boxes(page):
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/boxes")
    page.click("#l")
    page.same("() => [$('c').checked, $('c').hasAttribute('checked'), $('c').matches(':checked'), seen]",
              [True, False, True, ["c click", "c input", "c change"]], "a label's click checks its box")
    page.run("() => { seen.length = 0; stop = 1; }")
    page.click("#c")
    page.same("() => [$('c').checked, seen]", [True, ["c click", False]], "a click that is canceled leaves it, though it changed meanwhile")
    page.click("#l2")
    page.same("() => [$('r1').checked, $('r2').checked, $('f').elements.g.value, $('f').elements.g.length]", [False, True, "2", 3],
              "one radio button of a group is checked")
    flint.ask("key", key="ArrowDown")
    page.same("() => [document.activeElement.id, $('r3').checked, $('r2').checked]", ["r3", True, False], "an arrow goes to the next")
    page.run("() => { seen.length = 0; $('s').focus(); }")
    flint.ask("key", key="ArrowDown")
    page.same("() => [$('s').value, $('s').selectedIndex, $('s').selectedOptions[0].text, seen]", ["blue", 3, "blue", ["s input", "s change"]],
              "an arrow chooses the next option that is enabled")
    page.same("() => { $('s').value = 'G'; return $('s').selectedIndex; }", 1,
              "script chooses by value")
    page.click("#o1")
    page.same("() => [...$('ms').selectedOptions].map(o => o.id)", ["o1"], "an option of a list box is clicked")
    page.same("() => { $('f').reset(); return [$('c').checked, $('r1').checked, $('s').value, $('ms').value]; }", [False, True, "G", "y"],
              "a reset form is as its attributes say")
    page.same("() => [$('c').labels[0].id, $('l2').control.id, $('f').length, $('f').elements[0].id, $('c').form === $('f'), document.forms[0] === $('f')]",
              ["l", "r2", 6, "c", True, True], "labels, controls and forms know each other")
    page.same("() => [$('f').s === $('s'), $('f')[0] === $('c'), 'g' in $('f'), $('f').g.length, $('s')[1].value, $('f') instanceof HTMLFormElement, "
              "Object.keys($('f')).length, Object.prototype.toString.call($('f'))]", [True, True, True, 3, "G", True, 6, "[object HTMLFormElement]"],
              "a form has its controls as properties, and a select its options")
    page.same("() => { $('s')[4] = new Option('new', 'N', false, true); const r = [$('s').length, $('s').value]; $('s')[4] = null; r.push($('s').length); return r; }",
              [5, "N", 4], "an option is put at an index, and taken away by null")
    page.same("() => { const o = document.createElement('option'); o.text = ' a  b '; $('s').add(o, 0); return [$('s').length, $('s').options[0].value, o.index, $('s').type]; }",
              [5, "a b", 0, "select-one"], "a select takes another option")


def radios(page):
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/radios")

    def stops(key, count):
        found = []
        for _ in range(count):
            flint.ask("key", key=key)
            found.append(flint.ask("evaluate", source="() => document.activeElement.id")["value"])
        return found

    page.run("() => $('start').focus()")
    seen = stops("Tab", 4)
    check(seen == ["a", "b", "h", "j"], "Tab stops at the first button of a group in which none is checked", seen)
    page.run("() => { $('c').checked = true; $('start').focus(); }")
    seen = stops("Tab", 3)
    check(seen == ["b", "c", "h"], "and at the checked one of another", seen)
    seen = stops("Shift+Tab", 3)
    check(seen == ["c", "b", "start"], "as Shift+Tab does", seen)
    page.run("() => $('d').focus()")
    seen = stops("Shift+Tab", 2)
    check(seen == ["c", "b"], "from a button that is not checked it goes to the one that is", seen)
    page.run("() => $('j').focus({ preventScroll: true })")
    flint.ask("key", key="ArrowDown")
    page.same("() => [document.activeElement.id, scrollY > 3000]", ["k", True], "an arrow shows the button that it goes to")


def turned(page):
    """A control whose type a listener changes as it loses the focus, or as it is changed, loses the focus once and gets it back by nobody."""
    page.flint.ask("navigate", url=page.origin + "/turned")
    wanted = [[False, True, 0, 1, True]]
    kinds = ["search", "tel", "url", "email", "password", "number", "checkbox", "radio", "submit", "reset", "button"]
    for capture in ("false", "true"):
        for old, new in [("text", kind) for kind in kinds] + [(kind, "text") for kind in kinds]:
            seen = page.run("""async () => {
              const input = document.createElement("input"), tick = () => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
              input.type = "%s"; document.body.append(input);
              let gained = 0, lost = 0;
              input.addEventListener("blur", () => { lost++; input.type = "%s"; }, %s);
              input.focus(); input.addEventListener("focus", () => gained++);
              const had = document.activeElement === input && input.matches(":focus");
              input.blur(); await tick();
              const r = [input.matches(":focus"), document.activeElement === document.body, gained, lost, had && input.type === "%s"];
              input.remove(); return [r]; }""" % (old, new, capture, new))
            if seen != wanted:
                check(False, f"{old} becomes {new} as it loses the focus", seen)
    check(True, "a control that becomes another as it loses the focus has lost it")
    page.click("#t")
    page.flint.ask("key", key="End")
    page.flint.ask("type", text="b")
    page.click("#o")
    page.same("() => [$('t').type, $('t').value, $('t').checked, document.activeElement.id, seen]",
              ["checkbox", "ab", False, "o", ["t change", "t blur"]], "one that becomes a checkbox as it is changed goes on to lose the focus")


def attributes(page):
    page.flint.ask("navigate", url=page.origin + "/focus")
    page.same("() => new Promise(r => requestAnimationFrame(() => r([document.activeElement.id, $('b').autofocus, $('b').accessKey])))", ["b", True, "k"],
              "autofocus gives the focus")
    check(page.click("#in") == "NOT_INTERACTABLE", "what is inert is NOT_INTERACTABLE")
    page.same("() => { $('in').focus(); return [document.activeElement.id, $('i').inert]; }", ["b", True], "and takes no focus")


def lists(page):
    """What a list box shows of its groups, and what a click on it does."""
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/focus")
    page.run("() => { document.body.innerHTML = `<select id=s size=4><optgroup id=g label=Animals><option>Lion</optgroup></select><select id=l size=4><optgroup label=x><legend>Animals</legend><option>Lion</optgroup></select>"
             "<select id=n size=4><optgroup id=m><option>Lion</optgroup></select><select id=c size=2 onchange='window.changed = 1'><option>a<option id=o selected>b</select>"
             "<textarea id=t rows=1 placeholder='a&#13;&#10;b&#13;c'></textarea><textarea id=u rows=1>a&#10;b&#10;c</textarea>`; }")
    page.same("() => { const h = q => document.querySelector(q).getBoundingClientRect().height; return [h('#s option') === h('#l option'), h('#g') === 2 * h('#s option'), h('#l optgroup') === h('#g'), h('#m') === h('#n option'), $('t').scrollHeight === $('u').scrollHeight]; }",
              [True, True, True, True, True], "a group has a line for its label, which its legend is or its attribute says, and a text area's hint keeps its lines")
    page.same("() => { const s = document.createElement('style'); s.textContent = 'option { color: blue; background: green }'; document.head.append(s); const of = o => getComputedStyle(o).backgroundColor, [a, b] = [...$('c').options].map(of); return [a, a !== b]; }",
              ["rgb(0, 128, 0)", True], "the option that is chosen shows it whatever the page's colors are")
    page.click("#o")
    page.same("() => { $('o').removeAttribute('selected'); return [$('c').value, window.changed === undefined]; }", ["b", True], "a click on the option that is chosen chooses it for good, and changes nothing")


def nested(page):
    """The time that a page takes does not double with each fieldset around a field."""
    page.flint.ask("navigate", url=page.origin + "/focus")
    seen = page.run("() => { document.body.innerHTML = '<fieldset><legend>l</legend>'.repeat(60) + '<input id=i>'; const began = performance.now(), wide = $('i').getBoundingClientRect().width > 0; return [wide, performance.now() - began]; }")
    check(seen[0] and seen[1] < 2000, "a field in sixty fieldsets is laid out at once", seen)


def numbers(page):
    """What a user types into a number field, and what the arrow keys do."""
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/focus")
    page.run("() => { document.body.innerHTML = '<input id=n type=number maxlength=1 required>'; window.seen = []; for (const t of ['beforeinput', 'input', 'change']) $('n').addEventListener(t, e => { seen.push(t); if (window.halted) e.preventDefault(); }); }")
    tell = "() => [$('n').value, $('n').validity.badInput, $('n').validity.valueMissing, $('n').validity.valid]"
    page.click("#n")
    for text, wanted, why in [("12x3", ["123", False, False, True], "a letter does not go in, and a number field has no length"),
                              (".", ["123", False, False, True], "a point after a number leaves it one"), ("e", ["", True, True, False], "an exponent that is not there yet leaves none"),
                              ("+1", ["123.e+1", False, False, True], None)]:
        flint.ask("type", text=text)
        if why:
            page.same(tell, wanted, why)
    page.run("() => { $('n').value = ''; seen.length = 0; }")
    flint.ask("type", text="1e+1")
    for _ in range(2):
        flint.ask("key", key="ArrowLeft")
    flint.ask("type", text="-")
    page.same("() => $('n').valueAsNumber", 10, "a second sign does not go in")
    flint.ask("key", key="Home")
    flint.ask("type", text="+")
    page.same("() => [$('n').value, $('n').valueAsNumber]", ["1e+1", 10], "and a plus sign before a number says nothing")
    page.run("() => { $('n').value = '5'; seen.length = 0; }")
    flint.ask("key", key="ArrowUp")
    page.same("() => [$('n').value, seen.splice(0)]", ["6", ["beforeinput", "input", "change"]], "an arrow steps it, with the events of an edit")
    page.run("() => { window.halted = true; }")
    flint.ask("key", key="ArrowDown")
    page.same("() => [$('n').value, seen]", ["6", ["beforeinput"]], "unless a listener stops it")


def valid(page):
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/valid")
    page.click("#go")
    page.same("() => [seen, document.activeElement.id]", [["u invalid"], "u"], "a form that is not valid is not submitted, and the first field shown")
    page.same("() => [$('u').validity.valueMissing, $('u').validity.valid, $('u').validity === $('u').validity, $('u').validationMessage.length > 0]",
              [True, False, True, True], "an empty field that is required")
    for field, bad, good, member in [("e", "a@", "a@b.c", "typeMismatch"), ("w", "abcd", "abc", "patternMismatch"), ("n", "9", "4", "rangeOverflow"),
                                     ("n", "0", "8", "rangeUnderflow"), ("n", "5", "6", "stepMismatch"), ("url", "x", "x:y", "typeMismatch")]:
        page.same("() => [%s].map(v => { $('%s').value = v; return $('%s').validity.%s; })" % (json.dumps(bad) + "," + json.dumps(good), field, field, member),
                  [True, False], f"{member} of {field}")
    page.click("#len")
    flint.ask("type", text="ab")
    page.same("() => [$('len').validity.tooShort, $('c').validity.valueMissing, $('s').validity.valueMissing]", [True, True, True],
              "a typed text that is short, a box and a choice that are required")
    page.same("() => { $('u').value = 'x'; $('u').setCustomValidity('no'); const a = [$('u').validity.customError, $('u').validationMessage, $('f').checkValidity()]; "
              "$('u').setCustomValidity(''); return a; }", [True, "no", False], "a custom message makes a field not valid")


def submission(page):
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/login")
    SENT.clear()
    page.run("() => { stop = 1; }")
    page.click("#user")
    flint.ask("type", text="Ada")
    flint.ask("key", key="Enter")
    page.same("() => seen", [["submit", "go"]], "Enter submits by the form's first button")
    check(SENT == [] and page.url() == "/login", "a submit event that is canceled sends nothing", SENT)
    page.click("#pass")
    flint.ask("type", text="s3cret é")
    page.run("() => { stop = 0; }")
    check(page.click("#go") == {} and page.node("#done") is not None and page.url() == "/sent?q=1", "a click submits, and the next page is waited for")
    wanted = b"user=Ada&pass=s3cret+%C3%A9&token=a%26b+c&keep=on&lang=fa&note=x%0D%0Ay&how=button&added=late"
    check(SENT == [("POST", "/sent?q=1", "application/x-www-form-urlencoded", wanted, page.origin)], "the form's entries are sent", SENT)
    check(flint.ask("back")["url"].endswith("/login"), "back goes to the form")
    page.run("() => { $('user').value = 'B'; }")
    page.click("#other")
    check(SENT[-1][:2] == ("GET", "/other?user=B&pass=&token=a%26b+c&keep=on&lang=fa&note=x%0D%0Ay&how=other&added=late"),
          "a button's own action and method count", SENT[-1])

    flint.ask("navigate", url=page.origin + "/multi")
    page.run("() => { $('f').submit(); }")
    kind, body = SENT[-1][2], SENT[-1][3]
    boundary = kind.split("boundary=")[1].encode()
    check(kind.startswith("multipart/form-data; ") and body == b"--" + boundary + b'\r\nContent-Disposition: form-data; name="a%22b"\r\n\r\n1\r\n--'
          + boundary + b'\r\nContent-Disposition: form-data; name="c"\r\n\r\n\xc3\xa9\r\n--' + boundary + b"--\r\n", "a multipart form is sent as one", (kind, body))
    flint.ask("navigate", url=page.origin + "/multi")
    page.click("#q")
    flint.ask("type", text="a b")
    flint.ask("key", key="Enter")
    check(page.url() == "/sent?q=a+b#frag", "Enter submits a form of one field, whose query takes the old one's place", page.url())
    flint.ask("navigate", url=page.origin + "/multi")
    page.click("#x")
    flint.ask("key", key="Enter")
    check(page.url() == "/multi", "but not one of several fields without a button", page.url())
    page.same("() => [...new FormData($('f')).entries()]", [['a"b', "1"], ["c", "é"]], "FormData takes a form")


def looks(page):
    flint = page.flint
    flint.ask("navigate", url=page.origin + "/edit")
    page.same("() => [$('t').offsetWidth > 100, $('t').offsetHeight > 15, $('a').offsetHeight > $('t').offsetHeight]", [True, True, True], "fields have their sizes")

    def dark(selector):
        rect = flint.ask("rect", node=page.node(selector))["rect"]
        rows = pixels(base64.b64decode(flint.ask("screenshot")["base64"]))
        x0, y0 = int(rect["x"]) + 3, int(rect["y"]) + 3
        return sum(rows[y][x * 4] < 100 for y in range(y0, y0 + int(rect["height"]) - 6) for x in range(x0, x0 + int(rect["width"]) - 6))

    empty = dark("#m")
    page.click("#m")
    flint.ask("type", text="mmm")
    page.run("() => $('m').blur()")
    check(empty == 0 and dark("#m") > 30, "a field shows what is typed")
    flint.ask("navigate", url=page.origin + "/boxes")
    before = dark("#c")
    page.run("() => { $('c').checked = true; }")
    check(before == 0 and dark("#c") > 10, "a box shows its mark")
    check(dark("#s") > 20, "a drop-down box shows its choice")


def sizes(page):
    """A control's width and height are auto, and its natural size is what that comes to; only then does it stretch or shrink."""
    page.flint.ask("navigate", url=page.origin + "/edit")
    page.run("""() => { document.body.style.cssText = 'margin: 0; font: 20px/30px monospace'; document.body.innerHTML = `<style>input, textarea, select, button { font: inherit; margin: 0; padding: 0; border: 0; box-sizing: border-box }
.f { display: flex; width: 300px; height: 50px } .g { display: grid; width: 300px }</style><input id=a size=5><input id=b type=checkbox><textarea id=c rows=3 cols=4></textarea><select id=d size=3><option>x</select>
<div class=f><input id=e type=radio><div style="width: 600px; flex: none"></div></div><div class=g><input id=f></div><div style="width: 300px"><button id=g style="display: block">xx</button></div>
<div style="position: relative; width: 300px; height: 60px"><input id=h style="position: absolute; inset: 5px"></div><input id=i value=abc style="width: max-content"><button id=j style="display: table-cell">x</button><span id=zero>0</span>`; }""")
    ch = page.run("() => zero.getBoundingClientRect().width")
    page.same("() => Object.fromEntries([...'abcdefghij'].map(i => { const r = document.getElementById(i).getBoundingClientRect(); return [i, [Math.round(r.width), Math.round(r.height)]]; }))",
              {"a": [round(5 * ch), 30], "b": [13, 13], "c": [round(4 * ch), 90], "d": [round(ch), 90], "e": [13, 50], "f": [300, 30], "g": [round(2 * ch), 30],
               "h": [290, 50], "i": [round(3 * ch), 30], "j": [round(ch), 30]}, "controls have their natural sizes, stretch, and shrink no further")
    page.same("() => getComputedStyle(document.getElementById('j')).display", "table-cell", "and their computed display is as it was given")
    page.same("() => { c.style.display = 'block'; const r = c.getBoundingClientRect(); return [Math.round(r.width / zero.getBoundingClientRect().width), r.height]; }", [4, 90],
              "a textarea that is a block is as large")


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    for part in [editing, boxes, radios, turned, attributes, lists, nested, numbers, valid, submission, looks, sizes]:
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launcher_of(sys.argv[1]), [origin], folder)
            try:
                part(Page(flint, origin))
            except (AssertionError, KeyError, TypeError, ValueError, IndexError) as error:
                check(False, f"{part.__name__} went to its end", repr(error))
            check(flint.close() == 0, f"{part.__name__}: flint ends with 0")
    server.shutdown()
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
