// The C interface of woff2's decoder for the codec helper (woff2_decode.h). native/codec/build_libraries.sh compiles
// it with woff2's own sources into libwoff2dec.a.
#include "woff2_decode.h"

#include <stdlib.h>

#include <exception>

#include <woff2/decode.h>
#include <woff2/output.h>

extern "C" int flint_woff2_decode(const uint8_t *data, size_t length, size_t limit, uint8_t **out,
                                  size_t *out_length) {
  size_t final_size = woff2::ComputeWOFF2FinalSize(data, length);
  if (final_size == 0) return FLINT_WOFF2_INVALID;
  if (final_size > limit) return FLINT_WOFF2_TOO_LARGE;
  uint8_t *buffer = static_cast<uint8_t *>(malloc(final_size));
  if (buffer == nullptr) return FLINT_WOFF2_TOO_LARGE;
  woff2::WOFF2MemoryOut output(buffer, final_size);
  bool decoded;
  // The decoder makes room for what the file says that its tables take, up to a hundred times the file: more than the helper may have.
  try {
    decoded = woff2::ConvertWOFF2ToTTF(data, length, &output);
  } catch (const std::exception &) {
    free(buffer);
    return FLINT_WOFF2_TOO_LARGE;
  }
  if (!decoded) {
    free(buffer);
    return FLINT_WOFF2_INVALID;
  }
  *out = buffer;
  *out_length = output.Size();
  return FLINT_WOFF2_DECODED;
}
