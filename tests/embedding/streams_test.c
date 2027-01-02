// The library flint_view (crates/flint/view) on streams that are made here: what it makes of whole ones, of ones that are cut at each byte, and
// of damaged ones, which may end the view and nothing else. Built with the address and undefined-behaviour sanitizers it also shows that
// nothing is read or written that is not its own, and nothing is left behind.
//
//   streams_test [SEED]
#include "flint_view.h"

#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int failures = 0;

static void check(bool good, const char *what) {
  printf("%s %s\n", good ? "ok  " : "FAIL", what);
  failures += !good;
}

// ---- Streams

struct stream {
  uint8_t *data;
  size_t length;
};

static void put(struct stream *stream, const void *data, size_t length) {
  stream->data = realloc(stream->data, stream->length + length);
  if (stream->data == NULL) abort();
  memcpy(stream->data + stream->length, data, length);
  stream->length += length;
}

static void put_number(struct stream *stream, uint64_t value, int length) {
  uint8_t bytes[8];
  for (int i = 0; i < length; i++) bytes[i] = (uint8_t)(value >> 8 * (length - 1 - i));
  put(stream, bytes, (size_t)length);
}

static void put_words(struct stream *stream, const char *words) {
  put_number(stream, strlen(words) + 1, 4);
  put_number(stream, 1, 1);
  put(stream, words, strlen(words));
}

static void put_picture_of(struct stream *stream, uint64_t page, uint64_t generation, int layer, bool last, uint64_t input, const int sizes[6], uint8_t color) {
  size_t length = (size_t)sizes[4] * (size_t)sizes[5] * 4;
  put_number(stream, 1 + 54 + length, 4);
  put_number(stream, 2, 1);
  put_number(stream, page, 4);
  put_number(stream, generation, 8);
  put_number(stream, (uint64_t)layer, 1);
  put_number(stream, last, 1);
  put_number(stream, input, 8);
  for (int i = 0; i < 6; i++) put_number(stream, (uint64_t)sizes[i], 4);
  put_number(stream, 0, 8);
  uint8_t *pixels = malloc(length);
  if (pixels == NULL) abort();
  memset(pixels, color, length);
  put(stream, pixels, length);
  free(pixels);
}

static void put_picture(struct stream *stream, uint64_t generation, int layer, bool last, uint64_t input, const int sizes[6], uint8_t color) {
  put_picture_of(stream, 0, generation, layer, last, input, sizes, color);
}

#define PAGE(generation, path, loaded, failed) PAGE_OF("0", generation, path, loaded, failed)
#define PAGE_OF(number, generation, path, loaded, failed) \
  "{\"page\":{\"page\":" number ",\"generation\":\"" generation "\",\"url\":\"https://a.example/" path "\",\"origin\":\"https://a.example\",\"secure\":true,\"loaded\":" loaded \
  ",\"title\":\"T \\u00e9 \\ud83d\\ude00\",\"failed\":" failed "}}"

// A session's stream that has one of everything.
static struct stream session(void) {
  struct stream stream = {0};
  put_words(&stream, PAGE("1", "one", "false", "null"));
  put_picture(&stream, 1, 0, false, 0, (const int[6]){8, 6, 0, 0, 8, 4}, 10);
  put_picture(&stream, 1, 0, true, 0, (const int[6]){8, 6, 0, 4, 8, 2}, 20);
  put_words(&stream, PAGE("1", "one", "true", "null"));
  put_picture(&stream, 1, 0, true, 3, (const int[6]){8, 6, 2, 1, 3, 2}, 30);
  put_picture(&stream, 1, 0, true, 4, (const int[6]){8, 6, 5, 4, 1, 1}, 40);
  put_words(&stream, "{\"cursor\":{\"page\":0,\"shape\":\"text\"}}");
  put_words(&stream, "{\"caret\":{\"page\":0,\"at\":{\"x\":-3,\"y\":4,\"width\":1,\"height\":20}}}");
  put_words(&stream, "{\"float\":{\"page\":0,\"at\":{\"x\":5,\"y\":-7}}}");
  put_picture(&stream, 1, 1, true, 4, (const int[6]){3, 2, 0, 0, 3, 2}, 50);
  put_words(&stream, "{\"copied\":{\"page\":0,\"text\":\"a\\u0000b\\n\"}}");
  put_words(&stream, "{\"dialog\":{\"page\":0,\"open\":{\"number\":\"7\",\"kind\":\"prompt\",\"origin\":\"https://a.example\",\"text\":\"who?\",\"offered\":\"me\"}}}");
  put_words(&stream, "{\"dialog\":{\"page\":0,\"open\":null}}");
  put_words(&stream, "{\"unused\":{\"page\":0,\"number\":\"12\",\"event\":0}}");
  put_words(&stream, "{\"leave\":{\"page\":0,\"back\":true}}");
  put_words(&stream, "{\"holder\":{\"page\":0,\"host\":true}}");
  put_words(&stream, "{\"opens\":{\"page\":1,\"by\":0,\"popup\":true,\"width\":480,\"height\":null}}");
  put_words(&stream, PAGE_OF("1", "5", "in", "true", "null"));
  put_picture_of(&stream, 1, 5, 0, true, 1, (const int[6]){2, 2, 0, 0, 2, 2}, 70);
  put_words(&stream, "{\"raise\":{\"page\":1}}");
  put_words(&stream, "{\"closes\":{\"page\":1}}");
  put_words(&stream, " { \"later\" : { \"page\" : 0, \"is\" : [1.5e3, -0.1, true, {\"deep\": []}] } } ");
  put_words(&stream, PAGE("2", "two", "false", "null"));
  return stream;
}

