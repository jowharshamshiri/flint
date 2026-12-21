// A strict JSON reader (json.h).
#include "json.h"

#include <stdlib.h>
#include <string.h>

#define MAX_DEPTH 16

struct reader {
  const unsigned char *at;
  const unsigned char *end;
};

static void skip_space(struct reader *r) {
  while (r->at < r->end && (*r->at == ' ' || *r->at == '\t' || *r->at == '\n' || *r->at == '\r')) r->at++;
}

static struct json *node(enum json_kind kind) {
  struct json *value = calloc(1, sizeof *value);
  if (value != NULL) value->kind = kind;
  return value;
}

static int hex(unsigned char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

static bool read_hex4(struct reader *r, unsigned *value) {
  if (r->end - r->at < 4) return false;
  unsigned v = 0;
  for (int i = 0; i < 4; i++) {
    int d = hex(r->at[i]);
    if (d < 0) return false;
    v = v * 16 + (unsigned)d;
  }
  r->at += 4;
  *value = v;
  return true;
}

static size_t put_utf8(char *out, unsigned code) {
  if (code < 0x80) {
    out[0] = (char)code;
    return 1;
  }
  if (code < 0x800) {
    out[0] = (char)(0xc0 | (code >> 6));
    out[1] = (char)(0x80 | (code & 0x3f));
    return 2;
  }
  if (code < 0x10000) {
    out[0] = (char)(0xe0 | (code >> 12));
    out[1] = (char)(0x80 | ((code >> 6) & 0x3f));
    out[2] = (char)(0x80 | (code & 0x3f));
    return 3;
  }
  out[0] = (char)(0xf0 | (code >> 18));
  out[1] = (char)(0x80 | ((code >> 12) & 0x3f));
  out[2] = (char)(0x80 | ((code >> 6) & 0x3f));
  out[3] = (char)(0x80 | (code & 0x3f));
  return 4;
}

// The length of a well-formed UTF-8 sequence at `at`, or 0.
static size_t utf8_length(const unsigned char *at, const unsigned char *end) {
  unsigned char b = at[0];
  size_t n;
  unsigned min;
  unsigned code;
  if (b < 0x80) return 1;
  if (b >= 0xc2 && b <= 0xdf) {
    n = 2, min = 0x80, code = b & 0x1f;
  } else if (b >= 0xe0 && b <= 0xef) {
    n = 3, min = 0x800, code = b & 0x0f;
  } else if (b >= 0xf0 && b <= 0xf4) {
    n = 4, min = 0x10000, code = b & 0x07;
  } else {
    return 0;
  }
  if ((size_t)(end - at) < n) return 0;
  for (size_t i = 1; i < n; i++) {
    if ((at[i] & 0xc0) != 0x80) return 0;
    code = (code << 6) | (at[i] & 0x3f);
  }
  if (code < min || code > 0x10ffff || (code >= 0xd800 && code <= 0xdfff)) return 0;
  return n;
}

// Whether byte `c` stands for itself in a JSON string: ASCII from the space up, but the quote and the backslash.
static bool plain(unsigned char c) { return c >= 0x20 && c < 0x80 && c != '"' && c != '\\'; }

// A string after its opening quote: decoded into a new buffer.
static bool read_string(struct reader *r, char **text, size_t *length) {
  // The decoded string is never longer than its source, which ends at the first quote that no backslash escapes.
  const unsigned char *close = r->at;
  while (close < r->end) {
    const unsigned char *quote = memchr(close, '"', (size_t)(r->end - close));
    if (quote == NULL) return false;
    // The quote closes the string unless an odd run of backslashes escapes it.
    const unsigned char *b = quote;
    while (b > close && b[-1] == '\\') b--;
    close = quote;
    if ((quote - b) % 2 == 0) break;
    close = quote + 1;
  }
  if (close >= r->end) return false;
  char *out = malloc((size_t)(close - r->at) + 1);
  if (out == NULL) return false;
  size_t n = 0;
  while (r->at < r->end) {
    unsigned char c = *r->at;
    if (c == '"') {
      r->at++;
      out[n] = '\0';
      *text = out;
      *length = n;
      return true;
    }
    if (c < 0x20) break;
    if (c == '\\') {
      r->at++;
      if (r->at >= r->end) break;
      unsigned char e = *r->at++;
      unsigned code;
      switch (e) {
        case '"': out[n++] = '"'; continue;
        case '\\': out[n++] = '\\'; continue;
        case '/': out[n++] = '/'; continue;
        case 'b': out[n++] = '\b'; continue;
        case 'f': out[n++] = '\f'; continue;
        case 'n': out[n++] = '\n'; continue;
        case 'r': out[n++] = '\r'; continue;
        case 't': out[n++] = '\t'; continue;
        case 'u':
          if (!read_hex4(r, &code)) goto fail;
          if (code >= 0xd800 && code <= 0xdbff) {
            unsigned low;
            if (r->end - r->at < 2 || r->at[0] != '\\' || r->at[1] != 'u') goto fail;
            r->at += 2;
            if (!read_hex4(r, &low) || low < 0xdc00 || low > 0xdfff) goto fail;
            code = 0x10000 + ((code - 0xd800) << 10) + (low - 0xdc00);
          } else if (code >= 0xdc00 && code <= 0xdfff) {
            goto fail;
          }
          n += put_utf8(out + n, code);
          continue;
        default:
          goto fail;
      }
    }
    if (plain(c)) {
      // A run of plain ASCII, which stands for itself: copied whole, up to the next quote, backslash or other byte.
      const unsigned char *run = r->at + 1;
      while (run < r->end && plain(*run)) run++;
      memcpy(out + n, r->at, (size_t)(run - r->at));
      n += (size_t)(run - r->at);
      r->at = run;
      continue;
    }
    size_t sequence = utf8_length(r->at, r->end);
    if (sequence == 0) break;
    memcpy(out + n, r->at, sequence);
    n += sequence;
    r->at += sequence;
  }
fail:
  free(out);
  return false;
}

static bool is_digit(unsigned char c) { return c >= '0' && c <= '9'; }

static struct json *read_value(struct reader *r, int depth);

static struct json *read_number(struct reader *r) {
  const unsigned char *start = r->at;
  if (r->at < r->end && *r->at == '-') r->at++;
  if (r->at >= r->end) return NULL;
  if (*r->at == '0') {
    r->at++;
  } else if (*r->at >= '1' && *r->at <= '9') {
    while (r->at < r->end && is_digit(*r->at)) r->at++;
  } else {
    return NULL;
  }
  if (r->at < r->end && *r->at == '.') {
    r->at++;
    if (r->at >= r->end || !is_digit(*r->at)) return NULL;
    while (r->at < r->end && is_digit(*r->at)) r->at++;
  }
  if (r->at < r->end && (*r->at == 'e' || *r->at == 'E')) {
    r->at++;
    if (r->at < r->end && (*r->at == '+' || *r->at == '-')) r->at++;
    if (r->at >= r->end || !is_digit(*r->at)) return NULL;
    while (r->at < r->end && is_digit(*r->at)) r->at++;
  }
  struct json *value = node(JSON_NUMBER);
  if (value == NULL) return NULL;
  value->length = (size_t)(r->at - start);
  value->text = malloc(value->length + 1);
  if (value->text == NULL) {
    free(value);
    return NULL;
  }
  memcpy(value->text, start, value->length);
  value->text[value->length] = '\0';
  return value;
}

static bool literal(struct reader *r, const char *text) {
  size_t n = strlen(text);
  if ((size_t)(r->end - r->at) < n || memcmp(r->at, text, n) != 0) return false;
  r->at += n;
  return true;
}

static struct json *read_container(struct reader *r, int depth, bool object) {
  struct json *value = node(object ? JSON_OBJECT : JSON_ARRAY);
  if (value == NULL) return NULL;
  struct json **tail = &value->first;
  skip_space(r);
  if (r->at < r->end && *r->at == (object ? '}' : ']')) {
    r->at++;
    return value;
  }
  for (;;) {
    char *key = NULL;
    size_t key_length = 0;
    if (object) {
      skip_space(r);
      if (r->at >= r->end || *r->at != '"') goto fail;
      r->at++;
      if (!read_string(r, &key, &key_length)) goto fail;
      // A repeated name makes the object ambiguous.
      for (struct json *m = value->first; m != NULL; m = m->next) {
        if (m->key_length == key_length && memcmp(m->key, key, key_length) == 0) {
          free(key);
          goto fail;
        }
      }
      skip_space(r);
      if (r->at >= r->end || *r->at != ':') {
        free(key);
        goto fail;
      }
      r->at++;
    }
    struct json *element = read_value(r, depth + 1);
    if (element == NULL) {
      free(key);
      goto fail;
    }
    element->key = key;
    element->key_length = key_length;
    *tail = element;
    tail = &element->next;
    skip_space(r);
    if (r->at < r->end && *r->at == ',') {
      r->at++;
      continue;
    }
    if (r->at < r->end && *r->at == (object ? '}' : ']')) {
      r->at++;
      return value;
    }
    goto fail;
  }
fail:
  json_free(value);
  return NULL;
}

static struct json *read_value(struct reader *r, int depth) {
  if (depth > MAX_DEPTH) return NULL;
  skip_space(r);
  if (r->at >= r->end) return NULL;
  unsigned char c = *r->at;
  if (c == '{' || c == '[') {
    r->at++;
    return read_container(r, depth, c == '{');
  }
  if (c == '"') {
    r->at++;
    struct json *value = node(JSON_STRING);
    if (value == NULL) return NULL;
    if (!read_string(r, &value->text, &value->length)) {
      free(value);
      return NULL;
    }
    return value;
  }
  if (literal(r, "true")) return node(JSON_TRUE);
  if (literal(r, "false")) return node(JSON_FALSE);
  if (literal(r, "null")) return node(JSON_NULL);
  return read_number(r);
}

struct json *json_parse(const char *bytes, size_t size) {
  struct reader r = {.at = (const unsigned char *)bytes, .end = (const unsigned char *)bytes + size};
  struct json *value = read_value(&r, 0);
  if (value == NULL) return NULL;
  skip_space(&r);
  if (r.at != r.end) {
    json_free(value);
    return NULL;
  }
  return value;
}

void json_free(struct json *value) {
  while (value != NULL) {
    struct json *next = value->next;
    json_free(value->first);
    free(value->text);
    free(value->key);
    free(value);
    value = next;
  }
}

const struct json *json_member(const struct json *object, const char *name) {
  if (object == NULL || object->kind != JSON_OBJECT) return NULL;
  size_t n = strlen(name);
  for (const struct json *m = object->first; m != NULL; m = m->next) {
    if (m->key_length == n && memcmp(m->key, name, n) == 0) return m;
  }
  return NULL;
}

bool json_has_only(const struct json *object, const char *const *names) {
  if (object == NULL || object->kind != JSON_OBJECT) return false;
  size_t count = 0;
  for (const struct json *m = object->first; m != NULL; m = m->next) {
    bool known = false;
    for (const char *const *name = names; *name != NULL; name++) {
      if (m->key_length == strlen(*name) && memcmp(m->key, *name, m->key_length) == 0) known = true;
    }
    if (!known) return false;
    count++;
  }
  size_t wanted = 0;
  for (const char *const *name = names; *name != NULL; name++) wanted++;
  return count == wanted;
}

const char *json_string(const struct json *object, const char *name, size_t *length) {
  const struct json *m = json_member(object, name);
  if (m == NULL || m->kind != JSON_STRING) return NULL;
  *length = m->length;
  return m->text;
}

static bool decimal(const char *text, size_t length, uint64_t high, uint64_t *value) {
  if (length == 0 || length > 20 || (length > 1 && text[0] == '0')) return false;
  uint64_t v = 0;
  for (size_t i = 0; i < length; i++) {
    if (!is_digit((unsigned char)text[i])) return false;
    unsigned d = (unsigned)(text[i] - '0');
    if (v > (UINT64_MAX - d) / 10) return false;
    v = v * 10 + d;
  }
  if (v > high) return false;
  *value = v;
  return true;
}

bool json_counter(const struct json *object, const char *name, uint64_t *value) {
  size_t length;
  const char *text = json_string(object, name, &length);
  return text != NULL && decimal(text, length, UINT64_MAX, value);
}

bool json_natural(const struct json *number, uint64_t high, uint64_t *value) {
  return number != NULL && number->kind == JSON_NUMBER && decimal(number->text, number->length, high, value);
}

bool json_integer(const struct json *object, const char *name, uint64_t high, uint64_t *value) {
  return json_natural(json_member(object, name), high, value);
}
