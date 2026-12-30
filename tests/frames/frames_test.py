"""Which frames lay a page out, counted (docs/specification.md F10).

    frames_test.py CASES CODEC FONT [NAME...]

CASES is the runner (tests/frames/src), which writes how often the page was laid out each time that its script says something new; CODEC the
codec helper (native/codec), and FONT a font of the folder that it has its fonts from. With NAMEs only those cases run.
"""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

# `frame` ends once a frame is whole. An observer asks in each frame where a box is, as pictures that load lazily do, so that a frame that would lay the page out does.
PAGE = """<!doctype html><style>body { margin: 0 } #seen { width: 20px; height: 20px } .row { height: 30px } %s</style><div id=seen></div>%s%s
<script>const $ = id => document.getElementById(id), frame = () => new Promise(r => requestAnimationFrame(() => setTimeout(r))), top_ = id => $(id).getBoundingClientRect().top;
const told = []; new IntersectionObserver(l => told.push(...l)).observe($('seen'));
(async () => { await frame(); await frame(); await frame(); %s; await frame(); said = 'end'; })().catch(e => { said = 'failed: ' + e; });</script>"""
ROWS = "<div class=row>row <b>of</b> words</div>" * 60


def page(style, body, steps):
    return PAGE % (style, body, ROWS, steps)


# By name: the page, and the most layouts that each part of its script may take, from what is said before it to what is said next.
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
