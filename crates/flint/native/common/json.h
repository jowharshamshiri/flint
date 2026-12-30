// A strict JSON reader for the supervisor's frames (RFC 8259): a tree of values, strings decoded to UTF-8.
// flint's helpers read only frames that the supervisor writes (schemas/ipc-v1.json); anything that is not
// one well-formed JSON object is refused, and the helper then ends.
#ifndef FLINT_COMMON_JSON_H
#define FLINT_COMMON_JSON_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum json_kind { JSON_NULL, JSON_FALSE, JSON_TRUE, JSON_NUMBER, JSON_STRING, JSON_ARRAY, JSON_OBJECT };

struct json {
  enum json_kind kind;
  // A string's decoded bytes, or a number's text; NUL-terminated, with `length` bytes before the NUL.
  char *text;
  size_t length;
  // An object member's name.
  char *key;
  size_t key_length;
  // An array's or object's first element or member, and the one after this.
  struct json *first;
  struct json *next;
};

// Parses `size` bytes as one JSON value; NULL if they are not exactly one. Free the result with json_free.
struct json *json_parse(const char *bytes, size_t size);
void json_free(struct json *value);

// The member `name` of an object, or NULL.
const struct json *json_member(const struct json *object, const char *name);
// Whether an object has exactly the members named in `names` (a NULL-terminated list), each once.
bool json_has_only(const struct json *object, const char *const *names);
// A string member's bytes, or NULL; `length` gets its length.
const char *json_string(const struct json *object, const char *name, size_t *length);
// A counter member: a decimal string of at most 20 digits, no leading zeros, at most UINT64_MAX.
bool json_counter(const struct json *object, const char *name, uint64_t *value);
// A value that is a non-negative integer at most `high`.
bool json_natural(const struct json *number, uint64_t high, uint64_t *value);
// A non-negative integer member at most `high`.
bool json_integer(const struct json *object, const char *name, uint64_t high, uint64_t *value);

#endif
