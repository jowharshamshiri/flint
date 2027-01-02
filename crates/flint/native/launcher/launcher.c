// flint's launcher: the executable that an operator runs as `flint`, and the bounded OS adapter of
// docs/specification.md §4, §5 and §6. It starts and isolates processes, which no proved Rattle program can do
// (docs/trust-register.md, "The launcher boundary"), and decides nothing else: it parses no argument and no
// configuration, and it reads only the frames of its control protocol.
//
//   flint [ARGUMENT...]
//
// It starts the proved supervisor, flint_supervisor beside it, with the same arguments, the caller's
// standard input, output and error, and nine more descriptors:
//
//   3  the launcher's replies, which the supervisor reads
//   4  the supervisor's control requests, which the launcher reads
//   5  the launcher's private folder, a detached tmpfs that no path reaches
//   6  the packaged CA bundle, resources/ca-bundle.pem, read-only
//   7 to 26  the lines of up to four page workers, five for each:
//     +0 the worker's requests to the network helper, which the supervisor reads and passes on
//     +1 the network helper's answers to the worker, which the supervisor writes
//     +2 the worker's jobs for the codec helper, which the supervisor reads and passes on
//     +3 the codec helper's answers to the worker, which the supervisor writes
//     +4 the worker's pictures for a host that shows its page, which the supervisor reads
//   27 the packaged file of languages and time zones, for reading
//   28, 29 with --view, the host's stream and the one to it
//
// The supervisor asks for a child of a role with a control frame (schemas/ipc-v1.json, "Launcher control"); the
// launcher makes two FIFOs in the private folder, w<generation>.in and w<generation>.out, and starts the role's
// program, flint_worker, flint_network or flint_codec beside it, as an isolated child with the .in FIFO as its standard
// input and the .out FIFO as its standard output. The supervisor opens the FIFOs through descriptor 5, says that
// it has, and the launcher then closes its own ends and removes the names. A worker also has the other ends of five
// lines that no other has, as its descriptors 3 to 6 and, with --view alone, 8: the answer to its spawn says which, and it finds them
// empty. They are pipes and not FIFOs since the worker reads and writes them without waiting (RWF_NOWAIT), which Linux does for pipes alone. As its
// descriptor 7 it has the packaged file of languages and time zones, which it reads at places that the file's index names, in an opening that no
// other process has. The supervisor asks the launcher to
// terminate a generation when it retires it, or when the child breaks the protocol.
//
// Each child has no_new_privs, resource limits, no descriptor but its own three (a worker's eight, or nine with --view), and a seccomp filter. A worker
// also has new user, PID, network, mount, IPC, UTS and cgroup namespaces and an empty, read-only root. The network
// helper has the same but for the network, which is the host's, and its read-only root holds only the host's
// resolver files in /etc; its filter allows Internet sockets but no bind, listen or accept. The codec helper has a
// worker's namespaces, and its read-only root holds only the bundled fonts, resources/fonts bound read-only at
// /fonts, which it opens for reading; its filter allows the common calls and reading only. The filters allow only
// the system calls of their allowlists, answer the denied calls below with EPERM so that a program sees the
// refusal, and kill the process for any other call (§12 S01).
//
// It looks at the memory that they have in use together, sooner the less room is left, and when that passes the session's budget
// (§11) ends the largest of the pages that were opened, and the session's own last: the supervisor learns why when it has the generation ended.
//
// Exit status: the supervisor's own (0, 2, 3 or 4, §8.1); 4 if the supervisor is killed by a signal, or the session is over its
// budget without a page; 3 if the host has no AVX2 or a kernel before 6.8 (D02), the
// caller's hard limit of the stack is under what flint needs, or the
// launcher cannot set up a mechanism that isolation needs, which it names on standard error without starting
// anything; 128 + the signal's number after SIGTERM, SIGINT or SIGHUP, once every child has ended. If the launcher
// itself is killed, each child is killed by the kernel (PR_SET_PDEATHSIG).

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/mount.h>
#include <linux/sched.h>
#include <linux/seccomp.h>
#include <poll.h>
#include <sched.h>
#include <signal.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/signalfd.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

// The supervisor's private folder descriptor (above), and the descriptor that holds a program while it is
// executed. PROGRAM_FD is close-on-exec, so no program has it, and each filter allows execveat only on it.
enum { PRIVATE_FOLDER = 5, PROGRAM_FD = 1000 };

// A control frame is short; anything longer is a broken supervisor.
#define MAX_CONTROL_FRAME 512
// Four page workers, each with a codec helper, and the network helper.
#define MAX_PAGES 4
#define MAX_CHILDREN (2 * MAX_PAGES + 1)

// The memory that the session's processes may have in use together, in MiB: the least and the most that a configuration may set
// (docs/specification.md §8.1, limits.memoryMiB). MARGIN_MIB of it is kept for what they may take between two looks at it and for what no
// look sees, such as pipes and page tables (docs/interfaces.md says how that was measured).
#define LEAST_MEMORY_MIB 512L
#define MOST_MEMORY_MIB 2048L
#define MARGIN_MIB 32L
static long memory_mib = LEAST_MEMORY_MIB;
// Whether what the session may have is settled: the supervisor has set it, or a child was started, which has its address space by it.
static bool memory_settled = false;

static long budget_kib(void) {
  return (memory_mib - MARGIN_MIB) * 1024;
}

// The next look comes before a process could fill the room that is left: faster than any was measured to, in KiB a millisecond.
#define FILL_KIB_PER_MS (8L * 1024)

// The address space of a process, of which every Rattle program reserves RESERVE_KIB that it does not use. A program that is refused memory
// there ends as one in a defect does, so a page's worker has room for all that it may have in use before that: a list that grows by
// doubling maps up to four times what it holds, since half of its room may be empty and a block is mapped in whole units.
// The others' does not grow with what a configuration lets a page have: the codec helper holds one picture of at most 16 MiB at a time, which it
// gives away before it decodes the next, and 64 MiB of fonts at the most, however much a page's resources may have together.
#define SPACE_KIB (1L * 1024 * 1024)
#define RESERVE_KIB (256L * 1024)

// A worker's: 3 GiB for a session of 512 MiB, 9 GiB for one of 2048.
static long worker_space_kib(void) {
  return (4 * budget_kib() + RESERVE_KIB) / SPACE_KIB * SPACE_KIB + SPACE_KIB;
}

// ---------------------------------------------------------------------------------------------------------------
// Diagnostics: one JSON line on standard error (wire-v1.json, "diagnostic"), with no host path.

static void diagnose(const char *code, const char *what, int error) {
  if (error != 0) {
    fprintf(stderr, "{\"level\":\"error\",\"code\":\"%s\",\"message\":\"launcher: %s: %s\"}\n", code, what,
            strerror(error));
  } else {
    fprintf(stderr, "{\"level\":\"error\",\"code\":\"%s\",\"message\":\"launcher: %s\"}\n", code, what);
  }
}

// Fails closed: a mechanism that isolation needs is missing.
static _Noreturn void sandbox_failed(const char *what) {
  diagnose("SANDBOX", what, errno);
  _exit(3);
}

static _Noreturn void startup_failed(const char *what) {
  diagnose("STARTUP", what, errno);
  _exit(3);
}

// The oldest kernel that flint runs on (docs/specification.md §3 D02).
enum { KERNEL_MAJOR = 6, KERNEL_MINOR = 8 };

