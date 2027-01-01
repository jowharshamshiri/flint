// A supervisor that is slow to attach: it asks the launcher for a worker, waits half a second before it opens the
// worker's FIFOs (as a supervisor on a loaded host may), then sends the worker a viewport command and waits for
// its answer. A worker must wait for its supervisor, not see the end of its input because no one writes to it yet.
// It prints {"lateAttach":"answered"} and exits 0 if the worker answers, or {"lateAttach":"ended"} and exits 1.
#include "supervisor.h"

__attribute__((force_align_arg_pointer)) void _start(void) {
  control("{\"v\":1,\"kind\":\"request\",\"id\":\"1\",\"generation\":\"1\",\"payload\":{\"op\":\"spawn\",\"role\":\"worker\",\"page\":0}}");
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
