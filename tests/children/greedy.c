// Takes memory as fast as the host gives it, a page at a time and without an end, which takes the session past its memory
// (docs/specification.md §11): as a worker, on the supervisor's second viewport command, its first having been answered as it
// should; with AS_SUPERVISOR, as a supervisor, at once. With TRAPS the worker ends then as a Rattle program does that is out of stack,
// at int3, and takes nothing.

#include "child.h"

enum { PAGE = 4096, PROT_READ_WRITE = 3, MAP_PRIVATE_ANONYMOUS = 0x22 };
#define BLOCK (64ul * 1024 * 1024)

void _start(void) {
#ifndef AS_SUPERVISOR
  char body[4096];
  struct request r;
  if (!read_frame(body, sizeof body) || !parse_request(body, &r)) quit(2);
  reply_viewport(&r);
  if (!read_frame(body, sizeof body) || !parse_request(body, &r)) quit(2);
#endif
#ifdef TRAPS
  __asm__ volatile("int3");
#endif
  for (;;) {
    long block = sys(SYS_MMAP, 0, (long)BLOCK, PROT_READ_WRITE, MAP_PRIVATE_ANONYMOUS, -1, 0);
    if (block < 0) quit(1);
    for (size_t at = 0; at < BLOCK; at += PAGE) ((volatile char *)block)[at] = 1;
  }
}
