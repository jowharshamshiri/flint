// core_limit [PATTERN]: the launcher's own limit_dumps, given PATTERN as the text of kernel.core_pattern, or none as where it cannot be read. It prints the soft
// and the hard limit of core dumps that this leaves, and ends as the launcher would if it is refused. BUILD.bazel puts launcher.c before
// this file, whose main is launcher_main there.

int main(int argc, char **argv) {
  limit_dumps(argc > 1 ? argv[1] : NULL);
  struct rlimit it;
  if (getrlimit(RLIMIT_CORE, &it) != 0) return 1;
  printf("%llu %llu\n", (unsigned long long)it.rlim_cur, (unsigned long long)it.rlim_max);
  return 0;
}
