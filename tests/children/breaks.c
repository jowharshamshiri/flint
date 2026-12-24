// The network helper and the codec helper that ship, each linked again with this file: they serve as those do until a test asks for a
// break (tests/page:ends_test).
//
// A response to a URL that has /break-malformed, /break-large or /break-again in it, or a picture that is 301, 302 or 303 pixels wide,
// breaks the internal protocol in place of its reply: by a frame that is none of the protocol's, by a header that announces more than a
// frame may have, or by a second reply to the same request.
//
// The network helper can hang as it starts. The trust roots that a test gives may have the line `driver=PORT`. The helper then connects to 127.0.0.1:PORT before it sends its
// first frame, the answer to them, and sends that once the driver has sent a byte.

#define _GNU_SOURCE
#include <arpa/inet.h>
#include <netinet/in.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#include "frames.h"

bool __real_base64_decode(const char *text, size_t n, unsigned char **out, size_t *length);
void __real_write_frame(const struct text *body);

// The driver's port until it was asked; 0 for none.
static int driver;

bool __wrap_base64_decode(const char *text, size_t n, unsigned char **out, size_t *length) {
  if (!__real_base64_decode(text, n, out, length)) return false;
  static const char key[] = "driver=";
  const char *found = *out == NULL ? NULL : memmem(*out, *length, key, sizeof key - 1);
  if (found != NULL) {
    const char *end = (const char *)*out + *length;
    for (const char *at = found + sizeof key - 1; at < end && *at >= '0' && *at <= '9' && driver < 65536; at++) {
      driver = driver * 10 + (*at - '0');
    }
  }
  return true;
}

static void ask_driver(void) {
  struct sockaddr_in address = {.sin_family = AF_INET, .sin_port = htons((uint16_t)driver), .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
  driver = 0;
  int fd = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
  char go;
  if (fd < 0 || connect(fd, (struct sockaddr *)&address, sizeof address) != 0 || recv(fd, &go, 1, 0) != 1) {
    quit(4, "the test's driver did not answer");
  }
  close(fd);
}

static bool has(const struct text *body, const char *part) { return memmem(body->bytes, body->length, part, strlen(part)) != NULL; }

void __wrap_write_frame(const struct text *body) {
  if (driver != 0) ask_driver();
  if (has(body, "/break-malformed") || has(body, "\"image\":{\"width\":301,")) {
    static char other[] = "{\"v\":1,\"kind\":\"reply\"}";
    __real_write_frame(&(struct text){.bytes = other, .length = sizeof other - 1});
    return;
  }
  if (has(body, "/break-large") || has(body, "\"image\":{\"width\":302,")) {
    // 16 MiB + 1 bytes.
    static const char header[4] = {1, 0, 0, 1};
    if (write(1, header, sizeof header) != sizeof header) _exit(1);
    return;
  }
  __real_write_frame(body);
  if (has(body, "/break-again") || has(body, "\"image\":{\"width\":303,")) __real_write_frame(body);
}
