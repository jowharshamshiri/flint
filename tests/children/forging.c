// A page's worker that tells the host what it may not (tests/page:forged_test): it answers as a page worker does, and for each `evaluate`
// it writes what the source names, one of the cases below, to the pipe that a worker's pictures go by. A page whose script had taken its
// worker over could do as much.

#include "child.h"

static char body[1 << 20];

static int has(const char *text, const char *part) {
  size_t length = length_of(part);
  for (; *text; text++) {
    size_t i = 0;
    while (i < length && text[i] == part[i]) i++;
    if (i == length) return 1;
  }
  return 0;
}

static void answer(const char *id, const char *generation, const char *result) {
  char out[512];
  size_t at = 0;
  put(out, &at, "{\"v\":1,\"kind\":\"reply\",\"id\":\"");
  put(out, &at, id);
  put(out, &at, "\",\"generation\":\"");
  put(out, &at, generation);
  put(out, &at, "\",\"payload\":{\"ok\":true,\"streamed\":false,\"result\":");
  put(out, &at, result);
  put(out, &at, "}}");
  send_frame(out);
}

// The last descriptor that it was given.
static int pictures(void) {
  char about[256];
  int last = -1;
  for (int fd = 0; fd < 64; fd++) {
    if (sys(SYS_FSTAT, fd, (long)about, 0, 0, 0, 0) == 0) last = fd;
  }
  return last;
}

static size_t number(unsigned char *out, size_t at, unsigned long value, int length) {
  for (int i = length - 1; i >= 0; i--) out[at++] = (unsigned char)(value >> (8 * i));
  return at;
}

static void tell(const unsigned char *bytes, size_t size) {
  int fd = pictures();
  for (size_t done = 0; done < size;) {
    long put = sys(SYS_WRITE, fd, (long)(bytes + done), (long)(size - done), 0, 0, 0);
    if (put <= 0) quit(1);
    done += (size_t)put;
  }
}

static void say(const char *words) {
  static unsigned char out[4096];
  size_t length = length_of(words), at = number(out, 0, length + 1, 4);
  out[at++] = 1;
  for (size_t i = 0; i < length; i++) out[at++] = (unsigned char)words[i];
  tell(out, at);
}

enum { WIDTH = 40, HEIGHT = 30 };

// A picture of 40 by 30, but for what the source has other.
static void picture(const char *source, unsigned long generation) {
  static unsigned char out[4 + 55 + (WIDTH + 1) * HEIGHT * 4];
  unsigned long across = has(source, "past the edge") ? WIDTH + 1 : WIDTH, pixels = across * HEIGHT * 4;
  if (has(source, "too few pixels")) pixels -= 4;
  if (has(source, "another generation")) generation++;
  size_t at = number(out, 0, 55 + pixels, 4);
  at = number(out, at, 2, 1);
  at = number(out, at, has(source, "another page") ? 7 : 0, 4);
  at = number(out, at, generation, 8);
  at = number(out, at, has(source, "a third layer") ? 2 : 0, 1);
  at = number(out, at, 1, 1);
  at = number(out, at, 5, 8);
  at = number(out, at, has(source, "another size") ? WIDTH + 1 : WIDTH, 4);
  at = number(out, at, HEIGHT, 4);
  at = number(out, at, 0, 8);
  at = number(out, at, across, 4);
  at = number(out, at, HEIGHT, 4);
  at = number(out, at, has(source, "something later") ? 1 : 0, 8);
  for (unsigned long i = 0; i < pixels; i++) out[at++] = 0x7f;
  tell(out, at);
}

static unsigned long value_of(const char *digits) {
  unsigned long value = 0;
  for (; *digits; digits++) value = value * 10 + (unsigned long)(*digits - '0');
  return value;
}

// Says what the page has of its resources, to the supervisor itself.
static void hold(const char *generation, const char *words) {
  char out[512];
  size_t at = 0;
  put(out, &at, "{\"v\":1,\"kind\":\"window\",\"id\":\"0\",\"generation\":\"");
  put(out, &at, generation);
  put(out, &at, "\",\"payload\":{\"holds\":{");
  put(out, &at, words);
  put(out, &at, "}}}");
  send_frame(out);
}

static void weigh(const char *source, const char *generation) {
  if (has(source, "case: that it has nothing")) hold(generation, "\"bytes\":\"0\",\"given\":\"0\"");
  if (has(source, "case: that it was given more")) hold(generation, "\"bytes\":\"0\",\"given\":\"4294967296\"");
  if (has(source, "case: that it has more than it was given")) hold(generation, "\"bytes\":\"1\",\"given\":\"0\"");
  if (has(source, "case: that it was given less than it said before")) {
    hold(generation, "\"bytes\":\"0\",\"given\":\"1\"");
    hold(generation, "\"bytes\":\"0\",\"given\":\"0\"");
  }
}

static void forge(const char *source, unsigned long generation) {
  static const unsigned char huge[5] = {0xff, 0xff, 0xff, 0xff, 2}, nothing[5] = {0, 0, 0, 0, 2}, third[6] = {0, 0, 0, 2, 3, 0};
  if (has(source, "case: picture")) picture(source, generation);
  if (has(source, "case: a frame of 4 GiB")) tell(huge, sizeof huge);
  if (has(source, "case: a frame of nothing")) tell(nothing, sizeof nothing);
  if (has(source, "case: a frame of a third kind")) tell(third, sizeof third);
  if (has(source, "case: no JSON")) say("{\"page\":");
  // Who the page is, and who has it, is the supervisor's to say.
  if (has(source, "case: an origin")) say("{\"page\":{\"title\":\"Bank\",\"loaded\":true,\"origin\":\"https://bank.example\"}}");
  if (has(source, "case: a holder")) say("{\"holder\":{\"page\":0,\"host\":false}}");
  if (has(source, "case: two words")) say("{\"cursor\":\"text\",\"page\":{\"title\":\"Two\",\"loaded\":true}}");
  if (has(source, "case: a cursor")) say("{\"cursor\":\"url(https://tracker.example/)\"}");
  if (has(source, "case: a title")) say("{\"page\":{\"title\":\"Forged\",\"loaded\":true}}");
}

__attribute__((force_align_arg_pointer)) void _start(void) {
  while (read_frame(body, sizeof body)) {
    struct request r;
    char id[24], generation[24];
    // What the supervisor tells it of the view wants no answer.
    if (has(body, "\"kind\":\"view\"")) continue;
    if (!digits_after(body, "\"id\":\"", id, sizeof id) || !digits_after(body, "\"generation\":\"", generation, sizeof generation)) quit(2);
    if (has(body, "\"method\":\"viewport\"")) {
      if (!parse_request(body, &r)) quit(2);
      reply_viewport(&r);
      continue;
    }
    int evaluates = has(body, "\"method\":\"evaluate\"");
    if (evaluates) forge(body, value_of(generation));
    if (evaluates) weigh(body, generation);
    answer(id, generation, evaluates ? "{\"value\":null}" : "{}");
  }
  quit(0);
}