// A view whose stream has these bytes, and its end if `ends`; what it writes goes to `*heard` if that is there.
static flint_view *view_of(const uint8_t *data, size_t length, bool ends, int *writes, int *heard) {
  int in[2], out[2];
  if (pipe(in) != 0 || pipe(out) != 0) abort();
  flint_view *view = flint_view_new(in[0], out[1]);
  if (view == NULL) abort();
  // A pipe has room for 64 KiB at the least where it may have that, and no stream here is longer but the one that is written with care.
  if (length > 0 && write(in[1], data, length) != (ssize_t)length) abort();
  if (ends) {
    close(in[1]);
  } else {
    *writes = in[1];
  }
  if (heard != NULL) {
    *heard = out[0];
  } else {
    close(out[0]);
  }
  return view;
}

// Reads all that a view tells, and every byte of it, so that a sanitizer sees what is not there.
static unsigned look_at(flint_view *of, int *events) {
  unsigned sum = 0;
  struct flint_view_event event;
  while (flint_view_next(of, &event)) {
    (*events)++;
    flint_view *view = event.view;
    if (event.opener != NULL) sum += (unsigned)flint_view_scale(event.opener);
    for (size_t i = 0; i < event.length; i++) sum += (unsigned char)event.text[i];
    if (event.dialog != NULL) sum += (unsigned)(strlen(event.dialog->text) + strlen(event.dialog->origin) + strlen(event.dialog->offered));
    for (int layer = 0; layer < 2; layer++) {
      const struct flint_view_picture *picture = flint_view_picture_of(view, (enum flint_view_layer)layer);
      for (int i = 0; picture != NULL && i < picture->width * picture->height * 4; i++) sum += picture->pixels[i];
    }
    const struct flint_view_page *pages[] = {flint_view_told_page(view), flint_view_shown_page(view)};
    for (int i = 0; i < 2; i++) {
      if (pages[i] != NULL) sum += (unsigned)(strlen(pages[i]->url) + strlen(pages[i]->origin) + strlen(pages[i]->title) + (pages[i]->failed != NULL ? strlen(pages[i]->failed) : 0));
    }
  }
  return sum;
}

// ---- What a whole stream says

static void whole(void) {
  struct stream stream = session();
  int writes = -1, heard = -1;
  flint_view *view = view_of(stream.data, stream.length, false, &writes, &heard);
  check(flint_view_take(view) == FLINT_VIEW_OK && flint_view_why(view) == NULL, "a whole stream is taken");
  struct flint_view_event event;
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_PAGE, "first the page");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_PICTURE && event.layer == FLINT_VIEW_LAYER_PAGE && event.changed.x == 0 && event.changed.width == 8 && event.changed.height == 6, "then its picture, once it is whole");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_PAGE, "whose page is the one that is shown");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_PAGE, "which has loaded");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_PICTURE && event.changed.x == 2 && event.changed.y == 1 && event.changed.width == 4 && event.changed.height == 4, "changes that follow one another are one");
  const struct flint_view_picture *picture = flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE);
  check(picture != NULL && picture->width == 8 && picture->height == 6 && picture->input == 4 && picture->pixels[0] == 10 && picture->pixels[4 * 8 * 4] == 20 && picture->pixels[(1 * 8 + 2) * 4] == 30 &&
            picture->pixels[(4 * 8 + 5) * 4] == 40, "each part is in its place");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_CURSOR && strcmp(flint_view_cursor(view), "text") == 0, "the pointer's shape");
  struct flint_view_rect caret;
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_CARET && flint_view_caret(view, &caret) && caret.x == -3 && caret.y == 4 && caret.width == 1 && caret.height == 20, "where the next letter goes");
  int x, y;
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_FLOAT && flint_view_float_at(view, &x, &y) && x == 5 && y == -7, "where something floats");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_PICTURE && event.layer == FLINT_VIEW_LAYER_FLOAT && flint_view_picture_of(view, FLINT_VIEW_LAYER_FLOAT)->width == 3, "and its picture");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_COPIED && event.length == 4 && memcmp(event.text, "a\0b\n", 5) == 0, "what was copied, a zero in it too");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_DIALOG && event.dialog != NULL && event.dialog->kind == FLINT_VIEW_PROMPT && event.dialog->number == 7 && strcmp(event.dialog->text, "who?") == 0 &&
            strcmp(event.dialog->offered, "me") == 0 && strcmp(event.dialog->origin, "https://a.example") == 0, "a dialog");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_DIALOG && event.dialog == NULL, "which is over without an answer");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_UNUSED && event.number == 12, "a key that was not used");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_LEAVE && event.back, "Tab past the page's start");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_HOLDER && flint_view_is_held(view), "who has the page");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_OPENED && event.opener == view && event.view != view && event.popup && event.width == 480 && event.height == 0, "a page that the page opened");
  flint_view *opened = event.view;
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_PAGE && event.view == opened && strcmp(flint_view_told_page(opened)->url, "https://a.example/in") == 0, "which has a view of its own");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_PICTURE && event.view == opened && flint_view_picture_of(opened, FLINT_VIEW_LAYER_PAGE)->pixels[0] == 70 && flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE)->pixels[0] == 10, "and a picture beside the page's");
  check(flint_view_next(opened, &event) && event.type == FLINT_VIEW_EVENT_PAGE && flint_view_shown_page(opened) != NULL, "  which either tells of");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_RAISE && event.view == opened, "it is to be brought to the front");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_CLOSED && event.view == opened && flint_view_told_page(opened) != NULL, "and is closed, with what was told of it still there");
  check(flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_PAGE && event.view == view && !flint_view_next(view, &event), "nothing of words that it does not know, and then the next page");
  check(strcmp(flint_view_told_page(view)->url, "https://a.example/two") == 0 && strcmp(flint_view_shown_page(view)->url, "https://a.example/one") == 0, "the page that is shown is the last one, until the next has a picture");
  check(strcmp(flint_view_shown_page(view)->title, "T \xc3\xa9 \xf0\x9f\x98\x80") == 0, "with its title");

  struct stream more = {0};
  put_picture(&more, 2, 0, false, 9, (const int[6]){4, 4, 0, 0, 4, 2}, 60);
  if (write(writes, more.data, more.length) != (ssize_t)more.length) abort();
  flint_view_take(view);
  check(!flint_view_next(view, &event) && flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE)->width == 8, "a picture of another size is not there by halves");
  more.length = 0;
  put_picture(&more, 2, 0, true, 9, (const int[6]){4, 4, 0, 2, 4, 2}, 61);
  put_words(&more, "{\"float\":{\"page\":0,\"at\":null}}");
  put_words(&more, PAGE("0", "gone", "false", "\"NETWORK_ERROR\""));
  if (write(writes, more.data, more.length) != (ssize_t)more.length) abort();
  flint_view_take(view);
  int events = 0;
  look_at(view, &events);
  check(events == 4 && flint_view_picture_of(view, FLINT_VIEW_LAYER_FLOAT) == NULL && !flint_view_float_at(view, &x, &y), "what floated is gone");
  check(flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE) == NULL && flint_view_shown_page(view) == NULL && strcmp(flint_view_told_page(view)->failed, "NETWORK_ERROR") == 0, "and so is the picture of a page that failed");
  close(writes);
  check(flint_view_take(view) == FLINT_VIEW_ENDED && flint_view_why(view) != NULL && !flint_view_hide(view), "its end is the view's, to which nothing is said any more");
  flint_view_free(view);
  close(heard);
  free(more.data);
  free(stream.data);
}

