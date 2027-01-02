// The library flint_view (crates/flint/view) with flint itself: a host that has one loop, one picture and nothing else, and a user who fills in
// its form. session_test.py serves the page and writes the configuration.
//
//   session_test FLINT CONFIG ORIGIN
#include "flint_view.h"

#include <errno.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static int failures = 0;

static bool check(bool good, const char *what) {
  printf("%s %s\n", good ? "ok  " : "FAIL", what);
  failures += !good;
  return good;
}

struct host {
  flint_view *view;
  struct flint_view_process flint;
  enum flint_view_status status;
  // The last line of flint's answers, and how many there were.
  char answer[1 << 16];
  size_t length;
  int answers;
  // What happened, of each type the last.
  int happened[16];
  char copied[64];
  struct flint_view_dialog dialog;
  bool asks;
  struct flint_view_rect changed;
  uint64_t unused;
  bool left, back;
  // The page that was opened last, while it is there.
  flint_view *opened;
  struct flint_view_event opening;
};

static double now(void) {
  struct timespec time;
  clock_gettime(CLOCK_MONOTONIC, &time);
  return (double)time.tv_sec + (double)time.tv_nsec / 1e9;
}

// One turn of the host's loop.
static void turn(struct host *host) {
  struct pollfd ends[3] = {
      {.fd = flint_view_read_fd(host->view), .events = POLLIN},
      {.fd = flint_view_wants_write(host->view) ? flint_view_write_fd(host->view) : -1, .events = POLLOUT},
      {.fd = host->flint.output, .events = POLLIN},
  };
  if (host->status != FLINT_VIEW_OK) ends[0].fd = -1;
  poll(ends, 3, 50);
  if (ends[2].revents != 0) {
    static char data[1 << 16];
    ssize_t count = read(host->flint.output, data, sizeof data);
    for (ssize_t i = 0; i < count; i++) {
      if (data[i] == '\n') {
        host->answer[host->length] = '\0';
        host->length = 0;
        host->answers++;
      } else if (host->length + 1 < sizeof host->answer) {
        host->answer[host->length++] = data[i];
      }
    }
    if (count <= 0) host->flint.output = -1;
  }
  host->status = flint_view_take(host->view);
  flint_view_send(host->view);
  struct flint_view_event event;
  while (flint_view_next(host->view, &event)) {
    host->happened[event.type]++;
    if (event.type == FLINT_VIEW_EVENT_OPENED) {
      host->opened = event.view;
      host->opening = event;
    }
    if (event.type == FLINT_VIEW_EVENT_CLOSED && event.view == host->opened) host->opened = NULL;
    if (event.type == FLINT_VIEW_EVENT_PICTURE && event.view == host->view) host->changed = event.changed;
    if (event.type == FLINT_VIEW_EVENT_COPIED) snprintf(host->copied, sizeof host->copied, "%s", event.text);
    if (event.type == FLINT_VIEW_EVENT_UNUSED) host->unused = event.number;
    if (event.type == FLINT_VIEW_EVENT_LEAVE) {
      host->left = true;
      host->back = event.back;
    }
    if (event.type == FLINT_VIEW_EVENT_DIALOG) {
      host->asks = event.dialog != NULL;
      if (host->asks) {
        host->dialog = *event.dialog;
        check(strcmp(event.dialog->text, "sure?") == 0, "a dialog has the page's text");
      }
    }
  }
}

// Turns until `so` is, for so many seconds at the most.
#define WITHIN(seconds, host, so)                                             \
  ({                                                                          \
    double end = now() + (seconds);                                           \
    while (!(so) && (host)->status == FLINT_VIEW_OK && now() < end) turn(host); \
    (so);                                                                     \
  })
#define UNTIL(host, so) WITHIN(10, host, so)

static bool ask(struct host *host, const char *request) {
  int before = host->answers;
  size_t length = strlen(request);
  if (write(host->flint.input, request, length) != (ssize_t)length) return false;
  return UNTIL(host, host->answers > before) && strstr(host->answer, "\"ok\":true") != NULL;
}