// Fails closed: the host is none that flint runs on (D02). Each program that the launcher starts is built for AVX2, and would end at its
// first such instruction without a word; the launcher itself is not.
static void require_host(void) {
  __builtin_cpu_init();
  if (!__builtin_cpu_supports("avx2")) {
    diagnose("STARTUP", "the host's processor lacks AVX2, which flint needs", 0);
    _exit(3);
  }
  struct utsname host;
  if (uname(&host) != 0) startup_failed("reading the kernel's release");
  int major = 0, minor = 0;
  if (sscanf(host.release, "%d.%d", &major, &minor) != 2) {
    diagnose("STARTUP", "the kernel's release is not a version", 0);
    _exit(3);
  }
  if (major < KERNEL_MAJOR || (major == KERNEL_MAJOR && minor < KERNEL_MINOR)) {
    char what[96];
    snprintf(what, sizeof what, "the host's kernel is Linux %d.%d, and flint needs %d.%d or later", major, minor, KERNEL_MAJOR, KERNEL_MINOR);
    diagnose("STARTUP", what, 0);
    _exit(3);
  }
}

// The stack of each program that the launcher starts, whose main thread runs on the one that Linux gives it. The deepest page that the
// limits allow, laid out from the deepest calls of a script, took a worker up to 6.9 MiB.
#define STACK_MIB 16

// Gives this process that limit, which its children start with, whatever the caller's own (`ulimit -s`) is. Only a caller whose hard limit is
// lower keeps an unprivileged launcher from it: refused, since the worker would be lost on a page that it has to take.
static void require_stack(void) {
  struct rlimit it = {.rlim_cur = (rlim_t)STACK_MIB << 20, .rlim_max = (rlim_t)STACK_MIB << 20};
  if (setrlimit(RLIMIT_STACK, &it) == 0) return;
  if (errno != EPERM) startup_failed("setting the limit of the stack");
  char what[96];
  snprintf(what, sizeof what, "the hard limit of the stack (ulimit -H -s) is under the %d MiB that flint needs", STACK_MIB);
  diagnose("STARTUP", what, 0);
  _exit(3);
}

// The number that a file of /proc/sys holds; -1 if the kernel does not have it.
static long host_setting(const char *path) {
  char text[32];
  int fd = open(path, O_RDONLY | O_CLOEXEC);
  if (fd < 0) return -1;
  ssize_t got = read(fd, text, sizeof text - 1);
  close(fd);
  if (got <= 0) return -1;
  text[got] = '\0';
  return strtol(text, NULL, 10);
}

// Fails closed: the host refused the launcher a user namespace, or what comes with one. It names the setting that does, as far as
// one says so, or else the step that was refused.
static _Noreturn void namespaces_refused(const char *step) {
  int error = errno;
  if (host_setting("/proc/sys/user/max_user_namespaces") == 0) {
    diagnose("SANDBOX", "the host allows no user namespaces: user.max_user_namespaces is 0", 0);
  } else if (host_setting("/proc/sys/kernel/unprivileged_userns_clone") == 0) {
    diagnose("SANDBOX", "the host allows only root user namespaces: kernel.unprivileged_userns_clone is 0", 0);
  } else if ((error == EPERM || error == EACCES) &&
             host_setting("/proc/sys/kernel/apparmor_restrict_unprivileged_userns") > 0) {
    diagnose("SANDBOX",
             "the host lets a program use user namespaces only by an AppArmor profile, and flint has none: "
             "kernel.apparmor_restrict_unprivileged_userns is not 0",
             0);
  } else {
    diagnose("SANDBOX", step, error);
  }
  _exit(3);
}

// ---------------------------------------------------------------------------------------------------------------
// The seccomp filters.

// What the Rattle runtime and std make for the supervisor's and worker's operations: memory, signals, descriptors
// already open, time, entropy and resource accounting. restart_syscall is the kernel's own: it makes a process whose wait a stop
// interrupted (SIGSTOP, or a host that is suspended) go on waiting.
static const int common_allowed[] = {
    SYS_read, SYS_write, SYS_readv, SYS_writev, SYS_close, SYS_fstat, SYS_lseek, SYS_munmap, SYS_mremap, SYS_madvise,
    SYS_brk, SYS_futex, SYS_rt_sigaction, SYS_rt_sigprocmask, SYS_rt_sigreturn, SYS_sigaltstack,
    SYS_set_tid_address, SYS_set_robust_list, SYS_rseq, SYS_arch_prctl, SYS_getpid, SYS_getppid, SYS_gettid, SYS_getuid,
    SYS_geteuid, SYS_getgid, SYS_getegid, SYS_clock_gettime, SYS_clock_getres, SYS_clock_nanosleep,
    SYS_nanosleep, SYS_getrandom, SYS_getrusage, SYS_prlimit64, SYS_sched_getaffinity, SYS_sched_yield, SYS_poll,
    SYS_ppoll, SYS_exit, SYS_exit_group, SYS_tgkill, SYS_sysinfo, SYS_getrlimit, SYS_restart_syscall,
};

// What the supervisor needs beyond that: reading the configuration and CA bundle, and the FIFOs of its children.
static const int supervisor_allowed[] = {SYS_newfstatat, SYS_statx, SYS_pread64};

// What a worker needs beyond the common calls: the reads and writes of its lines to the helpers, which answer at once.
static const int worker_allowed[] = {SYS_preadv2, SYS_pwritev2};

// What the network helper needs beyond the common calls: its sockets (socket itself and socketpair are checked
// apart, by address family), reading the resolver's files, and curl's own wake-up descriptors. It may not bind,
// listen or accept.
static const int network_allowed[] = {
    SYS_connect, SYS_getsockopt, SYS_setsockopt, SYS_getsockname, SYS_getpeername, SYS_sendto, SYS_recvfrom,
    SYS_sendmsg, SYS_recvmsg, SYS_sendmmsg, SYS_recvmmsg, SYS_shutdown, SYS_fcntl, SYS_newfstatat, SYS_statx,
    SYS_uname, SYS_eventfd2, SYS_pipe2,
};

// Refused with EPERM: the network, starting or tracing processes, signalling another process, changing the
// namespaces, mounts or filters, and reading a link. The network helper's static glibc (2.44, deps.lock's
// c-toolchain) reads /proc/self/exe for $ORIGIN with readlinkat at start-up (_dl_get_origin, from
// _dl_non_dynamic_init, before main); it takes the refusal as "origin unknown" and goes on, and no child needs the
// answer. readlink is the older form of the same call.
static const int refused[] = {
    SYS_socket, SYS_socketpair, SYS_connect, SYS_bind, SYS_listen, SYS_accept, SYS_accept4, SYS_sendto,
    SYS_recvfrom, SYS_sendmsg, SYS_recvmsg, SYS_execve, SYS_fork, SYS_vfork, SYS_clone, SYS_clone3, SYS_ptrace,
    SYS_kill, SYS_tkill, SYS_unshare, SYS_setns, SYS_mount, SYS_umount2, SYS_pivot_root, SYS_seccomp, SYS_open,
    SYS_openat2, SYS_creat, SYS_dup, SYS_dup2, SYS_dup3, SYS_pipe, SYS_pipe2, SYS_mknod, SYS_mknodat,
    SYS_process_vm_readv, SYS_process_vm_writev, SYS_pidfd_open, SYS_pidfd_getfd, SYS_readlink,
    SYS_readlinkat,
};

enum role { SUPERVISOR, WORKER, NETWORK, CODEC };

#define COUNT(list) (sizeof(list) / sizeof((list)[0]))
#define FILTER_SIZE \
  (96 + 2 * (COUNT(common_allowed) + COUNT(supervisor_allowed) + COUNT(worker_allowed) + COUNT(network_allowed) + COUNT(refused)))

