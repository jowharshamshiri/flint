// A worker whose page ends in a defect: it answers as a page worker does until it is asked to evaluate, which it refuses with
// INTERNAL as the page's end, and so every command after that (tests/page:ends_test). A page without a defect cannot show what
// the supervisor makes of one.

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

static void answer(const char *id, const char *generation, const char *payload) {
  char out[512];
  size_t at = 0;
  put(out, &at, "{\"v\":1,\"kind\":\"reply\",\"id\":\"");
  put(out, &at, id);
  put(out, &at, "\",\"generation\":\"");
  put(out, &at, generation);
  put(out, &at, "\",\"payload\":");
  put(out, &at, payload);
  put(out, &at, "}");
  send_frame(out);
}

__attribute__((force_align_arg_pointer)) void _start(void) {
  int ended = 0;
  while (read_frame(body, sizeof body)) {
    struct request r;
    char id[24], generation[24];
    if (!digits_after(body, "\"id\":\"", id, sizeof id) || !digits_after(body, "\"generation\":\"", generation, sizeof generation)) quit(2);
    if (has(body, "\"method\":\"viewport\"")) {
      if (!parse_request(body, &r)) quit(2);
      reply_viewport(&r);
      continue;
    }
    ended = ended || has(body, "\"method\":\"evaluate\"");
    if (ended) {
      answer(id, generation, "{\"ok\":false,\"error\":{\"code\":\"INTERNAL\",\"message\":\"the page ended: it came to a defect\"}}");
    } else if (has(body, "\"method\":\"console\"")) {
      answer(id, generation, "{\"ok\":true,\"streamed\":false,\"result\":{\"entries\":[]}}");
    } else {
      answer(id, generation, "{\"ok\":true,\"streamed\":false,\"result\":{}}");
    }
  }
  quit(0);
}
