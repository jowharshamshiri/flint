// flint_view.h has what this does and how it is used.
// glibc has pipe2, which is POSIX's since 2024, under this name alone.
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include "flint_view.h"

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <math.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

// The bounds of the streams (schemas/view-v1.json).
enum {
  MOST_FRAME = 16 * 1024 * 1024,
  MOST_WIDTH = 3840,
  MOST_HEIGHT = 2160,
  HEAD = 54,
  MOST_TEXT = 65536,
  MOST_KEY = 64,
  MOST_DEPTH = 16,
  // What is read in one turn at the most, so that an application that draws comes to it.
  MOST_TAKEN = 32 * 1024 * 1024,
  // What waits for a flint that does not read.
  MOST_QUEUED = 16 * 1024 * 1024,
};

static const uint8_t WORDS = 1, PICTURE = 2;

// ---- Bytes

struct bytes {
  char *data;
  size_t length, room;
};

static bool reserve(struct bytes *bytes, size_t more) {
  if (more > SIZE_MAX / 2 - bytes->length) return false;
  size_t wanted = bytes->length + more;
  if (wanted <= bytes->room) return true;
  size_t room = bytes->room < 256 ? 256 : bytes->room;
  while (room < wanted) room *= 2;
  char *data = realloc(bytes->data, room);
  if (data == NULL) return false;
  bytes->data = data;
  bytes->room = room;
  return true;
}

static bool append(struct bytes *bytes, const void *data, size_t length) {
  if (!reserve(bytes, length)) return false;
  if (length > 0) memcpy(bytes->data + bytes->length, data, length);
  bytes->length += length;
  return true;
}

static bool append_text(struct bytes *bytes, const char *text) { return append(bytes, text, strlen(text)); }

// The length of the UTF-8 character at `text`, of which `left` bytes are there; 0 if it is none.
static size_t character(const unsigned char *text, size_t left) {
  if (left == 0) return 0;
  unsigned first = text[0];
  if (first < 0x80) return 1;
  size_t length = first >= 0xf0 ? 4 : first >= 0xe0 ? 3 : 2;
  if (first < 0xc2 || first > 0xf4 || left < length) return 0;
  for (size_t i = 1; i < length; i++) {
    if ((text[i] & 0xc0) != 0x80) return 0;
  }
  if ((first == 0xe0 && text[1] < 0xa0) || (first == 0xed && text[1] > 0x9f) || (first == 0xf0 && text[1] < 0x90) ||
      (first == 0xf4 && text[1] > 0x8f)) {
    return 0;
  }
  return length;
}

static bool is_utf8(const char *text, size_t length) {
  for (size_t at = 0; at < length;) {
    size_t step = character((const unsigned char *)text + at, length - at);
    if (step == 0) return false;
    at += step;
  }
  return true;
}

// ---- Reading JSON
//
// A value is the part of the frame's text that it has. `past_value` has checked all of it before any is read.

struct value {
  const char *at, *end;
};

static const char *past_space(const char *at, const char *end) {
  while (at < end && (*at == ' ' || *at == '\t' || *at == '\n' || *at == '\r')) at++;
  return at;
}

