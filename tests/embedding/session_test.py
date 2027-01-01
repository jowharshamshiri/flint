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
    "/next": "<!doctype html><title>Next</title><body style='background: #00b'>",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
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
        return subprocess.run(["bin/session_test", flint, config, origin], cwd=programs, timeout=60).returncode


if __name__ == "__main__":
    sys.exit(main())
