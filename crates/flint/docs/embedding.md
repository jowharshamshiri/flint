# Embedding flint

This guide shows a page in a part of your application's own window, and lets your user read it and fill it in. You need flint
([Getting started](getting-started.md)), an application with a window on Linux, and a little C; an application in another language can speak the
[view](api-reference.md#the-view) itself, which is two streams of bytes.

flint opens no window and connects to no display. Your application has the window, the keyboard, the pointer and the clipboard. It tells flint what
its user does, and flint gives it pictures of the page. A whole application of this kind, for GTK 4, is in
[`examples/embedding`](https://github.com/jowharshamshiri/flint/tree/main/examples/embedding): `host.c` has every step below.

## Build the library in

The library `flint_view` is two files, `flint_view.h` and `flint_view.c`, in
[`crates/flint/view`](https://github.com/jowharshamshiri/flint/tree/main/crates/flint/view). Copy them into your application from the release of flint that
you run, and compile them with it, as C11 and with `-lm`. They need nothing else, and the header has every function that this guide names.

## Start flint

```c
struct flint_view_process process;
flint_view *view = flint_view_start("/path/to/flint", "flint.json", &process);
```

`process.input` and `process.output` are the two ends of [the protocol](api-reference.md#the-protocol), by which a program drives the session. Open a page with it:

```json
{"id":"1","method":"navigate","params":{"url":"https://example.com/"}}
```

Read what flint answers, even if you do nothing with it. flint's session ends when you close `process.input`. Then wait for the process, which is your child.

## Put it in your loop

The library has no thread, and never waits. Watch its two descriptors in the loop that your toolkit has:

- when `flint_view_read_fd(view)` can be read, call `flint_view_take(view)`, and then `flint_view_next(view, &event)` until it gives false;
- when you have said something, call `flint_view_send(view)`. While `flint_view_wants_write(view)`, watch `flint_view_write_fd(view)` for writing too, and
  call it again.

Once `flint_view_take` gives anything but `FLINT_VIEW_OK` the view is over, and `flint_view_why` says why. Stop watching then.

## Give the page a place

```c
flint_view_show(view, width, height, scale, true, true);
```

`width` and `height` are in CSS pixels, which are your toolkit's logical ones, and `scale` is how many of the screen's pixels there are to each, 1.25 for
example. Call it again when either changes, as your user resizes the window or takes it to another screen. Call `flint_view_hide` while nobody can see the
window: flint paints nothing then, and there is no picture until you show the page again and a new one comes.

With each `FLINT_VIEW_EVENT_PICTURE` draw `flint_view_picture_of(view, event.layer)` again, which is always the whole picture; `event.changed` is the
part that is another. To be sharp each of its pixels has to come on one of the screen's: draw it `width / flint_view_scale(view)` wide, from a place where a
pixel of the screen begins. That scale is yours, unless no picture is large enough for it.

The last two arguments say that your application shows the page's [dialogs](#ask-what-the-page-asks), and [the pages that it opens](#show-the-pages-that-a-page-opens).

The layer `FLINT_VIEW_LAYER_FLOAT` has what lies over the page, such as an open list. `flint_view_float_at` says where. Give it a small window of
its own, since a list may reach out of the page and out of your window.

## Hand on what the user does

| Your toolkit tells you of | Call |
|---|---|
| the pointer's moves, and that it is gone | `flint_view_move`, `flint_view_out` |
| buttons and the wheel | `flint_view_press`, `flint_view_wheel` |
| keys | `flint_view_press_key` |
| text of an input method | `flint_view_text` |
| the keyboard's focus | `flint_view_focus` |

Places are in CSS pixels from the page's corner. Those of a pointer over the list are too: add where the list is.

A key has a name, a place, and the text that it gives. On Linux `flint_view_key_of` and `flint_view_code_of` give you the first two, from the keysym and
from the number that the kernel has for the key. `flint_view_command_of` says which keys edit a text, such as Ctrl+C, under a Persian
or Russian layout too.

**Copying and pasting.** With `FLINT_VIEW_EVENT_COPIED` put `event.text` on the clipboard. When your user pastes, read the clipboard and send its text with
the key, by the command `FLINT_VIEW_PASTE`. Read it at no other time: a page cannot ask for it.

**Shortcuts.** The page gets every key first. With `FLINT_VIEW_EVENT_UNUSED` it had no use for the key of the input `event.number`, which
`flint_view_press_key` gave you as you sent it. Then the key may be a shortcut of yours.

**Tab.** When the user comes to the page with Tab, say from which side: `flint_view_focus(view, true, FLINT_VIEW_FROM_START)`. With
`FLINT_VIEW_EVENT_LEAVE` Tab went on past the page's end, or with `event.back` before its start: move the focus to what you have there.

## Show whose page it is

Anything inside the picture is the page's own and may look like anything else, a password field of your application's included. So show your user, in a place
outside the picture, whose page it is: `flint_view_shown_page(view)->origin`. That is the page in the picture. `flint_view_told_page` may be the next one
already, which has no picture yet. A title is the page's own word too, and says nothing of whose it is.

If `secure` is false, the page came over a connection that others can read and change. If `failed` is not null there is no page: say so, and do not leave the last
picture there.

## Ask what the page asks

With `FLINT_VIEW_EVENT_DIALOG` the page's script waits for your user. Show `event.dialog->text` and, above it, `event.dialog->origin`: the words are the
page's. Put the origin in the dialog, since not every desktop shows a window's title, and never cut it at its end, which is the part that says whose
page it is. Then call `flint_view_answer`. For `FLINT_VIEW_LEAVE_PAGE` the page wants its user asked before it is left. It has no text: ask in your own words.

If `event.dialog` is null the dialog is over without an answer, and you take it away. If your application has no dialogs, give `flint_view_show` false
for them: then each is dismissed at once.

## Show the pages that a page opens

A page may open another, as a sign-in by another service does: the user clicks, a window of the service asks who he is, and tells the page that opened it.
With `FLINT_VIEW_EVENT_OPENED` there is such a page. `event.view` is its view, and every function of this guide takes it as it takes the first:

1. Make a window or a tab for it, beside the one of `event.opener`. `event.popup` says that the page asks for a window, and `event.width` and `event.height` how
   large a place it asks for, 0 for none.
2. Show it there, by `flint_view_show(event.view, ...)`, and [whose page it is](#show-whose-page-it-is). That matters more here than anywhere: it is most likely
   another's page than the one that the user came from, and about to ask for a password.
3. Hand on what the user does there to its view, and not to the first.

Each event says by `event.view` which page it happened to. The streams are the same for all: `flint_view_take`, `flint_view_next`, `flint_view_send` and the two
descriptors need only the first view.

When your user closes the window, call `flint_view_close(view)`. With `FLINT_VIEW_EVENT_CLOSED` the page is no more, because of that or by its own or its opener's
doing. Take its window away then, and do not use its view after that event: the library frees it. With `FLINT_VIEW_EVENT_RAISE` a page asks for the window of
`event.view` to come to the front.

A session has four pages at the most, and one is opened only where the user just clicked or pressed a key. To have none, give `flint_view_show` false for the
last argument: then `window.open` gives the page nothing, and a link to a new window goes to its own page. To refuse one page, close it as it is opened.
The program that drives the session sees of an opened page [its address and no more](api-reference.md#opened-pages).

## Let a program not see what is typed

A program that drives the session can read the page, and so what your user types into it. For a sign-in that it must not see, let the program and the
application with the window be two processes, and let the program [hand the page over](api-reference.md#handing-the-page-over):

1. The program starts flint itself, with `--view` and two pipes at the descriptors 3 and 4, and gives the other ends to the application.
2. The application makes its view of them by `flint_view_new`.
3. The program calls `handOver`. `FLINT_VIEW_EVENT_HOLDER` tells the application, and `flint_view_is_held` is true from then on.
4. When your user is done, the application calls `flint_view_done`.

What your user did until then is in no [response](api-reference.md#responses) that the program gets, however late it comes. But from then on the program can
read the page again, a field that still has what was typed included, and gets the responses to what the page's script sends later of itself. So call
`flint_view_done` once the page has gone on from the sign-in, and not before.

What a page does with what is typed is its own matter: hand over only pages of sites that you trust with it.