static int hex(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

// The code unit of the four digits at `at`; -1 if they are not there.
static int code_unit(const char *at, const char *end) {
  if (end - at < 4) return -1;
  int unit = 0;
  for (int i = 0; i < 4; i++) {
    int digit = hex(at[i]);
    if (digit < 0) return -1;
    unit = unit * 16 + digit;
  }
  return unit;
}

static const char *past_string(const char *at, const char *end) {
  if (at >= end || *at != '"') return NULL;
  for (at++; at < end; at++) {
    unsigned char c = (unsigned char)*at;
    if (c == '"') return at + 1;
    if (c < 0x20) return NULL;
    if (c != '\\') continue;
    at++;
    if (at >= end) return NULL;
    if (*at == 'u') {
      if (code_unit(at + 1, end) < 0) return NULL;
      at += 4;
    } else if (strchr("\"\\/bfnrt", *at) == NULL || *at == '\0') {
      return NULL;
    }
  }
  return NULL;
}

static const char *past_digits(const char *at, const char *end) {
  const char *start = at;
  while (at < end && *at >= '0' && *at <= '9') at++;
  return at > start ? at : NULL;
}

static const char *past_number(const char *at, const char *end) {
  if (at < end && *at == '-') at++;
  if (at < end && *at == '0') {
    at++;
  } else {
    at = past_digits(at, end);
  }
  if (at != NULL && at < end && *at == '.') at = past_digits(at + 1, end);
  if (at != NULL && at < end && (*at == 'e' || *at == 'E')) {
    at++;
    if (at < end && (*at == '+' || *at == '-')) at++;
    at = past_digits(at, end);
  }
  return at;
}

static const char *past_value(const char *at, const char *end, int depth);

// Past the members or the elements of what the bracket before `at` opened.
static const char *past_inside(const char *at, const char *end, char closing, int depth) {
  at = past_space(at, end);
  if (at < end && *at == closing) return at + 1;
  for (;;) {
    if (closing == '}') {
      at = past_string(past_space(at, end), end);
      if (at == NULL) return NULL;
      at = past_space(at, end);
      if (at >= end || *at != ':') return NULL;
      at++;
    }
    at = past_value(past_space(at, end), end, depth + 1);
    if (at == NULL) return NULL;
    at = past_space(at, end);
    if (at >= end) return NULL;
    if (*at == closing) return at + 1;
    if (*at != ',') return NULL;
    at++;
  }
}

static const char *past_value(const char *at, const char *end, int depth) {
  if (at >= end || depth > MOST_DEPTH) return NULL;
  static const char *const words[] = {"true", "false", "null"};
  for (size_t i = 0; i < 3; i++) {
    size_t length = strlen(words[i]);
    if ((size_t)(end - at) >= length && memcmp(at, words[i], length) == 0) return at + length;
  }
  if (*at == '"') return past_string(at, end);
  if (*at == '{') return past_inside(at + 1, end, '}', depth);
  if (*at == '[') return past_inside(at + 1, end, ']', depth);
  return past_number(at, end);
}

// The member `name` of an object; one without a place if there is none, or it is no object.
static struct value member(struct value object, const char *name) {
  const struct value none = {NULL, NULL};
  if (object.at == NULL || *object.at != '{') return none;
  size_t length = strlen(name);
  const char *at = past_space(object.at + 1, object.end);
  while (at < object.end && *at == '"') {
    const char *after = past_string(at, object.end);
    if (after == NULL) return none;
    bool is_it = (size_t)(after - at) == length + 2 && memcmp(at + 1, name, length) == 0;
    at = past_space(after, object.end);
    if (at >= object.end) return none;
    at = past_space(at + 1, object.end);
    const char *end = past_value(at, object.end, 0);
    if (end == NULL) return none;
    if (is_it) return (struct value){at, end};
    at = past_space(end, object.end);
    if (at >= object.end || *at != ',') return none;
    at = past_space(at + 1, object.end);
  }
  return none;
}

static bool is(struct value value, const char *text) {
  size_t length = strlen(text);
  return value.at != NULL && (size_t)(value.end - value.at) == length && memcmp(value.at, text, length) == 0;
}

static bool to_flag(struct value value, bool *out) {
  *out = is(value, "true");
  return *out || is(value, "false");
}

static bool to_count(const char *at, const char *end, uint64_t *out) {
  uint64_t count = 0;
  if (at >= end || (*at == '0' && end - at > 1)) return false;
  for (; at < end; at++) {
    if (*at < '0' || *at > '9') return false;
    unsigned digit = (unsigned)(*at - '0');
    if (count > (UINT64_MAX - digit) / 10) return false;
    count = count * 10 + digit;
  }
  *out = count;
  return true;
}

// A counter, which is a string of digits.
static bool to_counter(struct value value, uint64_t *out) {
  return value.at != NULL && *value.at == '"' && to_count(value.at + 1, value.end - 1, out);
}

static bool to_whole(struct value value, int *out) {
  if (value.at == NULL) return false;
  bool below = *value.at == '-';
  uint64_t count = 0;
  if (!to_count(value.at + below, value.end, &count) || count > INT_MAX) return false;
  *out = below ? -(int)count : (int)count;
  return true;
}

static size_t put_character(char *out, unsigned long c) {
  if (c < 0x80) {
    out[0] = (char)c;
    return 1;
  }
  size_t length = c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
  static const unsigned char first[] = {0, 0, 0xc0, 0xe0, 0xf0};
  for (size_t i = length - 1; i > 0; i--) {
    out[i] = (char)(0x80 | (c & 0x3f));
    c >>= 6;
  }
  out[0] = (char)(first[length] | c);
  return length;
}

enum reading { READ, NO_TEXT, NO_MEMORY };

// A string as the text that it stands for, with a zero behind it, which the caller frees.
static enum reading to_text(struct value value, char **out, size_t *length) {
  if (value.at == NULL || *value.at != '"') return NO_TEXT;
  // No character is longer than it is written.
  char *text = malloc((size_t)(value.end - value.at));
  if (text == NULL) return NO_MEMORY;
  size_t count = 0;
  for (const char *at = value.at + 1; at < value.end - 1; at++) {
    if (*at != '\\') {
      text[count++] = *at;
      continue;
    }
    at++;
    if (*at != 'u') {
      static const char written[] = "\"\\/bfnrt", meant[] = "\"\\/\b\f\n\r\t";
      text[count++] = meant[strchr(written, *at) - written];
      continue;
    }
    unsigned long c = (unsigned long)code_unit(at + 1, value.end);
    at += 4;
    if (c >= 0xd800 && c < 0xe000) {
      int low = c < 0xdc00 && value.end - at > 6 && at[1] == '\\' && at[2] == 'u' ? code_unit(at + 3, value.end) : -1;
      if (low < 0xdc00 || low > 0xdfff) {
        free(text);
        return NO_TEXT;
      }
      c = 0x10000 + ((c - 0xd800) << 10) + ((unsigned long)low - 0xdc00);
      at += 6;
    }
    count += put_character(text + count, c);
  }
  text[count] = '\0';
  *out = text;
  if (length != NULL) *length = count;
  return READ;
}

// ---- The view

// What flint told of a page, in memory of its own.
struct page {
  struct flint_view_page told;
  char *url, *origin, *title, *failed;
};

static void clear_page(struct page *page) {
  free(page->url);
  free(page->origin);
  free(page->title);
  free(page->failed);
  *page = (struct page){0};
}

static char *copy_of(const char *text) {
  if (text == NULL) return NULL;
  size_t length = strlen(text) + 1;
  char *copy = malloc(length);
  return copy == NULL ? NULL : memcpy(copy, text, length);
}

static void point_to_own(struct page *page) {
  page->told.url = page->url;
  page->told.origin = page->origin;
  page->told.title = page->title;
  page->told.failed = page->failed;
}

static bool copy_page(struct page *to, const struct page *from) {
  struct page copy = {.told = from->told, .url = copy_of(from->url), .origin = copy_of(from->origin), .title = copy_of(from->title), .failed = copy_of(from->failed)};
  if (copy.url == NULL || copy.origin == NULL || copy.title == NULL || (copy.failed == NULL) != (from->failed == NULL)) {
    clear_page(&copy);
    return false;
  }
  clear_page(to);
  *to = copy;
  point_to_own(to);
  return true;
}

// A layer's picture, and the next one while that is not whole, where it has another size.
struct layer {
  struct flint_view_picture picture;
  uint8_t *pixels;
  uint8_t *next;
  int next_width, next_height, rows;
  struct flint_view_rect changed;
};

static void clear_layer(struct layer *layer) {
  free(layer->pixels);
  free(layer->next);
  *layer = (struct layer){0};
}

// An event that waits, with what it points to.
struct item {
  struct flint_view_event event;
  char *text, *origin, *offered;
  bool asks;
  struct flint_view_dialog dialog;
};

static void clear_item(struct item *item) {
  free(item->text);
  free(item->origin);
  free(item->offered);
  *item = (struct item){0};
}

// The two streams, which a session's page and those that it opened have in common, and what happened to any of them.
struct stream {
  int from, to;
  enum flint_view_status status;
  char why[160];
  // The frame that is being read: its length first.
  uint8_t header[4];
  size_t header_length, wanted;
  struct bytes frame;
  // What waits to be written, how much of it was, and where its last frame begins if that is a move of the pointer over the page `mover`.
  struct bytes queue;
  size_t sent, last_move;
  bool ends_in_move;
  int mover;
  // The events that wait, from `first` on; the one before was given last.
  struct item *items;
  size_t first, count, room;
  struct item given;
  // The session's own page, and behind it those that were opened.
  flint_view *views;
};

struct flint_view {
  struct stream *stream;
  flint_view *next;
  // As flint counts the pages: 0 is the session's own.
  int number;
  // Flint said that the page is no more: the view is there for that event alone, and nothing else is of it.
  bool closed;
  uint64_t inputs;
  struct page page, shown;
  bool has_page, has_shown;
  // The page is hidden; and it was so once: a part of a picture may come then whose whole was thrown away.
  bool hides, hid;
  double scale;
  struct layer layers[2];
  bool floats, has_caret, held;
  int float_x, float_y;
  struct flint_view_rect caret;
  char cursor[32];
};

static enum flint_view_status stop(flint_view *view, enum flint_view_status status, const char *why) {
  if (view->stream->status == FLINT_VIEW_OK) {
    view->stream->status = status;
    snprintf(view->stream->why, sizeof view->stream->why, "%s", why);
  }
  return view->stream->status;
}

static void no_memory(flint_view *view) { stop(view, FLINT_VIEW_MEMORY, "there is no memory for what flint said"); }

static void broken(flint_view *view, const char *why) { stop(view, FLINT_VIEW_BROKEN, why); }

static struct item *add_item(flint_view *view, enum flint_view_event_type type) {
  if (view->stream->count == view->stream->room) {
    size_t room = view->stream->room == 0 ? 16 : view->stream->room * 2;
    struct item *items = room > SIZE_MAX / sizeof *items ? NULL : realloc(view->stream->items, room * sizeof *items);
    if (items == NULL) {
      no_memory(view);
      return NULL;
    }
    view->stream->items = items;
    view->stream->room = room;
  }
  struct item *item = &view->stream->items[view->stream->count++];
  *item = (struct item){.event.type = type, .event.view = view};
  return item;
}

static flint_view *add_view(struct stream *stream, int number) {
  flint_view *view = calloc(1, sizeof *view);
  if (view == NULL) return NULL;
  view->stream = stream;
  view->number = number;
  view->scale = 1;
  strcpy(view->cursor, "default");
  flint_view **last = &stream->views;
  while (*last != NULL) last = &(*last)->next;
  *last = view;
  return view;
}

static flint_view *find_view(const struct stream *stream, uint64_t number) {
  flint_view *view = stream->views;
  while (view != NULL && (view->closed || (uint64_t)view->number != number)) view = view->next;
  return view;
}

flint_view *flint_view_new(int from, int to) {
  const int ends[2] = {from, to};
  for (int i = 0; i < 2; i++) {
    int flags = fcntl(ends[i], F_GETFL);
    if (flags < 0 || fcntl(ends[i], F_SETFL, flags | O_NONBLOCK) < 0 || fcntl(ends[i], F_SETFD, FD_CLOEXEC) < 0) return NULL;
  }
  struct stream *stream = calloc(1, sizeof *stream);
  if (stream == NULL) return NULL;
  stream->from = from;
  stream->to = to;
  flint_view *view = add_view(stream, 0);
  if (view == NULL) free(stream);
  return view;
}

// Takes a view out of its stream's.
static void drop_view(flint_view *view) {
  flint_view **at = &view->stream->views;
  while (*at != view) at = &(*at)->next;
  *at = view->next;
  clear_page(&view->page);
  clear_page(&view->shown);
  clear_layer(&view->layers[0]);
  clear_layer(&view->layers[1]);
  free(view);
}

void flint_view_free(flint_view *view) {
  // That of an opened page goes with the page, or with the session's own.
  if (view == NULL || view->number != 0) return;
  struct stream *stream = view->stream;
  close(stream->from);
  close(stream->to);
  for (size_t i = stream->first; i < stream->count; i++) clear_item(&stream->items[i]);
  clear_item(&stream->given);
  free(stream->items);
  while (stream->views != NULL) drop_view(stream->views);
  free(stream->frame.data);
  free(stream->queue.data);
  free(stream);
}

// ---- Starting

// Both ends of a pipe at 10 or more, where no descriptor of the child's is, and closed in any other child.
static bool make_pipe(int ends[2]) {
  int made[2];
  if (pipe2(made, O_CLOEXEC) != 0) return false;
  for (int i = 0; i < 2; i++) ends[i] = fcntl(made[i], F_DUPFD_CLOEXEC, 10);
  int error = errno;
  close(made[0]);
  close(made[1]);
  errno = error;
  return ends[0] >= 0 && ends[1] >= 0;
}

static int spawn_flint(const char *flint, const char *config, const int ends[4], pid_t *pid) {
  extern char **environ;
  char name[] = "flint", run[] = "run", with[] = "--config", views[] = "--view";
  char *path = copy_of(config);
  if (path == NULL) return ENOMEM;
  char *arguments[] = {name, run, with, path, views, NULL};
  // Its standard input and output, and the view's two streams.
  static const int places[4] = {0, 1, 3, 4};
  posix_spawn_file_actions_t actions;
  posix_spawnattr_t attributes;
  int error = posix_spawn_file_actions_init(&actions);
  if (error == 0) {
    error = posix_spawnattr_init(&attributes);
    if (error == 0) {
      sigset_t none, usual;
      sigemptyset(&none);
      sigemptyset(&usual);
      sigaddset(&usual, SIGPIPE);
      posix_spawnattr_setsigmask(&attributes, &none);
      posix_spawnattr_setsigdefault(&attributes, &usual);
      error = posix_spawnattr_setflags(&attributes, POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSIGDEF);
      for (int i = 0; i < 4 && error == 0; i++) error = posix_spawn_file_actions_adddup2(&actions, ends[i], places[i]);
      if (error == 0) error = posix_spawn(pid, flint, &actions, &attributes, arguments, environ);
      posix_spawnattr_destroy(&attributes);
    }
    posix_spawn_file_actions_destroy(&actions);
  }
  free(path);
  return error;
}

flint_view *flint_view_start(const char *flint, const char *config, struct flint_view_process *process) {
  // Of each pipe the reading end is first: requests, answers, the host's words and flint's.
  int pipes[4][2] = {{-1, -1}, {-1, -1}, {-1, -1}, {-1, -1}};
  flint_view *view = NULL;
  int error = 0;
  for (int i = 0; i < 4 && error == 0; i++) {
    if (!make_pipe(pipes[i])) error = errno;
  }
  if (error == 0 && (view = flint_view_new(pipes[3][0], pipes[2][1])) == NULL) error = errno;
  if (error == 0) {
    const int ends[4] = {pipes[0][0], pipes[1][1], pipes[2][0], pipes[3][1]};
    error = spawn_flint(flint, config, ends, &process->pid);
  }
  const int theirs[4] = {pipes[0][0], pipes[1][1], pipes[2][0], pipes[3][1]};
  for (int i = 0; i < 4; i++) {
    if (theirs[i] >= 0) close(theirs[i]);
  }
  if (error == 0) {
    process->input = pipes[0][1];
    process->output = pipes[1][0];
    return view;
  }
  if (view != NULL) {
    flint_view_free(view);
  } else {
    if (pipes[3][0] >= 0) close(pipes[3][0]);
    if (pipes[2][1] >= 0) close(pipes[2][1]);
  }
  if (pipes[0][1] >= 0) close(pipes[0][1]);
  if (pipes[1][0] >= 0) close(pipes[1][0]);
  errno = error;
  return NULL;
}

// ---- What flint says

static struct flint_view_rect around(struct flint_view_rect a, struct flint_view_rect b) {
  if (a.width == 0) return b;
  int x = a.x < b.x ? a.x : b.x, y = a.y < b.y ? a.y : b.y;
  int right = a.x + a.width > b.x + b.width ? a.x + a.width : b.x + b.width;
  int bottom = a.y + a.height > b.y + b.height ? a.y + a.height : b.y + b.height;
  return (struct flint_view_rect){x, y, right - x, bottom - y};
}

static uint64_t big_endian(const uint8_t *at, int length) {
  uint64_t value = 0;
  for (int i = 0; i < length; i++) value = value << 8 | at[i];
  return value;
}

static void drop_next(struct layer *layer) {
  free(layer->next);
  layer->next = NULL;
  layer->changed = (struct flint_view_rect){0};
}

// A part came of a picture that is not there. After a hide that may be: flint painted it while the view had the whole, which a whole one follows.
static void no_whole(flint_view *view, struct layer *layer) {
  drop_next(layer);
  if (!view->hid) broken(view, "the first picture of a size is not whole");
}

static void take_picture(flint_view *own, const uint8_t *body, size_t length) {
  if (length < HEAD) {
    broken(own, "a picture's head is not whole");
    return;
  }
  uint64_t number = big_endian(body, 4), generation = big_endian(body + 4, 8), input = big_endian(body + 14, 8);
  unsigned kind = body[12], last = body[13];
  // Each is checked before it is anything else than a number.
  uint64_t sizes[6];
  for (int i = 0; i < 6; i++) sizes[i] = big_endian(body + 22 + 4 * i, 4);
  uint64_t whole_width = sizes[0], whole_height = sizes[1], left = sizes[2], top = sizes[3], across = sizes[4], down = sizes[5];
  if (kind > 1 || last > 1 || whole_width > MOST_WIDTH || whole_height > MOST_HEIGHT || across == 0 || down == 0 || left + across > whole_width ||
      top + down > whole_height || length - HEAD != across * down * 4) {
    broken(own, "a picture's head is none that the view has");
    return;
  }
  // One of a page that is closed, or that the application does not know, is for nobody.
  flint_view *view = find_view(own->stream, number);
  if (view == NULL) return;
  if (!view->has_page || generation != view->page.told.generation) {
    broken(view, "a picture is of a page that flint did not tell of");
    return;
  }
  // Painted before flint read that the page is hidden.
  if (view->hides) return;
  struct layer *layer = &view->layers[kind];
  int width = (int)whole_width, height = (int)whole_height;
  struct flint_view_rect part = {(int)left, (int)top, (int)across, (int)down};
  bool is_top = part.y == 0 && part.width == width, is_same = layer->pixels != NULL && layer->picture.width == width && layer->picture.height == height;
  // A picture that begins anew takes the place of one that flint gave up, since the host said another size meanwhile or the document is another.
  if (layer->next != NULL && is_top) drop_next(layer);
  uint8_t *into = layer->pixels;
  if (layer->next != NULL || !is_same) {
    // One of another size comes from the top down, row by row, beside the one that is shown until then.
    if (layer->next == NULL) {
      layer->next = malloc((size_t)width * (size_t)height * 4);
      if (layer->next == NULL) {
        no_memory(view);
        return;
      }
      layer->next_width = width;
      layer->next_height = height;
      layer->rows = 0;
    }
    if (layer->next_width != width || layer->next_height != height || part.width != width || part.y != layer->rows) {
      no_whole(view, layer);
      return;
    }
    layer->rows += part.height;
    into = layer->next;
  }
  const uint8_t *pixels = body + HEAD;
  size_t row = (size_t)part.width * 4, stride = (size_t)width * 4;
  for (int y = 0; y < part.height; y++) memcpy(into + (size_t)(part.y + y) * stride + (size_t)part.x * 4, pixels + (size_t)y * row, row);
  layer->changed = around(layer->changed, part);
  if (last == 0) return;
  if (layer->next != NULL) {
    if (layer->rows != height) {
      no_whole(view, layer);
      return;
    }
    free(layer->pixels);
    layer->pixels = layer->next;
    layer->next = NULL;
  }
  layer->picture = (struct flint_view_picture){width, height, layer->pixels, input};
  struct flint_view_rect changed = layer->changed;
  layer->changed = (struct flint_view_rect){0};
  struct item *item = view->stream->count > view->stream->first ? &view->stream->items[view->stream->count - 1] : NULL;
  if (item != NULL && item->event.type == FLINT_VIEW_EVENT_PICTURE && item->event.view == view && item->event.layer == (enum flint_view_layer)kind) {
    item->event.changed = around(item->event.changed, changed);
  } else if ((item = add_item(view, FLINT_VIEW_EVENT_PICTURE)) != NULL) {
    item->event.layer = (enum flint_view_layer)kind;
    item->event.changed = changed;
  }
  if (kind == FLINT_VIEW_LAYER_PAGE && (!view->has_shown || view->shown.told.generation != generation)) {
    if (!copy_page(&view->shown, &view->page)) {
      no_memory(view);
      return;
    }
    view->has_shown = true;
    add_item(view, FLINT_VIEW_EVENT_PAGE);
  }
}

// A text of an object's; the view is over if it is none.
static char *text_member(flint_view *view, struct value object, const char *name, size_t *length) {
  char *text = NULL;
  enum reading read = to_text(member(object, name), &text, length);
  if (read == NO_MEMORY) no_memory(view);
  if (read == NO_TEXT) broken(view, "a word of flint's has not the text that it is to have");
  return text;
}

static void take_page(flint_view *view, struct value words) {
  struct page page = {0};
  struct value failed = member(words, "failed");
  page.url = text_member(view, words, "url", NULL);
  page.origin = text_member(view, words, "origin", NULL);
  page.title = text_member(view, words, "title", NULL);
  if (!is(failed, "null")) page.failed = text_member(view, words, "failed", NULL);
  if (!to_counter(member(words, "generation"), &page.told.generation) || !to_flag(member(words, "secure"), &page.told.secure) ||
      !to_flag(member(words, "loaded"), &page.told.loaded)) {
    broken(view, "a page is not told of as the view has it");
  }
  if (view->stream->status != FLINT_VIEW_OK) {
    clear_page(&page);
    return;
  }
  clear_page(&view->page);
  view->page = page;
  point_to_own(&view->page);
  view->has_page = true;
  if (page.failed != NULL) {
    // The last picture is of a page that is no more.
    clear_page(&view->shown);
    view->has_shown = false;
    clear_layer(&view->layers[FLINT_VIEW_LAYER_PAGE]);
  } else if (view->has_shown && view->shown.told.generation == page.told.generation && !copy_page(&view->shown, &view->page)) {
    no_memory(view);
    return;
  }
  add_item(view, FLINT_VIEW_EVENT_PAGE);
}

static bool take_place(struct value at, bool sized, struct flint_view_rect *out) {
  return to_whole(member(at, "x"), &out->x) && to_whole(member(at, "y"), &out->y) &&
         (!sized || (to_whole(member(at, "width"), &out->width) && to_whole(member(at, "height"), &out->height)));
}

static void take_dialog(flint_view *view, struct value open) {
  static const char *const kinds[] = {"\"alert\"", "\"confirm\"", "\"prompt\"", "\"leave\""};
  struct item asked = {.event.type = FLINT_VIEW_EVENT_DIALOG, .event.view = view};
  int kind = 0;
  while (kind < 4 && !is(member(open, "kind"), kinds[kind])) kind++;
  // One of a kind that this does not know is no question that it could ask: flint dismisses it in time.
  if (!is(open, "null") && kind < 4) {
    asked.dialog.kind = (enum flint_view_dialog_kind)kind;
    asked.asks = true;
    if (!to_counter(member(open, "number"), &asked.dialog.number)) {
      broken(view, "a dialog has no number");
      return;
    }
    asked.origin = text_member(view, open, "origin", NULL);
    asked.text = text_member(view, open, "text", NULL);
    asked.offered = text_member(view, open, "offered", NULL);
  }
  struct item *item = view->stream->status == FLINT_VIEW_OK ? add_item(view, FLINT_VIEW_EVENT_DIALOG) : NULL;
  if (item != NULL) {
    *item = asked;
  } else {
    clear_item(&asked);
  }
}

// Flint opened a page, by the page `by`, for which there is a view from now on.
static void take_opened(flint_view *own, struct value words, int number) {
  int by = 0, width = 0, height = 0;
  bool popup = false;
  struct value across = member(words, "width"), down = member(words, "height");
  if (number <= 0 || find_view(own->stream, (uint64_t)number) != NULL || !to_whole(member(words, "by"), &by) || !to_flag(member(words, "popup"), &popup) ||
      (!is(across, "null") && !to_whole(across, &width)) || (!is(down, "null") && !to_whole(down, &height))) {
    broken(own, "a page that is opened is not told of as the view has it");
    return;
  }
  flint_view *view = add_view(own->stream, number);
  struct item *item = view != NULL ? add_item(view, FLINT_VIEW_EVENT_OPENED) : NULL;
  if (item == NULL) {
    no_memory(own);
    return;
  }
  item->event.opener = by < 0 ? NULL : find_view(own->stream, (uint64_t)by);
  item->event.popup = popup;
  item->event.width = width;
  item->event.height = height;
}

static void take_words(flint_view *own, const char *text, size_t length) {
  struct value root = {past_space(text, text + length), text + length};
  const char *end = is_utf8(text, length) ? past_value(root.at, root.end, 0) : NULL;
  if (end == NULL || past_space(end, root.end) != root.end || *root.at != '{') {
    broken(own, "what flint said is no JSON object");
    return;
  }
  root.end = end;
  struct value ended = member(root, "ended");
  if (ended.at != NULL) {
    char *why = text_member(own, ended, "reason", NULL);
    if (why != NULL) stop(own, FLINT_VIEW_ENDED, why);
    free(why);
    return;
  }
  static const char *const names[] = {"page", "cursor", "float", "caret", "copied", "dialog", "unused", "leave", "holder", "opens", "closes", "raise"};
  struct value words = {NULL, NULL};
  size_t name = 0;
  while (name < sizeof names / sizeof names[0] && (words = member(root, names[name])).at == NULL) name++;
  int page = 0;
  // Words that this does not know are of a later flint, and those of a page that is not there are for nobody.
  if (words.at == NULL) return;
  if (!to_whole(member(words, "page"), &page)) {
    broken(own, "a word of flint's is of no page");
    return;
  }
  if (name == 9) {
    take_opened(own, words, page);
    return;
  }
  flint_view *view = page < 0 ? NULL : find_view(own->stream, (uint64_t)page);
  if (view == NULL) return;
  struct value at = member(words, "at");
  struct flint_view_rect place = {0};
  struct item *item = NULL;
  char *text_of = NULL;
  size_t length_of = 0;
  uint64_t number = 0;
  bool back = false;
  switch (name) {
    case 0:
      take_page(view, words);
      break;
    case 1: {
      char *shape = text_member(view, words, "shape", NULL);
      if (shape != NULL) snprintf(view->cursor, sizeof view->cursor, "%s", shape);
      free(shape);
      add_item(view, FLINT_VIEW_EVENT_CURSOR);
      break;
    }
    case 2:
      view->floats = !is(at, "null");
      if (view->floats && !take_place(at, false, &place)) {
        broken(view, "what floats has no place");
        return;
      }
      view->float_x = place.x;
      view->float_y = place.y;
      if (!view->floats) clear_layer(&view->layers[FLINT_VIEW_LAYER_FLOAT]);
      add_item(view, FLINT_VIEW_EVENT_FLOAT);
      break;
    case 3:
      view->has_caret = !is(at, "null");
      if (view->has_caret && !take_place(at, true, &place)) {
        broken(view, "the insertion point has no place");
        return;
      }
      view->caret = place;
      add_item(view, FLINT_VIEW_EVENT_CARET);
      break;
    case 4:
      if ((text_of = text_member(view, words, "text", &length_of)) == NULL) return;
      if ((item = add_item(view, FLINT_VIEW_EVENT_COPIED)) == NULL) {
        free(text_of);
        return;
      }
      item->text = text_of;
      item->event.length = length_of;
      break;
    case 5:
      take_dialog(view, member(words, "open"));
      break;
    case 6:
      if (!to_counter(member(words, "number"), &number)) {
        broken(view, "a key that was not used is of no input");
        return;
      }
      if ((item = add_item(view, FLINT_VIEW_EVENT_UNUSED)) != NULL) item->event.number = number;
      break;
    case 7:
      if (!to_flag(member(words, "back"), &back)) {
        broken(view, "the focus leaves the page in no direction");
        return;
      }
      if ((item = add_item(view, FLINT_VIEW_EVENT_LEAVE)) != NULL) item->event.back = back;
      break;
    case 10:
      // What is told of it goes with the event, and it with the next one.
      if (page == 0) break;
      view->closed = true;
      add_item(view, FLINT_VIEW_EVENT_CLOSED);
      break;
    case 11:
      add_item(view, FLINT_VIEW_EVENT_RAISE);
      break;
    default:
      if (!to_flag(member(words, "host"), &view->held)) {
        broken(view, "nobody has the page");
        return;
      }
      add_item(view, FLINT_VIEW_EVENT_HOLDER);
  }
}

// Takes bytes of the stream: as many as came, in frames that may begin and end anywhere in them.
static void take_bytes(flint_view *view, const uint8_t *data, size_t length) {
  while (length > 0 && view->stream->status == FLINT_VIEW_OK) {
    if (view->stream->wanted == 0) {
      view->stream->header[view->stream->header_length++] = *data++;
      length--;
      if (view->stream->header_length < 4) continue;
      view->stream->header_length = 0;
      view->stream->wanted = (size_t)big_endian(view->stream->header, 4);
      view->stream->frame.length = 0;
      if (view->stream->wanted == 0 || view->stream->wanted > MOST_FRAME) {
        broken(view, "a frame has a length that none has");
        return;
      }
      continue;
    }
    size_t part = view->stream->wanted - view->stream->frame.length < length ? view->stream->wanted - view->stream->frame.length : length;
    // The memory grows with what came, and not with what a length says.
    if (!append(&view->stream->frame, data, part)) {
      no_memory(view);
      return;
    }
    data += part;
    length -= part;
    if (view->stream->frame.length < view->stream->wanted) continue;
    view->stream->wanted = 0;
    const uint8_t *body = (const uint8_t *)view->stream->frame.data;
    if (body[0] == WORDS) {
      take_words(view, view->stream->frame.data + 1, view->stream->frame.length - 1);
    } else if (body[0] == PICTURE) {
      take_picture(view, body + 1, view->stream->frame.length - 1);
    } else {
      broken(view, "a frame is of a kind that none is");
    }
  }
}

enum flint_view_status flint_view_take(flint_view *view) {
  uint8_t data[65536];
  for (size_t taken = 0; view->stream->status == FLINT_VIEW_OK && taken < MOST_TAKEN;) {
    ssize_t count = read(view->stream->from, data, sizeof data);
    if (count > 0) {
      take_bytes(view, data, (size_t)count);
      taken += (size_t)count;
    } else if (count == 0) {
      stop(view, FLINT_VIEW_ENDED, view->stream->wanted > 0 || view->stream->header_length > 0 ? "flint ended within a frame" : "flint ended");
    } else if (errno == EAGAIN || errno == EWOULDBLOCK) {
      break;
    } else if (errno != EINTR) {
      stop(view, FLINT_VIEW_SYSTEM, strerror(errno));
    }
  }
  return view->stream->status;
}

bool flint_view_next(flint_view *view, struct flint_view_event *event) {
  struct stream *stream = view->stream;
  // The view of a page that is closed was there for that event still.
  if (stream->given.event.type == FLINT_VIEW_EVENT_CLOSED && stream->given.event.view != NULL) drop_view(stream->given.event.view);
  clear_item(&stream->given);
  if (stream->first == stream->count) {
    stream->first = stream->count = 0;
    return false;
  }
  stream->given = stream->items[stream->first++];
  struct item *item = &stream->given;
  item->event.text = item->event.type == FLINT_VIEW_EVENT_COPIED ? item->text : NULL;
  if (item->asks) {
    item->dialog.origin = item->origin;
    item->dialog.text = item->text;
    item->dialog.offered = item->offered;
    item->event.dialog = &item->dialog;
  }
  *event = item->event;
  return true;
}

// ---- How things are

int flint_view_read_fd(const flint_view *view) { return view->stream->from; }
int flint_view_write_fd(const flint_view *view) { return view->stream->to; }
bool flint_view_wants_write(const flint_view *view) { return view->stream->status == FLINT_VIEW_OK && view->stream->sent < view->stream->queue.length; }
const char *flint_view_why(const flint_view *view) { return view->stream->status == FLINT_VIEW_OK ? NULL : view->stream->why; }
const struct flint_view_page *flint_view_told_page(const flint_view *view) { return view->has_page ? &view->page.told : NULL; }
const struct flint_view_page *flint_view_shown_page(const flint_view *view) { return view->has_shown ? &view->shown.told : NULL; }
double flint_view_scale(const flint_view *view) { return view->scale; }
const char *flint_view_cursor(const flint_view *view) { return view->cursor; }
bool flint_view_is_held(const flint_view *view) { return view->held; }

const struct flint_view_picture *flint_view_picture_of(const flint_view *view, enum flint_view_layer layer) {
  const struct layer *found = &view->layers[layer == FLINT_VIEW_LAYER_FLOAT];
  return found->pixels != NULL ? &found->picture : NULL;
}

bool flint_view_float_at(const flint_view *view, int *x, int *y) {
  *x = view->float_x;
  *y = view->float_y;
  return view->floats && !view->hides;
}

bool flint_view_caret(const flint_view *view, struct flint_view_rect *caret) {
  *caret = view->caret;
  return view->has_caret && !view->hides;
}

// ---- What the application says

// Writes without the signal that a broken pipe sends, which would end an application that does not expect it.
static ssize_t write_quietly(int to, const void *data, size_t length) {
  sigset_t pipe_signal, before, pending;
  sigemptyset(&pipe_signal);
  sigaddset(&pipe_signal, SIGPIPE);
  sigpending(&pending);
  bool was_pending = sigismember(&pending, SIGPIPE) == 1;
  if (pthread_sigmask(SIG_BLOCK, &pipe_signal, &before) != 0) return -1;
  ssize_t count = write(to, data, length);
  int error = errno;
  if (count < 0 && error == EPIPE && !was_pending) {
    const struct timespec none = {0, 0};
    while (sigtimedwait(&pipe_signal, NULL, &none) < 0 && errno == EINTR) {
    }
  }
  pthread_sigmask(SIG_SETMASK, &before, NULL);
  errno = error;
  return count;
}

enum flint_view_status flint_view_send(flint_view *view) {
  while (flint_view_wants_write(view)) {
    ssize_t count = write_quietly(view->stream->to, view->stream->queue.data + view->stream->sent, view->stream->queue.length - view->stream->sent);
    if (count > 0) {
      view->stream->sent += (size_t)count;
    } else if (count < 0 && errno == EINTR) {
      continue;
    } else if (count < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
      return view->stream->status;
    } else if (count < 0 && errno == EPIPE) {
      // What flint said before it went is still to be read, and tells more.
      view->stream->sent = view->stream->queue.length;
    } else {
      stop(view, FLINT_VIEW_SYSTEM, strerror(errno));
    }
  }
  if (view->stream->sent == view->stream->queue.length) {
    view->stream->queue.length = view->stream->sent = 0;
    view->stream->ends_in_move = false;
  }
  return view->stream->status;
}

static bool append_string(struct bytes *out, const char *text) {
  size_t length = strlen(text);
  if (!append(out, "\"", 1)) return false;
  for (size_t i = 0; i < length; i++) {
    unsigned char c = (unsigned char)text[i];
    char escaped[8];
    if (c == '"' || c == '\\') {
      snprintf(escaped, sizeof escaped, "\\%c", c);
    } else if (c < 0x20) {
      snprintf(escaped, sizeof escaped, "\\u%04x", c);
    } else {
      if (!append(out, text + i, 1)) return false;
      continue;
    }
    if (!append_text(out, escaped)) return false;
  }
  return append(out, "\"", 1);
}

static bool append_count(struct bytes *out, unsigned long long count) {
  char digits[24];
  snprintf(digits, sizeof digits, "%llu", count);
  return append_text(out, digits);
}

// A number with six places, whatever the application's locale writes.
static bool append_number(struct bytes *out, double number) {
  long long parts = llround(number * 1000000.0);
  unsigned long long size = parts < 0 ? 0ULL - (unsigned long long)parts : (unsigned long long)parts;
  char digits[40];
  snprintf(digits, sizeof digits, "%s%llu.%06llu", parts < 0 ? "-" : "", size / 1000000, size % 1000000);
  return append_text(out, digits);
}

// Begins a word of a page's.
static bool append_page(struct bytes *out, const char *word, const flint_view *view) {
  return append_text(out, "{\"") && append_text(out, word) && append_text(out, "\":{\"page\":") && append_count(out, (unsigned)view->number);
}

static bool is_place(double number) { return isfinite(number) && fabs(number) <= 1000000.0; }

static bool is_text(const char *text, size_t most) {
  size_t length = strlen(text);
  return length <= most && is_utf8(text, length);
}

// Begins a frame of words in the queue, whose length `end_words` fills in: where it begins, or SIZE_MAX.
static size_t begin_words(flint_view *view) {
  if (view->closed || view->stream->status != FLINT_VIEW_OK || view->stream->queue.length - view->stream->sent > MOST_QUEUED) return SIZE_MAX;
  // What was written is no more needed.
  if (view->stream->sent > 0) {
    memmove(view->stream->queue.data, view->stream->queue.data + view->stream->sent, view->stream->queue.length - view->stream->sent);
    view->stream->queue.length -= view->stream->sent;
    view->stream->sent = 0;
  }
  view->stream->ends_in_move = false;
  size_t start = view->stream->queue.length;
  return append(&view->stream->queue, "\0\0\0\0\1", 5) ? start : SIZE_MAX;
}

static bool end_words(flint_view *view, size_t start, bool whole) {
  size_t length = view->stream->queue.length - start - 4;
  if (!whole || length > MOST_FRAME) {
    view->stream->queue.length = start;
    return false;
  }
  for (int i = 0; i < 4; i++) view->stream->queue.data[start + (size_t)i] = (char)(length >> (24 - 8 * i));
  return true;
}

bool flint_view_show(flint_view *view, int width, int height, double scale, bool dialogs, bool pages) {
  if (width < 1 || height < 1 || !(scale > 0)) return false;
  // The largest picture that there is, of a place that would have a larger one. Flint counts scales in 120ths.
  if (width > MOST_WIDTH) width = MOST_WIDTH;
  if (height > MOST_HEIGHT) height = MOST_HEIGHT;
  double parts = scale < 1 ? 120 : scale > 4 ? 480 : round(scale * 120);
  parts = fmin(parts, fmin(MOST_WIDTH * 120 / width, MOST_HEIGHT * 120 / height));
  size_t start = begin_words(view);
  if (start == SIZE_MAX) return false;
  struct bytes *out = &view->stream->queue;
  bool whole = end_words(view, start, append_page(out, "show", view) && append_text(out, ",\"width\":") && append_count(out, (unsigned)width) && append_text(out, ",\"height\":") &&
                                    append_count(out, (unsigned)height) && append_text(out, ",\"scale\":") && append_number(out, parts / 120) &&
                                    append_text(out, dialogs ? ",\"dialogs\":true" : ",\"dialogs\":false") && append_text(out, pages ? ",\"pages\":true}}" : ",\"pages\":false}}"));
  if (whole) {
    view->scale = parts / 120;
    view->hides = false;
  }
  return whole;
}

// Says one word of a page, with what it has besides.
static bool say(flint_view *view, const char *word, const char *more) {
  size_t start = begin_words(view);
  struct bytes *out = &view->stream->queue;
  return start != SIZE_MAX && end_words(view, start, append_page(out, word, view) && append_text(out, more) && append_text(out, "}}"));
}

bool flint_view_close(flint_view *view) { return view->number != 0 && say(view, "end", ""); }

bool flint_view_hide(flint_view *view) {
  if (!say(view, "hide", "")) return false;
  clear_layer(&view->layers[FLINT_VIEW_LAYER_PAGE]);
  clear_layer(&view->layers[FLINT_VIEW_LAYER_FLOAT]);
  clear_page(&view->shown);
  view->has_shown = false;
  view->hides = view->hid = true;
  return true;
}

bool flint_view_done(flint_view *view) { return say(view, "done", ""); }

bool flint_view_focus(flint_view *view, bool has, enum flint_view_from from) {
  if (!has) return say(view, "focus", ",\"has\":false");
  return say(view, "focus",
             from == FLINT_VIEW_FROM_START ? ",\"has\":true,\"from\":\"start\""
             : from == FLINT_VIEW_FROM_END ? ",\"has\":true,\"from\":\"end\""
                                           : ",\"has\":true");
}

bool flint_view_answer(flint_view *view, uint64_t dialog, bool accept, const char *text) {
  if (text != NULL && !is_text(text, MOST_TEXT)) return false;
  size_t start = begin_words(view);
  if (start == SIZE_MAX) return false;
  struct bytes *out = &view->stream->queue;
  return end_words(view, start, append_page(out, "answer", view) && append_text(out, ",\"dialog\":\"") && append_count(out, dialog) &&
                                    append_text(out, accept ? "\",\"accept\":true,\"text\":" : "\",\"accept\":false,\"text\":") &&
                                    append_string(out, text == NULL ? "" : text) && append_text(out, "}}"));
}

// Begins an input of one event: where its frame begins, or SIZE_MAX without a picture that the user saw.
static size_t begin_input(flint_view *view, const char *type) {
  if (!view->has_shown) return SIZE_MAX;
  size_t start = begin_words(view);
  if (start == SIZE_MAX) return SIZE_MAX;
  struct bytes *out = &view->stream->queue;
  bool whole = append_page(out, "input", view) && append_text(out, ",\"number\":\"") && append_count(out, view->inputs + 1) && append_text(out, "\",\"generation\":\"") &&
               append_count(out, view->shown.told.generation) && append_text(out, "\",\"events\":[{\"type\":\"") && append_text(out, type) && append_text(out, "\"");
  if (whole) return start;
  view->stream->queue.length = start;
  return SIZE_MAX;
}

static uint64_t end_input(flint_view *view, size_t start, bool whole) {
  if (!end_words(view, start, whole && append_text(&view->stream->queue, "}]}}"))) return 0;
  return ++view->inputs;
}

static bool append_member(struct bytes *out, const char *name, const char *text) {
  return append_text(out, ",\"") && append_text(out, name) && append_text(out, "\":") && append_string(out, text);
}

static bool append_place(struct bytes *out, const char *name, double number) {
  return append_text(out, ",\"") && append_text(out, name) && append_text(out, "\":") && append_number(out, number);
}

static bool append_modifiers(struct bytes *out, unsigned modifiers) {
  static const char *const names[] = {"Shift", "Control", "Alt", "Meta", "AltGraph", "CapsLock", "NumLock"};
  bool whole = append_text(out, ",\"modifiers\":["), first = true;
  for (unsigned i = 0; i < 7; i++) {
    if ((modifiers >> i & 1) == 0) continue;
    whole = whole && (first || append_text(out, ",")) && append_string(out, names[i]);
    first = false;
  }
  return whole && append_text(out, "]");
}

uint64_t flint_view_move(flint_view *view, double x, double y, unsigned modifiers) {
  if (!is_place(x) || !is_place(y)) return 0;
  // A move that flint has read nothing of yet is over with the next.
  if (view->stream->ends_in_move && view->stream->mover == view->number && view->stream->last_move >= view->stream->sent) {
    view->stream->queue.length = view->stream->last_move;
  }
  size_t start = begin_input(view, "move");
  if (start == SIZE_MAX) return 0;
  struct bytes *out = &view->stream->queue;
  uint64_t number = end_input(view, start, append_place(out, "x", x) && append_place(out, "y", y) && append_modifiers(out, modifiers));
  if (number != 0) {
    view->stream->last_move = start;
    view->stream->ends_in_move = true;
    view->stream->mover = view->number;
  }
  return number;
}

uint64_t flint_view_out(flint_view *view, unsigned modifiers) {
  size_t start = begin_input(view, "out");
  return start == SIZE_MAX ? 0 : end_input(view, start, append_modifiers(&view->stream->queue, modifiers));
}

uint64_t flint_view_press(flint_view *view, enum flint_view_button button, bool down, double x, double y, unsigned modifiers) {
  static const char *const names[] = {"left", "middle", "right", "back", "forward"};
  if (!is_place(x) || !is_place(y) || (unsigned)button >= 5) return 0;
  size_t start = begin_input(view, down ? "down" : "up");
  if (start == SIZE_MAX) return 0;
  struct bytes *out = &view->stream->queue;
  return end_input(view, start,
                   append_place(out, "x", x) && append_place(out, "y", y) && append_member(out, "button", names[button]) && append_modifiers(out, modifiers));
}

uint64_t flint_view_wheel(flint_view *view, double x, double y, double across, double down, unsigned modifiers) {
  if (!is_place(x) || !is_place(y) || !is_place(across) || !is_place(down)) return 0;
  size_t start = begin_input(view, "wheel");
  if (start == SIZE_MAX) return 0;
  struct bytes *out = &view->stream->queue;
  return end_input(view, start, append_place(out, "x", x) && append_place(out, "y", y) && append_place(out, "dx", across) && append_place(out, "dy", down) &&
                                    append_modifiers(out, modifiers));
}

// The commands by flint's names, in the order of the enumeration.
static const char *const COMMANDS[] = {
    NULL, "copy", "cut", "paste", "selectAll",
    "moveBackward", "moveForward", "moveWordBackward", "moveWordForward", "moveLineStart", "moveLineEnd", "moveStart", "moveEnd", "moveUp", "moveDown",
    "selectBackward", "selectForward", "selectWordBackward", "selectWordForward", "selectLineStart", "selectLineEnd", "selectStart", "selectEnd", "selectUp", "selectDown",
    "deleteBackward", "deleteForward", "deleteWordBackward", "deleteWordForward", "deleteLineStart", "deleteLineEnd",
};

// Whether a command may have this text: paste has one, and no other.
static bool may_have(enum flint_view_command command, const char *text) {
  return (unsigned)command < sizeof COMMANDS / sizeof COMMANDS[0] && (command == FLINT_VIEW_PASTE ? text != NULL && is_text(text, MOST_TEXT) : text == NULL);
}

uint64_t flint_view_press_key(flint_view *view, const struct flint_view_key *key, bool down, unsigned modifiers) {
  if (key->key == NULL || key->key[0] == '\0' || !is_text(key->key, MOST_KEY) || (key->code != NULL && !is_text(key->code, MOST_KEY))) return 0;
  if (down && (key->command != FLINT_VIEW_NO_COMMAND ? !may_have(key->command, key->text) : key->text != NULL && !is_text(key->text, MOST_KEY))) return 0;
  size_t start = begin_input(view, down ? "keyDown" : "keyUp");
  if (start == SIZE_MAX) return 0;
  struct bytes *out = &view->stream->queue;
  bool whole = append_member(out, "key", key->key) && (key->code == NULL || append_member(out, "code", key->code));
  if (down) {
    whole = whole && (key->text == NULL || append_member(out, "text", key->text)) && append_text(out, key->repeat ? ",\"repeat\":true" : "") &&
            (key->command == FLINT_VIEW_NO_COMMAND || append_member(out, "command", COMMANDS[key->command]));
  }
  return end_input(view, start, whole && append_modifiers(out, modifiers));
}

uint64_t flint_view_text(flint_view *view, const char *text) {
  if (text[0] == '\0' || !is_text(text, MOST_TEXT)) return 0;
  size_t start = begin_input(view, "text");
  return start == SIZE_MAX ? 0 : end_input(view, start, append_member(&view->stream->queue, "text", text));
}

uint64_t flint_view_edit(flint_view *view, enum flint_view_command command, const char *text) {
  if (command == FLINT_VIEW_NO_COMMAND || !may_have(command, text)) return 0;
  size_t start = begin_input(view, "edit");
  if (start == SIZE_MAX) return 0;
  struct bytes *out = &view->stream->queue;
  return end_input(view, start, append_member(out, "command", COMMANDS[command]) && (text == NULL || append_member(out, "text", text)));
}

// ---- Linux's keys

// By the numbers of linux/input-event-codes.h, UI Events KeyboardEvent code Values.
static const char *const CODES[] = {
    [1] = "Escape", [2] = "Digit1", [3] = "Digit2", [4] = "Digit3", [5] = "Digit4", [6] = "Digit5", [7] = "Digit6", [8] = "Digit7", [9] = "Digit8",
    [10] = "Digit9", [11] = "Digit0", [12] = "Minus", [13] = "Equal", [14] = "Backspace", [15] = "Tab", [16] = "KeyQ", [17] = "KeyW", [18] = "KeyE",
    [19] = "KeyR", [20] = "KeyT", [21] = "KeyY", [22] = "KeyU", [23] = "KeyI", [24] = "KeyO", [25] = "KeyP", [26] = "BracketLeft", [27] = "BracketRight",
    [28] = "Enter", [29] = "ControlLeft", [30] = "KeyA", [31] = "KeyS", [32] = "KeyD", [33] = "KeyF", [34] = "KeyG", [35] = "KeyH", [36] = "KeyJ",
    [37] = "KeyK", [38] = "KeyL", [39] = "Semicolon", [40] = "Quote", [41] = "Backquote", [42] = "ShiftLeft", [43] = "Backslash", [44] = "KeyZ",
    [45] = "KeyX", [46] = "KeyC", [47] = "KeyV", [48] = "KeyB", [49] = "KeyN", [50] = "KeyM", [51] = "Comma", [52] = "Period", [53] = "Slash",
    [54] = "ShiftRight", [55] = "NumpadMultiply", [56] = "AltLeft", [57] = "Space", [58] = "CapsLock", [59] = "F1", [60] = "F2", [61] = "F3", [62] = "F4",
    [63] = "F5", [64] = "F6", [65] = "F7", [66] = "F8", [67] = "F9", [68] = "F10", [69] = "NumLock", [70] = "ScrollLock", [71] = "Numpad7", [72] = "Numpad8",
    [73] = "Numpad9", [74] = "NumpadSubtract", [75] = "Numpad4", [76] = "Numpad5", [77] = "Numpad6", [78] = "NumpadAdd", [79] = "Numpad1", [80] = "Numpad2",
    [81] = "Numpad3", [82] = "Numpad0", [83] = "NumpadDecimal", [86] = "IntlBackslash", [87] = "F11", [88] = "F12", [89] = "IntlRo", [92] = "Convert",
    [93] = "KanaMode", [94] = "NonConvert", [96] = "NumpadEnter", [97] = "ControlRight", [98] = "NumpadDivide", [99] = "PrintScreen", [100] = "AltRight",
    [102] = "Home", [103] = "ArrowUp", [104] = "PageUp", [105] = "ArrowLeft", [106] = "ArrowRight", [107] = "End", [108] = "ArrowDown", [109] = "PageDown",
    [110] = "Insert", [111] = "Delete", [113] = "AudioVolumeMute", [114] = "AudioVolumeDown", [115] = "AudioVolumeUp", [117] = "NumpadEqual", [119] = "Pause",
    [121] = "NumpadComma", [122] = "Lang1", [123] = "Lang2", [124] = "IntlYen", [125] = "MetaLeft", [126] = "MetaRight", [127] = "ContextMenu",
    [158] = "BrowserBack", [159] = "BrowserForward", [163] = "MediaTrackNext", [164] = "MediaPlayPause", [165] = "MediaTrackPrevious", [166] = "MediaStop",
    [172] = "BrowserHome", [173] = "BrowserRefresh", [183] = "F13", [184] = "F14", [185] = "F15", [186] = "F16", [187] = "F17", [188] = "F18", [189] = "F19",
    [190] = "F20", [191] = "F21", [192] = "F22", [193] = "F23", [194] = "F24", [217] = "BrowserSearch",
};

const char *flint_view_code_of(unsigned evdev) { return evdev < sizeof CODES / sizeof CODES[0] ? CODES[evdev] : NULL; }

// By the numbers of X11's keysymdef.h, UI Events KeyboardEvent key Values.
static const struct {
  uint32_t keysym;
  const char *key;
} KEYS[] = {
    {0xfe03, "AltGraph"}, {0xfe08, "GroupNext"}, {0xfe20, "Tab"}, {0xff08, "Backspace"}, {0xff09, "Tab"}, {0xff0b, "Clear"}, {0xff0d, "Enter"}, {0xff13, "Pause"},
    {0xff14, "ScrollLock"}, {0xff1b, "Escape"}, {0xff20, "Compose"}, {0xff50, "Home"}, {0xff51, "ArrowLeft"}, {0xff52, "ArrowUp"}, {0xff53, "ArrowRight"},
    {0xff54, "ArrowDown"}, {0xff55, "PageUp"}, {0xff56, "PageDown"}, {0xff57, "End"}, {0xff61, "PrintScreen"}, {0xff63, "Insert"}, {0xff67, "ContextMenu"},
    {0xff6a, "Help"}, {0xff7e, "ModeChange"}, {0xff7f, "NumLock"}, {0xff8d, "Enter"}, {0xff95, "Home"}, {0xff96, "ArrowLeft"}, {0xff97, "ArrowUp"},
    {0xff98, "ArrowRight"}, {0xff99, "ArrowDown"}, {0xff9a, "PageUp"}, {0xff9b, "PageDown"}, {0xff9c, "End"}, {0xff9d, "Clear"}, {0xff9e, "Insert"},
    {0xff9f, "Delete"}, {0xffe1, "Shift"}, {0xffe2, "Shift"}, {0xffe3, "Control"}, {0xffe4, "Control"}, {0xffe5, "CapsLock"}, {0xffe7, "Meta"}, {0xffe8, "Meta"},
    {0xffe9, "Alt"}, {0xffea, "Alt"}, {0xffeb, "Meta"}, {0xffec, "Meta"}, {0xffff, "Delete"}, {0x1008ff26, "BrowserBack"}, {0x1008ff27, "BrowserForward"},
    {0x1008ff29, "BrowserRefresh"},
};

const char *flint_view_key_of(uint32_t keysym) {
  for (size_t i = 0; i < sizeof KEYS / sizeof KEYS[0]; i++) {
    if (KEYS[i].keysym == keysym) return KEYS[i].key;
  }
  static const char *const functions[] = {"F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12",
                                          "F13", "F14", "F15", "F16", "F17", "F18", "F19", "F20", "F21", "F22", "F23", "F24"};
  if (keysym >= 0xffbe && keysym < 0xffbe + 24) return functions[keysym - 0xffbe];
  // The keys that give the next one an accent.
  return keysym >= 0xfe50 && keysym <= 0xfe93 ? "Dead" : NULL;
}

// Whether a keysym is a letter of another script than the Latin one: by X11's older numbers, of kana, Arabic, Cyrillic, Greek, Hebrew, Thai and
// Hangul, or by Unicode's, past Latin and but for more of that, for punctuation and for signs.
static bool is_of_another_script(uint32_t keysym) {
  uint32_t set = keysym >> 8, c = keysym - 0x1000000;
  if (keysym < 0x1000000) return (set >= 0x4 && set <= 0x7) || (set >= 0xc && set <= 0xe);
  return c >= 0x370 && c <= 0x10ffff && !(c >= 0x1e00 && c < 0x1f00) && !(c >= 0x2000 && c < 0x2c00);
}

enum flint_view_command flint_view_command_of(uint32_t keysym, unsigned evdev, unsigned modifiers) {
  unsigned held = modifiers & (FLINT_VIEW_SHIFT | FLINT_VIEW_CONTROL | FLINT_VIEW_ALT | FLINT_VIEW_META);
  const char *key = flint_view_key_of(keysym);
  if (key == NULL) {
    if (held != FLINT_VIEW_CONTROL) return FLINT_VIEW_NO_COMMAND;
    const char *place = flint_view_code_of(evdev);
    if (is_of_another_script(keysym) && place != NULL && strncmp(place, "Key", 3) == 0) keysym = (uint32_t)place[3];
    switch (keysym) {
      case 'a': case 'A': return FLINT_VIEW_SELECT_ALL;
      case 'c': case 'C': return FLINT_VIEW_COPY;
      case 'v': case 'V': return FLINT_VIEW_PASTE;
      case 'x': case 'X': return FLINT_VIEW_CUT;
      default: return FLINT_VIEW_NO_COMMAND;
    }
  }
  static const struct {
    unsigned held;
    const char *key;
    enum flint_view_command command;
  } keys[] = {
      {FLINT_VIEW_CONTROL, "Insert", FLINT_VIEW_COPY},
      {FLINT_VIEW_SHIFT, "Insert", FLINT_VIEW_PASTE},
      {FLINT_VIEW_SHIFT, "Delete", FLINT_VIEW_CUT},
      {FLINT_VIEW_CONTROL, "ArrowLeft", FLINT_VIEW_MOVE_WORD_BACKWARD},
      {FLINT_VIEW_CONTROL, "ArrowRight", FLINT_VIEW_MOVE_WORD_FORWARD},
      {FLINT_VIEW_CONTROL, "Home", FLINT_VIEW_MOVE_START},
      {FLINT_VIEW_CONTROL, "End", FLINT_VIEW_MOVE_END},
      {FLINT_VIEW_CONTROL | FLINT_VIEW_SHIFT, "ArrowLeft", FLINT_VIEW_SELECT_WORD_BACKWARD},
      {FLINT_VIEW_CONTROL | FLINT_VIEW_SHIFT, "ArrowRight", FLINT_VIEW_SELECT_WORD_FORWARD},
      {FLINT_VIEW_CONTROL | FLINT_VIEW_SHIFT, "Home", FLINT_VIEW_SELECT_START},
      {FLINT_VIEW_CONTROL | FLINT_VIEW_SHIFT, "End", FLINT_VIEW_SELECT_END},
      {FLINT_VIEW_CONTROL, "Backspace", FLINT_VIEW_DELETE_WORD_BACKWARD},
      {FLINT_VIEW_CONTROL, "Delete", FLINT_VIEW_DELETE_WORD_FORWARD},
      {FLINT_VIEW_CONTROL | FLINT_VIEW_SHIFT, "Backspace", FLINT_VIEW_DELETE_LINE_START},
      {FLINT_VIEW_CONTROL | FLINT_VIEW_SHIFT, "Delete", FLINT_VIEW_DELETE_LINE_END},
  };
  for (size_t i = 0; i < sizeof keys / sizeof keys[0]; i++) {
    if (keys[i].held == held && strcmp(keys[i].key, key) == 0) return keys[i].command;
  }
  return FLINT_VIEW_NO_COMMAND;
}