// ---- What is no stream of flint's

static void refused(void) {
  static const char *const words[] = {
      "", "[]", "{", "{}x", "{\"a\":01}", "{\"a\":1,}", "{\"a\" 1}", "{\"a\":\"\x01\"}", "{\"a\":\"\\x\"}", "{\"a\":\"\\u12\"}", "{\"a\":\"\xff\"}", "{\"a\":\"\xed\xa0\x80\"}", "{\"a\":tru}",
      "{\"a\":[[[[[[[[[[[[[[[[[[1]]]]]]]]]]]]]]]]]]}", "{\"page\":{}}", "{\"page\":[]}", "{\"cursor\":{\"page\":0}}", "{\"cursor\":{\"page\":0,\"shape\":\"\\ud800\"}}",
      "{\"caret\":{\"page\":0,\"at\":{\"x\":1,\"y\":2}}}", "{\"caret\":{\"page\":0,\"at\":{\"x\":99999999999,\"y\":2,\"width\":1,\"height\":1}}}", "{\"float\":{\"page\":0}}", "{\"copied\":{\"page\":0,\"text\":4}}",
      "{\"dialog\":{\"page\":0,\"open\":{\"number\":7,\"kind\":\"alert\",\"origin\":\"\",\"text\":\"\",\"offered\":\"\"}}}", "{\"unused\":{\"page\":0}}", "{\"leave\":{\"page\":0,\"back\":1}}", "{\"holder\":{\"page\":0,\"host\":null}}",
      PAGE("01", "", "true", "null"), PAGE("99999999999999999999", "", "true", "null"), PAGE("1", "", "1", "null"), PAGE("1", "", "true", "1"),
  };
  bool good = true;
  for (size_t i = 0; i < sizeof words / sizeof words[0]; i++) {
    struct stream stream = {0};
    put_words(&stream, words[i]);
    flint_view *view = view_of(stream.data, stream.length, true, NULL, NULL);
    if (flint_view_take(view) != FLINT_VIEW_BROKEN) {
      printf("     not refused: %s\n", words[i]);
      good = false;
    }
    int events = 0;
    look_at(view, &events);
    flint_view_free(view);
    free(stream.data);
  }
  check(good, "words that are none of the view's end it");

  static const int sizes[][6] = {{3841, 1, 0, 0, 1, 1}, {1, 2161, 0, 0, 1, 1}, {4, 4, 2, 0, 3, 1}, {4, 4, 0, 4, 4, 1}, {4, 4, 0, 0, 4, 3}, {4, 4, 0, 1, 4, 3}, {4, 4, 0, 0, 3, 4}};
  good = true;
  for (size_t i = 0; i < sizeof sizes / sizeof sizes[0]; i++) {
    struct stream stream = {0};
    put_words(&stream, PAGE("1", "", "true", "null"));
    put_picture(&stream, 1, 0, true, 0, sizes[i], 1);
    flint_view *view = view_of(stream.data, stream.length, true, NULL, NULL);
    good = good && flint_view_take(view) == FLINT_VIEW_BROKEN && flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE) == NULL;
    flint_view_free(view);
    free(stream.data);
  }
  check(good, "so do pictures that are larger than one may be, past their own edges, or the first and not whole");

  // Of a picture of one pixel a byte of the head each, and its length: where the frame's length has it, its kind is the byte after.
  struct stream stream = {0};
  flint_view *view = NULL;
  static const struct {
    int at;
    uint8_t value, length;
    const char *why, *what;
  } heads[] = {
      {5 + 12, 0, 55 + 3, "that the view has", "a picture with less than its pixels"},
      {5 + 12, 0, 55, "that the view has", "or with none"},
      {5 + 12, 0, 54, "not whole", "one whose head is not whole"},
      {5 + 12, 2, 55 + 4, "that the view has", "one of a third layer"},
      {5 + 13, 2, 55 + 4, "that the view has", "one that is neither the last part nor another"},
      {5 + 41, 0, 55, "that the view has", "one of no width"},
      {5 + 45, 0, 55, "that the view has", "one of no height"},
  };
  for (size_t i = 0; i < sizeof heads / sizeof heads[0]; i++) {
    struct stream page = {0};
    put_words(&page, PAGE("1", "", "true", "null"));
    stream.length = 0;
    put_picture(&stream, 1, 0, true, 0, (const int[6]){1, 1, 0, 0, 1, 1}, 1);
    stream.data[3] = heads[i].length;
    stream.data[heads[i].at] = heads[i].value;
    put(&page, stream.data, stream.length);
    // Without its end, so that what the frame lacks is not the reason.
    int writes = -1;
    view = view_of(page.data, page.length, false, &writes, NULL);
    check(flint_view_take(view) == FLINT_VIEW_BROKEN && flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE) == NULL && strstr(flint_view_why(view), heads[i].why) != NULL, heads[i].what);
    close(writes);
    flint_view_free(view);
    free(page.data);
  }
  stream.length = 0;
  put_picture(&stream, 5, 0, true, 0, (const int[6]){1, 1, 0, 0, 1, 1}, 1);
  view = view_of(stream.data, stream.length, true, NULL, NULL);
  check(flint_view_take(view) == FLINT_VIEW_BROKEN, "and one of a page that was not told of");
  flint_view_free(view);
  // A length that no memory is taken for.
  for (int i = 0; i < 2; i++) {
    stream.length = 0;
    put_number(&stream, i == 0 ? 0 : 0xffffffff, 4);
    put(&stream, "x", 1);
    view = view_of(stream.data, stream.length, true, NULL, NULL);
    check(flint_view_take(view) == FLINT_VIEW_BROKEN, i == 0 ? "a frame of nothing" : "a frame of 4 GiB");
    flint_view_free(view);
  }
  stream.length = 0;
  put_words(&stream, "{\"ended\":{\"reason\":\"a frame is none of schemas/view-v1.json\"}}");
  view = view_of(stream.data, stream.length, false, &(int){-1}, NULL);
  check(flint_view_take(view) == FLINT_VIEW_ENDED && strcmp(flint_view_why(view), "a frame is none of schemas/view-v1.json") == 0, "flint's own word why it is over");
  flint_view_free(view);
  free(stream.data);
}

