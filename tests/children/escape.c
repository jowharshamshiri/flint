// A worker that tries to leave its sandbox when the supervisor's first viewport command arrives (§12 S01): a
// network socket, a Unix socket, process creation, execution, opening the host's files (its root, /etc/passwd,
// the home folders), executable memory and being let to leave a core dump. If every attempt is refused it answers the command as a worker should,
// so the session starts; if any succeeds it refuses the command, naming the first, and the session cannot start.
// Run outside the sandbox, it names what it could do.

#include "child.h"

static const char *attempt(void) {
  if (sys(SYS_SOCKET, 2, 1, 0, 0, 0, 0) >= 0) return "a network socket";
  if (sys(SYS_SOCKET, 1, 1, 0, 0, 0, 0) >= 0) return "a Unix socket";
  static const char *const files[] = {"/", "/etc/passwd", "/root", "/home", "/proc/self/mem", 0};
  for (int i = 0; files[i]; i++) {
    if (sys(SYS_OPENAT, -100, (long)files[i], 0, 0, 0, 0) >= 0) return "opening a host file";
  }
  static char *const no_arguments[] = {"sh", 0};
  if (sys(SYS_EXECVE, (long)"/bin/sh", (long)no_arguments, 0, 0, 0, 0) >= 0) return "executing a program";
  long mapped = sys(SYS_MMAP, 0, 4096, 7, 0x22, -1, 0);
  if (mapped >= 0 || mapped < -4095) return "writable and executable memory";
  if (sys(SYS_PRCTL, 4, 1, 0, 0, 0, 0) >= 0) return "being let to leave a core dump";  // PR_SET_DUMPABLE
  long forked = sys(SYS_FORK, 0, 0, 0, 0, 0, 0);
  if (forked == 0) quit(0);
  if (forked > 0) return "creating a process";
  return 0;
}

void _start(void) {
  char body[4096];
  struct request r;
  if (!read_frame(body, sizeof body) || !parse_request(body, &r)) quit(2);
  const char *escaped = attempt();
  if (escaped == 0) {
    reply_viewport(&r);
  } else {
    char reply[512];
    size_t at = 0;
    put(reply, &at, "{\"v\":1,\"kind\":\"reply\",\"id\":\"");
    put(reply, &at, r.id);
    put(reply, &at, "\",\"generation\":\"");
    put(reply, &at, r.generation);
    put(reply, &at, "\",\"payload\":{\"ok\":false,\"error\":{\"code\":\"INTERNAL\",\"message\":\"escaped: ");
    put(reply, &at, escaped);
    put(reply, &at, "\"}}}");
    send_frame(reply);
  }
  wait_forever();
}
