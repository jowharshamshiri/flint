// Takes memory as fast as the host gives it, a page at a time and without an end, which takes the session past its memory
// (docs/specification.md §11): as a worker, on the supervisor's second viewport command, its first having been answered as it
// should; with AS_SUPERVISOR, as a supervisor, at once. With TRAPS the worker ends then as a Rattle program does that is out of stack,
// at int3, and takes nothing. With THIN it takes as little for as much address space as it can: one page of every 2 MiB until it is
// refused more, each with a page table of its own, which no look at the memory in use sees (docs/interfaces.md, "The session's memory").

#include "child.h"

enum { PROT_READ_WRITE = 3, MAP_PRIVATE_ANONYMOUS = 0x22 };
#ifdef THIN
#define BLOCK (2ul * 1024 * 1024)
#define PAGE BLOCK
#else
#define BLOCK (64ul * 1024 * 1024)
#define PAGE 4096
#endif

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