// Hands a view more of its stream, and takes it.
static enum flint_view_status more(flint_view *view, int writes, struct stream *stream) {
  if (write(writes, stream->data, stream->length) != (ssize_t)stream->length) abort();
  stream->length = 0;
  return flint_view_take(view);
}

// What flint painted before it read that the page is hidden comes still, and is of pictures that the view has no more.
static void hidden(void) {
  struct stream stream = {0};
  int writes = -1, x, y;
  put_words(&stream, PAGE("1", "one", "true", "null"));
  put_picture(&stream, 1, 0, true, 0, (const int[6]){8, 6, 0, 0, 8, 6}, 10);
  put_words(&stream, "{\"float\":{\"page\":0,\"at\":{\"x\":5,\"y\":7}}}");
  put_picture(&stream, 1, 1, true, 0, (const int[6]){3, 2, 0, 0, 3, 2}, 50);
  flint_view *view = view_of(stream.data, stream.length, false, &writes, NULL);
  stream.length = 0;
  flint_view_take(view);
  int events = 0;
  look_at(view, &events);
  check(flint_view_float_at(view, &x, &y) && flint_view_hide(view), "a page that is hidden");
  check(flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE) == NULL && flint_view_picture_of(view, FLINT_VIEW_LAYER_FLOAT) == NULL && flint_view_shown_page(view) == NULL && !flint_view_float_at(view, &x, &y), "has no picture, and nothing floats");
  put_picture(&stream, 1, 0, true, 1, (const int[6]){8, 6, 2, 1, 3, 2}, 20);
  put_picture(&stream, 1, 0, true, 1, (const int[6]){8, 6, 0, 0, 8, 2}, 20);
  put_picture(&stream, 1, 0, true, 1, (const int[6]){8, 6, 0, 0, 8, 6}, 20);
  put_picture(&stream, 1, 1, true, 1, (const int[6]){3, 2, 1, 1, 1, 1}, 51);
  check(more(view, writes, &stream) == FLINT_VIEW_OK && flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE) == NULL && flint_view_picture_of(view, FLINT_VIEW_LAYER_FLOAT) == NULL && flint_view_shown_page(view) == NULL,
        "what was painted before is nothing, a part or whole");
  check(flint_view_show(view, 8, 6, 1, false, false), "and is shown again");
  // Those of before go on until flint has read both, its last word on what floated among them.
  put_picture(&stream, 1, 0, true, 1, (const int[6]){8, 6, 0, 0, 8, 2}, 20);
  put_picture(&stream, 1, 0, false, 1, (const int[6]){8, 6, 0, 0, 8, 2}, 20);
  put_picture(&stream, 1, 0, true, 1, (const int[6]){8, 6, 2, 1, 3, 2}, 20);
  put_picture(&stream, 1, 1, true, 1, (const int[6]){3, 2, 0, 0, 3, 2}, 51);
  put_words(&stream, "{\"float\":{\"page\":0,\"at\":null}}");
  put_picture(&stream, 1, 1, true, 1, (const int[6]){3, 2, 1, 1, 1, 1}, 51);
  check(more(view, writes, &stream) == FLINT_VIEW_OK && flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE) == NULL && flint_view_shown_page(view) == NULL, "by a part alone it has no picture still");
  put_words(&stream, PAGE("1", "one", "true", "null"));
  put_picture(&stream, 1, 0, true, 2, (const int[6]){8, 6, 0, 0, 8, 6}, 30);
  check(more(view, writes, &stream) == FLINT_VIEW_OK && flint_view_shown_page(view) != NULL && flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE)->pixels[0] == 30, "and by a whole one it has");
  close(writes);
  flint_view_free(view);
  free(stream.data);
}

