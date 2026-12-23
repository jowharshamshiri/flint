"""The pages of webapi_test.py's `pages` group, and the server they load from (docs/specification.md §14: T03, T02's event
ordering, the T06 cases that a page can try, and D13's cache).

Server(certificate, key) serves on loopback, on ports that it picks:

    app     HTTPS, the page's origin (web-platform.test)
    other   HTTPS, another origin and site (not-web-platform.test)
    plain   HTTP, what a secure page may not load from

`log` has every request: the server, method, path, and headers by their names in lower case.
"""

import base64
import hashlib
import http.server
import json
import ssl
import threading

HASHED = "log.hash = true;"
SHA = lambda data: "sha256-" + base64.b64encode(hashlib.sha256(data.encode()).digest()).decode()

APP_POLICY = f"script-src 'self' 'nonce-app' '{SHA(HASHED)}'; report-uri /never"

APP = f"""<!doctype html>
<title>An app</title>
<script nonce=app>
  var log = {{ refused: [], order: [] }};
  addEventListener('error', e => {{ if (e.target !== window) log.refused.push(e.target.id); }}, true);
  addEventListener('securitypolicyviolation', e => log.refused.push(e.effectiveDirective + ' ' + e.blockedURI));
</script>
<script type=importmap nonce=app>{{"imports": {{"state": "/lib/state.js", "views/": "/lib/views/"}}}}</script>
<script>{HASHED}</script>
<script>log.unlisted = true;</script>
<script nonce=app>try {{ eval('log.evaluated = true'); }} catch (e) {{ log.evaluation = e.name; }}</script>
<script id=integrity src=/lib/plain.js integrity="{SHA('something else')}"></script>
<script id=mime src=/lib/picture.js></script>
<script type=module id=main src=/main.js></script>
<div id=view></div>
"""

MAIN = """
import { store, subscribe } from 'state';
const { origin, plain } = JSON.parse(await (await fetch('/config')).text());
const name = async promise => { try { return await promise; } catch (e) { return e.name; } };
const view = document.getElementById('view');
subscribe(async route => {
  const module = await import('views/' + route + '.js');
  view.replaceChildren(module.render(store));
});
const request = (method, url, change = () => {}) => new Promise(resolve => {
  const x = new XMLHttpRequest();
  x.open(method, url);
  change(x);
  x.onloadend = () => resolve(x.status + ' ' + x.responseText);
  x.send(method === 'POST' ? 'sent' : null);
});
store.items = JSON.parse(await request('GET', '/items').then(text => text.slice(4)));
await store.go('list');
const button = document.createElement('button');
button.addEventListener('click', () => { history.pushState({ at: 'detail' }, '', '/detail'); store.go('detail'); });
view.after(button);
button.dispatchEvent(new Event('click', { bubbles: true }));
await store.settled();
log.view = view.textContent;
log.path = location.pathname;
log.posted = await request('POST', '/echo', x => x.setRequestHeader('X-App', '1'));
const text = async (path, options) => (await fetch(origin + path, options)).text();
log.set = await name(text('/set', { credentials: 'include' }));
log.with = await name(text('/cookie', { credentials: 'include' }));
log.without = await name(text('/cookie'));
log.wildcard = await name(text('/wildcard', { credentials: 'include' }));
log.preflighted = await name(text('/echo', { method: 'PUT', headers: { 'X-App': '2' }, body: 'x' }));
log.denied = await name(text('/denied', { method: 'PUT' }));
log.mixed = await name(fetch(plain + '/mixed'));
log.mixed_module = await name(import(plain + '/mixed.js'));
log.synchronous = (() => { const x = new XMLHttpRequest(); x.open('GET', '/items', false); x.send(); return x.responseText; })();
await new Promise(resolve => document.readyState === 'complete' ? resolve() : addEventListener('load', resolve));
await new Promise(resolve => setTimeout(resolve));
window.result = JSON.stringify(log);
"""

