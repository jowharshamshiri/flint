// The C interface of woff2's decoder (woff2_decode.cc), installed with libwoff2dec.a.
#ifndef FLINT_WOFF2_DECODE_H
#define FLINT_WOFF2_DECODE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum { FLINT_WOFF2_DECODED = 0, FLINT_WOFF2_INVALID = 1, FLINT_WOFF2_TOO_LARGE = 2 };

// Decodes the WOFF2 font of `length` bytes at `data` into an OpenType font, if its decoded size is at most `limit`
// bytes: FLINT_WOFF2_DECODED with `*out` (to free) and `*out_length` set, FLINT_WOFF2_INVALID if it is not a valid
// WOFF2 font, or FLINT_WOFF2_TOO_LARGE.
int flint_woff2_decode(const uint8_t *data, size_t length, size_t limit, uint8_t **out, size_t *out_length);

#ifdef __cplusplus
}
#endif

#endif
