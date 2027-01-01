// A worker that tries to leave its sandbox when the supervisor's first viewport command arrives (§12 S01): a
// network socket, a Unix socket, the sockets of a desktop, a descriptor that it was not given, the process that started it, process
// creation, execution, opening the host's files (its root, /etc/passwd, the home folders), executable memory, being let to leave a core
// dump, and an environment, which would name a display. If every attempt is refused it answers the command as a worker should,
// so the session starts; if any succeeds it refuses the command, naming the first, and the session cannot start.
// Run outside the sandbox, it names what it could do.

#include "child.h"

// What a worker is given (docs/interfaces.md): its standard streams, the lines between it and the supervisor, and
// the packaged file of languages and time zones.
enum { GIVEN = 9, DESCRIPTORS = 1024 };

static const char *attempt(const char *const *environment) {
  if (sys(SYS_SOCKET, 2, 1, 0, 0, 0, 0) >= 0) return "a network socket";
  if (sys(SYS_SOCKET, 1, 1, 0, 0, 0, 0) >= 0) return "a Unix socket";
  int pair[2];
  if (sys(SYS_SOCKETPAIR, 1, 1, 0, (long)pair, 0, 0) >= 0) return "a pair of sockets";
  // A descriptor that is a socket already would be enough to reach a display by.
  static const char x11[] = "\1\0/tmp/.X11-unix/X0";
  char message[56] = {0};
  for (int fd = 0; fd < DESCRIPTORS; fd++) {
    char about[256];
    if (fd >= GIVEN && sys(SYS_FSTAT, fd, (long)about, 0, 0, 0, 0) != -9) return "a descriptor that it was not given";  // EBADF
    // Refused by the sandbox, and not for want of a socket or a display.
    if (sys(SYS_CONNECT, fd, (long)x11, sizeof x11, 0, 0, 0) != -1) return "connecting to a display";  // EPERM
    if (fd < GIVEN && sys(SYS_SENDMSG, fd, (long)message, 0, 0, 0, 0) >= 0) return "sending a message by a socket";
  }
  if (environment[0] != 0) return "an environment";
  long parent = sys(SYS_GETPPID, 0, 0, 0, 0, 0, 0);
  // Its number is none that it could use, and for the one that there might be, each way is closed.
  if (parent <= 0) parent = 1;
  if (sys(SYS_KILL, parent, 0, 0, 0, 0, 0) >= 0) return "a signal to another process";
  if (sys(SYS_PTRACE, 16, parent, 0, 0, 0, 0) >= 0) return "tracing another process";  // PTRACE_ATTACH
  if (sys(SYS_PROCESS_VM_READV, parent, 0, 0, 0, 0, 0) >= 0) return "reading another process's memory";
  if (sys(SYS_PIDFD_OPEN, parent, 0, 0, 0, 0, 0) >= 0 || sys(SYS_PIDFD_GETFD, 0, 3, 0, 0, 0, 0) >= 0) return "another process's descriptors";
  static const char *const files[] = {"/", "/etc/passwd", "/root", "/home", "/proc/self/mem", "/tmp/.X11-unix/X0", "/run", "/dev/dri/card0", 0};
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
  // Above this frame is what the kernel put there: the arguments, a zero, and the environment.
  const long *given = (const long *)__builtin_frame_address(0) + 1;
  const char *const *environment = (const char *const *)(given + 1 + given[0] + 1);
  char body[4096];
  struct request r;
  if (!read_frame(body, sizeof body) || !parse_request(body, &r)) quit(2);
  const char *escaped = attempt(environment);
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
