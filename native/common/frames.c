// What flint's helpers share for the internal protocol (frames.h).
#include "frames.h"

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

_Noreturn void quit(int status, const char *what) {
  fprintf(stderr, "%s: %s\n", program_name, what);
  _exit(status);
}

void put(struct text *t, const void *bytes, size_t n) {
  if (t->length + n + 1 > t->capacity) {
    size_t capacity = t->capacity == 0 ? 256 : t->capacity;
    while (t->length + n + 1 > capacity) capacity *= 2;
    char *grown = realloc(t->bytes, capacity);
    if (grown == NULL) quit(4, "out of memory");
    t->bytes = grown;
    t->capacity = capacity;
  }
  memcpy(t->bytes + t->length, bytes, n);
  t->length += n;
  t->bytes[t->length] = '\0';
}

void puts_text(struct text *t, const char *s) { put(t, s, strlen(s)); }

void put_u64(struct text *t, uint64_t value) {
  char digits[24];
  snprintf(digits, sizeof digits, "%llu", (unsigned long long)value);
  puts_text(t, digits);
}

void put_i64(struct text *t, int64_t value) {
  char digits[24];
  snprintf(digits, sizeof digits, "%lld", (long long)value);
  puts_text(t, digits);
}

void put_string(struct text *t, const char *s, size_t n) {
  static const char hex[] = "0123456789abcdef";
  put(t, "\"", 1);
  const unsigned char *at = (const unsigned char *)s, *end = at + n;
  while (at < end) {
    unsigned char c = *at;
    if (c == '"' || c == '\\') {
      char escaped[2] = {'\\', (char)c};
      put(t, escaped, 2);
      at++;
    } else if (c < 0x20) {
      char escaped[6] = {'\\', 'u', '0', '0', hex[c >> 4], hex[c & 15]};
      put(t, escaped, 6);
      at++;
    } else if (c < 0x80) {
      put(t, at, 1);
      at++;
    } else {
      size_t length = 0;
      unsigned code = 0, min = 0;
      if (c >= 0xc2 && c <= 0xdf) length = 2, code = c & 0x1f, min = 0x80;
      else if (c >= 0xe0 && c <= 0xef) length = 3, code = c & 0x0f, min = 0x800;
      else if (c >= 0xf0 && c <= 0xf4) length = 4, code = c & 0x07, min = 0x10000;
      bool good = length > 0 && (size_t)(end - at) >= length;
      for (size_t i = 1; good && i < length; i++) {
        if ((at[i] & 0xc0) != 0x80) good = false;
        code = (code << 6) | (at[i] & 0x3f);
      }
      if (good && (code < min || code > 0x10ffff || (code >= 0xd800 && code <= 0xdfff))) good = false;
      if (good) {
        put(t, at, length);
        at += length;
      } else {
        put(t, "\xef\xbf\xbd", 3);
        at++;
      }
    }
  }
  put(t, "\"", 1);
}

void put_base64(struct text *t, const unsigned char *bytes, size_t n) {
  static const char alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  put(t, "\"", 1);
  size_t i = 0;
  char group[4];
  for (; i + 3 <= n; i += 3) {
    unsigned v = (unsigned)bytes[i] << 16 | (unsigned)bytes[i + 1] << 8 | bytes[i + 2];
    group[0] = alphabet[v >> 18], group[1] = alphabet[(v >> 12) & 63];
    group[2] = alphabet[(v >> 6) & 63], group[3] = alphabet[v & 63];
    put(t, group, 4);
  }
  if (n - i == 1) {
    unsigned v = (unsigned)bytes[i] << 16;
    group[0] = alphabet[v >> 18], group[1] = alphabet[(v >> 12) & 63], group[2] = '=', group[3] = '=';
    put(t, group, 4);
  } else if (n - i == 2) {
    unsigned v = (unsigned)bytes[i] << 16 | (unsigned)bytes[i + 1] << 8;
    group[0] = alphabet[v >> 18], group[1] = alphabet[(v >> 12) & 63], group[2] = alphabet[(v >> 6) & 63];
    group[3] = '=';
    put(t, group, 4);
  }
  put(t, "\"", 1);
}

static int base64_value(unsigned char c) {
  if (c >= 'A' && c <= 'Z') return c - 'A';
  if (c >= 'a' && c <= 'z') return c - 'a' + 26;
  if (c >= '0' && c <= '9') return c - '0' + 52;
  if (c == '+') return 62;
  if (c == '/') return 63;
  return -1;
}

bool base64_decode(const char *text, size_t n, unsigned char **out, size_t *length) {
  if (n % 4 != 0) return false;
  unsigned char *bytes = malloc(n / 4 * 3 + 1);
  if (bytes == NULL) return false;
  size_t k = 0;
  for (size_t i = 0; i < n; i += 4) {
    int v[4];
    int pad = 0;
    for (int j = 0; j < 4; j++) {
      unsigned char c = (unsigned char)text[i + (size_t)j];
      if (c == '=' && i + 4 == n && j >= 2) {
        v[j] = 0;
        pad++;
      } else {
        v[j] = pad > 0 ? -1 : base64_value(c);
      }
      if (v[j] < 0) {
        free(bytes);
        return false;
      }
    }
    // Canonical: the bits that padding drops are zero.
    if ((pad == 1 && (v[2] & 3) != 0) || (pad == 2 && (v[1] & 15) != 0)) {
      free(bytes);
      return false;
    }
    unsigned w = (unsigned)v[0] << 18 | (unsigned)v[1] << 12 | (unsigned)v[2] << 6 | (unsigned)v[3];
    bytes[k++] = (unsigned char)(w >> 16);
    if (pad < 2) bytes[k++] = (unsigned char)(w >> 8);
    if (pad < 1) bytes[k++] = (unsigned char)w;
  }
  *out = bytes;
  *length = k;
  return true;
}

static void write_out(const char *bytes, size_t n) {
  while (n > 0) {
    ssize_t written = write(1, bytes, n);
    if (written < 0 && errno == EINTR) continue;
    if (written <= 0) _exit(0);
    bytes += written;
    n -= (size_t)written;
  }
}

void write_frame(const struct text *body) {
  if (body->length == 0 || body->length > MAX_FRAME) quit(4, "a frame would exceed 16 MiB");
  unsigned char header[4] = {(unsigned char)(body->length >> 24), (unsigned char)(body->length >> 16),
                             (unsigned char)(body->length >> 8), (unsigned char)body->length};
  write_out((const char *)header, 4);
  write_out(body->bytes, body->length);
}

void serve_frames(struct text *input, void (*serve)(const char *body, size_t length)) {
  size_t at = 0;
  while (input->length - at >= 4) {
    const unsigned char *h = (const unsigned char *)input->bytes + at;
    uint32_t length = (uint32_t)h[0] << 24 | (uint32_t)h[1] << 16 | (uint32_t)h[2] << 8 | h[3];
    if (length == 0 || length > MAX_FRAME) quit(2, "a frame's length was 0 or more than 16 MiB");
    if (input->length - at - 4 < length) break;
    serve(input->bytes + at + 4, length);
    at += 4 + (size_t)length;
  }
  memmove(input->bytes, input->bytes + at, input->length - at);
  input->length -= at;
}
