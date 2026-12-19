// A supervisor that is slow to attach: it asks the launcher for a worker, waits half a second before it opens the
// worker's FIFOs (as a supervisor on a loaded host may), then sends the worker a viewport command and waits for
// its answer. A worker must wait for its supervisor, not see the end of its input because no one writes to it yet.
// It prints {"lateAttach":"answered"} and exits 0 if the worker answers, or {"lateAttach":"ended"} and exits 1.
#include "child.h"

enum { SYS_POLL = 7, SYS_NANOSLEEP = 35 };
enum { CONTROL_REPLIES = 3, CONTROL_REQUESTS = 4, PRIVATE_FOLDER = 5 };
enum { O_RDONLY = 0, O_WRONLY = 1, O_NONBLOCK = 0x800, O_CLOEXEC = 0x80000 };

static void write_to(int fd, const char *buffer, size_t size) {
  size_t done = 0;
  while (done < size) {
    long put = sys(SYS_WRITE, fd, (long)(buffer + done), (long)(size - done), 0, 0, 0);
    if (put <= 0) quit(3);
    done += (size_t)put;
  }
}

static void frame_to(int fd, const char *body) {
  size_t length = length_of(body);
  unsigned char header[4] = {(unsigned char)(length >> 24), (unsigned char)(length >> 16),
                             (unsigned char)(length >> 8), (unsigned char)length};
  write_to(fd, (const char *)header, 4);
  write_to(fd, body, length);
}

// Waits until `fd` can be read, then reads into `buffer`; the count, 0 at the end of input.
static long read_from(int fd, char *buffer, size_t size) {
  struct {
    int fd;
    short events, revents;
  } entry = {fd, 1, 0};
  for (;;) {
    long ready = sys(SYS_POLL, (long)&entry, 1, 5000, 0, 0, 0);
    if (ready == -4) continue;
    if (ready <= 0) quit(4);
    long got = sys(SYS_READ, fd, (long)buffer, (long)size, 0, 0, 0);
    if (got == -11 || got == -4) continue;
    return got;
  }
}

// Reads exactly `size` bytes from `fd`, waiting as needed; 0 if its input ends first.
static int read_all(int fd, char *buffer, size_t size) {
  size_t done = 0;
  while (done < size) {
    long got = read_from(fd, buffer + done, size - done);
    if (got <= 0) return 0;
    done += (size_t)got;
  }
  return 1;
}

// Reads one frame's body from `fd` into `body`, ended with a zero; 0 if its input ends first.
static int frame_from(int fd, char *body, size_t size) {
  unsigned char header[4];
  if (!read_all(fd, (char *)header, 4)) return 0;
  size_t length = (size_t)header[0] << 24 | (size_t)header[1] << 16 | (size_t)header[2] << 8 | header[3];
  if (length == 0 || length >= size) quit(6);
  if (!read_all(fd, body, length)) return 0;
  body[length] = 0;
  return 1;
}

// Whether `text` holds `part`.
static int holds(const char *text, const char *part) {
  for (const char *at = text; *at; at++) {
    size_t i = 0;
    while (part[i] && at[i] == part[i]) i++;
    if (!part[i]) return 1;
  }
  return 0;
}

// Sends a launcher control request and checks that its reply succeeded.
static void control(const char *request) {
  char reply[1024];
  frame_to(CONTROL_REQUESTS, request);
  if (!frame_from(CONTROL_REPLIES, reply, sizeof reply)) quit(5);
  if (!holds(reply, "\"ok\":true")) quit(5);
}

static void say(const char *line) {
  sys(SYS_WRITE, 1, (long)line, (long)length_of(line), 0, 0, 0);
}

__attribute__((force_align_arg_pointer)) void _start(void) {
  control("{\"v\":1,\"kind\":\"request\",\"id\":\"1\",\"generation\":\"1\",\"payload\":{\"op\":\"spawn\",\"role\":\"worker\"}}");
  struct {
    long seconds, nanos;
  } half = {0, 500000000};
  sys(SYS_NANOSLEEP, (long)&half, 0, 0, 0, 0, 0);
  long output = sys(SYS_OPENAT, PRIVATE_FOLDER, (long)"w1.out", O_RDONLY | O_NONBLOCK | O_CLOEXEC, 0, 0, 0);
  long input = sys(SYS_OPENAT, PRIVATE_FOLDER, (long)"w1.in", O_WRONLY | O_NONBLOCK | O_CLOEXEC, 0, 0, 0);
  if (output < 0 || input < 0) {
    say("{\"lateAttach\":\"ended\"}\n");
    quit(1);
  }
  control("{\"v\":1,\"kind\":\"request\",\"id\":\"2\",\"generation\":\"1\",\"payload\":{\"op\":\"attached\"}}");
  frame_to((int)input, "{\"v\":1,\"kind\":\"request\",\"id\":\"1\",\"generation\":\"1\",\"payload\":{\"command\":{\"method\":\"viewport\",\"params\":{\"width\":800,\"height\":600}}}}");
  char reply[4096];
  int got = frame_from((int)output, reply, sizeof reply);
  if (!got) {
    say("{\"lateAttach\":\"ended\"}\n");
    quit(1);
  }
  say("{\"lateAttach\":\"answered\"}\n");
  quit(0);
}
