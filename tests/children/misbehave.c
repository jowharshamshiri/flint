// A worker that answers the supervisor's first viewport command as it should, and its second with a frame that
// breaks the internal protocol in one way (T06): SCENARIO is one of the cases below, set when it is compiled.
// It then waits to be killed.

#include "child.h"

#define KIND 1
#define SEQUENCE 2
#define ID 3
#define LENGTH 4
#define GENERATION 5

#ifndef SCENARIO
#error "SCENARIO must name a case"
#endif

// One more than the decimal number in `text`, which has at most 19 digits.
__attribute__((unused)) static void plus_one(const char *text, char *out) {
  unsigned long n = 0;
  for (const char *d = text; *d; d++) n = n * 10 + (unsigned long)(*d - '0');
  n++;
  char reversed[24];
  size_t count = 0;
  do {
    reversed[count++] = (char)('0' + n % 10);
    n /= 10;
  } while (n);
  for (size_t i = 0; i < count; i++) out[i] = reversed[count - 1 - i];
  out[count] = 0;
}

static void misbehave(__attribute__((unused)) const struct request *r) {
  __attribute__((unused)) char body[512], other[24];
  __attribute__((unused)) size_t at = 0;
#if SCENARIO == KIND
  // A storage write: a kind that a worker of this release may not send.
  put(body, &at, "{\"v\":1,\"kind\":\"storageWrite\",\"id\":\"");
  put(body, &at, r->id);
  put(body, &at, "\",\"generation\":\"");
  put(body, &at, r->generation);
  put(body, &at, "\",\"payload\":{\"origin\":\"https://127.0.0.1:8443\",\"storage\":\"local\",\"op\":\"clear\"}}");
  send_frame(body);
#elif SCENARIO == SEQUENCE
  // A streamed reply whose first chunk claims sequence 1.
  put(body, &at, "{\"v\":1,\"kind\":\"reply\",\"id\":\"");
  put(body, &at, r->id);
  put(body, &at, "\",\"generation\":\"");
  put(body, &at, r->generation);
  put(body, &at, "\",\"payload\":{\"ok\":true,\"streamed\":true,\"result\":{}}}");
  send_frame(body);
  at = 0;
  put(body, &at, "{\"v\":1,\"kind\":\"chunk\",\"id\":\"");
  put(body, &at, r->id);
  put(body, &at, "\",\"generation\":\"");
  put(body, &at, r->generation);
  put(body, &at, "\",\"payload\":{\"sequence\":\"1\",\"bytes\":\"AAAA\",\"eof\":true}}");
  send_frame(body);
#elif SCENARIO == ID
  // A reply to a request that the supervisor never sent.
  plus_one(r->id, other);
  put(body, &at, "{\"v\":1,\"kind\":\"reply\",\"id\":\"");
  put(body, &at, other);
  put(body, &at, "\",\"generation\":\"");
  put(body, &at, r->generation);
  put(body, &at, "\",\"payload\":{\"ok\":true,\"streamed\":false,\"result\":{}}}");
  send_frame(body);
#elif SCENARIO == LENGTH
  // A header that announces 16 MiB + 1 bytes.
  static const char header[4] = {1, 0, 0, 1};
  write_all(header, 4);
#elif SCENARIO == GENERATION
  // A well-formed reply from another generation.
  plus_one(r->generation, other);
  put(body, &at, "{\"v\":1,\"kind\":\"reply\",\"id\":\"");
  put(body, &at, r->id);
  put(body, &at, "\",\"generation\":\"");
  put(body, &at, other);
  put(body, &at, "\",\"payload\":{\"ok\":true,\"streamed\":false,\"result\":{\"width\":");
  put(body, &at, r->width);
  put(body, &at, ",\"height\":");
  put(body, &at, r->height);
  put(body, &at, "}}}");
  send_frame(body);
#else
#error "unknown SCENARIO"
#endif
}

void _start(void) {
  char body[4096];
  struct request r;
  if (!read_frame(body, sizeof body) || !parse_request(body, &r)) quit(2);
  reply_viewport(&r);
  if (!read_frame(body, sizeof body) || !parse_request(body, &r)) quit(2);
  misbehave(&r);
  wait_forever();
}
