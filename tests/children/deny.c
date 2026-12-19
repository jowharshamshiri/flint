// Runs a program as a host that blocks a mechanism of isolation would (§13 "If host blocks those mechanisms, fail
// closed"; §16 "Linux distribution"):
//
//   deny namespaces PROGRAM [ARGUMENT...]   unshare and clone3 fail with EPERM, and clone with a namespace flag
//   deny seccomp PROGRAM [ARGUMENT...]      seccomp and prctl(PR_SET_SECCOMP) fail with EPERM
//
// Everything else is allowed. The filter stays on the program and everything it starts.

#define _GNU_SOURCE
#include <errno.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <sched.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>

#define NAMESPACE_FLAGS \
  (CLONE_NEWUSER | CLONE_NEWNS | CLONE_NEWPID | CLONE_NEWNET | CLONE_NEWIPC | CLONE_NEWUTS | CLONE_NEWCGROUP)

int main(int argc, char **argv) {
  if (argc < 3) {
    fprintf(stderr, "usage: deny namespaces|seccomp PROGRAM [ARGUMENT...]\n");
    return 2;
  }
  struct sock_filter namespaces[] = {
      BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr)),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_unshare, 4, 0),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_clone3, 3, 0),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_clone, 0, 3),
      BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, args[0])),
      BPF_JUMP(BPF_JMP | BPF_JSET | BPF_K, NAMESPACE_FLAGS, 0, 1),
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ERRNO | EPERM),
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),
  };
  struct sock_filter seccomp[] = {
      BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr)),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_seccomp, 3, 0),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_prctl, 0, 3),
      BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, args[0])),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, PR_SET_SECCOMP, 0, 1),
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ERRNO | EPERM),
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),
  };
  struct sock_fprog filter;
  if (strcmp(argv[1], "namespaces") == 0) {
    filter = (struct sock_fprog){.len = sizeof namespaces / sizeof namespaces[0], .filter = namespaces};
  } else if (strcmp(argv[1], "seccomp") == 0) {
    filter = (struct sock_fprog){.len = sizeof seccomp / sizeof seccomp[0], .filter = seccomp};
  } else {
    fprintf(stderr, "deny: unknown mechanism %s\n", argv[1]);
    return 2;
  }
  if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0 || syscall(SYS_seccomp, SECCOMP_SET_MODE_FILTER, 0, &filter) != 0) {
    perror("deny: installing the filter");
    return 1;
  }
  execv(argv[2], argv + 2);
  perror("deny: executing the program");
  return 1;
}