static void install_filter(enum role role) {
  struct sock_filter program[FILTER_SIZE];
  size_t n = 0;
#define STEP(code, k) program[n++] = (struct sock_filter)BPF_STMT(code, k)
#define JUMP(code, k, yes, no) program[n++] = (struct sock_filter)BPF_JUMP(code, k, yes, no)
#define LOAD(field) STEP(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, field))
#define ALLOW STEP(BPF_RET | BPF_K, SECCOMP_RET_ALLOW)
#define REFUSE STEP(BPF_RET | BPF_K, SECCOMP_RET_ERRNO | EPERM)
#define KILL STEP(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS)
  // Only x86-64's own calls: another architecture's numbers, or x32's, kill the process.
  LOAD(arch);
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, AUDIT_ARCH_X86_64, 1, 0);
  KILL;
  LOAD(nr);
  JUMP(BPF_JMP | BPF_JGE | BPF_K, 0x40000000, 0, 1);
  KILL;

  // execveat only for the launcher's own execution of the program: on PROGRAM_FD with an empty path.
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_execveat, 0, 6);
  LOAD(args[0]);
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, PROGRAM_FD, 0, 2);
  LOAD(args[4]);
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, AT_EMPTY_PATH, 1, 0);
  KILL;
  ALLOW;

  // mmap and mprotect never make memory executable: the program's own code is mapped by execveat.
  LOAD(nr);
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_mmap, 1, 0);
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_mprotect, 0, 4);
  LOAD(args[2]);
  JUMP(BPF_JMP | BPF_JSET | BPF_K, PROT_EXEC, 0, 1);
  REFUSE;
  ALLOW;

  // prctl only to ask for no_new_privs, and to make the process leave no core dump, which each program does first (an execve undoes it,
  // so the launcher cannot do it for them), and to ask whether it is so. None can be made to leave one again.
  LOAD(nr);
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_prctl, 0, 8);
  LOAD(args[0]);
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, PR_GET_NO_NEW_PRIVS, 4, 0);
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, PR_GET_DUMPABLE, 3, 0);
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, PR_SET_DUMPABLE, 0, 3);
  LOAD(args[1]);
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, 0, 0, 1);
  ALLOW;
  REFUSE;

  // openat: a worker opens nothing. The supervisor opens for reading anywhere, and for writing only in the
  // private folder (its children's FIFOs); it never creates a file. The network helper and the codec helper open
  // for reading only, and their roots hold nothing but the resolver's files and the bundled fonts.
  LOAD(nr);
  JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_openat, 0, role == SUPERVISOR ? 8 : role == WORKER ? 1 : 4);
  if (role == WORKER) {
    REFUSE;
  } else if (role == NETWORK || role == CODEC) {
    LOAD(args[2]);
    JUMP(BPF_JMP | BPF_JSET | BPF_K, O_CREAT | O_TRUNC | O_TMPFILE | O_PATH | O_WRONLY | O_RDWR, 0, 1);
    REFUSE;
    ALLOW;
  } else {
    LOAD(args[2]);
    JUMP(BPF_JMP | BPF_JSET | BPF_K, O_CREAT | O_TRUNC | O_TMPFILE | O_PATH, 0, 1);
    REFUSE;
    JUMP(BPF_JMP | BPF_JSET | BPF_K, O_WRONLY | O_RDWR, 0, 3);
    LOAD(args[0]);
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, PRIVATE_FOLDER, 1, 0);
    REFUSE;
    ALLOW;
  }

  if (role == NETWORK) {
    // Sockets of the Internet families only; a socket pair (curl's wake-up) of the local family only; and of the
    // ioctls, only FIONREAD (the resolver's).
    LOAD(nr);
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_socket, 0, 5);
    LOAD(args[0]);
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, AF_INET, 2, 0);
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, AF_INET6, 1, 0);
    REFUSE;
    ALLOW;
    LOAD(nr);
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_socketpair, 0, 4);
    LOAD(args[0]);
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, AF_UNIX, 1, 0);
    REFUSE;
    ALLOW;
    LOAD(nr);
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_ioctl, 0, 4);
    LOAD(args[1]);
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, FIONREAD, 1, 0);
    REFUSE;
    ALLOW;
  }

  LOAD(nr);
  for (size_t i = 0; i < COUNT(common_allowed); i++) {
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, (unsigned)common_allowed[i], 0, 1);
    ALLOW;
  }
  if (role == SUPERVISOR) {
    for (size_t i = 0; i < COUNT(supervisor_allowed); i++) {
      JUMP(BPF_JMP | BPF_JEQ | BPF_K, (unsigned)supervisor_allowed[i], 0, 1);
      ALLOW;
    }
  }
  if (role == WORKER) {
    for (size_t i = 0; i < COUNT(worker_allowed); i++) {
      JUMP(BPF_JMP | BPF_JEQ | BPF_K, (unsigned)worker_allowed[i], 0, 1);
      ALLOW;
    }
  }
  if (role == NETWORK) {
    for (size_t i = 0; i < COUNT(network_allowed); i++) {
      JUMP(BPF_JMP | BPF_JEQ | BPF_K, (unsigned)network_allowed[i], 0, 1);
      ALLOW;
    }
  }
  for (size_t i = 0; i < COUNT(refused); i++) {
    JUMP(BPF_JMP | BPF_JEQ | BPF_K, (unsigned)refused[i], 0, 1);
    REFUSE;
  }
  KILL;
#undef STEP
#undef JUMP
#undef LOAD
#undef ALLOW
#undef REFUSE
#undef KILL
  struct sock_fprog filter = {.len = (unsigned short)n, .filter = program};
  if (syscall(SYS_seccomp, SECCOMP_SET_MODE_FILTER, SECCOMP_FILTER_FLAG_TSYNC, &filter) != 0) {
    sandbox_failed("installing the seccomp filter");
  }
}

// ---------------------------------------------------------------------------------------------------------------
// Starting a child.

static void write_file(const char *path, const char *text) {
  int fd = open(path, O_WRONLY | O_CLOEXEC);
  if (fd < 0) namespaces_refused(path);
  size_t length = strlen(text);
  if (write(fd, text, length) != (ssize_t)length) namespaces_refused(path);
  if (close(fd) != 0) namespaces_refused(path);
}

static void limit(int resource, rlim_t value, const char *name) {
  struct rlimit it = {.rlim_cur = value, .rlim_max = value};
  if (setrlimit(resource, &it) != 0) sandbox_failed(name);
}

// Moves descriptor `from` to `to`, which it must not already be.
static void place(int from, int to, const char *what) {
  if (from == to) return;
  if (dup2(from, to) != to) sandbox_failed(what);
  if (close(from) != 0) sandbox_failed(what);
}

// Puts each of `count` descriptors at its target (0, 1, 2, ...), whatever numbers they start at: first above
// every target, then down.
static void arrange(int *fds, int count) {
  for (int i = 0; i < count; i++) {
    int moved = fcntl(fds[i], F_DUPFD, 64);
    if (moved < 0) sandbox_failed("arranging the child's descriptors");
    fds[i] = moved;
  }
  for (int i = 0; i < count; i++) {
    if (dup2(fds[i], i) != i) sandbox_failed("arranging the child's descriptors");
  }
}