// A picture of several frames that flint gives up, since the host said another size or the document is another.
static void given_up(void) {
  static const struct {
    bool has_one;  // one of 8 by 4 was whole before
    int half[2];
    const char *generation;
    int whole[2];
    const char *what;
  } cases[] = {
      {false, {8, 4}, "1", {6, 2}, "a picture that is given up half-way, and another of another size"},
      {false, {8, 4}, "1", {8, 6}, "one as wide and higher"},
      {false, {8, 4}, "1", {8, 4}, "one of the same size"},
      {false, {8, 4}, "2", {8, 4}, "one of another document"},
      {true, {6, 4}, "1", {8, 4}, "one of the size that the last whole one had"},
      {true, {8, 4}, "2", {8, 4}, "one of the last one's size that was given up, of another document"},
      {true, {6, 4}, "2", {5, 5}, "a third size of another document"},
  };
  for (size_t i = 0; i < sizeof cases / sizeof cases[0]; i++) {
    struct stream stream = {0};
    int writes = -1, events = 0;
    const int *half = cases[i].half, *whole = cases[i].whole;
    put_words(&stream, PAGE("1", "", "true", "null"));
    if (cases[i].has_one) put_picture(&stream, 1, 0, true, 0, (const int[6]){8, 4, 0, 0, 8, 4}, 9);
    put_picture(&stream, 1, 0, false, 0, (const int[6]){half[0], half[1], 0, 0, half[0], 2}, 10);
    if (cases[i].generation[0] == '2') put_words(&stream, PAGE("2", "", "true", "null"));
    flint_view *view = view_of(stream.data, stream.length, false, &writes, NULL);
    stream.length = 0;
    flint_view_take(view);
    look_at(view, &events);
    uint64_t generation = (uint64_t)(cases[i].generation[0] - '0');
    put_picture(&stream, generation, 0, false, 1, (const int[6]){whole[0], whole[1], 0, 0, whole[0], 1}, 20);
    put_picture(&stream, generation, 0, true, 1, (const int[6]){whole[0], whole[1], 0, 1, whole[0], whole[1] - 1}, 20);
    bool good = more(view, writes, &stream) == FLINT_VIEW_OK;
    const struct flint_view_picture *picture = flint_view_picture_of(view, FLINT_VIEW_LAYER_PAGE);
    good = good && picture != NULL && picture->width == whole[0] && picture->height == whole[1] && flint_view_shown_page(view)->generation == generation;
    for (int at = 0; good && at < whole[0] * whole[1] * 4; at++) good = picture->pixels[at] == 20;
    struct flint_view_event event;
    good = good && flint_view_next(view, &event) && event.type == FLINT_VIEW_EVENT_PICTURE && event.changed.x == 0 && event.changed.y == 0 && event.changed.width == whole[0] && event.changed.height == whole[1];
    check(good, cases[i].what);
    close(writes);
    flint_view_free(view);
    free(stream.data);
  }
}

// Cut at each byte, and given in two parts that are divided there: no event that the whole has not, and no other end than the stream's.
static void cut(void) {
  struct stream stream = session();
  int all = 0, writes = -1;
  flint_view *view = view_of(stream.data, stream.length, false, &writes, NULL);
  flint_view_take(view);
  unsigned sum = look_at(view, &all);
  close(writes);
  flint_view_free(view);
  bool good = true;
  for (size_t at = 0; at <= stream.length; at++) {
    int events = 0;
    view = view_of(stream.data, at, true, NULL, NULL);
    good = good && flint_view_take(view) == FLINT_VIEW_ENDED;
    look_at(view, &events);
    good = good && events <= all;
    flint_view_free(view);
    events = 0;
    view = view_of(stream.data, at, false, &writes, NULL);
    flint_view_take(view);
    if (write(writes, stream.data + at, stream.length - at) != (ssize_t)(stream.length - at)) abort();
    good = good && flint_view_take(view) == FLINT_VIEW_OK;
    // Divided between two turns the view is asked only once here, so that it tells the same.
    good = good && look_at(view, &events) == sum && events == all;
    close(writes);
    flint_view_free(view);
  }
  printf("     %zu bytes, %d events\n", stream.length, all);
  check(good, "a stream that is cut or divided at any byte");
  free(stream.data);
}

static uint64_t state;

static uint64_t chance(void) {
  state ^= state << 13;
  state ^= state >> 7;
  state ^= state << 17;
  return state;
}

// Damaged in some places: whatever it says, the view goes on or ends, and says why.
static void damaged(uint64_t seed) {
  state = seed;
  struct stream stream = session();
  uint8_t *copy = malloc(stream.length);
  if (copy == NULL) abort();
  bool good = true;
  int ends = 0;
  for (int round = 0; round < 20000; round++) {
    memcpy(copy, stream.data, stream.length);
    for (uint64_t i = 1 + chance() % 4; i > 0; i--) {
      size_t at = chance() % stream.length;
      switch (chance() % 4) {
        case 0: copy[at] ^= (uint8_t)(1 << chance() % 8); break;
        case 1: copy[at] = (uint8_t)chance(); break;
        case 2: copy[at] = (uint8_t)"{}[]\",:\\u0e"[chance() % 11]; break;
        default: {
          size_t from = chance() % stream.length, length = chance() % 40;
          if (from + length <= stream.length && at + length <= stream.length) memmove(copy + at, copy + from, length);
        }
      }
    }
    flint_view *view = view_of(copy, stream.length, true, NULL, NULL);
    enum flint_view_status status = flint_view_take(view);
    int events = 0;
    look_at(view, &events);
    good = good && (status == FLINT_VIEW_ENDED || status == FLINT_VIEW_BROKEN) && flint_view_why(view) != NULL;
    ends += status == FLINT_VIEW_ENDED;
    flint_view_free(view);
  }
  printf("     20000 streams by the seed %llu, of which %d were whole still\n", (unsigned long long)seed, ends);
  check(good, "a damaged stream ends the view and nothing else");
  free(copy);
  free(stream.data);
}

// ---- What the application says

// The frames that came, as text, each behind a line end.
static char *heard_of(int from) {
  static char text[1 << 20];
  static uint8_t data[1 << 20];
  size_t length = 0, put_at = 0;
  struct pollfd ready = {.fd = from, .events = POLLIN};
  while (length < sizeof data && poll(&ready, 1, 0) > 0) {
    ssize_t count = read(from, data + length, sizeof data - length);
    if (count <= 0) break;
    length += (size_t)count;
  }
  for (size_t at = 0; at + 5 <= length;) {
    size_t size = (size_t)data[at] << 24 | (size_t)data[at + 1] << 16 | (size_t)data[at + 2] << 8 | data[at + 3];
    if (data[at + 4] != 1 || at + 4 + size > length) return NULL;
    memcpy(text + put_at, data + at + 5, size - 1);
    put_at += size - 1;
    text[put_at++] = '\n';
    at += 4 + size;
  }
  text[put_at] = '\0';
  return text;
}

