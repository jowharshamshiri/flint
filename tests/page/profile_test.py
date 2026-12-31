"""What the profile leaves out, through `flint run` (crates/flint/docs/supported-profile.md; docs/specification.md F02, F05).

    profile_test.py FLINT CA CERTIFICATE KEY [PART...]

`tls` goes to servers that speak one version of TLS alone: 1.1 is refused, and a client that takes it shows that the server speaks it.
`absent` looks for the globals that the engine is not to have, in the page's realm, in a frame's and through the constructors that a page could
reach them by. This driver serves the pages on loopback with CERTIFICATE and KEY, which CA signed. FLINT is the launcher of a flint_runtime
folder.
"""

import http.server
import os
import socket
import ssl
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from commands_test import FAILURES, Flint, check, launcher_of  # noqa: E402

CAME = []


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        CAME.append(self.path)
        body = b"<!doctype html><title>Page</title><iframe src=/inner></iframe>" if self.path == "/" else b"<!doctype html><title>Inner</title>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve(certificate, key, version):
    """A server that speaks this version of TLS alone, however weak its ciphers: its port."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.set_ciphers("ALL:@SECLEVEL=0")
    context.minimum_version = context.maximum_version = version
    context.load_cert_chain(certificate, key)
    server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    server.handle_error = lambda *args: None
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_port


def spoken(port, ca):
    """The version that a client agrees on with the server which takes any."""
    context = ssl.create_default_context(cafile=ca)
    context.set_ciphers("ALL:@SECLEVEL=0")
    context.minimum_version = ssl.TLSVersion.TLSv1
    with socket.create_connection(("127.0.0.1", port), timeout=5) as plain, context.wrap_socket(plain, server_hostname="127.0.0.1") as wrapped:
        return wrapped.version()


def tls(launcher, ca, certificate, key):
    for version, name, taken in [(ssl.TLSVersion.TLSv1_1, "TLSv1.1", False), (ssl.TLSVersion.TLSv1_2, "TLSv1.2", True), (ssl.TLSVersion.TLSv1_3, "TLSv1.3", True)]:
        port = serve(certificate, key, version)
        check(spoken(port, ca) == name, f"a server speaks {name} alone")
        origin = f"https://127.0.0.1:{port}"
        with tempfile.TemporaryDirectory() as folder:
            flint = Flint(launcher, [origin], folder, more={"caBundle": ca})
            CAME.clear()
            answer = flint.ask("navigate", url=origin + "/")
            if taken:
                check(isinstance(answer, dict) and "/" in CAME, "  and flint speaks it", answer)
            else:
                check(answer == "TLS_ERROR" and CAME == [], "  and flint refuses it, before any request", (answer, CAME))
            check(flint.close() == 0, "  close ends flint with 0")


ABSENT = ["SharedArrayBuffer", "Atomics", "WeakRef", "FinalizationRegistry", "WebAssembly"]


def absent(launcher, ca, certificate, key):
    origin = f"https://127.0.0.1:{serve(certificate, key, ssl.TLSVersion.TLSv1_3)}"
    with tempfile.TemporaryDirectory() as folder:
        flint = Flint(launcher, [origin], folder, more={"caBundle": ca})
        flint.ask("navigate", url=origin + "/")
        ask = """names => { const inner = document.querySelector('iframe').contentWindow;
          return names.map(name => [name in globalThis, Reflect.has(inner, name), Function('return typeof ' + name)(), inner.eval('typeof ' + name)]); }"""
        for name, found in zip(["WeakMap"] + ABSENT, flint.ask("evaluate", source=ask, args=[["WeakMap"] + ABSENT])["value"]):
            there = [True, True, "function", "function"] if name == "WeakMap" else [False, False, "undefined", "undefined"]
            check(found == there, f"{name} is {'there' if there[0] else 'absent'}, in a page and in a frame", found)
        check(flint.close() == 0, "close ends flint with 0")


PARTS = [tls, absent]


def main():
    launcher, files = launcher_of(sys.argv[1]), [os.path.abspath(path) for path in sys.argv[2:5]]
    for part in PARTS:
        if sys.argv[5:] and part.__name__ not in sys.argv[5:]:
            continue
        try:
            part(launcher, *files)
        except (AssertionError, KeyError, OSError, TypeError, ValueError) as error:
            check(False, f"{part.__name__} went to its end", repr(error))
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
