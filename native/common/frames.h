// What flint's helpers share for the internal protocol (docs/specification.md §8.3, schemas/ipc-v1.json): a growing
// text buffer for writing JSON, base64 both ways, and the framing of standard input and output (a 4-byte big-endian
// length of 1 to 16 MiB, then one JSON object).
//
// A helper defines `program_name`, which every diagnostic on standard error starts with.
#ifndef FLINT_COMMON_FRAMES_H
#define FLINT_COMMON_FRAMES_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MAX_FRAME (16u * 1024 * 1024)

extern const char program_name[];

// Ends the helper with `status`, saying `what` on standard error.
_Noreturn void quit(int status, const char *what);

struct text {
  char *bytes;
  size_t length;
  size_t capacity;
};

// Each appends to `t`; the helper ends with status 4 if it runs out of memory. `bytes` stays NUL-terminated.
void put(struct text *t, const void *bytes, size_t n);
void puts_text(struct text *t, const char *s);
void put_u64(struct text *t, uint64_t value);
void put_i64(struct text *t, int64_t value);
// A JSON string. Bytes that are not UTF-8 are written as U+FFFD, so the frame stays UTF-8.
void put_string(struct text *t, const char *s, size_t n);
// A JSON string of the canonical padded base64 of the bytes.
void put_base64(struct text *t, const unsigned char *bytes, size_t n);

// Decodes canonical padded base64; false if `text` is not that, or memory runs out. Free `*out` after use.
bool base64_decode(const char *text, size_t n, unsigned char **out, size_t *length);

// Writes `body` as one frame to standard output. The helper ends with status 4 if it would exceed 16 MiB, and with
// 0 if standard output is gone, as its supervisor is.
void write_frame(const struct text *body);

// Serves each whole frame in `input` with `serve`, and keeps what is left. A length of 0 or over 16 MiB ends the
// helper with status 2.
void serve_frames(struct text *input, void (*serve)(const char *body, size_t length));

#endif
