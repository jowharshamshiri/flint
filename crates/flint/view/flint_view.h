// flint_view: shows a flint session's page in a place of an application's own window (docs/specification.md §8.4).
//
// It is this header and flint_view.c, in C11 and for Linux, or another system with POSIX.1-2024, without a dependency: an application builds both in. It speaks the
// view's two streams (schemas/view-v1.json) and does nothing that they do not allow, so an application may as well speak them itself.
//
// It has no thread and no state but a `flint_view`'s, calls nothing of the application's, and waits for nothing. The application watches
// the descriptors in its own loop:
//
//   poll `flint_view_read_fd` for reading, and `flint_view_write_fd` for writing while `flint_view_wants_write`
//   when either is ready: flint_view_take(view), flint_view_send(view), and then flint_view_next(view, &event) until it is false
//
// A page may open others, where the application says that it shows them. Each has a `flint_view` of its own, which comes with an event, and all of
// them have the streams of the session's in common: what reads, writes and tells of events does so for all, whichever view it is given.
//
// A view belongs to one thread at a time, and with it those of the pages that it opened. What it gives points into it: text and pixels hold until the next flint_view_take, and what an
// event points to until the next flint_view_next.
#ifndef FLINT_VIEW_H
#define FLINT_VIEW_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct flint_view flint_view;

// ---- Starting

// A flint process, with the ends of its protocol (docs/api-reference.md, "The protocol"), which are the application's to read, write and
// close. A program that only shows pages to its user may leave them to another process.
struct flint_view_process {
  pid_t pid;
  int input;   // write requests here; closing it ends the session
  int output;  // read answers here
};

// Starts `flint run --config CONFIG --view`, FLINT being the path of the program, and makes its view. Returns NULL, with errno, if it cannot.
// The process is the application's child, to be waited for.
flint_view *flint_view_start(const char *flint, const char *config, struct flint_view_process *process);

// A view over two streams that are there already: `from` is read, which flint writes at its descriptor 4, and `to` is written, which it reads
// at its 3. Both become the view's, which closes them, and are set to be read and written without waiting. NULL, with errno, if it cannot.
flint_view *flint_view_new(int from, int to);

// Ends the view of the session's page, and those of the pages that it opened, which ends nothing else of the session. For the view of an opened page
// it does nothing: that is there until the event which says that the page is closed has been looked at.
void flint_view_free(flint_view *view);

// ---- The streams

int flint_view_read_fd(const flint_view *view);
int flint_view_write_fd(const flint_view *view);
bool flint_view_wants_write(const flint_view *view);

enum flint_view_status {
  FLINT_VIEW_OK,
  FLINT_VIEW_ENDED,   // flint ended its stream, or said that the view is over
  FLINT_VIEW_BROKEN,  // what came is none of the view's: no more is read
  FLINT_VIEW_MEMORY,  // there is no memory for what came
  FLINT_VIEW_SYSTEM,  // reading or writing failed, by errno
};

// Reads what is there, as much as `flint_view_next` then tells of, and returns at once. Any status but OK stays: the last picture can be shown
// still, and nothing more comes.
enum flint_view_status flint_view_take(flint_view *view);

// Writes what waits for flint, as far as there is room.
enum flint_view_status flint_view_send(flint_view *view);

// Why the view is over, for a log: flint's own word, or what was wrong; NULL while it is not.
const char *flint_view_why(const flint_view *view);

// ---- What the page is like

struct flint_view_page {
  uint64_t generation;  // of its document; 0 for a page that could not be loaded
  const char *url;
  const char *origin;  // whose page it is: show this, and not the title, where a user is to know
  const char *title;   // the page's own word
  bool secure;         // it came by HTTPS, or from this computer
  bool loaded;
  const char *failed;  // NULL, or the code by which it could not be loaded or ended
};

// The page as flint told of it last; NULL before there is one.
const struct flint_view_page *flint_view_told_page(const flint_view *view);

// The page that is in the picture: another than flint_view_told_page while a new document has no picture yet, and NULL without a picture. An
// address that is shown above the picture is to be this one's.
const struct flint_view_page *flint_view_shown_page(const flint_view *view);

// How many pixels the picture has to a CSS pixel, as it was asked for last: draw it `width / scale` wide.
double flint_view_scale(const flint_view *view);

struct flint_view_picture {
  int width, height;      // in pixels; rows follow one another without a gap
  const uint8_t *pixels;  // red, green, blue and alpha, which is 255, a byte each
  uint64_t input;         // the number of the last input that the page had done with
};

enum flint_view_layer {
  FLINT_VIEW_LAYER_PAGE,
  FLINT_VIEW_LAYER_FLOAT,  // what lies over the page, such as an open list, and may reach out of it
};

// The picture of a layer, whole; NULL while there is none.
const struct flint_view_picture *flint_view_picture_of(const flint_view *view, enum flint_view_layer layer);

struct flint_view_rect {
  int x, y, width, height;
};

