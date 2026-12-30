"""Which frames lay a page out, counted (docs/specification.md F10).

    frames_test.py CASES CODEC FONT [NAME...]

CASES is the runner (tests/frames/src), which writes how often the page was laid out each time that its script says something new; CODEC the
codec helper (crates/flint/native/codec), and FONT a font of the folder that it has its fonts from. With NAMEs only those cases run.
"""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

# `frame` ends once a frame is whole. An observer asks in each frame where a box is, as pictures that load lazily do, so that a frame that would lay the page out does.
PAGE = """<!doctype html><style>body { margin: 0 } #seen { width: 20px; height: 20px } .row { height: 30px } %s</style><div id=seen></div>%s%s
<script>const $ = id => document.getElementById(id), frame = () => new Promise(r => requestAnimationFrame(() => setTimeout(r))), top_ = id => $(id).getBoundingClientRect().top;
const told = []; new IntersectionObserver(l => told.push(...l)).observe($('seen'));
(async () => { await frame(); await frame(); await frame(); %s; await frame(); said = 'end'; })().catch(e => { said = 'failed: ' + e; setTimeout(() => { said = 'end'; }, 50); });</script>"""
ROWS = "<div class=row>row <b>of</b> words</div>" * 60


def page(style, body, steps):
    return PAGE % (style, body, ROWS, steps)


def playing(style, body, each, end):
    """A page on which something plays without an end: in each of 60 frames `each` looks at it, `i` counting them, `see` holding what is to be true.
    `moves` has the places that #a was at, and `end` says whether enough happened. The page says `good`, or what was not so."""
    return page(style, body, "const at = e => e.getBoundingClientRect().x, shift = t => t == 'none' ? 0 : +t.slice(7, -1).split(',')[4], moves = new Set(), wrong = new Set(), see = (is, what) => { if (!is) wrong.add(what); }; let turns = 0; "
        "said = 'from'; for (let i = 1; i <= 60; i++) { await new Promise(r => requestAnimationFrame(r)); moves.add(at($('a'))); %s; await new Promise(r => setTimeout(r)); } "
        "said = wrong.size ? [...wrong].join() : !(%s) ? 'too little happened' : turns ? `good ${turns}` : 'good'" % (each, end))


PLAYED = [("from", None), ("good", 0)]


