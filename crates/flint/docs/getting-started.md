# Getting started

In this tutorial we read a page's text with flint, take a picture of the page, and fill in a form. flint has no window: everything goes in and comes out as
lines of JSON, in the terminal first and then from Python. You need a Linux computer, [rack](https://rattlerack.com/install), `git`
and Python 3.

## Install flint

On Ubuntu 23.10 and later:

```sh
sudo rack install --system --allow-user-namespaces flint
```

On any other Linux:

```sh
rack install flint
```

[The operator guide](operator-guide.md#install) says what the build needs. It takes about ten minutes. Then see that flint runs here:

```sh
flint --self-test
```

The line that it prints begins with `{"selfTest":"passed"`.

## Read a page

Make a folder to work in, and say in a file which site flint may load from:

```sh
mkdir first-flint
cd first-flint
echo '{"version": 1, "allowOrigins": ["https://example.com"]}' > flint.json
```

Now start flint, and give it three requests: open the page, read its first paragraph, and end.

```sh
flint run --config flint.json << 'END'
{"id": "1", "method": "navigate", "params": {"url": "https://example.com/"}}
{"id": "2", "method": "evaluate", "params": {"source": "() => document.querySelector('p').innerText"}}
{"id": "3", "method": "close", "params": {}}
END
```

flint prints four lines. The first says that it is ready, and each of the others answers the request with its `id`:

```
{"event":"ready","version":1,"session":"2da02025c673364cd62ba62a5ec71580"}
{"id":"1","ok":true,"result":{"url":"https://example.com/","generation":"1","status":200}}
{"id":"2","ok":true,"result":{"value":"This domain is for use in documentation examples without needing permission. …"}}
{"id":"3","ok":true,"result":{}}
```

The session's name is another each time. `evaluate` ran our function in the page, and its value came back.

## Take a picture

A program asks in the same way: it writes a line, and reads the answer. Save this as `picture.py`:

```python
import base64
import json
import subprocess

flint = subprocess.Popen(["flint", "run", "--config", "flint.json"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
flint.stdout.readline()  # flint is ready


def ask(id, method, **params):
    flint.stdin.write(json.dumps({"id": id, "method": method, "params": params}) + "\n")
    flint.stdin.flush()
    answer = json.loads(flint.stdout.readline())
    if not answer["ok"]:
        raise SystemExit(f"{method}: {answer['error']['code']}: {answer['error']['message']}")
    return answer["result"]


ask("1", "navigate", url="https://example.com/")
picture = ask("2", "screenshot")
with open("example.png", "wb") as file:
    file.write(base64.b64decode(picture["base64"]))
print(f"example.png, {picture['width']} x {picture['height']}")
ask("3", "close")
```

Run it:

```sh
python3 picture.py
```

It prints `example.png, 1280 x 720`. Open the picture: it is the page as flint draws it. Notice the rows of empty boxes among its
languages: flint draws with fonts of its own, which have no Arabic and no Chinese letters. The text is there all the same, and `evaluate` reads it.

## Fill in a form

flint's source has an example that clicks, types and waits. It brings its own page, which it serves on your computer:

```sh
git clone --depth 1 https://github.com/jowharshamshiri/flint.git
python3 flint/examples/greeting.py "$(command -v flint)"
```

It prints `success: Hello, Ada, in result.png of 1280 x 720`. The new picture shows the form with the name that flint typed, and the page's answer below it.
[The example's `greet`](https://github.com/jowharshamshiri/flint/blob/main/examples/greeting.py) has the requests one after another: `query` finds the field, `click`, `type` and `key` use it, and `wait`
waits for the answer.

## See what flint does not load

Ask for a page of a site that `flint.json` does not name:

```sh
flint run --config flint.json << 'END'
{"id": "1", "method": "navigate", "params": {"url": "https://example.org/"}}
{"id": "2", "method": "close", "params": {}}
END
```

The answer to the first request is a refusal, and nothing was sent to that site:

```
{"id":"1","ok":false,"error":{"code":"POLICY_DENIED","message":"the URL's origin is not one of the allowed origins"}}
```

Notice that this holds for everything in a page too. When a page takes its scripts, styles, fonts or pictures from another site, such as a CDN, name that origin
in `allowOrigins` as well. Otherwise the page goes on without them, and may look bare or do nothing. `refused`
in the answer to `info` names those that it asked for.

## Where to go on

You have opened pages, read them, taken their picture and used a form.

- flint shows less than the big browsers do. When a page looks other than you expect, see [what pages may use](supported-profile.md).
- [The API reference](api-reference.md) has every request, error and limit.
- [The operator guide](operator-guide.md) says how to run flint safely, and how to keep it running.