// Where the float's picture is, in CSS pixels from the page's corner: false while nothing floats.
bool flint_view_float_at(const flint_view *view, int *x, int *y);

// Where the next letter goes, in CSS pixels: false where no field takes one.
bool flint_view_caret(const flint_view *view, struct flint_view_rect *caret);

// The pointer's shape over the page, by its name in CSS.
const char *flint_view_cursor(const flint_view *view);

// Whether the program handed the page over to the user alone.
bool flint_view_is_held(const flint_view *view);

// ---- What happened

enum flint_view_event_type {
  FLINT_VIEW_EVENT_PICTURE,  // `layer`'s picture changed in `changed`, in its pixels: draw it again
  FLINT_VIEW_EVENT_PAGE,     // flint_view_told_page or flint_view_shown_page is another
  FLINT_VIEW_EVENT_FLOAT,    // flint_view_float_at is another: where there is none any more, draw without it
  FLINT_VIEW_EVENT_CARET,
  FLINT_VIEW_EVENT_CURSOR,
  FLINT_VIEW_EVENT_HOLDER,
  FLINT_VIEW_EVENT_COPIED,  // the user copied or cut `text`, which has `length` bytes: put it on the clipboard
  FLINT_VIEW_EVENT_DIALOG,  // `dialog` asks the user something, and flint_view_answer answers it; NULL: it is over without an answer, take it away
  FLINT_VIEW_EVENT_UNUSED,  // the page did nothing with the key of the input `number`: it may be a shortcut of the application's
  FLINT_VIEW_EVENT_LEAVE,   // Tab went past the page's end, or with `back` before its start: move the focus there, and call flint_view_focus
  FLINT_VIEW_EVENT_OPENED,  // `view` is that of a page which `opener` opened: show it, or close it
  FLINT_VIEW_EVENT_CLOSED,  // the page of `view` is no more: take its place away. The view goes with the next flint_view_next
  FLINT_VIEW_EVENT_RAISE,   // a page asks that the one of `view` be brought to the front
};

enum flint_view_dialog_kind {
  FLINT_VIEW_ALERT,
  FLINT_VIEW_CONFIRM,
  FLINT_VIEW_PROMPT,
  FLINT_VIEW_LEAVE_PAGE,  // whether the page may be left: ask in words of the application's, there is no text
};

struct flint_view_dialog {
  enum flint_view_dialog_kind kind;
  uint64_t number;
  const char *origin;   // whose text it is: show it with the text
  const char *text;     // the page's own
  const char *offered;  // what a prompt offers to be answered
};

struct flint_view_event {
  enum flint_view_event_type type;
  flint_view *view;  // the page that it happened to
  enum flint_view_layer layer;
  struct flint_view_rect changed;
  const char *text;
  size_t length;
  const struct flint_view_dialog *dialog;
  uint64_t number;
  bool back;
  // Of a page that was opened: who did, NULL if that is closed by now; whether it asks for a window of its own, and not a tab; and the size of its place
  // in CSS pixels that it asks for, 0 for none.
  flint_view *opener;
  bool popup;
  int width, height;
};

// The next thing that happened, in order: false once there is none. Pictures of one layer that follow one another are one event.
bool flint_view_next(flint_view *view, struct flint_view_event *event);

// ---- What the application says
//
// Each puts words in the queue for flint, and returns false, or 0 for an input's number, if the view is over, an argument is none that flint
// takes, or there is no memory. Text is UTF-8, at most 65,536 bytes, and the names of a key at most 64. flint_view_send writes them; call it once after all that one turn of the loop has to say.

// Shows the page in a place of this size in CSS pixels, each of them `scale` of the screen's pixels wide; call it again as either changes. A
// picture has at most 3840 by 2160 pixels, and a scale from 1 to 4: where that is too little the page is asked for at a smaller scale, which
// flint_view_scale says, and a place that is larger still is filled from its corner. With `dialogs` the application shows the dialogs of the
// page's script. With `pages`, said of the session's page, it shows those that pages open; without, none is opened.
bool flint_view_show(flint_view *view, int width, int height, double scale, bool dialogs, bool pages);

// Shows the page no more, until flint_view_show. From here to the first whole picture after that there is no picture, no page that is shown,
// and nothing that takes input; what flint painted before it read this is thrown away.
bool flint_view_hide(flint_view *view);

// Closes a page that was opened, as its user does; FLINT_VIEW_EVENT_CLOSED follows. False for the session's own.
bool flint_view_close(flint_view *view);

enum flint_view_from { FLINT_VIEW_FROM_NOWHERE, FLINT_VIEW_FROM_START, FLINT_VIEW_FROM_END };

// The user's keys go to the page, or to something else of the application's. `from` is where the Tab key came into the page from, if it did.
bool flint_view_focus(flint_view *view, bool has, enum flint_view_from from);

