// The compatibility probes' launcher: it starts one proved Rattle program as an isolated child, which Rattle cannot
// do itself (docs/trust-register.md, "The probe launcher"), so that tests/probes/isolated_child can confirm its
// isolation from inside.
//
//   probe_launcher PROGRAM [ARGUMENT...]
//
// The child gets new user, PID, network, mount, IPC, UTS and cgroup namespaces; no_new_privs; resource limits; no
// descriptors but 0, 1 and 2; and a seccomp filter that allows only the system calls of the allowlist below, answers
// the network and process calls of the denylist with EPERM, and kills the process for any other. The launcher passes
// its own standard input and output to the child, so the caller's pipes are the child's framed channel, and it ends
// the child if it dies itself. It exits with the child's status, or 128 and the signal's number.
//
// It fails closed (§12 S01): if any mechanism is unavailable, it says which on standard error and exits 3 without
// running the program. Invalid arguments exit 2.

#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <fcntl.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/sched.h>
#include <linux/seccomp.h>
#include <sched.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

// The descriptor that holds the program while the launcher executes it. It is close-on-exec, so the program never
// has it, and the filter allows execveat only on it.
#define PROGRAM_FD 1000

static void failed(const char *what) {
  fprintf(stderr, "{\"error\":\"STARTUP\",\"message\":\"launcher: %s: %s\"}\n", what, strerror(errno));
  _exit(3);
}

static void write_file(const char *path, const char *text) {
  int fd = open(path, O_WRONLY | O_CLOEXEC);
  if (fd < 0) failed(path);
  size_t length = strlen(text);
  if (write(fd, text, length) != (ssize_t)length) failed(path);
  if (close(fd) != 0) failed(path);
}

// The system calls that a proved program may make: those that Rattle's runtime and std make for the probes'
// operations (memory, threads, signals, descriptors, time, entropy, resource accounting). sysinfo, getrlimit and
// sched_yield are the calls that Rattle's model of Linux reserves for the runtime (logic/linux/calls, left_out);
// the runtime reads sysinfo as a program starts.
static const int allowed[] = {
    SYS_read, SYS_write, SYS_readv, SYS_writev, SYS_pread64, SYS_pwrite64, SYS_close, SYS_fstat, SYS_lseek,
    SYS_mmap, SYS_munmap, SYS_mprotect, SYS_madvise, SYS_brk, SYS_futex, SYS_rt_sigaction, SYS_rt_sigprocmask,
    SYS_rt_sigreturn, SYS_sigaltstack, SYS_set_tid_address, SYS_set_robust_list, SYS_rseq, SYS_arch_prctl,
    SYS_getpid, SYS_gettid, SYS_getuid, SYS_geteuid, SYS_getgid, SYS_getegid, SYS_prctl, SYS_clock_gettime,
    SYS_clock_getres, SYS_clock_nanosleep, SYS_nanosleep, SYS_getrandom, SYS_getrusage, SYS_prlimit64,
    SYS_sched_getaffinity, SYS_sched_yield, SYS_sysinfo, SYS_getrlimit, SYS_exit, SYS_exit_group, SYS_tgkill,
};

// Calls that the child must not make, answered with EPERM so that a program sees the refusal.
static const int refused[] = {
    SYS_socket, SYS_socketpair, SYS_connect, SYS_bind, SYS_listen, SYS_accept, SYS_accept4, SYS_sendto,
    SYS_recvfrom, SYS_open, SYS_openat, SYS_openat2, SYS_execve, SYS_fork, SYS_vfork, SYS_clone, SYS_clone3,
    SYS_ptrace, SYS_kill, SYS_unshare, SYS_setns, SYS_mount, SYS_seccomp,
};

#define COUNT(list) (sizeof(list) / sizeof((list)[0]))

static void install_filter(void) {
  struct sock_filter program[16 + 2 * (COUNT(allowed) + COUNT(refused))];
  size_t n = 0;
#define STEP(code, k) program[n++] = (struct sock_filter)BPF_STMT(code, k)
#define JUMP(code, k, yes, no) program[n++] = (struct sock_filter)BPF_JUMP(code, k, yes, no)
  // Only x86-64's own calls: another architecture's numbers, or x32's, kill the process.
  STEP(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, arch));
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, AUDIT_ARCH_X86_64, 1, 0);
  STEP(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS);
  STEP(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr));
  JUMP(BPF_JMP | BPF_JGE | BPF_K, 0x40000000, 0, 1);
  STEP(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS);
  // The launcher's own execveat of the program, on PROGRAM_FD with an empty path. Another call goes on to the lists.
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_execveat, 0, 6);
  STEP(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, args[0]));
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, PROGRAM_FD, 0, 2);
  STEP(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, args[4]));
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, AT_EMPTY_PATH, 1, 0);
  STEP(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS);
  STEP(BPF_RET | BPF_K, SECCOMP_RET_ALLOW);
  STEP(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr));
  for (size_t i = 0; i < COUNT(allowed); i++) {
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, (unsigned)allowed[i], 0, 1);
    STEP(BPF_RET | BPF_K, SECCOMP_RET_ALLOW);
  }
  for (size_t i = 0; i < COUNT(refused); i++) {
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, (unsigned)refused[i], 0, 1);
    STEP(BPF_RET | BPF_K, SECCOMP_RET_ERRNO | EPERM);
  }
  STEP(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS);