# By name: the page, and how many layouts each part of its script takes, from what is said before it to what is said next.
CASES = {
    "scrolled page": (page("#bar { position: fixed; top: 0 } #stuck { position: sticky; top: 5px; height: 9px }", "<div id=bar>bar</div><div id=stuck></div>",
        "said = 'from'; for (let i = 1; i <= 60; i++) { scrollTo(0, i * 7); await frame(); } said = `${scrollY} ${top_('bar')} ${top_('stuck')} ${top_('seen')}`"),
        [("from", None), ("420 0 5 -420", 0)]),
    "scrolled container": (page("#port { height: 100px; overflow: auto } #long { height: 4000px } #in { position: sticky; top: 2px; height: 9px } #cut { width: 40px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis }",
        "<div id=port><div id=in></div><div id=cut>words that are cut</div><div id=long></div></div>",
        "const at = top_('port'); said = 'from'; for (let i = 1; i <= 60; i++) { $('port').scrollTop = i * 7; await frame(); } said = `${top_('in') - at} ${top_('cut') - at}`; $('port').scrollTop = 0; await frame(); said = `${top_('in') - at} ${top_('cut') - at}`"),
        [("from", None), ("2 -411", 0), ("2 9", 0)]),
    # What is fixed as far down as a box may be stays there as the page is scrolled, and cannot be moved back: each frame after the first lays the page out.
    "box at the farthest place": (page("#far { position: fixed; top: 4194300px } #bar { position: fixed; top: 0 }", "<div id=far>far</div><div id=bar>bar</div>",
        "said = 'from'; for (let i = 1; i <= 5; i++) { scrollTo(0, i * 7); await frame(); } said = `${scrollY} ${top_('bar')} ${top_('seen')}`"),
        [("from", None), ("35 0 -35", 4)]),
    "transform and opacity": (playing("#a { width: 40px; height: 40px; animation: a 0.4s linear infinite alternate } @keyframes a { from { transform: translateX(0) rotate(0); opacity: 0.1 } to { transform: translateX(300px) rotate(90deg); opacity: 0.9 } }",
        "<div id=a></div>", "see(at($('a')) != at($('a').parentNode), 'the box moves')", "moves.size > 20"), PLAYED),
    # What is under a point, and what an observer and a scroll container are told, go with the box.
    "hit test": (playing("#a { width: 40px; height: 40px; animation: a 0.4s linear infinite alternate } @keyframes a { from { transform: translate(0, 100px) } to { transform: translate(400px, 100px) } }",
        "<div id=a></div>", "const r = $('a').getBoundingClientRect(); see(document.elementFromPoint(r.x + 20, r.y + 20) == $('a') && document.elementFromPoint(r.x + 50, r.y + 20) != $('a'), 'it is hit where it is')", "moves.size > 20"), PLAYED),
    "observer": (playing("#a { width: 40px; height: 40px; animation: a 0.2s linear infinite alternate } @keyframes a { from { transform: translateX(0) } to { transform: translateX(3000px) } }",
        "<div id=a></div>", "if (i == 1) { window.o = []; new IntersectionObserver(l => l.forEach(e => o.push(e.isIntersecting))).observe($('a')); }", "o.length > 3 && o.every((seen, i) => i == 0 || seen != o[i - 1])"), PLAYED),
    "overflow": (playing("#port { width: 100px; height: 100px; overflow: auto } #a { width: 40px; height: 40px; animation: a 0.4s linear infinite alternate } @keyframes a { from { translate: 0 900px } to { translate: 0 100px } }",
        "<div id=port><div id=a></div></div>", "const p = $('port'), y = parseFloat(getComputedStyle($('a')).translate.split(' ')[1]); see(Math.abs(p.scrollHeight - y - 40) <= 1, 'it is scrolled as far as the box is'); "
        "if (i == 1) { p.scrollTop = 1e6; window.most = p.scrollTop; } see(p.scrollTop <= p.scrollHeight - 100 + 1, 'and no farther, though it was')", "$('port').scrollTop < most - 100"), PLAYED),
    "overflow of the page": (playing("#a { width: 40px; height: 40px; animation: a 0.4s linear infinite alternate } @keyframes a { from { translate: 0 9000px } to { translate: 0 4000px } }",
        "<div id=a></div>", "const y = parseFloat(getComputedStyle($('a')).translate.split(' ')[1]), all = document.documentElement; see(Math.abs(all.scrollHeight - y - 60) <= 1, 'the page is as high as the box is far'); "
        "if (i == 1) { scrollTo(0, 1e6); window.most = scrollY; } see(scrollY <= all.scrollHeight - innerHeight + 1, 'and is scrolled no farther')", "scrollY < most - 100"), PLAYED),
    # Only what is less than opaque stacks: then it is over the box after it, which else is over it.
    "opacity that reaches 1": (playing("#a, #b { width: 40px; height: 40px } #b { margin-top: -40px } #a { animation: a 0.4s steps(4) infinite } @keyframes a { from { opacity: 1 } to { opacity: 0.2 } }",
        "<div id=a></div><div id=b></div>", "const r = $('b').getBoundingClientRect(), whole = getComputedStyle($('a')).opacity == '1'; moves.add('' + whole); see(document.elementFromPoint(r.x + 9, r.y + 9).id == (whole ? 'b' : 'a'), 'it is over the other while it is not opaque')",
        "moves.has('true') && moves.has('false')"), PLAYED),
    "children that inherit": (playing("#a { width: 40px; height: 40px; animation: a 0.4s linear infinite alternate } #b { transform: inherit; opacity: inherit; width: 9px; height: 9px } @keyframes a { from { transform: translateX(0); opacity: 0.1 } to { transform: translateX(300px); opacity: 0.9 } }",
        "<div id=a><div id=b></div></div>", "see(Math.abs($('b').getBoundingClientRect().x - 2 * at($('a'))) < 0.1 && getComputedStyle($('b')).opacity == getComputedStyle($('a')).opacity, 'the child moves twice as far')", "moves.size > 20"), PLAYED),
    "root": (playing("html { animation: a 0.4s linear infinite alternate } @keyframes a { from { transform: translateX(0); opacity: 0.1 } to { transform: translateX(300px); opacity: 0.9 } }",
        "<div id=a></div>", "see(Math.abs(at($('seen')) - at(document.documentElement)) < 0.1, 'all of the page moves')", "moves.size > 20"), PLAYED),
    "sticky box in a scroller that moves": (playing("#a { width: 90px; height: 90px; animation: a 0.4s linear infinite alternate } #port { height: 80px; overflow: auto } #in { position: sticky; top: 3px; height: 9px } #long { height: 2000px } @keyframes a { from { transform: translate(0, 0) } to { transform: translate(300px, 90px) } }",
        "<div id=a><div id=port><div id=in></div><div id=long></div></div></div>", "$('port').scrollTop = i * 5; see(Math.abs(top_('in') - top_('port') - 3) < 0.1 && Math.abs(top_('long') - top_('port') - 9 + i * 5) < 0.1, 'it sticks')", "moves.size > 20"), PLAYED),
    "fixed box in one that moves": (playing("#a { width: 90px; height: 90px; animation: a 0.4s linear infinite alternate } #in { position: fixed; left: 7px; width: 9px; height: 9px } @keyframes a { from { transform: translateX(0) } to { transform: translateX(300px) } }",
        "<div id=a><div id=in></div></div>", "scrollTo(0, i); see(Math.abs(at($('in')) - at($('a')) - 7) < 0.1, 'it goes with the box')", "moves.size > 20"), PLAYED),
    "part of a drawing": (playing("#a { animation: a 0.4s linear infinite alternate } @keyframes a { from { transform: translateX(0); opacity: 0.1 } to { transform: translateX(300px); opacity: 0.9 } }",
        "<svg width=400 height=40><g id=a><rect width=9 height=9 /></g></svg>", "see(Math.abs(at($('a')) - shift(getComputedStyle($('a')).transform)) < 0.1, 'it is where its transform has it')", "moves.size > 20"), PLAYED),
    "generated box": (playing("#a::before { content: 'x'; display: block; width: 40px; animation: a 0.4s linear infinite alternate } #port { width: 100px; overflow: auto } @keyframes a { from { transform: translateX(100px) } to { transform: translateX(500px) } }",
        "<div id=port><div id=a></div></div>", "const x = shift(getComputedStyle($('a'), '::before').transform); moves.add(x); see(Math.abs($('port').scrollWidth - x - 40) <= 1, 'it is scrolled to')", "moves.size > 20"), PLAYED),
    # What is only painted moves no box, but the borders that collapse have their colors from the layout.
    "colors": (playing("#a { width: 40px; height: 40px; animation: a 0.4s linear infinite alternate } #b { border-top: 1px solid } @keyframes a { from { color: rgb(0, 0, 0); background-color: red; transform: translateX(0) } to { color: rgb(250, 0, 0); background-color: blue; transform: translateX(300px) } }",
        "<div id=a><div id=b>b</div></div>", "see(getComputedStyle($('b')).color == getComputedStyle($('a')).color, 'the child has the color')", "moves.size > 20"), PLAYED),
    "colors that collapse": (playing("#a { border-collapse: collapse; animation: a 0.4s linear infinite alternate } td { border: 1px solid; padding: 0 } @keyframes a { from { color: rgb(0, 0, 0) } to { color: rgb(250, 0, 0) } }",
        "<table id=a><tr><td>a<td>b</table>", "moves.add(getComputedStyle($('a')).color); turns++", "moves.size > 10"), [("from", None), ("good", "turns or more")]),
    # A box that is transformed holds what is fixed in it, and one that is not does not: each of the two turns of a round lays the page out, and no other frame.
    "transform that ends": (playing("#a { margin-left: 50px; animation: a 0.5s linear infinite } #in { position: fixed; left: 7px; top: 0 } @keyframes a { from { transform: none } 50% { transform: none } to { transform: translateX(100px) } }",
        "<div id=a><div id=in>in</div></div>", "const t = getComputedStyle($('a')).transform; if (i > 1 && t != window.last && (t == 'none' || window.last == 'none')) turns++; window.last = t; see(Math.abs(at($('in')) - (t == 'none' ? 7 : 57 + shift(t))) < 0.1, 'it holds the fixed box while it is transformed')", "turns >= 3"),
        [("from", None), ("good", "turns")]),
    "content that changes": (page("", "<p id=p>text</p>", "said = 'from'; for (let i = 1; i <= 5; i++) { $('p').style.height = i * 10 + 'px'; await frame(); } said = `${$('p').offsetHeight}`"),
        [("from", None), ("50", 5)]),
}


