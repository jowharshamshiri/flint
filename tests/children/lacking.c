// Runs a program as on a host that lacks something flint needs (docs/specification.md §3 D02): its processor has no AVX2, or its
// kernel has another release.
//
//   lacking avx2 PROGRAM [ARGUMENT...]
//   lacking kernel=RELEASE PROGRAM [ARGUMENT...]
//
// It traces the program. For avx2 it has the kernel fault each CPUID instruction (arch_prctl ARCH_SET_CPUID, which an execve resets, so
// the program is made to call it at its start), and answers it as the processor does but for AVX2's bit. For kernel it writes RELEASE into
// what uname gave. What the program starts itself is not traced. Its exit status is the program's; 99 if the host cannot do this.

#define _GNU_SOURCE
#include <asm/prctl.h>
#include <cpuid.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ptrace.h>
#include <sys/syscall.h>
#include <sys/user.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <unistd.h>

static pid_t program;

static _Noreturn void failed(const char *what) {
  perror(what);
  if (program > 0) kill(program, SIGKILL);
  exit(99);
}

static struct user_regs_struct registers(void) {
  struct user_regs_struct regs;
  if (ptrace(PTRACE_GETREGS, program, 0, &regs) != 0) failed("lacking: PTRACE_GETREGS");
  return regs;
}

static void set_registers(const struct user_regs_struct *regs) {
  if (ptrace(PTRACE_SETREGS, program, 0, regs) != 0) failed("lacking: PTRACE_SETREGS");
}

// Makes the program, stopped at its first instruction, call arch_prctl(ARCH_SET_CPUID, 0).
static void fault_cpuid(void) {
  const struct user_regs_struct before = registers();
  long text = ptrace(PTRACE_PEEKTEXT, program, before.rip, 0);
  if (ptrace(PTRACE_POKETEXT, program, before.rip, (text & ~0xffffL) | 0x050f) != 0) failed("lacking: PTRACE_POKETEXT");
  struct user_regs_struct call = before;
  call.rax = SYS_arch_prctl;
  call.orig_rax = (unsigned long long)-1;
  call.rdi = ARCH_SET_CPUID;
  call.rsi = 0;
  set_registers(&call);
  int status;
  if (ptrace(PTRACE_SINGLESTEP, program, 0, 0) != 0 || waitpid(program, &status, 0) != program || !WIFSTOPPED(status)) {
    failed("lacking: PTRACE_SINGLESTEP");
  }
  if (registers().rax != 0) {
    fprintf(stderr, "lacking: the processor cannot fault CPUID\n");
    kill(program, SIGKILL);
    exit(99);
  }
  if (ptrace(PTRACE_POKETEXT, program, before.rip, text) != 0) failed("lacking: PTRACE_POKETEXT");
  set_registers(&before);
}

// Answers the CPUID instruction that the program stopped at; 0 if it stopped at another.
static int answer_cpuid(void) {
  struct user_regs_struct regs = registers();
  if ((ptrace(PTRACE_PEEKTEXT, program, regs.rip, 0) & 0xffff) != 0xa20f) return 0;
  unsigned leaf = (unsigned)regs.rax, part = (unsigned)regs.rcx, a, b, c, d;
  __cpuid_count(leaf, part, a, b, c, d);
  if (leaf == 7 && part == 0) b &= ~(unsigned)bit_AVX2;
  regs.rax = a;
  regs.rbx = b;
  regs.rcx = c;
  regs.rdx = d;
  regs.rip += 2;
  set_registers(&regs);
  return 1;
}

// Writes `release` into the struct utsname at `address` of the program.
static void write_release(unsigned long long address, const char *release) {
  char field[sizeof((struct utsname *)0)->release] = {0};
  _Static_assert(sizeof field % sizeof(long) == 1, "a field of 65 bytes, whose last stays 0");
  snprintf(field, sizeof field, "%s", release);
  for (size_t at = 0; at + sizeof(long) <= sizeof field; at += sizeof(long)) {
    long word;
    memcpy(&word, field + at, sizeof word);
    if (ptrace(PTRACE_POKEDATA, program, address + offsetof(struct utsname, release) + at, word) != 0) failed("lacking: PTRACE_POKEDATA");
  }
}

int main(int argc, char **argv) {
  const char *release = argc > 2 && strncmp(argv[1], "kernel=", 7) == 0 ? argv[1] + 7 : NULL;
  if (argc < 3 || (release == NULL && strcmp(argv[1], "avx2") != 0)) {
    fprintf(stderr, "usage: lacking avx2|kernel=RELEASE PROGRAM [ARGUMENT...]\n");
    return 99;
  }
  program = fork();
  if (program < 0) failed("lacking: fork");
  if (program == 0) {
    if (ptrace(PTRACE_TRACEME, 0, 0, 0) != 0) _exit(99);
    execv(argv[2], argv + 2);
    _exit(99);
  }
  int status;
  if (waitpid(program, &status, 0) != program || !WIFSTOPPED(status)) failed("lacking: starting the program");
  if (ptrace(PTRACE_SETOPTIONS, program, 0, PTRACE_O_EXITKILL | PTRACE_O_TRACESYSGOOD) != 0) failed("lacking: PTRACE_SETOPTIONS");
  if (release == NULL) fault_cpuid();
  int inside = 0, deliver = 0;
  for (;;) {
    if (ptrace(release == NULL ? PTRACE_CONT : PTRACE_SYSCALL, program, 0, deliver) != 0) failed("lacking: going on");
    if (waitpid(program, &status, 0) != program) failed("lacking: waitpid");
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    if (WIFSIGNALED(status)) return 128 + WTERMSIG(status);
    deliver = WSTOPSIG(status);
    if (deliver == (SIGTRAP | 0x80)) {
      deliver = 0;
      inside = !inside;
      struct user_regs_struct regs = registers();
      if (!inside && regs.orig_rax == SYS_uname && regs.rax == 0) write_release(regs.rdi, release);
    } else if (deliver == SIGSEGV && release == NULL && answer_cpuid()) {
      deliver = 0;
    }
  }
}
