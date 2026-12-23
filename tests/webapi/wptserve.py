"""Starts WPT's test server from the snapshot, for webapi_test.py (test configuration only, docs/conformance.md).

    wptserve.py ROOT CONFIG

ROOT is the WPT snapshot's root, which the server serves; CONFIG is the server's JSON configuration, which
webapi_test.py writes. The server runs until it is sent SIGTERM. Its handlers run in this interpreter, deps.lock's
Python, with the snapshot's own tools/ and the packages it vendors in tools/third_party, and nothing else.

One change is made to the server: it ends each TLS connection with a close_notify. wptserve sends a body whose
length it does not know (a static file's among them) delimited by closing the connection, and closes TLS sockets
without close_notify. flint's network helper takes the end of a close-delimited body only from a clean TLS close,
as RFC 9112 §9.8 says, since an unclean one cannot be told apart from a truncation (docs/trust-register.md, "The
network helper").

The server's processes are started by spawning, which runs this module again in each of them, so the path and the
change are set up at the module's top, and the server is started only in the first.
"""

import os
import ssl
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(sys.argv[1] if __name__ == "__main__" else os.environ["WPT_ROOT"], "tools"))
os.environ["WPT_ROOT"] = os.path.dirname(sys.path[0])
# Handlers import the snapshot's tools as a package (tools.wpt.utils).
sys.path.append(os.environ["WPT_ROOT"])
import localpaths  # noqa: F401, E402 (puts the snapshot's tools/third_party on the path)
from wptserve import server as wptserve_server  # noqa: E402

_shutdown_request = wptserve_server.WebTestServer.shutdown_request


def _shutdown_request_cleanly(self, request):
    """Sends close_notify before the socket is shut down, waiting at most a second for the client's."""
    if isinstance(request, ssl.SSLSocket):
        try:
            request.settimeout(1)
            request.unwrap()
        except (OSError, ValueError):
            pass
    _shutdown_request(self, request)


wptserve_server.WebTestServer.shutdown_request = _shutdown_request_cleanly

if __name__ == "__main__":
    from serve import serve  # noqa: E402

    serve.run(config_path=sys.argv[2], doc_root=sys.argv[1], h2=True, webtransport_h3=False, websocket_h3=False,
              dns=False, exit_after_start=False)