def run(cases, codec, fonts, name):
    """What the runner wrote of a page: how often it was laid out, and what the page said."""
    source, wanted = CASES[name]
    jobs, replies = os.pipe(), os.pipe()
    helper = subprocess.Popen([codec, fonts], stdin=jobs[0], stdout=replies[1], env={})

    def descriptors():
        # Through numbers above them all, so that neither end is overwritten if it already is one of the two.
        for n, end in enumerate((jobs[1], replies[0])):
            os.dup2(end, 100 + n)
        for n in range(2):
            os.dup2(100 + n, 3 + n)
            os.close(100 + n)

    runner = subprocess.Popen([cases], stdin=subprocess.PIPE, stdout=subprocess.PIPE, close_fds=False, preexec_fn=descriptors, env={})
    for end in jobs + replies:
        os.close(end)
    out = runner.communicate(source.encode())[0].decode()
    helper.wait()
    lines = [line.split("\t", 1) for line in out.splitlines()]
    seen = [(int(count), said) for count, said in lines if said != "end"]
    took = [(said, count - seen[i - 1][0] if i else None) for i, (count, said) in enumerate(seen)]
    # A page that counts itself how often it has to be laid out says so after `good`. A frame that it did not look at may be one more.
    if str(wanted[-1][1]).startswith("turns") and took and took[-1][0].startswith("good "):
        turns = int(took[-1][0].split()[1])
        wanted = wanted[:-1] + [(took[-1][0], max(turns, took[-1][1]) if wanted[-1][1] == "turns or more" else turns)]
    exact = lines and lines[-1][1] == "end" and [said for said, _ in took] == [said for said, _ in wanted]
    return name, exact and all(most is None or count == most for (_, count), (_, most) in zip(took, wanted)), took


def main():
    cases, codec, font = (os.path.abspath(path) for path in sys.argv[1:4])
    names = sys.argv[4:] or list(CASES)
    failures = 0
    # One at a time would wait for a page's frames, most of which it sleeps through.
    with ThreadPoolExecutor(1 if len(names) == 1 else 4) as pool:
        for name, passed, took in pool.map(lambda name: run(cases, codec, os.path.dirname(font), name), names):
            print(("ok   " if passed else "FAIL ") + name + ("" if passed else f": {took}, not {CASES[name][1]}"))
            failures += not passed
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
