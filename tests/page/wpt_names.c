// The names of WPT's test server, for a network helper of the page gate's own (tests/page/wpt_test.py): linked into it with
// --wrap=getaddrinfo and --wrap=connect, so that crates/flint/native/network/network.c, the supervisor and its policy are what Flint ships.
//
// web-platform.test, not-web-platform.test and the names under them have the address STANDIN, which is public, as the supervisor
// requires of a name; those that WPT keeps for tests of failure, and every other, have none. A connection to STANDIN goes to
// loopback, where the test server is, and one to any other address is refused: nothing leaves the host.

#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <netdb.h>
#include <netinet/in.h>
#include <stdbool.h>
#include <string.h>
#include <sys/socket.h>

#define STANDIN "25.0.0.1"
#define STANDIN_BITS 0x19000001u

int __real_getaddrinfo(const char *node, const char *service, const struct addrinfo *hints, struct addrinfo **found);
int __real_connect(int descriptor, const struct sockaddr *address, socklen_t length);

static bool is_under(const char *name, const char *domain) {
  size_t length = strlen(name), own = strlen(domain);
  return length >= own && strcmp(name + length - own, domain) == 0 && (length == own || name[length - own - 1] == '.');
}

int __wrap_getaddrinfo(const char *node, const char *service, const struct addrinfo *hints, struct addrinfo **found) {
  struct in6_addr raw;
  if (node == NULL || inet_pton(AF_INET, node, &raw) == 1 || inet_pton(AF_INET6, node, &raw) == 1) {
    return __real_getaddrinfo(node, service, hints, found);
  }
  if (is_under(node, "web-platform.test") || is_under(node, "not-web-platform.test")) {
    if (strncmp(node, "nonexistent.", 12) != 0) {
      struct addrinfo numeric = {.ai_family = AF_INET, .ai_socktype = SOCK_STREAM, .ai_flags = AI_NUMERICHOST};
      return __real_getaddrinfo(STANDIN, service, &numeric, found);
    }
  }
  return EAI_NONAME;
}

int __wrap_connect(int descriptor, const struct sockaddr *address, socklen_t length) {
  if (address->sa_family == AF_INET && length >= sizeof(struct sockaddr_in)) {
    struct sockaddr_in to = *(const struct sockaddr_in *)address;
    if (to.sin_addr.s_addr == htonl(STANDIN_BITS)) {
      to.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
      return __real_connect(descriptor, (const struct sockaddr *)&to, sizeof to);
    }
  }
  errno = ECONNREFUSED;
  return -1;
}