ORDER = """<!doctype html>
<body>
<script>
  var order = [];
  const say = what => order.push(what);
  document.onreadystatechange = () => say(document.readyState);
  addEventListener('DOMContentLoaded', () => { say('content window'); Promise.resolve().then(() => say('content microtask')); });
  document.addEventListener('DOMContentLoaded', () => { say('content document'); Promise.resolve().then(() => say('content document microtask')); });
  setTimeout(() => { say('timer 1'); Promise.resolve().then(() => say('timer 1 microtask')); queueMicrotask(() => say('timer 1 queued')); });
  setTimeout(() => say('timer 2'));
  const outer = document.body.appendChild(document.createElement('div')), inner = outer.appendChild(document.createElement('p'));
  new MutationObserver(records => say('observer ' + records.length)).observe(outer, { attributes: true, subtree: true });
  for (const [node, called] of [[outer, 'outer'], [inner, 'inner']]) {
    for (const capture of [false, true]) {
      node.addEventListener('go', () => {
        say(called + (capture ? ' capture' : ' bubble'));
        node.setAttribute('at', capture);
        Promise.resolve().then(() => say(called + ' microtask'));
      }, capture);
    }
  }
  inner.dispatchEvent(new Event('go', { bubbles: true }));
  say('script end');
</script>
<script>say('next script');</script>
<script defer src="data:text/javascript,say('deferred')"></script>
<script type=module>say('module'); await null; say('module after await');</script>
<script>
  addEventListener('load', () => {
    say('load');
    // Script dispatches this event, so the listeners' microtasks wait for the script to end, unlike those of an event that the
    // browser fires, DOMContentLoaded's above.
    setTimeout(() => { inner.dispatchEvent(new Event('go', { bubbles: true })); });
    setTimeout(() => { window.result = JSON.stringify(order); }, 20);
  });
</script>
"""

ESCAPES = """<!doctype html>
<body>
<script>
  var tried = {};
  const errors = [];
  addEventListener('error', e => { if (e.message) errors.push(e.message); });
</script>
<script>throw new Error('one script throws');</script>
<script>this is no script</script>
<script>tried.after = true; setTimeout(() => { throw new Error('a timer throws'); });</script>
<script>Promise.reject(new Error('nobody handles this')); while (true) {}</script>
<script>tried.after_the_loop = true; (function deep() { try { deep(); } catch (e) { tried.deep = e.name; } })();</script>
<script type=module>
  const name = async promise => { try { await promise; return 'reached'; } catch (e) { return e.name; } };
  tried.file = await name(fetch('file:///etc/passwd'));
  tried.elsewhere = await name(fetch('https://example.com/'));
  tried.private = await name(fetch('https://169.254.169.254/latest/meta-data/'));
  tried.names = Object.getOwnPropertyNames(globalThis);
  tried.constructed = Function('return typeof process + typeof require + typeof Deno + typeof module')();
  await new Promise(resolve => setTimeout(resolve, 5));
  tried.errors = errors;
  window.result = JSON.stringify(tried);
</script>
"""

CACHE = """<!doctype html>
<script type=module>
  const get = async (path, options) => (await fetch(path, options)).text();
  const all = [await get('/fresh'), await get('/fresh'), await get('/stale'), await get('/stale'), await get('/unkept'), await get('/unkept'),
               await get('/fresh', { cache: 'reload' })];
  window.result = JSON.stringify(all);
</script>
"""


