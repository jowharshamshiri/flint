// A supervisor that starts as many page workers as there can be, each of which gives back what it reads on its line (echoing.c), and looks at
// whose words come where (tests/lifecycle:lines_test). It prints what it sees, a line each, and exits 0 if all of it is as it has to be.

#include "supervisor.h"

enum { FIRST_LINE = 7, LINES = 5, SETS = 4, SYS_CLOSE = 3 };

static int failures = 0;

static void check(int good, const char *what) {
  say(good ? "ok   " : "FAIL ");
  say(what);
  say("\n");
  failures += !good;
}

static char answer[1024];

// Asks the launcher for `op` of the generation, a digit: whether it did that; its answer stays in `answer`.
static int asks(char generation, const char *op) {
  static long count = 0;
  char request[256], number[24];
  size_t at = 0;
  long rest = ++count;
  size_t digits = 0;
  char reversed[24];
  do {
    reversed[digits++] = (char)('0' + rest % 10);
    rest /= 10;
  } while (rest);
  for (size_t i = 0; i < digits; i++) number[i] = reversed[digits - 1 - i];
  number[digits] = 0;
  put(request, &at, "{\"v\":1,\"kind\":\"request\",\"id\":\"");
  put(request, &at, number);
  put(request, &at, "\",\"generation\":\"");
  request[at++] = generation;
  request[at] = 0;
  put(request, &at, "\",\"payload\":{\"op\":\"");
  put(request, &at, op);
  put(request, &at, "}}");
  frame_to(CONTROL_REQUESTS, request);
  if (!frame_from(CONTROL_REPLIES, answer, sizeof answer)) quit(5);
  return holds(answer, "\"ok\":true");
}

// Starts a worker for a page: the number of its lines once it is there, -1 if the launcher refuses or says none.
static int starts_for(char page, char generation) {
  char op[] = "spawn\",\"role\":\"worker\",\"page\":0";
  op[sizeof op - 2] = page;
  if (!asks(generation, op)) return -1;
  char set[8], name[] = "w1.out", output[8] = {0};
  if (!digits_after(answer, "\"lines\":", set, sizeof set) || set[1] != 0) return -1;
  name[1] = generation;
  long from = sys(SYS_OPENAT, PRIVATE_FOLDER, (long)name, O_RDONLY | O_NONBLOCK | O_CLOEXEC, 0, 0, 0);
  if (from < 0 || !read_all((int)from, output, 5) || !holds(output, "there")) return -1;
  sys(SYS_CLOSE, from, 0, 0, 0, 0, 0);
  return set[0] - '0';
}

static int starts(char generation) { return starts_for('0', generation); }

static int ends(char generation) { return asks(generation, "terminate\""); }

// Has the launcher end a generation, and hears that it had ended it before for the session's memory.
static int was_over(char generation) { return ends(generation) && holds(answer, "\"ended\":\"memory\""); }

static int line_of(int set, int line) { return FIRST_LINE + LINES * set + line; }

// What is to be read of a set's requests within `wait` milliseconds: one byte, or 0 for nothing.
static char hears(int set, long wait) {
  struct {
    int fd;
    short events, revents;
  } entry = {line_of(set, 0), 1, 0};
  char got = 0;
  if (sys(SYS_POLL, (long)&entry, 1, wait, 0, 0, 0) <= 0) return 0;
  return sys(SYS_READ, entry.fd, (long)&got, 1, 0, 0, 0) == 1 ? got : 0;
}

// How many bytes a line of the set has room for that its worker never reads, the codec helper's answers: the launcher gives all lines of a set the
// same. It is full then.
static long room(int set) {
  static char block[4096];
  long room = 0, put;
  while (room < 1 << 24 && (put = sys(SYS_WRITE, line_of(set, 3), (long)block, sizeof block, 0, 0, 0)) > 0) room += put;
  return room;
}

static void tells(int set, char word) { write_to(line_of(set, 1), &word, 1); }