static uint64_t seen(struct host *host) {
  const struct flint_view_picture *picture = flint_view_picture_of(host->view, FLINT_VIEW_LAYER_PAGE);
  return picture == NULL ? 0 : picture->input;
}

static uint64_t type(struct host *host, const char *text, uint32_t keysym, unsigned evdev, unsigned modifiers) {
  const char *name = flint_view_key_of(keysym);
  struct flint_view_key key = {.key = name != NULL ? name : text, .code = flint_view_code_of(evdev), .command = flint_view_command_of(keysym, evdev, modifiers)};
  if (key.command == FLINT_VIEW_NO_COMMAND && name == NULL) key.text = text;
  uint64_t number = flint_view_press_key(host->view, &key, true, modifiers);
  flint_view_press_key(host->view, &key, false, modifiers);
  return number;
}

static void click_in(flint_view *view, double x, double y) {
  flint_view_move(view, x, y, 0);
  flint_view_press(view, FLINT_VIEW_LEFT, true, x, y, 0);
  flint_view_press(view, FLINT_VIEW_LEFT, false, x, y, 0);
}

static void click(struct host *host, double x, double y) { click_in(host->view, x, y); }

static bool is_titled(const flint_view *view, const char *title) { return flint_view_told_page(view) != NULL && strcmp(flint_view_told_page(view)->title, title) == 0; }

static const uint8_t *pixel(struct host *host, int x, int y) {
  const struct flint_view_picture *picture = flint_view_picture_of(host->view, FLINT_VIEW_LAYER_PAGE);
  return picture->pixels + (y * picture->width + x) * 4;
}