#undef STEP
#undef JUMP
  struct sock_fprog filter = {.len = (unsigned short)n, .filter = program};
  if (syscall(SYS_seccomp, SECCOMP_SET_MODE_FILTER, SECCOMP_FILTER_FLAG_TSYNC, &filter) != 0) failed("seccomp");
}

static void limit(int resource, rlim_t value, const char *name) {
  struct rlimit it = {.rlim_cur = value, .rlim_max = value};
  if (setrlimit(resource, &it) != 0) failed(name);
}

// Runs in the child, in its new namespaces, as PID 1 of its PID namespace.
static void become_isolated(uid_t uid, gid_t gid, int program, int alive, char **argv) {
  char map[64];
  // The child is root in its user namespace, mapped to the caller's own user, and has no other identity.
  write_file("/proc/self/setgroups", "deny");
  snprintf(map, sizeof map, "0 %u 1\n", (unsigned)uid);
  write_file("/proc/self/uid_map", map);
  snprintf(map, sizeof map, "0 %u 1\n", (unsigned)gid);
  write_file("/proc/self/gid_map", map);
  // Nothing it mounts reaches the caller's mount namespace.
  if (mount(NULL, "/", NULL, MS_REC | MS_PRIVATE, NULL) != 0) failed("making mounts private");
  if (prctl(PR_SET_PDEATHSIG, SIGKILL) != 0) failed("PR_SET_PDEATHSIG");
  // If the launcher died before that, its end of the pipe is closed, and the child must not run.
  struct pollfd parent = {.fd = alive, .events = POLLIN};
  if (poll(&parent, 1, 0) != 0) {
    errno = ESRCH;
    failed("the launcher ended before its child started");
  }
  if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0) failed("PR_SET_NO_NEW_PRIVS");
  if (prctl(PR_SET_DUMPABLE, 0) != 0) failed("PR_SET_DUMPABLE");
  if (dup2(program, PROGRAM_FD) != PROGRAM_FD) failed("placing the program's descriptor");
  if (fcntl(PROGRAM_FD, F_SETFD, FD_CLOEXEC) != 0) failed("closing the program's descriptor on exec");
  if (syscall(SYS_close_range, 3, PROGRAM_FD - 1, 0) != 0) failed("closing inherited descriptors");
  if (syscall(SYS_close_range, PROGRAM_FD + 1, ~0U, 0) != 0) failed("closing inherited descriptors");
  limit(RLIMIT_CORE, 0, "RLIMIT_CORE");
  limit(RLIMIT_NOFILE, 64, "RLIMIT_NOFILE");
  limit(RLIMIT_AS, (rlim_t)1 << 30, "RLIMIT_AS");
  limit(RLIMIT_FSIZE, 0, "RLIMIT_FSIZE");
  install_filter();
  static char *const no_environment[] = {NULL};
  syscall(SYS_execveat, PROGRAM_FD, "", argv, no_environment, AT_EMPTY_PATH);
  failed("executing the program");
}

int main(int argc, char **argv) {
  if (argc < 2) {
    fprintf(stderr, "{\"error\":\"INVALID_ARGUMENTS\",\"message\":\"usage: launcher PROGRAM [ARGUMENT...]\"}\n");
    return 2;
  }
  int program = open(argv[1], O_RDONLY | O_CLOEXEC);
  if (program < 0) {
    fprintf(stderr, "{\"error\":\"INVALID_ARGUMENTS\",\"message\":\"launcher: %s: %s\"}\n", argv[1], strerror(errno));
    return 2;
  }
  // The child watches the read end: it sees the launcher's end close if the launcher dies.
  int alive[2];
  if (pipe2(alive, O_CLOEXEC) != 0) failed("making the liveness pipe");
  uid_t uid = getuid();
  gid_t gid = getgid();
  struct clone_args args = {
      .flags = CLONE_NEWUSER | CLONE_NEWPID | CLONE_NEWNET | CLONE_NEWNS | CLONE_NEWIPC | CLONE_NEWUTS |
               CLONE_NEWCGROUP,
      .exit_signal = SIGCHLD,
  };
  long child = syscall(SYS_clone3, &args, sizeof args);
  if (child < 0) failed("creating the isolated child");
  if (child == 0) {
    close(alive[1]);
    become_isolated(uid, gid, program, alive[0], argv + 1);
  }
  close(program);
  close(alive[0]);
  int status;
  while (waitpid((pid_t)child, &status, 0) < 0) {
    if (errno != EINTR) failed("waiting for the child");
  }
  if (WIFEXITED(status)) return WEXITSTATUS(status);
  return 128 + WTERMSIG(status);
}
