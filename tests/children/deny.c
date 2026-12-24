// Runs a program as a host that blocks a mechanism of isolation would (§13 "If host blocks those mechanisms, fail
// closed"; §16 "Linux distribution"):
//
//   deny namespaces PROGRAM [ARGUMENT...]   unshare and clone3 fail with EPERM, and clone with a namespace flag
//   deny seccomp PROGRAM [ARGUMENT...]      seccomp and prctl(PR_SET_SECCOMP) fail with EPERM
//   deny NAME=VALUE PROGRAM [ARGUMENT...]   as namespaces, and the file NAME of /proc/sys holds VALUE
//
// Everything else is allowed. The filter stays on the program and everything it starts.

#define _GNU_SOURCE
#include <errno.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <sched.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>

#define NAMESPACE_FLAGS \
  (CLONE_NEWUSER | CLONE_NEWNS | CLONE_NEWPID | CLONE_NEWNET | CLONE_NEWIPC | CLONE_NEWUTS | CLONE_NEWCGROUP)

static void need(int held, const char *what) {
  if (held) return;
  perror(what);
  exit(1);
}

static void write_text(const char *path, const char *text) {
  FILE *file = fopen(path, "we");
  need(file != NULL && fputs(text, file) >= 0 && fclose(file) == 0, path);
}

// Lets /proc/sys/NAME hold VALUE, for this process and what it starts: in a mount namespace of its own another file is there.
static void pretend(char *setting) {
  char name[256], map[64], file[] = "/tmp/deny.XXXXXX";
  char *value = strchr(setting, '=');
  unsigned uid = getuid(), gid = getgid();
  *value++ = '\0';
  snprintf(name, sizeof name, "/proc/sys/%s", setting);
  int made = mkstemp(file);
  need(made >= 0 && write(made, value, strlen(value)) == (ssize_t)strlen(value) && close(made) == 0, "deny: the setting's file");
  need(unshare(CLONE_NEWUSER | CLONE_NEWNS) == 0, "deny: a mount namespace");
  write_text("/proc/self/setgroups", "deny");
  snprintf(map, sizeof map, "%u %u 1", uid, uid);
  write_text("/proc/self/uid_map", map);
  snprintf(map, sizeof map, "%u %u 1", gid, gid);
  write_text("/proc/self/gid_map", map);
  need(mount(NULL, "/", NULL, MS_REC | MS_PRIVATE, NULL) == 0 && mount(file, name, NULL, MS_BIND, NULL) == 0, "deny: the setting");
  unlink(file);
}

int main(int argc, char **argv) {
  if (argc < 3) {
    fprintf(stderr, "usage: deny namespaces|seccomp|NAME=VALUE PROGRAM [ARGUMENT...]\n");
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
  bool pretends = strchr(argv[1], '=') != NULL;
  if (pretends) pretend(argv[1]);
  if (pretends || strcmp(argv[1], "namespaces") == 0) {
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