static void said(void) {
  struct stream stream = {0};
  int writes = -1, heard = -1;
  flint_view *view = view_of(NULL, 0, false, &writes, &heard);
  check(flint_view_move(view, 1, 2, 0) == 0 && flint_view_text(view, "a") == 0 && !flint_view_wants_write(view), "without a picture there is nothing to do anything to");
  check(flint_view_show(view, 400, 300, 1.25, true, false) && flint_view_scale(view) == 1.25 && !flint_view_show(view, 0, 1, 1, false, false) && !flint_view_show(view, 10, 10, 0, false, false) && !flint_view_show(view, 10, 10, 0.0 / 0.0, false, false), "a place has a size and a scale");
  check(flint_view_show(view, 5000, 1080, 2, false, false) && flint_view_scale(view) == 1 && flint_view_show(view, 1600, 1000, 3, false, false) && flint_view_scale(view) == 259.0 / 120 && flint_view_show(view, 10, 10, 9, false, false) && flint_view_scale(view) == 4 &&
            flint_view_show(view, 10, 10, 0.5, false, false) && flint_view_scale(view) == 1, "and where no picture is that large, the largest that there is");
  put_words(&stream, PAGE("18446744073709551615", "", "true", "null"));
  put_picture(&stream, UINT64_MAX, 0, true, 0, (const int[6]){1, 1, 0, 0, 1, 1}, 1);
  if (write(writes, stream.data, stream.length) != (ssize_t)stream.length) abort();
  flint_view_take(view);
  check(flint_view_move(view, 1, 1, 0) == 1 && flint_view_move(view, 2.5, -3.015625, FLINT_VIEW_SHIFT | FLINT_VIEW_NUM_LOCK) == 2, "moves have numbers");
  check(flint_view_press(view, FLINT_VIEW_RIGHT, true, 2, 3, 0) == 3 && flint_view_move(view, 4, 4, 0) == 4 && flint_view_press(view, FLINT_VIEW_RIGHT, false, 4, 4, 0) == 5, "and so has the rest");
  check(flint_view_wheel(view, 1, 1, 0, 120, 0) == 6 && flint_view_press_key(view, &(struct flint_view_key){.key = "\"", .code = "Quote", .text = "\"", .repeat = true}, true, 0) == 7 &&
            flint_view_press_key(view, &(struct flint_view_key){.key = "v", .text = "a\n\xc3\xa9", .command = FLINT_VIEW_PASTE}, true, FLINT_VIEW_CONTROL) == 8 &&
            flint_view_press_key(view, &(struct flint_view_key){.key = "v"}, false, 0) == 9 && flint_view_text(view, "\xe2\x82\xac") == 10 && flint_view_edit(view, FLINT_VIEW_DELETE_LINE_END, NULL) == 11 && flint_view_out(view, 0) == 12, "keys, text and commands");
  check(flint_view_text(view, "") == 0 && flint_view_text(view, "\xff") == 0 && flint_view_edit(view, FLINT_VIEW_PASTE, NULL) == 0 && flint_view_edit(view, FLINT_VIEW_COPY, "x") == 0 && flint_view_edit(view, (enum flint_view_command)99, NULL) == 0 &&
            flint_view_press_key(view, &(struct flint_view_key){.key = ""}, true, 0) == 0 && flint_view_move(view, 1e300, 0, 0) == 0 && flint_view_wheel(view, 0, 0, 0.0 / 0.0, 0, 0) == 0, "none that flint would refuse");
  check(flint_view_focus(view, true, FLINT_VIEW_FROM_END) && flint_view_answer(view, 7, true, "me\t") && flint_view_done(view), "the rest");
  check(flint_view_send(view) == FLINT_VIEW_OK && !flint_view_wants_write(view), "all of it is written");
  static const char wanted[] =
      "{\"show\":{\"page\":0,\"width\":400,\"height\":300,\"scale\":1.250000,\"dialogs\":true,\"pages\":false}}\n"
#define SHOW(width, height, scale) "{\"show\":{\"page\":0,\"width\":" width ",\"height\":" height ",\"scale\":" scale ",\"dialogs\":false,\"pages\":false}}\n"
      SHOW("3840", "1080", "1.000000") SHOW("1600", "1000", "2.158333") SHOW("10", "10", "4.000000") SHOW("10", "10", "1.000000")
#define INPUT(number, event) "{\"input\":{\"page\":0,\"number\":\"" number "\",\"generation\":\"18446744073709551615\",\"events\":[" event "]}}\n"
      INPUT("2", "{\"type\":\"move\",\"x\":2.500000,\"y\":-3.015625,\"modifiers\":[\"Shift\",\"NumLock\"]}")
      INPUT("3", "{\"type\":\"down\",\"x\":2.000000,\"y\":3.000000,\"button\":\"right\",\"modifiers\":[]}")
      INPUT("4", "{\"type\":\"move\",\"x\":4.000000,\"y\":4.000000,\"modifiers\":[]}")
      INPUT("5", "{\"type\":\"up\",\"x\":4.000000,\"y\":4.000000,\"button\":\"right\",\"modifiers\":[]}")
      INPUT("6", "{\"type\":\"wheel\",\"x\":1.000000,\"y\":1.000000,\"dx\":0.000000,\"dy\":120.000000,\"modifiers\":[]}")
      INPUT("7", "{\"type\":\"keyDown\",\"key\":\"\\\"\",\"code\":\"Quote\",\"text\":\"\\\"\",\"repeat\":true,\"modifiers\":[]}")
      INPUT("8", "{\"type\":\"keyDown\",\"key\":\"v\",\"text\":\"a\\u000a\xc3\xa9\",\"command\":\"paste\",\"modifiers\":[\"Control\"]}")
      INPUT("9", "{\"type\":\"keyUp\",\"key\":\"v\",\"modifiers\":[]}")
      INPUT("10", "{\"type\":\"text\",\"text\":\"\xe2\x82\xac\"}")
      INPUT("11", "{\"type\":\"edit\",\"command\":\"deleteLineEnd\"}")
      INPUT("12", "{\"type\":\"out\",\"modifiers\":[]}")
      "{\"focus\":{\"page\":0,\"has\":true,\"from\":\"end\"}}\n"
      "{\"answer\":{\"page\":0,\"dialog\":\"7\",\"accept\":true,\"text\":\"me\\u0009\"}}\n"
      "{\"done\":{\"page\":0}}\n";
  const char *came = heard_of(heard);
  check(came != NULL && strcmp(came, wanted) == 0, "as the schema has it, and of moves that follow one another the last");
  if (came != NULL && strcmp(came, wanted) != 0) printf("%s", came);

  // A flint that does not read: nothing waits for it, and of a pointer that moves on and on there is one move.
  int count = 0;
  while (flint_view_send(view) == FLINT_VIEW_OK && !flint_view_wants_write(view) && count < 100000) {
    flint_view_press(view, FLINT_VIEW_LEFT, count++ % 2 == 0, 1, 1, 0);
  }
  for (int i = 0; i < 1000; i++) flint_view_move(view, i, i, 0);
  check(flint_view_wants_write(view) && count < 100000, "a full pipe is waited for by nobody");
  size_t moves = 0;
  for (int turn = 0; turn < 100 && (turn == 0 || flint_view_wants_write(view)); turn++) {
    const char *text = heard_of(heard);
    // The frames may be divided anywhere here: count what has a move's name.
    for (const char *at = text; at != NULL && (at = strstr(at, "\"move\"")) != NULL; at++) moves++;
    flint_view_send(view);
    if (text == NULL) break;
  }
  check(moves <= 1, "and has one move to come, not a thousand");
  close(heard);
  for (int i = 0; i < 3; i++) {
    flint_view_press(view, FLINT_VIEW_LEFT, true, 1, 1, 0);
    flint_view_send(view);
  }
  check(flint_view_take(view) == FLINT_VIEW_OK, "one that reads no more ends neither the application nor what it still says");
  close(writes);
  check(flint_view_take(view) == FLINT_VIEW_ENDED, "but its own end does");
  flint_view_free(view);
  free(stream.data);
}