int main(int argc, char **argv) {
  if (argc != 4) return 2;
  setvbuf(stdout, NULL, _IOLBF, 0);
  static struct host host;
  host.view = flint_view_start(argv[1], argv[2], &host.flint);
  if (!check(host.view != NULL, "flint starts")) return 1;
  flint_view *view = host.view;
  check(UNTIL(&host, host.answers == 1), "and its program hears of it");
  check(flint_view_show(view, 400, 300, 1, true, true) && flint_view_focus(view, true, FLINT_VIEW_FROM_NOWHERE), "a place for the page");
  char request[512];
  snprintf(request, sizeof request, "{\"id\":\"1\",\"method\":\"navigate\",\"params\":{\"url\":\"%s/form\"}}\n", argv[3]);
  check(ask(&host, request), "the program opens it");
  if (!check(UNTIL(&host, flint_view_shown_page(view) != NULL && flint_view_told_page(view)->loaded), "and the host has its picture")) return 1;
  check(strcmp(flint_view_shown_page(view)->origin, argv[3]) == 0 && strcmp(flint_view_shown_page(view)->title, "Sign in") == 0, "and knows whose it is");
  const struct flint_view_picture *picture = flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE);
  check(picture->width == 400 && picture->height == 300 && memcmp(pixel(&host, 390, 290), "\x00\xaa\x00\xff", 4) == 0, "of the size and the colour");

  click(&host, 20, 20);
  struct flint_view_rect caret;
  check(UNTIL(&host, flint_view_caret(view, &caret)) && strcmp(flint_view_cursor(view), "text") == 0, "a click puts the insertion point into the field");
  double x = caret.x;
  uint64_t number = type(&host, "A", 'A', 30, FLINT_VIEW_SHIFT);
  number = type(&host, "d", 'd', 32, 0);
  number = type(&host, "a", 'a', 30, 0);
  check(UNTIL(&host, seen(&host) >= number && flint_view_caret(view, &caret) && caret.x > x), "letters go in, and it moves on");
  check(host.changed.width > 0 && host.changed.height < 300, "of the picture only a part changes");
  type(&host, "a", 'a', 30, FLINT_VIEW_CONTROL);
  type(&host, "c", 'c', 46, FLINT_VIEW_CONTROL);
  check(UNTIL(&host, host.happened[FLINT_VIEW_EVENT_COPIED] == 1) && strcmp(host.copied, "Ada") == 0, "what is selected and copied comes to the host");
  struct flint_view_key paste = {.key = "v", .code = "KeyV", .text = "Grace", .command = FLINT_VIEW_PASTE};
  number = flint_view_press_key(view, &paste, true, FLINT_VIEW_CONTROL);
  check(UNTIL(&host, seen(&host) >= number), "and the clipboard's text to the page");
  number = type(&host, NULL, 0xffc2, 63, 0);
  check(UNTIL(&host, host.unused == number), "a key that the page has no use for is the host's");

  click(&host, 60, 120);
  check(UNTIL(&host, host.asks) && host.dialog.kind == FLINT_VIEW_CONFIRM, "the page asks its user something");
  check(flint_view_answer(view, host.dialog.number, true, NULL), "who answers");
  check(UNTIL(&host, strcmp(flint_view_told_page(view)->title, "Hello Grace true") == 0), "and the page has all that it was given");
  host.asks = false;
  click(&host, 60, 120);
  check(UNTIL(&host, host.asks) && flint_view_show(view, 400, 300, 1, false, true) && UNTIL(&host, !host.asks), "one that nobody is to answer any more is over");
  check(UNTIL(&host, strcmp(flint_view_told_page(view)->title, "Hello Grace false") == 0), "as if it had been dismissed");

  click(&host, 20, 70);
  int at_x, at_y;
  check(UNTIL(&host, flint_view_float_at(view, &at_x, &at_y) && flint_view_picture_of(view, FLINT_VIEW_LAYER_FLOAT) != NULL) && at_y > 60, "an open list floats over the page");
  type(&host, NULL, 0xff1b, 1, 0);
  check(UNTIL(&host, !flint_view_float_at(view, &at_x, &at_y)), "until it is closed");
  for (int i = 0; i < 4 && !host.left; i++) {
    number = type(&host, NULL, 0xff09, 15, 0);
    UNTIL(&host, seen(&host) >= number || host.left);
  }
  check(UNTIL(&host, host.left) && !host.back, "Tab goes past the page's end");

  check(flint_view_show(view, 300, 200, 1.25, true, true) && UNTIL(&host, flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE)->width == 375), "another size and scale");
  check(flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE)->height == 250, "have a picture of theirs");
  snprintf(request, sizeof request, "{\"id\":\"2\",\"method\":\"navigate\",\"params\":{\"url\":\"%s/next\"}}\n", argv[3]);
  check(ask(&host, request) && UNTIL(&host, strcmp(flint_view_shown_page(view)->title, "Next") == 0) && memcmp(pixel(&host, 200, 200), "\x00\x00\xbb\xff", 4) == 0, "the next page takes the place");

  // A page that fails takes the picture with it, and the one after it has to come whole.
  for (int i = 0; i < 3; i++) {
    snprintf(request, sizeof request, "{\"id\":\"f%d\",\"method\":\"navigate\",\"params\":{\"url\":\"%s/%s\"}}\n", i, argv[3], i == 1 ? "heavy" : "cut");
    if (i == 1) {
      check(ask(&host, request) && UNTIL(&host, flint_view_shown_page(view) != NULL && strcmp(flint_view_shown_page(view)->title, "Heavy") == 0), "a page that will take too much memory");
      click(&host, 50, 50);
      // By the limit of its time or of its memory, whichever is first.
      check(WITHIN(25, &host, flint_view_told_page(view)->failed != NULL), "ends as it does");
    } else {
      check(!ask(&host, request) && UNTIL(&host, flint_view_told_page(view)->failed != NULL), "a page that cannot be loaded fails");
    }
    check(flint_view_shown_page(view) == NULL && flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE) == NULL, "and has no picture");
    snprintf(request, sizeof request, "{\"id\":\"n%d\",\"method\":\"navigate\",\"params\":{\"url\":\"%s/next\"}}\n", i, argv[3]);
    check(ask(&host, request) && UNTIL(&host, flint_view_shown_page(view) != NULL) && host.changed.x == 0 && host.changed.y == 0 && host.changed.width == 375 && host.changed.height == 250 &&
              memcmp(pixel(&host, 200, 200), "\x00\x00\xbb\xff", 4) == 0, "the next has a whole one");
  }
  // A page opens another, whose user answers it there.
  snprintf(request, sizeof request, "{\"id\":\"o\",\"method\":\"navigate\",\"params\":{\"url\":\"%s/opener\"}}\n", argv[3]);
  check(ask(&host, request) && UNTIL(&host, flint_view_shown_page(view) != NULL && is_titled(view, "Opener")), "a page that opens another");
  click(&host, 50, 20);
  if (check(UNTIL(&host, host.opened != NULL) && host.opening.opener == view && host.opening.popup && host.opening.width == 200 && host.opening.height == 120, "does so at its user's click, for a place of a size")) {
    flint_view *opened = host.opened;
    check(flint_view_show(opened, 200, 120, 1.25, true, false) && UNTIL(&host, flint_view_shown_page(opened) != NULL && is_titled(opened, "Opened")), "which is shown beside it");
    picture = flint_view_picture_of(opened, FLINT_VIEW_LAYER_PAGE);
    check(picture->width == 250 && picture->height == 150 && memcmp(picture->pixels, "\xbb\x00\x00\xff", 4) == 0 && memcmp(pixel(&host, 200, 200), "\xbb\x00\x00\xff", 4) != 0, "with a picture of its own");
    click_in(opened, 100, 60);
    check(UNTIL(&host, is_titled(view, "told")), "what its user does there comes to the page that opened it");
    click(&host, 50, 20);
    check(UNTIL(&host, host.happened[FLINT_VIEW_EVENT_RAISE] == 1), "which may have it brought to the front");
    check(flint_view_close(opened) && UNTIL(&host, host.opened == NULL) && UNTIL(&host, is_titled(view, "closed")), "its user closes it, and its opener sees that");
  }
  int opened_before = host.happened[FLINT_VIEW_EVENT_OPENED];
  snprintf(request, sizeof request, "{\"id\":\"p\",\"method\":\"navigate\",\"params\":{\"url\":\"%s/opener\"}}\n", argv[3]);
  check(flint_view_show(view, 300, 200, 1.25, true, false) && ask(&host, request) && UNTIL(&host, is_titled(view, "Opener")), "without a place for others");
  number = (click(&host, 50, 20), flint_view_move(view, 51, 21, 0));
  check(UNTIL(&host, seen(&host) >= number || is_titled(view, "none")) && UNTIL(&host, is_titled(view, "none")) && host.happened[FLINT_VIEW_EVENT_OPENED] == opened_before, "none is opened");

  // A page that changes all the time is hidden and shown, in the same size and in another.
  snprintf(request, sizeof request, "{\"id\":\"m\",\"method\":\"navigate\",\"params\":{\"url\":\"%s/moves\"}}\n", argv[3]);
  check(ask(&host, request) && UNTIL(&host, flint_view_shown_page(view) != NULL && strcmp(flint_view_shown_page(view)->title, "Moves") == 0), "a page that moves");
  bool good = true;
  for (int i = 0; i < 60 && good; i++) {
    double until = now() + 0.005 * (i % 7);
    while (now() < until) turn(&host);
    good = flint_view_hide(view);
    if (i % 3 == 0) turn(&host);
    good = good && flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE) == NULL && flint_view_show(view, i % 2 == 0 ? 300 : 200, 200, 1.25, true, true);
    if (i % 4 == 0) good = good && UNTIL(&host, flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE) != NULL);
  }
  check(good && UNTIL(&host, flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE) != NULL), "is hidden and shown again and again");
  close(host.flint.input);
  double end = now() + 10;
  while (host.status == FLINT_VIEW_OK && now() < end) turn(&host);
  check(host.status == FLINT_VIEW_ENDED && flint_view_shown_page(view) != NULL, "the session ends with its program, and the last picture stays");
  printf("     %s\n", flint_view_why(view));
  int how = -1;
  check(waitpid(host.flint.pid, &how, 0) == host.flint.pid && WIFEXITED(how), "and flint with it");
  flint_view_free(view);
  printf("%d failures\n", failures);
  return failures > 0;
}