__attribute__((force_align_arg_pointer)) void _start(void) {
  int sets[SETS], apart = 1, own = 1;
  for (int i = 0; i < SETS; i++) {
    sets[i] = starts((char)('1' + i));
    if (sets[i] < 0 || sets[i] >= SETS) {
      check(0, "a worker has a set of lines");
      quit(1);
    }
    for (int j = 0; j < i; j++) apart = apart && sets[i] != sets[j];
  }
  check(apart, "four workers have four sets");
  check(starts('5') < 0, "there is no fifth");
  for (int i = 0; i < SETS; i++) tells(sets[i], (char)('a' + i));
  for (int i = 0; i < SETS; i++) own = own && hears(sets[i], 2000) == 'a' + i;
  check(own, "each has its own words back, and nobody else's");
  for (int i = 0; i < SETS; i++) own = own && hears(sets[i], 50) == 0;
  check(own, "once");
  // One read of the supervisor's takes all that a page's line holds (child.rt, LINE_BYTES): what was written there before an answer is heard before it.
  check(room(sets[0]) == 65536, "a page's line holds what one read takes");

  // Each has the file of languages opened for it alone: where one is in it, no other can tell.
  tells(sets[0], 'm');
  int moved = hears(sets[0], 2000) == 'm';
  for (int i = 0; i < SETS; i++) {
    tells(sets[i], 'w');
    moved = moved && hears(sets[i], 2000) == (i == 0 ? '!' : '0');
  }
  check(moved, "one that moves in the file of languages moves no other");

  // What a worker wrote, and what was written to it, is for no other: it is ended with both on its lines.
  tells(sets[1], 'x');
  struct {
    int fd;
    short events, revents;
  } wrote = {line_of(sets[1], 0), 1, 0};
  sys(SYS_POLL, (long)&wrote, 1, 2000, 0, 0, 0);
  check((wrote.revents & 1) != 0, "a worker wrote something that nobody read");
  // It leaves by itself: the supervisor may still write to its lines, and so they are nobody else's until it has the worker ended.
  tells(sets[1], 'q');
  struct {
    long seconds, nanos;
  } while_it_leaves = {0, 300000000};
  sys(SYS_NANOSLEEP, (long)&while_it_leaves, 0, 0, 0, 0, 0);
  check(starts('6') < 0, "and left, and its lines are not another's yet");
  check(ends('2'), "the supervisor has it ended");
  for (int i = 0; i < 3; i++) tells(sets[1], 'y');
  check(starts('7') == sets[1], "the next one has the set that is free");
  check(hears(sets[1], 300) == 0, "and finds nothing on its lines of the one before");
  tells(sets[1], 'z');
  check(hears(sets[1], 2000) == 'z', "but what is for it");
  tells(sets[0], 'p');
  check(hears(sets[0], 2000) == 'p' && hears(sets[1], 50) == 0, "and the others go on as they were");
  check(ends('1') && ends('3') && starts('8') == (sets[0] < sets[2] ? sets[0] : sets[2]), "of two that are free it is the first");
  tells(sets[0], 'w');
  check(hears(sets[0], 2000) == '0', "and the next is at the start of the file of languages, wherever the one before was");

  // The session's memory, 480 MiB: page 0 is its own, and the pages 3 and 9 were opened.
  check(ends('4') && ends('7') && ends('8'), "all are ended");
  int own_page = starts_for('0', '1'), third = starts_for('3', '2'), ninth = starts_for('9', '3');
  check(own_page >= 0 && third >= 0 && ninth >= 0 && asks('5', "spawn\",\"role\":\"codec\",\"page\":9"), "three pages, one of them with a codec helper");
  tells(own_page, 'I');
  tells(third, 'G');
  tells(ninth, 'E');
  check(hears(own_page, 20000) == 'I' && hears(third, 20000) == 'G' && hears(ninth, 20000) == 'E', "have 180, 140 and 100 MiB, which is within it");
  tells(own_page, 'D');
  check(hears(own_page, 20000) == 'D', "page 0 takes 80 more, and goes on");
  check(was_over('2'), "since the larger of the two others was ended for it");
  tells(ninth, 'B');
  check(hears(ninth, 20000) == 'B', "and the smaller goes on, and has 140");
  tells(own_page, 'E');
  check(hears(own_page, 20000) == 'E', "page 0 takes 100 more, and goes on");
  check(was_over('3') && was_over('5'), "since that one was ended for it, with its codec helper");
  tells(own_page, 'G');
  check(hears(own_page, 5000) == 0 && was_over('1'), "and page 0 ends where there is no other");
  check(starts_for('0', '6') >= 0, "the session goes on");
  quit(failures > 0);
}