// Two pages at once: whom each word is for, and what becomes of one that is closed.
static void pages(void) {
  struct stream stream = {0};
  int writes = -1, heard = -1;
  flint_view *view = view_of(NULL, 0, false, &writes, &heard);
  check(flint_view_show(view, 40, 30, 1, true, true) && !flint_view_close(view), "a page is shown with those that it opens, and is itself not closed");
  put_words(&stream, PAGE("1", "", "true", "null"));
  put_picture(&stream, 1, 0, true, 0, (const int[6]){1, 1, 0, 0, 1, 1}, 1);
  put_words(&stream, "{\"opens\":{\"page\":3,\"by\":9,\"popup\":false,\"width\":null,\"height\":null}}");
  put_words(&stream, PAGE_OF("3", "8", "", "true", "null"));
  put_picture_of(&stream, 3, 8, 0, true, 0, (const int[6]){1, 1, 0, 0, 1, 1}, 1);
  // Of a page that there is not nothing is told.
  put_words(&stream, "{\"raise\":{\"page\":4}}");
  put_picture_of(&stream, 4, 8, 0, true, 0, (const int[6]){1, 1, 0, 0, 1, 1}, 1);
  if (write(writes, stream.data, stream.length) != (ssize_t)stream.length) abort();
  check(flint_view_take(view) == FLINT_VIEW_OK, "pages that are not there end nothing");
  flint_view *opened = NULL;
  struct flint_view_event event;
  int others = 0;
  while (flint_view_next(view, &event)) {
    if (event.type == FLINT_VIEW_EVENT_OPENED) {
      opened = event.view;
      check(event.opener == NULL && !event.popup && event.width == 0, "one whose opener is gone");
    } else {
      others += event.type == FLINT_VIEW_EVENT_RAISE;
    }
  }
  if (opened == NULL || others != 0) {
    check(false, "a page is opened, and no other raised");
    return;
  }
  flint_view_free(opened);
  check(flint_view_show(opened, 20, 10, 2, true, false) && flint_view_scale(opened) == 2 && flint_view_scale(view) == 1, "each has a scale");
  check(flint_view_move(view, 1, 1, 0) == 1 && flint_view_move(opened, 2, 2, 0) == 1 && flint_view_move(opened, 3, 3, 0) == 2, "each counts its inputs");
  check(flint_view_focus(opened, true, FLINT_VIEW_FROM_NOWHERE) && flint_view_answer(opened, 1, false, NULL) && flint_view_hide(opened) && flint_view_close(opened), "and is spoken to");
  check(flint_view_send(opened) == FLINT_VIEW_OK, "by either");
  const char *came = heard_of(heard);
  static const char wanted[] =
      "{\"show\":{\"page\":0,\"width\":40,\"height\":30,\"scale\":1.000000,\"dialogs\":true,\"pages\":true}}\n"
      "{\"show\":{\"page\":3,\"width\":20,\"height\":10,\"scale\":2.000000,\"dialogs\":true,\"pages\":false}}\n"
      "{\"input\":{\"page\":0,\"number\":\"1\",\"generation\":\"1\",\"events\":[{\"type\":\"move\",\"x\":1.000000,\"y\":1.000000,\"modifiers\":[]}]}}\n"
      "{\"input\":{\"page\":3,\"number\":\"2\",\"generation\":\"8\",\"events\":[{\"type\":\"move\",\"x\":3.000000,\"y\":3.000000,\"modifiers\":[]}]}}\n"
      "{\"focus\":{\"page\":3,\"has\":true}}\n{\"answer\":{\"page\":3,\"dialog\":\"1\",\"accept\":false,\"text\":\"\"}}\n{\"hide\":{\"page\":3}}\n{\"end\":{\"page\":3}}\n";
  check(came != NULL && strcmp(came, wanted) == 0, "by its number, and a move of one is not over with a move of the other");
  if (came != NULL && strcmp(came, wanted) != 0) printf("%s", came);
  stream.length = 0;
  put_words(&stream, "{\"closes\":{\"page\":3}}");
  // What comes of it behind that is for nobody, and its number may be another's.
  put_words(&stream, "{\"raise\":{\"page\":3}}");
  put_words(&stream, "{\"closes\":{\"page\":3}}");
  put_words(&stream, "{\"opens\":{\"page\":5,\"by\":0,\"popup\":false,\"width\":1,\"height\":1}}");
  put_words(&stream, "{\"opens\":{\"page\":5,\"by\":0,\"popup\":false,\"width\":1,\"height\":1}}");
  if (write(writes, stream.data, stream.length) != (ssize_t)stream.length) abort();
  check(flint_view_take(view) == FLINT_VIEW_BROKEN, "one that is opened twice is none of the view's");
  int events = 0;
  look_at(view, &events);
  check(events == 2, "what came before is told");
  close(writes);
  close(heard);
  flint_view_free(view);
  free(stream.data);
}