// What the user said to a dialog; `text`, or NULL, is the answer to a prompt.
bool flint_view_answer(flint_view *view, uint64_t dialog, bool accept, const char *text);

// The user has done with a page that was handed over.
bool flint_view_done(flint_view *view);

enum flint_view_modifier {
  FLINT_VIEW_SHIFT = 1,
  FLINT_VIEW_CONTROL = 2,
  FLINT_VIEW_ALT = 4,
  FLINT_VIEW_META = 8,
  FLINT_VIEW_ALT_GRAPH = 16,
  FLINT_VIEW_CAPS_LOCK = 32,
  FLINT_VIEW_NUM_LOCK = 64,
};

enum flint_view_button { FLINT_VIEW_LEFT, FLINT_VIEW_MIDDLE, FLINT_VIEW_RIGHT, FLINT_VIEW_BACK, FLINT_VIEW_FORWARD };

// What the user did, to the page in the picture, without which there is nothing to do it to: places are in CSS pixels from its corner, and may be past its edges while a button is held or
// something floats there. Each returns the input's number, which a later picture has once the page was done with it.
uint64_t flint_view_move(flint_view *view, double x, double y, unsigned modifiers);
uint64_t flint_view_out(flint_view *view, unsigned modifiers);
uint64_t flint_view_press(flint_view *view, enum flint_view_button button, bool down, double x, double y, unsigned modifiers);
uint64_t flint_view_wheel(flint_view *view, double x, double y, double across, double down, unsigned modifiers);

enum flint_view_command {
  FLINT_VIEW_NO_COMMAND,
  FLINT_VIEW_COPY,
  FLINT_VIEW_CUT,
  FLINT_VIEW_PASTE,
  FLINT_VIEW_SELECT_ALL,
  FLINT_VIEW_MOVE_BACKWARD,
  FLINT_VIEW_MOVE_FORWARD,
  FLINT_VIEW_MOVE_WORD_BACKWARD,
  FLINT_VIEW_MOVE_WORD_FORWARD,
  FLINT_VIEW_MOVE_LINE_START,
  FLINT_VIEW_MOVE_LINE_END,
  FLINT_VIEW_MOVE_START,
  FLINT_VIEW_MOVE_END,
  FLINT_VIEW_MOVE_UP,
  FLINT_VIEW_MOVE_DOWN,
  FLINT_VIEW_SELECT_BACKWARD,
  FLINT_VIEW_SELECT_FORWARD,
  FLINT_VIEW_SELECT_WORD_BACKWARD,
  FLINT_VIEW_SELECT_WORD_FORWARD,
  FLINT_VIEW_SELECT_LINE_START,
  FLINT_VIEW_SELECT_LINE_END,
  FLINT_VIEW_SELECT_START,
  FLINT_VIEW_SELECT_END,
  FLINT_VIEW_SELECT_UP,
  FLINT_VIEW_SELECT_DOWN,
  FLINT_VIEW_DELETE_BACKWARD,
  FLINT_VIEW_DELETE_FORWARD,
  FLINT_VIEW_DELETE_WORD_BACKWARD,
  FLINT_VIEW_DELETE_WORD_FORWARD,
  FLINT_VIEW_DELETE_LINE_START,
  FLINT_VIEW_DELETE_LINE_END,
};

// A key, by UI Events' names; NULL for what it has not. `key` is what it means, such as "a", "Enter" or "Shift", and `code` where it is, such as
// "KeyA". `text` is what it gives, if it gives any; with FLINT_VIEW_PASTE it is the clipboard's.
struct flint_view_key {
  const char *key, *code, *text;
  bool repeat;
  enum flint_view_command command;
};

uint64_t flint_view_press_key(flint_view *view, const struct flint_view_key *key, bool down, unsigned modifiers);

// Text that came without a key, as an input method makes it.
uint64_t flint_view_text(flint_view *view, const char *text);

// An editing command without a key, as from a menu, with the clipboard's text for FLINT_VIEW_PASTE and else NULL.
uint64_t flint_view_edit(flint_view *view, enum flint_view_command command, const char *text);

// ---- Linux's keys
//
// A toolkit on X11 and Wayland has for each key its place as a number of linux/input-event-codes.h (X11's keycode less 8), its keysym, and
// the text that it gives.

// UI Events' `code` of a place; NULL for one that has none.
const char *flint_view_code_of(unsigned evdev);

// UI Events' `key` of a keysym that gives no text, such as Return or Left; NULL for any other, whose `key` is its text.
const char *flint_view_key_of(uint32_t keysym);

// What a key does to a text on Linux with these modifiers held, where it is more than the key alone says: the one of this keysym, at the place
// `evdev`. Of a layout whose letters are not Latin, such as Persian or Russian, Control+C is the key where others have C. The page does it only
// where a field has the focus, and is asked first.
enum flint_view_command flint_view_command_of(uint32_t keysym, unsigned evdev, unsigned modifiers);

#ifdef __cplusplus
}
#endif

#endif
