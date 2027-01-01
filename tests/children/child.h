// Freestanding helpers for the test children that take a worker's place under the launcher. They make raw system
// calls and nothing else, since the worker's seccomp filter kills a C library's own start-up calls.

#ifndef FLINT_TEST_CHILD_H
#define FLINT_TEST_CHILD_H

typedef unsigned long size_t;
typedef long ssize_t;

static long sys(long n, long a, long b, long c, long d, long e, long f) {
  long result;
  register long r10 __asm__("r10") = d;
  register long r8 __asm__("r8") = e;
  register long r9 __asm__("r9") = f;
  __asm__ volatile("syscall"
                   : "=a"(result)
                   : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9)
                   : "rcx", "r11", "memory");
  return result;
}

enum { SYS_READ = 0, SYS_WRITE = 1, SYS_FSTAT = 5, SYS_MMAP = 9, SYS_SOCKET = 41, SYS_CONNECT = 42, SYS_SENDMSG = 46,
       SYS_SOCKETPAIR = 53, SYS_FORK = 57, SYS_EXECVE = 59, SYS_KILL = 62, SYS_PTRACE = 101, SYS_GETPPID = 110, SYS_PRCTL = 157, SYS_EXIT_GROUP = 231,
       SYS_OPENAT = 257, SYS_PROCESS_VM_READV = 310, SYS_PIDFD_OPEN = 434, SYS_PIDFD_GETFD = 438 };

static void quit(int status) {
  sys(SYS_EXIT_GROUP, status, 0, 0, 0, 0, 0);
  for (;;) {
  }
}

static size_t length_of(const char *s) {
  size_t n = 0;
  while (s[n]) n++;
  return n;
}

static int read_exactly(char *buffer, size_t size) {
  size_t done = 0;
  while (done < size) {
    long got = sys(SYS_READ, 0, (long)(buffer + done), (long)(size - done), 0, 0, 0);
    if (got <= 0) return 0;
    done += (size_t)got;
  }
  return 1;
}

static void write_all(const char *buffer, size_t size) {
  size_t done = 0;
  while (done < size) {
    long put = sys(SYS_WRITE, 1, (long)(buffer + done), (long)(size - done), 0, 0, 0);
    if (put <= 0) quit(1);
    done += (size_t)put;
  }
}

// Reads one frame's body into `body` (at most `size` - 1 bytes) and ends it with a zero; 0 at the end of input.
static int read_frame(char *body, size_t size) {
  unsigned char header[4];
  if (!read_exactly((char *)header, 4)) return 0;
  size_t length = (size_t)header[0] << 24 | (size_t)header[1] << 16 | (size_t)header[2] << 8 | header[3];
  if (length == 0 || length >= size) quit(2);
  if (!read_exactly(body, length)) quit(2);
  body[length] = 0;
  return 1;
}

static void send_frame(const char *body) {
  size_t length = length_of(body);
  unsigned char header[4] = {(unsigned char)(length >> 24), (unsigned char)(length >> 16),
                             (unsigned char)(length >> 8), (unsigned char)length};
  write_all((const char *)header, 4);
  write_all(body, length);
}

// Copies the digits that follow `key` in `text` into `out`; 0 if there are none.
static int digits_after(const char *text, const char *key, char *out, size_t size) {
  size_t key_length = length_of(key);
  for (const char *at = text; *at; at++) {
    size_t i = 0;
    while (i < key_length && at[i] == key[i]) i++;
    if (i == key_length) {
      const char *d = at + key_length;
      size_t n = 0;
      while (d[n] >= '0' && d[n] <= '9' && n + 1 < size) {
        out[n] = d[n];
        n++;
      }
      out[n] = 0;
      return n > 0;
    }
  }
  return 0;
}

// Appends `s` to `out` at *at.
static void put(char *out, size_t *at, const char *s) {
  while (*s) out[(*at)++] = *s++;
  out[*at] = 0;
}

// A request's id, generation, and viewport width and height.
struct request {
  char id[24], generation[24], width[8], height[8];
};

static int parse_request(const char *body, struct request *r) {
  return digits_after(body, "\"id\":\"", r->id, sizeof r->id) &&
         digits_after(body, "\"generation\":\"", r->generation, sizeof r->generation) &&
         digits_after(body, "\"width\":", r->width, sizeof r->width) &&
         digits_after(body, "\"height\":", r->height, sizeof r->height);
}

// The reply that a well-behaved worker sends to a viewport command.
static void reply_viewport(const struct request *r) {
  char body[512];
  size_t at = 0;
  put(body, &at, "{\"v\":1,\"kind\":\"reply\",\"id\":\"");
  put(body, &at, r->id);
  put(body, &at, "\",\"generation\":\"");
  put(body, &at, r->generation);
  put(body, &at, "\",\"payload\":{\"ok\":true,\"streamed\":false,\"result\":{\"width\":");
  put(body, &at, r->width);
  put(body, &at, ",\"height\":");
  put(body, &at, r->height);
  put(body, &at, "}}}");
  send_frame(body);
}

// Waits until it is killed, or its input ends: by reading, since a worker's sandbox lets it do no more than a worker needs, and ends it at any
// other call.
static void wait_forever(void) {
  char rest[512];
  while (sys(SYS_READ, 0, (long)rest, sizeof rest, 0, 0, 0) > 0) {
  }
  quit(0);
}

#endif
