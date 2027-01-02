# A window with a page in it

`host.c` is a small application for Linux desktops, X11 and Wayland, that embeds flint: a window of GTK 4's with a button, an address and, below them, a
page that its user reads and fills in. A page that this one opens, as a sign-in by another service does, has a window of its own. [Embedding flint](../../crates/flint/docs/embedding.md) explains how it works.

## Build it

It needs a C compiler, `pkg-config`, and GTK 4.14 or later with its headers, which distributions call `libgtk-4-dev`, `gtk4-devel` or `gtk4`. In this
folder:

```sh
cc -O2 -o host host.c ../../crates/flint/view/flint_view.c -I../../crates/flint/view $(pkg-config --cflags --libs gtk4) -lm
```

## Run it

Give it the path of flint, a configuration, and a page of an origin that the configuration allows:

```sh
./host "$(command -v flint)" flint.json https://example.com/
```

Ctrl+Q closes the window, unless the page has a use for it. With `--times` before the path of flint it writes, for a key that you press, how long it took
until the window was painted with what the key did.
