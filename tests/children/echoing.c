// A page's worker that gives back what it reads (tests/lifecycle:lines_test): what comes by its line for the network helper's answers it writes
// to its line for requests, and it leaves by itself at a `q`. At a capital letter it
// takes memory before it gives that back: 20 MiB for an A, 40 for a B, and so on. Before that it says on its output that it is there.

#include "child.h"

enum { REQUESTS = 3, REPLIES = 4 };

__attribute__((force_align_arg_pointer)) void _start(void) {
  enum { SYS_POLL = 7 };
  write_all("there", 5);
  for (;;) {
    struct {
      int fd;
      short events, revents;
    } entry = {REPLIES, 1, 0};
    sys(SYS_POLL, (long)&entry, 1, -1, 0, 0, 0);
    char some[64];
    long got = sys(SYS_READ, REPLIES, (long)some, sizeof some, 0, 0, 0);
    if (got > 0 && some[0] == 'q') quit(0);
    if (got > 0 && some[0] >= 'A' && some[0] <= 'Z') {
      long size = (some[0] - 'A' + 1) * 20L * 1024 * 1024, block = sys(SYS_MMAP, 0, size, 3, 0x22, -1, 0);
      if (block < 0) quit(1);
      for (long at = 0; at < size; at += 4096) ((volatile char *)block)[at] = 1;
    }
    if (got > 0) sys(SYS_WRITE, REQUESTS, (long)some, got, 0, 0, 0);
  }
}
