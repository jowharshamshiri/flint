"""The page that Flint's example uses, served over HTTPS on 127.0.0.1:8443 (docs/specification.md §10).

    python3 fixture.py

Once it listens it prints the page's address as one line. It ends when its standard input does.

server.pem names 127.0.0.1 and is signed by ca.pem, which flint.json gives Flint as its caBundle. Both are fixtures: their keys
are published, so nothing else may trust them.
"""

import http.server
import os
import ssl
import sys
import threading
import urllib.parse

ADDRESS = ("127.0.0.1", 8443)
HERE = os.path.dirname(os.path.abspath(__file__))

PAGE = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<title>Greeting</title>
<style>
  body { font-family: sans-serif; margin: 40px }
  #result.ready { margin-top: 20px; padding: 10px; background: #e0f0e0 }
</style>
<h1>Who is there?</h1>
<form id="form">
  <label>Name <input id="name" name="name" required></label>
  <button>Greet</button>
</form>
<p id="result"></p>
<script>
  const result = document.querySelector('#result');
  document.querySelector('#form').addEventListener('submit', async event => {
    event.preventDefault();
    const name = new FormData(event.target).get('name');
    const response = await fetch('/greeting?' + new URLSearchParams({name}));
    result.textContent = await response.text();
    localStorage.setItem('name', name);
    result.className = 'ready';
  });
</script>
"""


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/":
            self.answer(200, "text/html", PAGE)
        elif url.path == "/greeting":
            name = urllib.parse.parse_qs(url.query).get("name", ["nobody"])[0]
            self.answer(200, "text/plain", f"Hello, {name}")
        else:
            self.answer(404, "text/plain", "There is no such page.")

    def answer(self, status, kind, text):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    server = http.server.ThreadingHTTPServer(ADDRESS, Handler)
    server.daemon_threads = True
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(os.path.join(HERE, "server.pem"), os.path.join(HERE, "server.key"))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("https://%s:%d/" % ADDRESS, flush=True)
    sys.stdin.read()


if __name__ == "__main__":
    main()