static void keys(void) {
  check(strcmp(flint_view_code_of(30), "KeyA") == 0 && strcmp(flint_view_code_of(96), "NumpadEnter") == 0 && strcmp(flint_view_code_of(194), "F24") == 0 && flint_view_code_of(0) == NULL && flint_view_code_of(84) == NULL && flint_view_code_of(4000) == NULL, "where a key is");
  check(strcmp(flint_view_key_of(0xff0d), "Enter") == 0 && strcmp(flint_view_key_of(0xffbe), "F1") == 0 && strcmp(flint_view_key_of(0xffd5), "F24") == 0 && strcmp(flint_view_key_of(0xfe51), "Dead") == 0 && flint_view_key_of('a') == NULL && flint_view_key_of(0xffd6) == NULL, "what it means");
  static const struct {
    uint32_t keysym;
    unsigned evdev, modifiers;
    enum flint_view_command command;
    const char *what;
  } commands[] = {
      {'c', 46, FLINT_VIEW_CONTROL | FLINT_VIEW_NUM_LOCK, FLINT_VIEW_COPY, "Control+C copies"},
      {'c', 46, 0, FLINT_VIEW_NO_COMMAND, "C alone does not"},
      {'c', 46, FLINT_VIEW_CONTROL | FLINT_VIEW_ALT, FLINT_VIEW_NO_COMMAND, "nor with Alt"},
      {0xff51, 105, FLINT_VIEW_CONTROL | FLINT_VIEW_SHIFT, FLINT_VIEW_SELECT_WORD_BACKWARD, "Control+Shift+Left selects a word"},
      {0xff51, 105, 0, FLINT_VIEW_NO_COMMAND, "Left alone is a key as any"},
      {0xffff, 111, FLINT_VIEW_SHIFT, FLINT_VIEW_CUT, "Shift+Delete cuts"},
      {0x1000632, 46, FLINT_VIEW_CONTROL, FLINT_VIEW_COPY, "Persian Control+C, which is ze there"},
      {0x5d1, 47, FLINT_VIEW_CONTROL, FLINT_VIEW_PASTE, "Persian Control+V, by the older number of re"},
      {0x1000637, 45, FLINT_VIEW_CONTROL, FLINT_VIEW_CUT, "Persian Control+X"},
      {0x6c6, 30, FLINT_VIEW_CONTROL, FLINT_VIEW_SELECT_ALL, "Russian Control+A"},
      {0x7f8, 46, FLINT_VIEW_CONTROL, FLINT_VIEW_COPY, "Greek Control+C"},
      {0x6c6, 30, 0, FLINT_VIEW_NO_COMMAND, "without Control a letter"},
      {0x6d3, 31, FLINT_VIEW_CONTROL, FLINT_VIEW_NO_COMMAND, "another place is none"},
      {'a', 16, FLINT_VIEW_CONTROL, FLINT_VIEW_SELECT_ALL, "AZERTY Control+A, where others have Q"},
      {'q', 30, FLINT_VIEW_CONTROL, FLINT_VIEW_NO_COMMAND, "and its Control+Q is no Control+A"},
      {'.', 47, FLINT_VIEW_CONTROL, FLINT_VIEW_NO_COMMAND, "a full stop of a Latin layout is none, though others have V there"},
      {0x10020ac, 46, FLINT_VIEW_CONTROL, FLINT_VIEW_NO_COMMAND, "nor is a sign"},
  };
  for (size_t i = 0; i < sizeof commands / sizeof commands[0]; i++) check(flint_view_command_of(commands[i].keysym, commands[i].evdev, commands[i].modifiers) == commands[i].command, commands[i].what);
}

static void starting(void) {
  struct flint_view_process process;
  check(flint_view_start("/nothing/flint", "config.json", &process) == NULL, "a program that is not there is not started");
  check(flint_view_new(-1, -1) == NULL, "nor is there a view without streams");
}

int main(int argc, char **argv) {
  setvbuf(stdout, NULL, _IOLBF, 0);
  int before = dup(0);
  whole();
  refused();
  hidden();
  given_up();
  cut();
  damaged(argc > 1 ? strtoull(argv[1], NULL, 10) : 20270101);
  said();
  pages();
  keys();
  starting();
  int after = dup(0);
  check(after == before + 1, "no descriptor is left open");
  printf("%d failures\n", failures);
  return failures > 0;
}
