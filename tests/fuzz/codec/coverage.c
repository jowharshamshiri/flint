// Which places of an instrumented program have run: GCC calls __sanitizer_cov_trace_pc at the start of each block
// (-fsanitize-coverage=trace-pc), and this marks a byte for it in the map that the driver shares as descriptor 3
// (tests/fuzz/process.py, Shared). It is compiled without that flag itself.
#include <stdint.h>
#include <sys/mman.h>

#define PLACES (1u << 18)

static unsigned char none[PLACES];
static unsigned char *places = none;

__attribute__((constructor)) static void share(void) {
  void *map = mmap(0, PLACES, PROT_READ | PROT_WRITE, MAP_SHARED, 3, 0);
  if (map != MAP_FAILED) places = map;
}

void __sanitizer_cov_trace_pc(void);

void __sanitizer_cov_trace_pc(void) {
  uint64_t place = (uint64_t)(uintptr_t)__builtin_return_address(0);
  places[(place * 0x9E3779B97F4A7C15u) >> 46] = 1;
}
