"""Serves the page of session_test.c, and runs that with flint.

    session_test.py PROGRAMS FLINT

PROGRAMS is what build.sh makes.
"""

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading

PAGES = {
    "/form": """<!doctype html><title>Sign in</title><style>body { margin: 0; background: #0a0; font: 20px/30px monospace } input, select, button { position: absolute; left: 10px; width: 200px; height: 30px; margin: 0; font: inherit }</style>
<input id=i style="top: 10px"><select style="top: 60px"><option>one<option>two</select><button style="top: 110px" onclick="const sure = confirm('sure?'); document.title = `Hello ${i.value} ${sure}`">go</button>""",
    "/heavy": "<!doctype html><title>Heavy</title><body onclick='let all = []; for (;;) all.push(new Array(1e6).fill(1))' style='height: 300px'>",
    "/moves": "<!doctype html><title>Moves</title><body style='margin: 0'><div id=d style='position: absolute; top: 50px; width: 40px; height: 40px'></div><script>let n = 0; (function step() { d.style.background = `rgb(${++n % 256}, 0, 0)`; d.style.left = n % 90 + 'px'; requestAnimationFrame(step); })()</script>",
    "/opener": """<!doctype html><title>Opener</title><body style="margin: 0; height: 200px"><script>let w = null;
onmessage = e => { document.title = e.data; };
onclick = () => { if (w) { w.focus(); return; } w = open('/opened', 'o', 'width=200,height=120'); if (!w) { document.title = 'none'; return; } setInterval(() => { if (w.closed) document.title = 'closed'; }, 20); };</script>""",
    "/opened": "<!doctype html><title>Opened</title><body style='margin: 0; height: 120px; background: #b00' onclick='opener.postMessage(\"told\", \"*\")'>",
    "/next": "<!doctype html><title>Next</title><body style='background: #00b'>",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/cut":
            self.close_connection = True
            return
        body = PAGES.get(self.path, "").encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    programs, flint = (os.path.abspath(path) for path in sys.argv[1:3])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    with tempfile.TemporaryDirectory() as folder:
        config = os.path.join(folder, "flint.json")
        with open(config, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "allowOrigins": [origin], "timeoutMs": 10000}, out)
        return subprocess.run(["bin/session_test", flint, config, origin], cwd=programs, timeout=100).returncode


if __name__ == "__main__":
    sys.exit(main())
