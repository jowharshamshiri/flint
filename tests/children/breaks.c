// The network helper that ships, linked again with this file: it hangs as it starts when the test says so (tests/page:ends_test).
//
// The trust roots that a test gives may have the line `driver=PORT`. The helper then connects to 127.0.0.1:PORT before it sends its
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

void __wrap_write_frame(const struct text *body) {
  if (driver != 0) ask_driver();
  __real_write_frame(body);
}
