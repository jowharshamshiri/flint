"""The controlled HTTP and HTTPS fixture server of flint's tests (docs/specification.md §5, §14 T01, T05, T06).

    server.py TLS_FOLDER LOG

Serves, on loopback ports that it picks, four servers that share one set of routes:

    https       127.0.0.1 and ::1, with a certificate the fixture CA signed (TLS_FOLDER/server.pem)
    wrongHost   127.0.0.1, with a certificate for another host, signed by the CA
    untrusted   127.0.0.1, with a self-signed certificate
    http        127.0.0.1, without TLS

Once all listen, it prints {"https": PORT, "https6": PORT, "wrongHost": PORT, "untrusted": PORT, "http": PORT} as
one line on standard output. Every request it receives is appended to LOG as one JSON line: the server, method,
path, headers, body (base64) and the port it came from, so that a test can show what flint sent, and what it never sent. It ends when its
standard input does.

Routes:
    /ok                      200, text/html "hello"
    /missing                 404
    /redirect/N              302 to /redirect/N-1, and /redirect/0 is 200 "landed"
    /to?location=L&status=S  status S (302 if absent) with Location L
    /gzip                    200, a gzip body that decodes to GZIP_TEXT
    /coded/KIND              200, a body whose Content-Encoding is br, or gzip and br, with "not decoded"; or gzip with bytes
                             that are none (bad-gzip) or that end early (cut-gzip)
    /chunked                 200, chunked, CHUNKED_TEXT in several chunks
    /cookies?set=H&set=H...  200, a Set-Cookie header for each H
    /echo                    200, application/json: the method, path, headers and body (base64) it got
    /big?size=N              200, N bytes of "x"
    /reason                  200 with the reason phrase "Fine Indeed"
    /stray                   304 with a body, which HTTP forbids: its bytes stay on the connection, kept open
    /raw/KIND                bytes as they are, the connection then closed: 200 "to the close" with a Content-Length of letters,
                             of -1 or of none (letters, negative, empty), of 12 twice (twice), of 12 and 012 (differ); or a head that a
                             lone CR ends, with more after it (lone-cr) or not (last-cr), or that the close ends, after a line (unended) or inside one (cut)
    /drop                    no response: the connection closes once the request is read
    /closing/KIND            200, text/plain CLOSING_TEXT, the connection then closed: over TLS uncleanly (no
                             close_notify) for KIND length (a whole Content-Length), chunked (the terminal chunk),
                             short (a Content-Length of twice the bytes sent) and delimited (neither, the body
                             ended by the close); cleanly (close_notify first) for clean-delimited (neither)
"""

import base64
import gzip
import http.server
import json
import socket
import ssl
import sys
import threading
import time
import urllib.parse

GZIP_TEXT = b"<!doctype html><p>" + b"compressed " * 400 + b"</p>"
CHUNKED_TEXT = b"".join(b"chunk %d;" % n for n in range(200))
CLOSING_TEXT = b"closing " * 64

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
            "from": self.client_address[1],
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
        elif path.startswith("/empty/"):
            self.send(int(path[len("/empty/"):]), b"", [("Set-Cookie", "empty=1; Path=/")])
        elif path == "/download":
            self.send(200, b"<p>kept", [("Content-Type", "text/html"), ("Content-Disposition", 'Attachment; filename="a.html"')])
        elif path == "/archive":
            self.send(200, bytes(range(256)), [("Content-Type", "application/octet-stream"), ("Content-Disposition", "attachment")])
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
        elif path.startswith("/coded/"):
            kind = path[len("/coded/"):]
            coding = {"br": "br", "gzip-br": "gzip, br"}.get(kind, "gzip")
            body = {"bad-gzip": b"\x1f\x8bnothing", "cut-gzip": gzip.compress(GZIP_TEXT)[:40]}.get(kind, b"not decoded")
            self.send(200, body, [("Content-Type", "text/plain"), ("Content-Encoding", coding)])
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
        elif path == "/reason":
            self.send_response(200, "Fine Indeed")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif path == "/stray":
            self.send_response(304)
            self.end_headers()
            self.wfile.flush()
            time.sleep(0.05)
            self.wfile.write(b"stray")
        elif path.startswith("/raw/"):
            length = {"letters": "letters", "negative": "-1", "empty": "", "twice": "12, 12", "differ": "12, 012"}
            kind = path[len("/raw/"):]
            head = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n"
            if kind in length:
                self.wfile.write(head + f"Content-Length: {length[kind]}\r\n\r\nto the close".encode("ascii"))
            else:
                self.wfile.write(head + {"lone-cr": b"\rto the close", "last-cr": b"\r", "unended": b"X: 1\r\n", "cut": b"X: 1"}[kind])
            self.close_connection = True
            if isinstance(self.connection, ssl.SSLSocket):
                # TLS says that this is the end (close_notify), so that only the head's own end is missing.
                self.wfile.flush()
                self.connection.settimeout(5)
                self.connection.unwrap()
        elif path == "/drop":
            self.close_connection = True
        elif path.startswith("/closing/"):
            self.closing(path[len("/closing/"):])
        elif path == "/big":
            self.send(200, b"x" * int(query["size"][0]), [("Content-Type", "text/plain")])
        else:
            self.send(404, b"no such route", [("Content-Type", "text/plain")])

    def closing(self, kind):
        """A response that ends with the connection's close: RFC 9112 §9.8's cases of a TLS close."""
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        if kind == "length":
            self.send_header("Content-Length", str(len(CLOSING_TEXT)))
        elif kind == "short":
            self.send_header("Content-Length", str(2 * len(CLOSING_TEXT)))
        elif kind == "chunked":
            self.send_header("Transfer-Encoding", "chunked")
        elif kind not in ("delimited", "clean-delimited"):
            raise ValueError("no such closing kind: " + kind)
        self.send_header("Connection", "close")
        self.end_headers()
        if kind == "chunked":
            self.wfile.write(b"%x\r\n%s\r\n0\r\n\r\n" % (len(CLOSING_TEXT), CLOSING_TEXT))
        else:
            self.wfile.write(CLOSING_TEXT)
        self.wfile.flush()
        self.close_connection = True
        if isinstance(self.connection, ssl.SSLSocket):
            if kind == "clean-delimited":
                self.connection.unwrap()
            # An SSLSocket's shutdown drops its TLS state without a closure alert: the close is unclean.
            self.connection.shutdown(socket.SHUT_RDWR)

    def __getattr__(self, name):
        # Every method is served alike, whatever its name: the request line's method selects `do_` + it.
        if name.startswith("do_"):
            return self.handle_any
        raise AttributeError(name)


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
