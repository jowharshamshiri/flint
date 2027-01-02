// A supervisor that asks the launcher for what its arguments say: each is a control request's payload, sent in its turn with generation 1.
// It prints a line for each that the launcher answered, "done" or "refused", and ends with 0. A launcher that finds the protocol broken
// ends it before its line.
#include "supervisor.h"

__attribute__((used)) static void ask(long *stack) {
  long count = stack[0];
  char **arguments = (char **)(stack + 1);
  for (long i = 1; i < count && i < 10; i++) {
    static const char opening[] = "{\"v\":1,\"kind\":\"request\",\"id\":\"", between[] = "\",\"generation\":\"1\",\"payload\":";
    char body[1024], reply[1024];
    size_t size = 0;
    for (const char *at = opening; *at; at++) body[size++] = *at;
    body[size++] = (char)('0' + i);
    for (const char *at = between; *at; at++) body[size++] = *at;
    for (const char *at = arguments[i]; *at && size < sizeof body - 2; at++) body[size++] = *at;
    body[size++] = '}';
    body[size] = 0;
    frame_to(CONTROL_REQUESTS, body);
    if (!frame_from(CONTROL_REPLIES, reply, sizeof reply)) quit(5);
    say(holds(reply, "\"ok\":true") ? "done\n" : "refused\n");
  }
  quit(0);
}

__attribute__((naked)) void _start(void) {
  __asm__("mov %rsp, %rdi\n and $-16, %rsp\n call ask\n");
}