// An empty, read-only tmpfs becomes the worker's root, so no host path is left to it.
static void empty_root(void) {
  if (mount(NULL, "/", NULL, MS_REC | MS_PRIVATE, NULL) != 0) sandbox_failed("making mounts private");
  if (mount("flint", "/tmp", "tmpfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, "size=4k,nr_inodes=4,mode=0500") != 0) {
    sandbox_failed("mounting the worker's root");
  }
  if (chdir("/tmp") != 0) sandbox_failed("entering the worker's root");
  if (syscall(SYS_pivot_root, ".", ".") != 0) sandbox_failed("pivot_root");
  if (umount2(".", MNT_DETACH) != 0) sandbox_failed("detaching the host's root");
  if (chdir("/") != 0) sandbox_failed("entering the worker's root");
  if (mount(NULL, "/", NULL, MS_REMOUNT | MS_BIND | MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL) != 0) {
    sandbox_failed("making the worker's root read-only");
  }
}

// The resolver's files, which are all that the network helper's root holds of the host (each read-only, and only
// if the host has it): what glibc's getaddrinfo reads, statically linked, for names and DNS.
static const char *const resolver_files[] = {"hosts", "resolv.conf", "nsswitch.conf", "host.conf", "gai.conf"};

// A read-only tmpfs becomes the network helper's root, with /etc holding the host's resolver files bound
// read-only (a symbolic link, such as systemd's resolv.conf, is followed to its file).
static void network_root(void) {
  if (mount(NULL, "/", NULL, MS_REC | MS_PRIVATE, NULL) != 0) sandbox_failed("making mounts private");
  if (mount("flint", "/tmp", "tmpfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, "size=16k,nr_inodes=16,mode=0755") != 0) {
    sandbox_failed("mounting the network helper's root");
  }
  if (mkdir("/tmp/etc", 0755) != 0) sandbox_failed("making the network helper's /etc");
  for (size_t i = 0; i < sizeof resolver_files / sizeof resolver_files[0]; i++) {
    char host[64], inside[64];
    snprintf(host, sizeof host, "/etc/%s", resolver_files[i]);
    snprintf(inside, sizeof inside, "/tmp/etc/%s", resolver_files[i]);
    struct stat found;
    if (stat(host, &found) != 0 || !S_ISREG(found.st_mode)) continue;
    int placeholder = open(inside, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0444);
    if (placeholder < 0) sandbox_failed("making a resolver file's place");
    close(placeholder);
    if (mount(host, inside, NULL, MS_BIND, NULL) != 0) sandbox_failed("binding a resolver file");
    if (mount(NULL, inside, NULL, MS_REMOUNT | MS_BIND | MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL) != 0) {
      sandbox_failed("making a resolver file read-only");
    }
  }
  if (chdir("/tmp") != 0) sandbox_failed("entering the network helper's root");
  if (syscall(SYS_pivot_root, ".", ".") != 0) sandbox_failed("pivot_root");
  if (umount2(".", MNT_DETACH) != 0) sandbox_failed("detaching the host's root");
  if (chdir("/") != 0) sandbox_failed("entering the network helper's root");
  if (mount(NULL, "/", NULL, MS_REMOUNT | MS_BIND | MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL) != 0) {
    sandbox_failed("making the network helper's root read-only");
  }
}

// The package's bundled fonts, resources/fonts beside the launcher: the codec helper's whole root.
static char fonts_folder[PATH_MAX];

// A read-only tmpfs becomes the codec helper's root, with /fonts the package's fonts bound read-only.
static void codec_root(void) {
  if (mount(NULL, "/", NULL, MS_REC | MS_PRIVATE, NULL) != 0) sandbox_failed("making mounts private");
  // Taken before the root is mounted on /tmp, which hides a package that was unpacked there.
  int fonts = (int)syscall(SYS_open_tree, AT_FDCWD, fonts_folder, OPEN_TREE_CLONE | OPEN_TREE_CLOEXEC);
  if (fonts < 0) sandbox_failed("finding the bundled fonts");
  if (mount("flint", "/tmp", "tmpfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, "size=4k,nr_inodes=4,mode=0755") != 0) {
    sandbox_failed("mounting the codec helper's root");
  }
  if (mkdir("/tmp/fonts", 0555) != 0) sandbox_failed("making the codec helper's /fonts");
  if (syscall(SYS_move_mount, fonts, "", AT_FDCWD, "/tmp/fonts", MOVE_MOUNT_F_EMPTY_PATH) != 0) {
    sandbox_failed("binding the bundled fonts");
  }
  close(fonts);
  if (mount(NULL, "/tmp/fonts", NULL, MS_REMOUNT | MS_BIND | MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL) !=
      0) {
    sandbox_failed("making the bundled fonts read-only");
  }
  if (chdir("/tmp") != 0) sandbox_failed("entering the codec helper's root");
  if (syscall(SYS_pivot_root, ".", ".") != 0) sandbox_failed("pivot_root");
  if (umount2(".", MNT_DETACH) != 0) sandbox_failed("detaching the host's root");
  if (chdir("/") != 0) sandbox_failed("entering the codec helper's root");
  if (mount(NULL, "/", NULL, MS_REMOUNT | MS_BIND | MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL) != 0) {
    sandbox_failed("making the codec helper's root read-only");
  }
}

// Runs in the child after clone3. `fds` are the descriptors it keeps, in order from 0; `alive` is the read end of
// the launcher's liveness pipe.
static _Noreturn void become(enum role role, uid_t uid, gid_t gid, int program, int alive, int *fds, int count,
                             char **argv) {
  if (role != SUPERVISOR) {
    char map[64];
    // The files below belong to the host's root while the process leaves no core dump, as it is by the launcher's. It holds nothing of a page.
    if (prctl(PR_SET_DUMPABLE, 1, 0, 0, 0) != 0) sandbox_failed("PR_SET_DUMPABLE");
    // Root in its own user namespace, mapped to the launcher's user, with no other identity.
    write_file("/proc/self/setgroups", "deny");
    snprintf(map, sizeof map, "0 %u 1\n", (unsigned)uid);
    write_file("/proc/self/uid_map", map);
    snprintf(map, sizeof map, "0 %u 1\n", (unsigned)gid);
    write_file("/proc/self/gid_map", map);
    if (role == WORKER) {
      empty_root();
    } else if (role == NETWORK) {
      network_root();
    } else {
      codec_root();
    }
  }
  if (prctl(PR_SET_PDEATHSIG, SIGKILL) != 0) sandbox_failed("PR_SET_PDEATHSIG");
  // If the launcher died before that, its end of the pipe is closed, and the child must not run.
  struct pollfd parent = {.fd = alive, .events = POLLIN};
  if (poll(&parent, 1, 0) != 0) {
    errno = ESRCH;
    sandbox_failed("the launcher ended before its child started");
  }
  sigset_t none;
  sigemptyset(&none);
  if (sigprocmask(SIG_SETMASK, &none, NULL) != 0) sandbox_failed("unblocking signals");
  // A supervisor whose caller has gone sees EPIPE and ends cleanly, rather than dying of SIGPIPE.
  if (role == SUPERVISOR && signal(SIGPIPE, SIG_IGN) == SIG_ERR) sandbox_failed("ignoring SIGPIPE");
  if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0) sandbox_failed("PR_SET_NO_NEW_PRIVS");
  place(program, PROGRAM_FD, "placing the program's descriptor");
  if (fcntl(PROGRAM_FD, F_SETFD, FD_CLOEXEC) != 0) sandbox_failed("closing the program's descriptor on exec");
  arrange(fds, count);
  if (syscall(SYS_close_range, (unsigned)count, PROGRAM_FD - 1, 0) != 0) sandbox_failed("closing descriptors");
  if (syscall(SYS_close_range, PROGRAM_FD + 1, ~0U, 0) != 0) sandbox_failed("closing descriptors");
  limit(RLIMIT_NOFILE, 64, "RLIMIT_NOFILE");
  limit(RLIMIT_AS, (rlim_t)(role == WORKER ? worker_space_kib() : SPACE_KIB) * 1024, "RLIMIT_AS");
  if (role != SUPERVISOR) {
    // A worker or a helper writes no file and starts no process; its outputs are a FIFO and
    // /dev/null. The supervisor's standard output and error are the operator's, which may be files.
    limit(RLIMIT_FSIZE, 0, "RLIMIT_FSIZE");
    limit(RLIMIT_NPROC, 0, "RLIMIT_NPROC");
  }
  install_filter(role);
  static char *const no_environment[] = {NULL};
  syscall(SYS_execveat, PROGRAM_FD, "", argv, no_environment, AT_EMPTY_PATH);
  startup_failed("executing the program");
}

static int alive_pipe[2] = {-1, -1};
static uid_t launcher_uid;
static gid_t launcher_gid;

// Starts `program` as a child of `role` with descriptors `fds` as its 0, 1, 2...; returns its pid.
static pid_t start(enum role role, int program, int *fds, int count, char **argv) {
  struct clone_args args = {.exit_signal = SIGCHLD};
  if (role == WORKER || role == CODEC) {
    args.flags = CLONE_NEWUSER | CLONE_NEWPID | CLONE_NEWNET | CLONE_NEWNS | CLONE_NEWIPC | CLONE_NEWUTS |
                 CLONE_NEWCGROUP;
  }
  if (role == NETWORK) {
    // As a worker, but on the host's network.
    args.flags = CLONE_NEWUSER | CLONE_NEWPID | CLONE_NEWNS | CLONE_NEWIPC | CLONE_NEWUTS | CLONE_NEWCGROUP;
  }
  long child = syscall(SYS_clone3, &args, sizeof args);
  if (child < 0) return -1;
  if (child == 0) {
    close(alive_pipe[1]);
    become(role, launcher_uid, launcher_gid, program, alive_pipe[0], fds, count, argv);
  }
  return (pid_t)child;
}

// ---------------------------------------------------------------------------------------------------------------
// The children.

struct child {
  pid_t pid;  // 0 once reaped
  bool used;     // whether the supervisor has yet to end the generation: its place is not given to another until then
  bool over;     // the launcher ended it since the session's memory was over the budget
  enum role role;
  uint64_t generation;
  uint64_t page;  // whom a worker or a codec helper works for: 0 is the session's own page, the others are those that pages opened
  int keep_in;   // the launcher's writer of w<generation>.in, until the supervisor has attached
  int keep_out;  // the launcher's reader of w<generation>.out, until then
  bool named;    // whether the FIFOs still have names
  int lines;     // a worker's: which of the lines it has
};

static struct child children[MAX_CHILDREN];
static pid_t supervisor = 0;
static int worker_program = -1;
static int network_program = -1;
static int codec_program = -1;
static int devnull = -1;
static int folder = -1;   // the private folder
static int replies = -1;  // the write end of the supervisor's descriptor 3
// The lines of each page's worker: the read and the write end of each pipe, its requests to the network helper, their answers, its jobs for the
// codec helper, theirs, and its pictures. The launcher keeps the workers' ends for the workers to come.
enum { LINES = 5 };
static int lines[MAX_PAGES][LINES][2];
// The packaged file of languages and time zones, opened for reading once for each set of lines: an opening has a place in the file, which whoever
// has it can move and ask for, and so two workers with one between them could tell each other things.
static int intl[MAX_PAGES];
// Whether flint was started with a view: without one no worker gets the line for pictures.
static bool views = false;

// Lines that no worker has are as small as Linux gives a pipe beyond a user's share, and those of a worker as large as it gives any other: the
// share (pipe-user-pages-soft) goes by size, and is that of all sessions of a user who is not root. Past it a pipe cannot be made larger, and
// its line goes on as it is, with more and smaller reads and writes.
static void size_lines(int page, int size) {
  for (int i = 0; i < LINES; i++) (void)fcntl(lines[page][i][0], F_SETPIPE_SZ, size);
}
enum { IDLE_LINE = 8 * 1024, LENT_LINE = 64 * 1024 };

// Empties the lines `page` of what an ended worker left in them. That is a page's, so nothing of it stays for the children to come, which start
// as copies of the launcher. (splice to /dev/null would not do: it takes from a pipe that it can be read without waiting, as the worker does.)
static bool drain_lines(int page) {
  char rest[65536];
  bool drained = true;
  int error = 0;
  for (int i = 0; i < LINES && drained; i++) {
    ssize_t got;
    while ((got = read(lines[page][i][0], rest, sizeof rest)) != 0) {
      if (got < 0 && errno == EINTR) continue;
      if (got < 0 && errno == EAGAIN) break;
      if (got < 0) {
        error = errno;
        drained = false;
        break;
      }
    }
  }
  explicit_bzero(rest, sizeof rest);
  if (!drained) errno = error;
  return drained;
}

static struct child *find(uint64_t generation) {
  for (int i = 0; i < MAX_CHILDREN; i++) {
    if (children[i].used && children[i].generation == generation) return &children[i];
  }
  return NULL;
}

static void fifo_name(char *name, size_t size, uint64_t generation, const char *end) {
  snprintf(name, size, "w%llu.%s", (unsigned long long)generation, end);
}

static void forget_names(struct child *c) {
  char name[32];
  if (c->keep_in >= 0) close(c->keep_in);
  if (c->keep_out >= 0) close(c->keep_out);
  c->keep_in = c->keep_out = -1;
  if (c->named) {
    fifo_name(name, sizeof name, c->generation, "in");
    unlinkat(folder, name, 0);
    fifo_name(name, sizeof name, c->generation, "out");
    unlinkat(folder, name, 0);
    c->named = false;
  }
}

// Kills and reaps one child.
static void end_child(struct child *c) {
  if (c->pid == 0) return;
  kill(c->pid, SIGKILL);
  while (waitpid(c->pid, NULL, 0) < 0 && errno == EINTR) {
  }
  c->pid = 0;
  forget_names(c);
}

static void end_all_children(void) {
  for (int i = 0; i < MAX_CHILDREN; i++) end_child(&children[i]);
}

// Spawns a child of `role` (a worker or a helper) for `generation`, which works for the page `of_page` unless it is the network helper; returns NULL with errno set if it cannot.
static const char *spawn_child(uint64_t generation, enum role role, uint64_t of_page) {
  if (find(generation) != NULL) return "the generation already has a child";
  struct child *slot = NULL;
  for (int i = 0; i < MAX_CHILDREN && slot == NULL; i++) {
    if (!children[i].used) slot = &children[i];
  }
  if (slot == NULL) return "too many children";
  memory_settled = true;
  int page = 0;
  if (role == WORKER) {
    bool taken[MAX_PAGES] = {false};
    for (int i = 0; i < MAX_CHILDREN; i++) {
      if (children[i].used && children[i].role == WORKER) taken[children[i].lines] = true;
    }
    while (page < MAX_PAGES && taken[page]) page++;
    if (page == MAX_PAGES) return "every page's lines are taken";
    if (!drain_lines(page)) return "emptying the worker's lines";
    for (int i = 0; i < MAX_PAGES; i++) {
      if (!taken[i] && i != page) size_lines(i, IDLE_LINE);
    }
    size_lines(page, LENT_LINE);
    if (lseek(intl[page], 0, SEEK_SET) != 0) return "going to the start of the languages and time zones";
  }
  char in[32], out[32];
  fifo_name(in, sizeof in, generation, "in");
  fifo_name(out, sizeof out, generation, "out");
  if (mknodat(folder, in, S_IFIFO | 0600, 0) != 0) return "making the worker's input FIFO";
  if (mknodat(folder, out, S_IFIFO | 0600, 0) != 0) {
    unlinkat(folder, in, 0);
    return "making the worker's output FIFO";
  }
  *slot = (struct child){.pid = 0, .used = true, .role = role, .generation = generation, .page = of_page, .keep_in = -1, .keep_out = -1, .named = true, .lines = page};
  // Readers first, so that the writers' opens do not wait: the child's standard input is a reader of .in. Until the
  // supervisor has opened its own end, the launcher holds a writer of .in, so that the child's first read waits for
  // the supervisor rather than finding no writer and the end of its input; and a reader of .out, so that the child's
  // writes do not fail.
  int child_in = openat(folder, in, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
  slot->keep_in = openat(folder, in, O_WRONLY | O_NONBLOCK | O_CLOEXEC);
  slot->keep_out = openat(folder, out, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
  int child_out = openat(folder, out, O_WRONLY | O_CLOEXEC);
  const char *failure = NULL;
  if (child_in < 0 || slot->keep_in < 0 || slot->keep_out < 0 || child_out < 0) {
    failure = "opening the worker's FIFOs";
  } else if (fcntl(child_in, F_SETFL, 0) != 0) {
    failure = "making the worker's input blocking";
  } else {
    int(*own)[2] = lines[page];
    // The last is there with a view alone.
    int fds[4 + LINES] = {child_in, child_out, devnull, own[0][1], own[1][0], own[2][1], own[3][0], intl[page], own[4][1]};
    static char worker_name[] = "flint_worker", network_name[] = "flint_network", codec_name[] = "flint_codec",
                fonts_inside[] = "/fonts";
    char *worker_argv[] = {worker_name, NULL}, *network_argv[] = {network_name, NULL},
         *codec_argv[] = {codec_name, fonts_inside, NULL};
    pid_t pid = role == WORKER    ? start(role, worker_program, fds, 4 + LINES - !views, worker_argv)
                : role == NETWORK ? start(role, network_program, fds, 3, network_argv)
                                  : start(role, codec_program, fds, 3, codec_argv);
    if (pid < 0) {
      failure = "creating the isolated child";
    } else {
      slot->pid = pid;
    }
  }
  int saved = errno;
  if (child_in >= 0) close(child_in);
  if (child_out >= 0) close(child_out);
  if (failure != NULL) {
    forget_names(slot);
    slot->used = false;
    errno = saved;
  }
  return failure;
}

// ---------------------------------------------------------------------------------------------------------------
// The control protocol: exactly the canonical frames that the supervisor writes (schemas/ipc-v1.json).

// Reads exactly `size` bytes; false at the end of input or on an error.
static bool read_exactly(int fd, char *buffer, size_t size) {
  size_t done = 0;
  while (done < size) {
    ssize_t got = read(fd, buffer + done, size - done);
    if (got < 0 && errno == EINTR) continue;
    if (got <= 0) return false;
    done += (size_t)got;
  }
  return true;
}

static bool write_exactly(int fd, const char *buffer, size_t size) {
  size_t done = 0;
  while (done < size) {
    ssize_t put = write(fd, buffer + done, size - done);
    if (put < 0 && errno == EINTR) continue;
    if (put <= 0) return false;
    done += (size_t)put;
  }
  return true;
}

// Matches a literal at *at and moves past it.
static bool literal(const char **at, const char *text) {
  size_t length = strlen(text);
  if (strncmp(*at, text, length) != 0) return false;
  *at += length;
  return true;
}

// Matches a canonical decimal counter (wire-v1.json "counter") and moves past it.
static bool counter(const char **at, uint64_t *value, char *text, size_t text_size) {
  const char *start = *at;
  uint64_t n = 0;
  size_t digits = 0;
  while (**at >= '0' && **at <= '9') {
    unsigned digit = (unsigned)(**at - '0');
    if (digits == 1 && n == 0) return false;
    if (n > (UINT64_MAX - digit) / 10) return false;
    n = n * 10 + digit;
    digits++;
    (*at)++;
  }
  if (digits == 0 || digits >= text_size) return false;
  memcpy(text, start, digits);
  text[digits] = '\0';
  *value = n;
  return true;
}

enum op { MEMORY, SPAWN, ATTACHED, TERMINATE };

struct control {
  enum op op;
  enum role role;  // for SPAWN
  uint64_t generation;
  uint64_t page;  // for SPAWN of a worker or a codec helper
  uint64_t mib;   // for MEMORY
  char id[24];
  char generation_text[24];
};

static bool parse_control(const char *frame, struct control *c) {
  const char *at = frame;
  uint64_t id;
  if (!literal(&at, "{\"v\":1,\"kind\":\"request\",\"id\":\"")) return false;
  if (!counter(&at, &id, c->id, sizeof c->id)) return false;
  if (!literal(&at, "\",\"generation\":\"")) return false;
  if (!counter(&at, &c->generation, c->generation_text, sizeof c->generation_text)) return false;
  if (!literal(&at, "\",\"payload\":{\"op\":\"")) return false;
  c->page = 0;
  bool is_worker = literal(&at, "spawn\",\"role\":\"worker\",\"page\":");
  if (is_worker || literal(&at, "spawn\",\"role\":\"codec\",\"page\":")) {
    char digits[24];
    c->op = SPAWN;
    c->role = is_worker ? WORKER : CODEC;
    if (!counter(&at, &c->page, digits, sizeof digits) || !literal(&at, "}}")) return false;
  } else if (literal(&at, "spawn\",\"role\":\"network\"}}")) {
    c->role = NETWORK;
    c->op = SPAWN;
  } else if (literal(&at, "memory\",\"mib\":")) {
    char digits[24];
    c->op = MEMORY;
    if (!counter(&at, &c->mib, digits, sizeof digits) || !literal(&at, "}}")) return false;
  } else if (literal(&at, "attached\"}}")) {
    c->op = ATTACHED;
  } else if (literal(&at, "terminate\"}}")) {
    c->op = TERMINATE;
  } else {
    return false;
  }
  return *at == '\0';
}

// Answers a control request with `result`, an object's JSON text, or with what failed.
static bool reply(const struct control *c, const char *result, const char *failure, int error) {
  char body[MAX_CONTROL_FRAME + 64];
  int length;
  if (failure == NULL) {
    length = snprintf(body, sizeof body,
                      "{\"v\":1,\"kind\":\"reply\",\"id\":\"%s\",\"generation\":\"%s\",\"payload\":"
                      "{\"ok\":true,\"streamed\":false,\"result\":%s}}",
                      c->id, c->generation_text, result);
  } else {
    length = snprintf(body, sizeof body,
                      "{\"v\":1,\"kind\":\"reply\",\"id\":\"%s\",\"generation\":\"%s\",\"payload\":"
                      "{\"ok\":false,\"error\":{\"code\":\"INTERNAL\",\"message\":\"launcher: %s: %s\"}}}",
                      c->id, c->generation_text, failure, strerror(error));
  }
  if (length < 0 || (size_t)length >= sizeof body) return false;
  unsigned char header[4] = {0, 0, (unsigned char)(length >> 8), (unsigned char)length};
  return write_exactly(replies, (const char *)header, 4) && write_exactly(replies, body, (size_t)length);
}

enum served { SERVED, ENDED, BROKEN };

// Serves one control frame. ENDED: the supervisor closed its requests between frames. BROKEN: it broke the
// protocol, or a pipe failed.
static enum served serve_control(int from) {
  unsigned char header[4];
  ssize_t first = read(from, header, 1);
  if (first == 0) return ENDED;
  if (first != 1 || !read_exactly(from, (char *)header + 1, 3)) return BROKEN;
  uint32_t length = (uint32_t)header[0] << 24 | (uint32_t)header[1] << 16 | (uint32_t)header[2] << 8 | header[3];
  if (length == 0 || length > MAX_CONTROL_FRAME) return BROKEN;
  char frame[MAX_CONTROL_FRAME + 1];
  if (!read_exactly(from, frame, length)) return BROKEN;
  frame[length] = '\0';
  struct control c;
  if (!parse_control(frame, &c)) return BROKEN;
  struct child *child = find(c.generation);
  bool replied = false;
  switch (c.op) {
    case MEMORY:
      // Once, and before any child: what a session may have does not change while it runs, whatever becomes of its supervisor.
      if (memory_settled || c.mib < LEAST_MEMORY_MIB || c.mib > MOST_MEMORY_MIB) return BROKEN;
      memory_mib = (long)c.mib;
      memory_settled = true;
      replied = reply(&c, "{}", NULL, 0);
      break;
    case SPAWN: {
      const char *failure = spawn_child(c.generation, c.role, c.page);
      char result[24] = "{}";
      if (failure == NULL && c.role == WORKER) snprintf(result, sizeof result, "{\"lines\":%d}", find(c.generation)->lines);
      replied = reply(&c, result, failure, failure == NULL ? 0 : errno);
      break;
    }
    case ATTACHED:
      // A child that has already ended was reaped, which removed its names; the supervisor sees its channel end.
      if (child != NULL) forget_names(child);
      replied = reply(&c, "{}", NULL, 0);
      break;
    case TERMINATE: {
      // A child that has already ended has nothing left to end but its place.
      bool memory = false;
      if (child != NULL) {
        end_child(child);
        memory = child->over;
        child->used = false;
      }
      replied = reply(&c, memory ? "{\"ended\":\"memory\"}" : "{\"ended\":\"other\"}", NULL, 0);
      break;
    }
  }
  return replied ? SERVED : BROKEN;
}

// ---------------------------------------------------------------------------------------------------------------
// The session's memory.

// The memory that a process has taken of the machine, in KiB: what it has resident and what the kernel has moved to swap. 0 for one that is gone.
static long in_use(pid_t pid) {
  char path[32], text[8192];
  snprintf(path, sizeof path, "/proc/%d/status", (int)pid);
  int fd = open(path, O_RDONLY | O_CLOEXEC);
  if (fd < 0) return 0;
  long sum = 0;
  size_t have = 0;
  for (bool whole = false; !whole;) {
    ssize_t got = read(fd, text + have, sizeof text - 1 - have);
    if (got <= 0) break;
    have += (size_t)got;
    text[have] = '\0';
    char *line = text;
    for (char *end; (end = strchr(line, '\n')) != NULL; line = end + 1) {
      *end = '\0';
      // The last that is wanted is VmSwap.
      whole = whole || strncmp(line, "VmSwap:", 7) == 0;
      if (strncmp(line, "VmRSS:", 6) == 0 || strncmp(line, "VmSwap:", 7) == 0) sum += strtol(strchr(line, ':') + 1, NULL, 10);
    }
    have -= (size_t)(line - text);
    memmove(text, line, have);
    // A line that fills all of the room is that of the user's groups: none of it is wanted.
    if (have == sizeof text - 1) have = 0;
  }
  close(fd);
  return sum;
}

// What all of the session's processes have in use together.
static long session_in_use(void) {
  long sum = in_use(getpid());
  if (supervisor != 0) sum += in_use(supervisor);
  for (int i = 0; i < MAX_CHILDREN; i++) {
    if (children[i].pid != 0) sum += in_use(children[i].pid);
  }
  return sum;
}

static _Noreturn void finish(int code);

// The page to end next, by one of its children: of those that pages opened the one that has the most in use, its worker and its codec helper
// together, and the session's own only where there is no other. NULL where no page has a child.
static struct child *largest_page(void) {
  struct child *found = NULL;
  long most = -1;
  for (int i = 0; i < MAX_CHILDREN; i++) {
    struct child *c = &children[i];
    if (c->pid == 0 || c->role == NETWORK) continue;
    long sum = 0;
    for (int j = 0; j < MAX_CHILDREN; j++) {
      if (children[j].pid != 0 && children[j].role != NETWORK && children[j].page == c->page) sum += in_use(children[j].pid);
    }
    bool before = found == NULL || (found->page == 0 && c->page != 0) || (c->page != 0 && sum > most);
    if (before) {
      found = c;
      most = sum;
    }
  }
  return found;
}

// Keeps the session within its budget: over it, pages end one after the other, each with its worker and the codec helper that works for it
// alone, until the rest is within; and the session, if it is over the budget without any. Returns after how many milliseconds to look again.
static int keep_budget(void) {
  long used = session_in_use();
  while (used > budget_kib()) {
    struct child *one = largest_page();
    if (one == NULL) {
      diagnose("FATAL", "the session's processes took more memory than it may have, without a page", 0);
      finish(4);
    }
    uint64_t page = one->page;
    for (int i = 0; i < MAX_CHILDREN; i++) {
      struct child *c = &children[i];
      if (c->pid != 0 && c->role != NETWORK && c->page == page) {
        end_child(c);
        c->over = true;
      }
    }
    used = session_in_use();
  }
  long pause = (budget_kib() - used) / FILL_KIB_PER_MS;
  return pause < 1 ? 1 : (int)pause;
}

static long now_ms(void) {
  struct timespec now;
  if (clock_gettime(CLOCK_MONOTONIC, &now) != 0) startup_failed("reading the clock");
  return now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

// ---------------------------------------------------------------------------------------------------------------
// Setup and the main loop.

// The folder that holds the launcher's executable, with a trailing slash.
static void own_folder(char *path, size_t size) {
  ssize_t length = readlink("/proc/self/exe", path, size - 1);
  if (length <= 0 || (size_t)length >= size - 1) startup_failed("finding the launcher's own folder");
  path[length] = '\0';
  char *slash = strrchr(path, '/');
  if (slash == NULL) startup_failed("finding the launcher's own folder");
  slash[1] = '\0';
}

// Opens a file of the package by its path from the launcher's folder.
static int open_own(const char *own, const char *name) {
  char path[PATH_MAX];
  if ((size_t)snprintf(path, sizeof path, "%s%s", own, name) >= sizeof path) {
    errno = ENAMETOOLONG;
    startup_failed("finding a file of the package");
  }
  int fd = open(path, O_RDONLY | O_CLOEXEC);
  if (fd < 0) startup_failed("opening a file of the package");
  return fd;
}

// The launcher's own user and mount namespaces hold the private folder: a tmpfs that is never attached to any
// path, reached only through its descriptor, and gone with the last process that holds it.
static int private_folder(void) {
  launcher_uid = getuid();
  launcher_gid = getgid();
  if (unshare(CLONE_NEWUSER | CLONE_NEWNS) != 0) namespaces_refused("creating the launcher's namespaces");
  char map[64];
  write_file("/proc/self/setgroups", "deny");
  snprintf(map, sizeof map, "%u %u 1\n", (unsigned)launcher_uid, (unsigned)launcher_uid);
  write_file("/proc/self/uid_map", map);
  snprintf(map, sizeof map, "%u %u 1\n", (unsigned)launcher_gid, (unsigned)launcher_gid);
  write_file("/proc/self/gid_map", map);
  int context = (int)syscall(SYS_fsopen, "tmpfs", FSOPEN_CLOEXEC);
  if (context < 0) namespaces_refused("fsopen tmpfs");
  if (syscall(SYS_fsconfig, context, FSCONFIG_SET_STRING, "size", "64k", 0) != 0 ||
      syscall(SYS_fsconfig, context, FSCONFIG_SET_STRING, "nr_inodes", "64", 0) != 0 ||
      syscall(SYS_fsconfig, context, FSCONFIG_SET_STRING, "mode", "0700", 0) != 0 ||
      syscall(SYS_fsconfig, context, FSCONFIG_CMD_CREATE, NULL, NULL, 0) != 0) {
    sandbox_failed("configuring the private folder");
  }
  int mounted = (int)syscall(SYS_fsmount, context, FSMOUNT_CLOEXEC, MOUNT_ATTR_NOSUID | MOUNT_ATTR_NODEV |
                                                                        MOUNT_ATTR_NOEXEC);
  if (mounted < 0) sandbox_failed("mounting the private folder");
  close(context);
  return mounted;
}

static int exit_code_of(int status) {
  if (WIFEXITED(status)) return WEXITSTATUS(status);
  return 4;
}

// Ends every child and exits with `code`.
static _Noreturn void finish(int code) {
  if (supervisor != 0) {
    kill(supervisor, SIGKILL);
    while (waitpid(supervisor, NULL, 0) < 0 && errno == EINTR) {
    }
    supervisor = 0;
  }
  end_all_children();
  _exit(code);
}

// Reaps the children that have ended. If the supervisor has, the run is over.
static void reap(void) {
  for (;;) {
    int status;
    pid_t pid = waitpid(-1, &status, WNOHANG);
    if (pid <= 0) return;
    if (pid == supervisor) {
      supervisor = 0;
      if (!WIFEXITED(status)) diagnose("FATAL", "the supervisor was killed by a signal", 0);
      finish(exit_code_of(status));
    }
    for (int i = 0; i < MAX_CHILDREN; i++) {
      if (children[i].pid == pid) {
        children[i].pid = 0;
        forget_names(&children[i]);
      }
    }
  }
}

int main(int argc, char **argv) {
  require_host();
  require_stack();
  // With a view, descriptors 3 and 4 are the host's streams, which the supervisor gets and no other process. No write to a host that does not
  // read waits. All above are the launcher's own from here on.
  views = argc == 5 && strcmp(argv[4], "--view") == 0;
  for (int i = 3; views && i < 5; i++) {
    int flags = fcntl(i, F_GETFL);
    if (flags < 0 || fcntl(i, F_SETFL, flags | O_NONBLOCK) != 0 || fcntl(i, F_SETFD, FD_CLOEXEC) != 0) {
      diagnose("INVALID_ARGUMENTS", "--view needs descriptors 3, to read from, and 4, to write to", errno);
      _exit(2);
    }
  }
  if (syscall(SYS_close_range, views ? 5 : 3, ~0U, 0) != 0) startup_failed("closing inherited descriptors");
  char own[PATH_MAX];
  own_folder(own, sizeof own);
  int supervisor_program = open_own(own, "flint_supervisor");
  worker_program = open_own(own, "flint_worker");
  network_program = open_own(own, "flint_network");
  codec_program = open_own(own, "flint_codec");
  struct stat fonts;
  if ((size_t)snprintf(fonts_folder, sizeof fonts_folder, "%sresources/fonts", own) >= sizeof fonts_folder) {
    errno = ENAMETOOLONG;
    startup_failed("finding the package's fonts");
  }
  if (stat(fonts_folder, &fonts) != 0) startup_failed("finding the package's fonts");
  if (!S_ISDIR(fonts.st_mode)) {
    errno = ENOTDIR;
    startup_failed("finding the package's fonts");
  }
  devnull = open("/dev/null", O_WRONLY | O_CLOEXEC);
  if (devnull < 0) startup_failed("opening /dev/null");
  for (int i = 0; i < MAX_CHILDREN; i++) children[i] = (struct child){.keep_in = -1, .keep_out = -1};

  // Signals come through a signalfd; each child unblocks them before it executes its program.
  sigset_t handled;
  sigemptyset(&handled);
  sigaddset(&handled, SIGCHLD);
  sigaddset(&handled, SIGTERM);
  sigaddset(&handled, SIGINT);
  sigaddset(&handled, SIGHUP);
  sigaddset(&handled, SIGPIPE);
  if (sigprocmask(SIG_BLOCK, &handled, NULL) != 0) startup_failed("blocking signals");
  int signals = signalfd(-1, &handled, SFD_CLOEXEC);
  if (signals < 0) startup_failed("signalfd");

  folder = private_folder();
  // No process of flint that holds a page's data leaves a core dump. The launcher does, of an ended worker (drain_lines), and is kept from
  // it here, once it has written its own maps; each program that it starts sees to it itself, since an execve undoes this.
  if (prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0) sandbox_failed("PR_SET_DUMPABLE");
  if (pipe2(alive_pipe, O_CLOEXEC) != 0) startup_failed("making the liveness pipe");
  int to_supervisor[2], to_launcher[2];
  if (pipe2(to_supervisor, O_CLOEXEC) != 0 || pipe2(to_launcher, O_CLOEXEC) != 0) {
    startup_failed("making the control pipes");
  }
  // Descriptor 6 is the packaged CA bundle, which the supervisor reads if the configuration names none.
  int bundle = open_own(own, "resources/ca-bundle.pem");
  int fds[7 + MAX_PAGES * LINES + 3] = {0, 1, 2, to_supervisor[0], to_launcher[1], folder, bundle};
  int count = 7;
  for (int page = 0; page < MAX_PAGES; page++) {
    for (int i = 0; i < LINES; i++) {
      if (pipe2(lines[page][i], O_CLOEXEC | O_NONBLOCK) != 0) startup_failed("making the workers' lines");
      // The supervisor writes what answers the worker, and reads the others.
      bool answers = i == 1 || i == 3;
      fds[count++] = lines[page][i][answers];
    }
    size_lines(page, IDLE_LINE);
    intl[page] = open_own(own, "resources/intl.dat");
  }
  // The supervisor's own opening of the languages and time zones.
  int languages = open_own(own, "resources/intl.dat");
  fds[count++] = languages;
  if (views) {
    fds[count++] = 3;
    fds[count++] = 4;
  }
  supervisor = start(SUPERVISOR, supervisor_program, fds, count, argv);
  if (supervisor < 0) sandbox_failed("starting the supervisor");
  close(supervisor_program);
  close(bundle);
  close(languages);
  if (views) {
    close(3);
    close(4);
  }
  close(to_supervisor[0]);
  close(to_launcher[1]);
  replies = to_supervisor[1];
  int requests = to_launcher[0];

  struct pollfd watched[2] = {{.fd = signals, .events = POLLIN}, {.fd = requests, .events = POLLIN}};
  long look = now_ms();
  for (;;) {
    long now = now_ms();
    if (now >= look) {
      int pause = keep_budget();
      look = now_ms() + pause;
      now = look - pause;
    }
    if (poll(watched, 2, (int)(look - now)) < 0) {
      if (errno == EINTR) continue;
      diagnose("FATAL", "poll", errno);
      finish(4);
    }
    if (watched[0].revents & POLLIN) {
      struct signalfd_siginfo info;
      if (read(signals, &info, sizeof info) != (ssize_t)sizeof info) {
        diagnose("FATAL", "reading a signal", errno);
        finish(4);
      }
      switch (info.ssi_signo) {
        case SIGCHLD:
          reap();
          break;
        case SIGPIPE:
          break;
        default:
          finish(128 + (int)info.ssi_signo);
      }
    }
    if (watched[1].revents & (POLLIN | POLLHUP | POLLERR)) {
      switch (serve_control(requests)) {
        case SERVED:
          break;
        case ENDED:
          // The supervisor directs no child any more; it exits next.
          end_all_children();
          close(requests);
          watched[1].fd = -1;
          break;
        case BROKEN:
          diagnose("FATAL", "the supervisor broke the control protocol", 0);
          finish(4);
      }
    }
  }
}
