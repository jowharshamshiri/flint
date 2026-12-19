"""The controlled HTTP and HTTPS fixture server of flint's tests (docs/specification.md §5, §14 T01, T05, T06).

    server.py TLS_FOLDER LOG

Serves, on loopback ports that it picks, four servers that share one set of routes:

    https       127.0.0.1 and ::1, with a certificate the fixture CA signed (TLS_FOLDER/server.pem)
    wrongHost   127.0.0.1, with a certificate for another host, signed by the CA
    untrusted   127.0.0.1, with a self-signed certificate
    http        127.0.0.1, without TLS

Once all listen, it prints {"https": PORT, "https6": PORT, "wrongHost": PORT, "untrusted": PORT, "http": PORT} as
one line on standard output. Every request it receives is appended to LOG as one JSON line: the server, method,
path, headers and body (base64), so that a test can show what flint sent, and what it never sent. It ends when its
standard input does.

Routes:
    /ok                      200, text/html "hello"
    /missing                 404
    /redirect/N              302 to /redirect/N-1, and /redirect/0 is 200 "landed"
    /to?location=L&status=S  status S (302 if absent) with Location L
    /gzip                    200, a gzip body that decodes to GZIP_TEXT
    /chunked                 200, chunked, CHUNKED_TEXT in several chunks
    /cookies?set=H&set=H...  200, a Set-Cookie header for each H
    /echo                    200, application/json: the method, path, headers and body (base64) it got
    /big?size=N              200, N bytes of "x"
    /drop                    no response: the connection closes once the request is read
"""

import base64
import gzip
import http.server
import json
import socket
import ssl
import sys
import threading
import urllib.parse

GZIP_TEXT = b"<!doctype html><p>" + b"compressed " * 400 + b"</p>"
CHUNKED_TEXT = b"".join(b"chunk %d;" % n for n in range(200))

log_lock = threading.Lock()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "flint-fixture"
    sys_version = ""

    def log_message(self, format, *args):
        pass

    def record(self, body):
        entry = {
            "server": self.server.name,
            "method": self.command,
            "path": self.path,
            "headers": [[name, value] for name, value in self.headers.items()],
            "body": base64.b64encode(body).decode("ascii"),
        }
        with log_lock, open(self.server.log, "a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")

    def send(self, status, body, headers=()):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def handle_any(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        self.record(body)
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
        path = url.path
        if path == "/ok":
            self.send(200, b"hello", [("Content-Type", "text/html")])
        elif path == "/missing":
            self.send(404, b"not here", [("Content-Type", "text/plain")])
        elif path.startswith("/redirect/"):
            left = int(path[len("/redirect/"):])
            if left > 0:
                self.send(302, b"", [("Location", f"/redirect/{left - 1}")])
            else:
                self.send(200, b"landed", [("Content-Type", "text/plain")])
        elif path == "/to":
            status = int(query.get("status", ["302"])[0])
            self.send(status, b"", [("Location", query["location"][0])])
        elif path == "/gzip":
            self.send(200, gzip.compress(GZIP_TEXT), [("Content-Type", "text/html"), ("Content-Encoding", "gzip")])
        elif path == "/chunked":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for at in range(0, len(CHUNKED_TEXT), 97):
                piece = CHUNKED_TEXT[at:at + 97]
                self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
            self.wfile.write(b"0\r\n\r\n")
        elif path == "/cookies":
            self.send(200, b"set", [("Set-Cookie", value) for value in query.get("set", [])])
        elif path == "/echo":
            answer = {
                "method": self.command,
                "path": self.path,
                "headers": [[name, value] for name, value in self.headers.items()],
                "body": base64.b64encode(body).decode("ascii"),
            }
            self.send(200, json.dumps(answer).encode("utf-8"), [("Content-Type", "application/json")])
        elif path == "/drop":
            self.close_connection = True
        elif path == "/big":
            self.send(200, b"x" * int(query["size"][0]), [("Content-Type", "text/plain")])
        else:
            self.send(404, b"no such route", [("Content-Type", "text/plain")])

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = handle_any


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # A client that ends a transfer early (a refused TLS handshake, a body over its limit) is expected here.
        if not isinstance(sys.exc_info()[1], (ConnectionError, ssl.SSLError)):
            super().handle_error(request, client_address)


class Server6(Server):
    address_family = socket.AF_INET6


def serve(name, server_class, address, log, certificate=None, key=None):
    server = server_class((address, 0), Handler)
    server.name = name
    server.log = log
    if certificate is not None:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(certificate, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def main():
    tls, log = sys.argv[1], sys.argv[2]
    open(log, "w", encoding="utf-8").close()
    ports = {
        "https": serve("https", Server, "127.0.0.1", log, f"{tls}/server.pem", f"{tls}/server.key"),
        "https6": serve("https6", Server6, "::1", log, f"{tls}/server.pem", f"{tls}/server.key"),
        "wrongHost": serve("wrongHost", Server, "127.0.0.1", log, f"{tls}/wrong-host.pem", f"{tls}/wrong-host.key"),
        "untrusted": serve("untrusted", Server, "127.0.0.1", log, f"{tls}/untrusted.pem", f"{tls}/untrusted.key"),
        "http": serve("http", Server, "127.0.0.1", log),
    }
    print(json.dumps(ports), flush=True)
    sys.stdin.read()


if __name__ == "__main__":
    main()