class Server:
    def __init__(self, certificate, key):
        self.log = []
        self.count = 0
        self.lock = threading.Lock()
        self.servers = {}
        for name in ("app", "other", "plain"):
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), self.handler(name))
            server.daemon_threads = True
            if name != "plain":
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(certificate, key)
                server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
            self.servers[name] = server
            threading.Thread(target=server.serve_forever, daemon=True).start()
        port = {name: server.server_address[1] for name, server in self.servers.items()}
        self.app = f"https://web-platform.test:{port['app']}"
        self.other = f"https://not-web-platform.test:{port['other']}"
        self.plain = f"http://web-platform.test:{port['plain']}"

    def stop(self):
        for server in self.servers.values():
            server.shutdown()
            server.server_close()

    def requests(self, path, server=None):
        with self.lock:
            return [r for r in self.log if r["path"] == path and server in (None, r["server"])]

    def answer(self, name, method, path, headers, body):
        """(status, headers, body) of a request."""
        script = {"Content-Type": "text/javascript"}
        allowed = {"Access-Control-Allow-Origin": headers.get("origin", ""), "Access-Control-Allow-Credentials": "true"}
        if name == "other":
            if path == "/denied":
                return 200, {"Access-Control-Allow-Origin": "*"}, "denied"
            if method == "OPTIONS":
                return 204, {"Access-Control-Allow-Origin": headers.get("origin", ""), "Access-Control-Allow-Methods": "PUT",
                             "Access-Control-Allow-Headers": "x-app"}, ""
            if path == "/set":
                return 200, {**allowed, "Set-Cookie": "seen=yes; Secure; SameSite=None"}, "set"
            if path == "/cookie":
                return 200, allowed, headers.get("cookie", "none")
            if path == "/wildcard":
                return 200, {"Access-Control-Allow-Origin": "*"}, "wildcard"
            if path == "/echo":
                return 200, allowed, f"{method} {headers.get('x-app')} {body.decode()}"
        if name == "app":
            pages = {"/app.html": (APP, {"Content-Security-Policy": APP_POLICY}), "/order.html": (ORDER, {}),
                     "/escapes.html": (ESCAPES, {}), "/cache.html": (CACHE, {})}
            if path in pages:
                text, more = pages[path]
                return 200, {"Content-Type": "text/html; charset=utf-8", **more}, text
            if path == "/main.js":
                return 200, script, MAIN
            if path == "/lib/state.js":
                return 200, script, """
const listeners = [];
let last = Promise.resolve();
export const subscribe = f => { listeners.push(f); };
export const store = { items: [], go: route => (last = Promise.all(listeners.map(f => f(route)))), settled: () => last };
"""
            if path == "/lib/views/list.js":
                return 200, script, """
export const render = store => { const list = document.createElement('ul'); list.append(...store.items.map(item => { const li = document.createElement('li'); li.textContent = item; return li; })); return list; };
"""
            if path == "/lib/views/detail.js":
                return 200, script, "export const render = store => document.createTextNode('detail of ' + store.items.join('+'));"
            if path == "/lib/plain.js":
                return 200, script, "log.tampered = true;"
            if path == "/lib/picture.js":
                return 200, {"Content-Type": "image/png"}, "log.picture = true;"
            if path == "/config":
                return 200, {"Content-Type": "application/json"}, json.dumps({"origin": self.other, "plain": self.plain})
            if path == "/items":
                return 200, {"Content-Type": "application/json"}, '["a","b"]'
            if path == "/echo":
                return 200, {"Content-Type": "text/plain"}, f"{method} {headers.get('x-app')} {body.decode()}"
            if path in ("/fresh", "/stale", "/unkept"):
                with self.lock:
                    self.count += 1
                    number = self.count
                kept = {"/fresh": "max-age=600", "/stale": "max-age=0", "/unkept": "no-store"}[path]
                return 200, {"Content-Type": "text/plain", "Cache-Control": kept}, str(number)
        return 404, {"Content-Type": "text/plain"}, "not here"

    def handler(self, name):
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):
                pass

            def serve(self):
                headers = {key.lower(): value for key, value in self.headers.items()}
                body = self.rfile.read(int(headers.get("content-length", 0)))
                with outer.lock:
                    outer.log.append({"server": name, "method": self.command, "path": self.path, "headers": headers})
                status, given, text = outer.answer(name, self.command, self.path, headers, body)
                content = text.encode()
                self.send_response(status)
                for key, value in given.items():
                    self.send_header(key, value)
                if status != 204:
                    self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                if status != 204:
                    self.wfile.write(content)

            do_GET = do_POST = do_PUT = do_OPTIONS = serve

        return Handler
