// flint's network helper (docs/specification.md §4, §5, §8.3, §12 S02): the libcurl adapter, with no policy.
//
// The launcher starts it isolated (its own user, PID, mount, IPC and UTS namespaces, the host's network, a root
// that holds only the resolver's files from /etc, a seccomp filter) with the supervisor's frames on standard input
// and its own on standard output. It does what the supervisor asks and decides nothing: which URLs, which
// addresses, which headers and which limits are the supervisor's. Its requests (schemas/ipc-v1.json):
//
//   {"trust":{"bundle":BASE64}}      the PEM trust roots for every HTTPS connection; replied {}
//   {"resolve":{"host":NAME}}        the addresses of a domain; replied {"addresses":[TEXT, ...]}
//   {"fetch":REQUEST}                one HTTP exchange, connecting only to REQUEST's addresses
//   {"selfTest":{}}                  what the helper sees of its isolation (flint --self-test)
//
// and `cancel`, which ends a fetch. A fetch is replied {"status","url","headers"} when its response's headers are in,
// then its decoded body follows as chunks, the last with eof true; a failure before the reply is a reply with ok
// false, and after it the last chunk's error. Redirects are not followed: a 3xx is a response like any other, and
// the supervisor decides whether to ask for its Location. TLS chain and host verification are always on. Nothing
// is read from the environment, which the launcher empties.

#define _GNU_SOURCE
#include <arpa/inet.h>
#include <curl/curl.h>
#include <errno.h>
#include <netdb.h>
#include <nss.h>
#include <poll.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#include "frames.h"
#include "json.h"

#define MAX_TRANSFERS 8
#define MAX_HEADER_BYTES (64u * 1024)
#define CHUNK_BYTES (256u * 1024)
#define MAX_ADDRESSES 32

// ---------------------------------------------------------------------------------------------------------------
// Output.

const char program_name[] = "flint-network";

// Sends one frame of `kind` for request `id` with `payload` (a JSON object's text).
static void send_frame(const char *kind, uint64_t id, const struct text *payload) {
  struct text frame = {0};
  puts_text(&frame, "{\"v\":1,\"kind\":\"");
  puts_text(&frame, kind);
  puts_text(&frame, "\",\"id\":\"");
  put_u64(&frame, id);
  puts_text(&frame, "\",\"generation\":\"0\",\"payload\":");
  put(&frame, payload->bytes, payload->length);
  puts_text(&frame, "}");
  write_frame(&frame);
  free(frame.bytes);
}

static void send_failure(uint64_t id, const char *code, const char *message) {
  struct text p = {0};
  puts_text(&p, "{\"ok\":false,\"error\":{\"code\":\"");
  puts_text(&p, code);
  puts_text(&p, "\",\"message\":");
  put_string(&p, message, strlen(message));
  puts_text(&p, "}}");
  send_frame("reply", id, &p);
  free(p.bytes);
}

static void send_result(uint64_t id, bool streamed, const struct text *result) {
  struct text p = {0};
  puts_text(&p, streamed ? "{\"ok\":true,\"streamed\":true,\"result\":" : "{\"ok\":true,\"streamed\":false,\"result\":");
  put(&p, result->bytes, result->length);
  puts_text(&p, "}");
  send_frame("reply", id, &p);
  free(p.bytes);
}

// ---------------------------------------------------------------------------------------------------------------
// Transfers.

struct transfer {
  bool used;
  uint64_t id;
  CURL *easy;
  struct curl_slist *headers;
  struct curl_slist *resolve;
  unsigned char *body;
  char *url;
  // The final response's header lines, as name and value pairs, in order.
  struct text header_pairs;
  size_t header_count;
  size_t header_bytes;
  bool replied;
  uint64_t sequence;
  uint64_t received;
  uint64_t limit;
  struct text pending;
  // Why the transfer was stopped by a callback, if it was.
  const char *stopped_code;
  const char *stopped_message;
};

static struct transfer transfers[MAX_TRANSFERS];
static CURLM *multi;
static unsigned char *trust_bundle;
static size_t trust_length;

static uint64_t monotonic_ms(void) {
  struct timespec now;
  clock_gettime(CLOCK_MONOTONIC, &now);
  return (uint64_t)now.tv_sec * 1000 + (uint64_t)now.tv_nsec / 1000000;
}

static void send_chunk(struct transfer *t, bool eof, const char *code, const char *message) {
  struct text p = {0};
  puts_text(&p, "{\"sequence\":\"");
  put_u64(&p, t->sequence);
  puts_text(&p, "\",\"bytes\":");
  put_base64(&p, (const unsigned char *)t->pending.bytes, t->pending.length);
  puts_text(&p, eof ? ",\"eof\":true" : ",\"eof\":false");
  if (code != NULL) {
    puts_text(&p, ",\"error\":{\"code\":\"");
    puts_text(&p, code);
    puts_text(&p, "\",\"message\":");
    put_string(&p, message, strlen(message));
    puts_text(&p, "}");
  }
  puts_text(&p, "}");
  send_frame("chunk", t->id, &p);
  free(p.bytes);
  t->sequence++;
  t->pending.length = 0;
}

static void send_reply(struct transfer *t) {
  long status = 0;
  curl_easy_getinfo(t->easy, CURLINFO_RESPONSE_CODE, &status);
  struct text r = {0};
  puts_text(&r, "{\"status\":");
  put_u64(&r, (uint64_t)status);
  puts_text(&r, ",\"url\":");
  put_string(&r, t->url, strlen(t->url));
  puts_text(&r, ",\"headers\":[");
  if (t->header_pairs.length > 0) put(&r, t->header_pairs.bytes, t->header_pairs.length);
  puts_text(&r, "]}");
  send_result(t->id, true, &r);
  free(r.bytes);
  t->replied = true;
}

static void stop(struct transfer *t, const char *code, const char *message) {
  t->stopped_code = code;
  t->stopped_message = message;
}

static size_t on_header(char *data, size_t size, size_t count, void *user) {
  struct transfer *t = user;
  size_t n = size * count;
  t->header_bytes += n;
  if (t->header_bytes > MAX_HEADER_BYTES) {
    stop(t, "RESOURCE_LIMIT", "a response's headers exceed 64 KiB");
    return 0;
  }
  // A status line starts a response: an interim one's headers are dropped.
  if (n >= 5 && memcmp(data, "HTTP/", 5) == 0) {
    t->header_pairs.length = 0;
    t->header_count = 0;
    return n;
  }
  size_t end = n;
  while (end > 0 && (data[end - 1] == '\n' || data[end - 1] == '\r')) end--;
  if (end == 0) return n;
  char *colon = memchr(data, ':', end);
  if (colon == NULL) return n;
  size_t name_length = (size_t)(colon - data);
  size_t value_start = name_length + 1;
  while (value_start < end && (data[value_start] == ' ' || data[value_start] == '\t')) value_start++;
  size_t value_end = end;
  while (value_end > value_start && (data[value_end - 1] == ' ' || data[value_end - 1] == '\t')) value_end--;
  if (t->header_count > 0) put(&t->header_pairs, ",", 1);
  put(&t->header_pairs, "[", 1);
  put_string(&t->header_pairs, data, name_length);
  put(&t->header_pairs, ",", 1);
  put_string(&t->header_pairs, data + value_start, value_end - value_start);
  put(&t->header_pairs, "]", 1);
  t->header_count++;
  return n;
}

static size_t on_body(char *data, size_t size, size_t count, void *user) {
  struct transfer *t = user;
  size_t n = size * count;
  if (t->received + n > t->limit) {
    stop(t, "RESOURCE_LIMIT", "a response's body exceeds its limit");
    return 0;
  }
  t->received += n;
  if (!t->replied) send_reply(t);
  size_t at = 0;
  while (at < n) {
    size_t room = CHUNK_BYTES - t->pending.length;
    size_t take = n - at < room ? n - at : room;
    put(&t->pending, data + at, take);
    at += take;
    if (t->pending.length >= CHUNK_BYTES) send_chunk(t, false, NULL, NULL);
  }
  return n;
}

static void release(struct transfer *t) {
  if (t->easy != NULL) {
    curl_multi_remove_handle(multi, t->easy);
    curl_easy_cleanup(t->easy);
  }
  curl_slist_free_all(t->headers);
  curl_slist_free_all(t->resolve);
  free(t->body);
  free(t->url);
  free(t->header_pairs.bytes);
  free(t->pending.bytes);
  memset(t, 0, sizeof *t);
}

static const char *code_of(CURLcode result) {
  switch (result) {
    case CURLE_PEER_FAILED_VERIFICATION:
    case CURLE_SSL_CONNECT_ERROR:
    case CURLE_SSL_CERTPROBLEM:
    case CURLE_SSL_CIPHER:
    case CURLE_SSL_CACERT_BADFILE:
    case CURLE_SSL_ISSUER_ERROR:
    case CURLE_SSL_PINNEDPUBKEYNOTMATCH:
    case CURLE_SSL_INVALIDCERTSTATUS:
    case CURLE_SSL_ENGINE_INITFAILED:
    case CURLE_SSL_SHUTDOWN_FAILED:
    case CURLE_SSL_CRL_BADFILE:
    case CURLE_USE_SSL_FAILED:
      return "TLS_ERROR";
    case CURLE_OPERATION_TIMEDOUT:
      return "TIMEOUT";
    default:
      return "NETWORK_ERROR";
  }
}

// Ends a transfer whose exchange is over, with `result`.
static void finish(struct transfer *t, CURLcode result) {
  if (result == CURLE_OK) {
    if (!t->replied) send_reply(t);
    send_chunk(t, true, NULL, NULL);
  } else {
    const char *code = t->stopped_code != NULL ? t->stopped_code : code_of(result);
    const char *message = t->stopped_message != NULL ? t->stopped_message : curl_easy_strerror(result);
    if (t->replied) {
      send_chunk(t, true, code, message);
    } else {
      send_failure(t->id, code, message);
    }
  }
  release(t);
}

static struct transfer *transfer_of(uint64_t id) {
  for (int i = 0; i < MAX_TRANSFERS; i++) {
    if (transfers[i].used && transfers[i].id == id) return &transfers[i];
  }
  return NULL;
}

// ---------------------------------------------------------------------------------------------------------------
// Requests.

static void serve_trust(uint64_t id, const struct json *trust) {
  static const char *const members[] = {"bundle", NULL};
  size_t length;
  const char *text = json_string(trust, "bundle", &length);
  unsigned char *bundle;
  size_t bundle_length;
  if (!json_has_only(trust, members) || text == NULL || !base64_decode(text, length, &bundle, &bundle_length) ||
      bundle_length == 0) {
    send_failure(id, "INVALID_REQUEST", "trust needs a non-empty base64 bundle");
    return;
  }
  free(trust_bundle);
  trust_bundle = bundle;
  trust_length = bundle_length;
  struct text empty = {0};
  puts_text(&empty, "{}");
  send_result(id, false, &empty);
  free(empty.bytes);
}

static void serve_resolve(uint64_t id, const struct json *resolve) {
  static const char *const members[] = {"host", NULL};
  size_t length;
  const char *host = json_string(resolve, "host", &length);
  if (!json_has_only(resolve, members) || host == NULL || length == 0 || strlen(host) != length) {
    send_failure(id, "INVALID_REQUEST", "resolve needs a host");
    return;
  }
  struct addrinfo hints = {.ai_family = AF_UNSPEC, .ai_socktype = SOCK_STREAM}, *found = NULL;
  int failure = getaddrinfo(host, NULL, &hints, &found);
  if (failure != 0) {
    send_failure(id, "NETWORK_ERROR", gai_strerror(failure));
    return;
  }
  struct text r = {0};
  puts_text(&r, "{\"addresses\":[");
  char seen[MAX_ADDRESSES][INET6_ADDRSTRLEN];
  int count = 0;
  for (struct addrinfo *a = found; a != NULL && count < MAX_ADDRESSES; a = a->ai_next) {
    char address[INET6_ADDRSTRLEN];
    const void *raw = a->ai_family == AF_INET ? (const void *)&((struct sockaddr_in *)a->ai_addr)->sin_addr
                      : a->ai_family == AF_INET6 ? (const void *)&((struct sockaddr_in6 *)a->ai_addr)->sin6_addr
                                                 : NULL;
    if (raw == NULL || inet_ntop(a->ai_family, raw, address, sizeof address) == NULL) continue;
    bool repeated = false;
    for (int i = 0; i < count; i++) {
      if (strcmp(seen[i], address) == 0) repeated = true;
    }
    if (repeated) continue;
    strcpy(seen[count], address);
    if (count > 0) puts_text(&r, ",");
    put_string(&r, address, strlen(address));
    count++;
  }
  freeaddrinfo(found);
  puts_text(&r, "]}");
  if (count == 0) {
    send_failure(id, "NETWORK_ERROR", "the host has no address");
  } else {
    send_result(id, false, &r);
  }
  free(r.bytes);
}

static bool add_header(struct curl_slist **list, const char *line) {
  struct curl_slist *grown = curl_slist_append(*list, line);
  if (grown == NULL) return false;
  *list = grown;
  return true;
}

// Whether a header field's name and value are safe to put in a request line by line: no CR, LF or NUL, a name of
// token characters.
static bool header_ok(const char *name, size_t name_length, const char *value, size_t value_length) {
  if (name_length == 0) return false;
  for (size_t i = 0; i < name_length; i++) {
    unsigned char c = (unsigned char)name[i];
    if (c <= ' ' || c >= 0x7f || strchr("()<>@,;:\\\"/[]?={}", c) != NULL) return false;
  }
  for (size_t i = 0; i < value_length; i++) {
    unsigned char c = (unsigned char)value[i];
    if (c == '\r' || c == '\n' || c == '\0') return false;
  }
  return true;
}

static const char *setup_fetch(struct transfer *t, const struct json *fetch) {
  static const char *const members[] = {"sourceOrigin", "url", "method", "headers", "body", "destination",
                                        "redirectCount", "deadlineMs", "addresses", "maxBodyBytes", NULL};
  if (!json_has_only(fetch, members)) return "a fetch has the members of ipc-v1.json's fetchRequest";
  size_t url_length, method_length, body_text_length;
  const char *url = json_string(fetch, "url", &url_length);
  const char *method = json_string(fetch, "method", &method_length);
  const char *body_text = json_string(fetch, "body", &body_text_length);
  uint64_t deadline, limit, redirects;
  if (url == NULL || strlen(url) != url_length || method == NULL || body_text == NULL ||
      !json_counter(fetch, "deadlineMs", &deadline) || !json_integer(fetch, "maxBodyBytes", 16u * 1024 * 1024, &limit) ||
      !json_integer(fetch, "redirectCount", 10, &redirects)) {
    return "a fetch's url, method, body, deadlineMs, maxBodyBytes or redirectCount is malformed";
  }
  size_t body_length;
  if (!base64_decode(body_text, body_text_length, &t->body, &body_length)) return "a fetch's body is not base64";
  t->url = strdup(url);
  t->limit = limit;
  t->easy = curl_easy_init();
  if (t->url == NULL || t->easy == NULL) return "out of memory";
  CURL *e = t->easy;

  // Where to connect: the supervisor's checked addresses for the URL's host and port, and nowhere else.
  CURLU *parts = curl_url();
  char *host = NULL, *port = NULL;
  if (parts == NULL || curl_url_set(parts, CURLUPART_URL, url, CURLU_NON_SUPPORT_SCHEME) != CURLUE_OK ||
      curl_url_get(parts, CURLUPART_HOST, &host, 0) != CURLUE_OK ||
      curl_url_get(parts, CURLUPART_PORT, &port, CURLU_DEFAULT_PORT) != CURLUE_OK) {
    curl_free(host);
    curl_free(port);
    curl_url_cleanup(parts);
    return "a fetch's url is not one that curl reads";
  }
  struct text pin = {0};
  puts_text(&pin, host);
  puts_text(&pin, ":");
  puts_text(&pin, port);
  puts_text(&pin, ":");
  curl_free(host);
  curl_free(port);
  curl_url_cleanup(parts);
  const struct json *addresses = json_member(fetch, "addresses");
  int count = 0;
  for (const struct json *a = addresses != NULL && addresses->kind == JSON_ARRAY ? addresses->first : NULL; a != NULL;
       a = a->next) {
    unsigned char raw[sizeof(struct in6_addr)];
    bool six = a->kind == JSON_STRING && inet_pton(AF_INET6, a->text, raw) == 1;
    bool four = a->kind == JSON_STRING && inet_pton(AF_INET, a->text, raw) == 1;
    if (!six && !four) {
      free(pin.bytes);
      return "a fetch's addresses must be IP addresses";
    }
    if (count > 0) puts_text(&pin, ",");
    if (six) puts_text(&pin, "[");
    puts_text(&pin, a->text);
    if (six) puts_text(&pin, "]");
    count++;
  }
  if (count == 0) {
    free(pin.bytes);
    return "a fetch needs at least one address";
  }
  bool pinned = add_header(&t->resolve, pin.bytes);
  free(pin.bytes);
  if (!pinned) return "out of memory";

  const struct json *headers = json_member(fetch, "headers");
  if (headers == NULL || headers->kind != JSON_ARRAY) return "a fetch's headers must be an array";
  for (const struct json *h = headers->first; h != NULL; h = h->next) {
    const struct json *name = h->kind == JSON_ARRAY ? h->first : NULL;
    const struct json *value = name != NULL ? name->next : NULL;
    if (name == NULL || value == NULL || value->next != NULL || name->kind != JSON_STRING ||
        value->kind != JSON_STRING || !header_ok(name->text, name->length, value->text, value->length)) {
      return "a fetch's header is not a [name, value] that HTTP allows";
    }
    struct text line = {0};
    put(&line, name->text, name->length);
    // "Name;" is curl's spelling of a header with an empty value; "Name:" would remove the header instead.
    if (value->length == 0) {
      puts_text(&line, ";");
    } else {
      puts_text(&line, ": ");
      put(&line, value->text, value->length);
    }
    bool added = add_header(&t->headers, line.bytes);
    free(line.bytes);
    if (!added) return "out of memory";
  }
  // curl's own headers that the supervisor did not ask for.
  if (!add_header(&t->headers, "Accept:") || !add_header(&t->headers, "Expect:")) return "out of memory";

  uint64_t now = monotonic_ms();
  if (deadline <= now) {
    stop(t, "TIMEOUT", "the request's deadline has passed");
    return "the request's deadline has passed";
  }
  long timeout = deadline - now > 0x7fffffff ? 0x7fffffff : (long)(deadline - now);
  // curl is built without proxy support (deps.lock), so it uses no proxy, from the environment or anywhere else.
#define SET(option, value)                                                         \
  if (curl_easy_setopt(e, option, value) != CURLE_OK) return "curl refused " #option;
  SET(CURLOPT_URL, url)
  SET(CURLOPT_PROTOCOLS_STR, "http,https")
  SET(CURLOPT_FOLLOWLOCATION, 0L)
  SET(CURLOPT_RESOLVE, t->resolve)
  SET(CURLOPT_HTTPHEADER, t->headers)
  SET(CURLOPT_ACCEPT_ENCODING, "gzip")
  SET(CURLOPT_HTTP_VERSION, (long)CURL_HTTP_VERSION_2TLS)
  SET(CURLOPT_SSLVERSION, (long)CURL_SSLVERSION_TLSv1_2)
  SET(CURLOPT_SSL_VERIFYPEER, 1L)
  SET(CURLOPT_SSL_VERIFYHOST, 2L)
  SET(CURLOPT_TIMEOUT_MS, timeout)
  SET(CURLOPT_NOSIGNAL, 1L)
  SET(CURLOPT_HEADERFUNCTION, on_header)
  SET(CURLOPT_HEADERDATA, t)
  SET(CURLOPT_WRITEFUNCTION, on_body)
  SET(CURLOPT_WRITEDATA, t)
  bool set = true;
  if (set && trust_bundle != NULL) {
    struct curl_blob blob = {.data = trust_bundle, .len = trust_length, .flags = CURL_BLOB_COPY};
    set = curl_easy_setopt(e, CURLOPT_CAINFO_BLOB, &blob) == CURLE_OK;
  }
  if (!set) return "curl refused an option";
  if (trust_bundle == NULL && strncmp(url, "https:", 6) == 0) return "no trust roots have been given";

  // The method, and the body for those that send one.
  if (memcmp(method, "GET", 4) == 0) {
    set = curl_easy_setopt(e, CURLOPT_HTTPGET, 1L) == CURLE_OK;
  } else if (memcmp(method, "HEAD", 5) == 0) {
    set = curl_easy_setopt(e, CURLOPT_NOBODY, 1L) == CURLE_OK;
  } else if (memcmp(method, "POST", 5) == 0 || memcmp(method, "PUT", 4) == 0 || memcmp(method, "PATCH", 6) == 0 ||
             memcmp(method, "DELETE", 7) == 0 || memcmp(method, "OPTIONS", 8) == 0) {
    set = curl_easy_setopt(e, CURLOPT_CUSTOMREQUEST, method) == CURLE_OK;
    // curl sends a request again, unasked, if a connection it reused turns out closed (F02: no transparent retry
    // of a request that is not idempotent): POST and PATCH never reuse one.
    if (set && (memcmp(method, "POST", 5) == 0 || memcmp(method, "PATCH", 6) == 0)) {
      set = curl_easy_setopt(e, CURLOPT_FRESH_CONNECT, 1L) == CURLE_OK;
    }
    if (set && (body_length > 0 || memcmp(method, "POST", 5) == 0 || memcmp(method, "PUT", 4) == 0 ||
                memcmp(method, "PATCH", 6) == 0)) {
      set = curl_easy_setopt(e, CURLOPT_POSTFIELDSIZE_LARGE, (curl_off_t)body_length) == CURLE_OK &&
            curl_easy_setopt(e, CURLOPT_POSTFIELDS, (const char *)t->body) == CURLE_OK;
    }
  } else {
    return "a fetch's method is not one of ipc-v1.json's";
  }
  if (!set) return "curl refused an option";
  (void)redirects;
  return NULL;
}

static void serve_fetch(uint64_t id, const struct json *fetch) {
  struct transfer *t = NULL;
  for (int i = 0; i < MAX_TRANSFERS && t == NULL; i++) {
    if (!transfers[i].used) t = &transfers[i];
  }
  if (t == NULL) {
    send_failure(id, "RESOURCE_LIMIT", "more than 8 fetches at once");
    return;
  }
  memset(t, 0, sizeof *t);
  t->used = true;
  t->id = id;
  const char *problem = setup_fetch(t, fetch);
  if (problem != NULL) {
    send_failure(id, t->stopped_code != NULL ? t->stopped_code : "INVALID_REQUEST", problem);
    release(t);
    return;
  }
  if (curl_multi_add_handle(multi, t->easy) != CURLM_OK) {
    send_failure(id, "INTERNAL", "curl refused the transfer");
    release(t);
  }
}

// flint --self-test: what the helper sees of its isolation, each a system call's answer (a negative error number
// for a refusal). Executing "/" fails whatever the filter says, so the check never replaces the helper. Reading a
// link is asked of the kernel directly, in both its forms: readlinkat, which glibc's start-up makes, and readlink.
static long answer_of(long result) { return result < 0 ? -(long)errno : result; }

static void serve_self_test(uint64_t id) {
  struct text r = {0};
  puts_text(&r, "{\"pid\":");
  put_u64(&r, (uint64_t)getpid());
  puts_text(&r, ",\"parentPid\":");
  put_u64(&r, (uint64_t)getppid());
  puts_text(&r, ",\"uid\":");
  put_u64(&r, (uint64_t)getuid());
  char number[32];
  snprintf(number, sizeof number, "%ld", answer_of(prctl(PR_GET_NO_NEW_PRIVS, 0, 0, 0, 0)));
  puts_text(&r, ",\"noNewPrivs\":");
  puts_text(&r, number);
  int opened = open("/etc/passwd", O_RDONLY | O_CLOEXEC);
  snprintf(number, sizeof number, "%ld", answer_of(opened));
  if (opened >= 0) close(opened);
  puts_text(&r, ",\"openPasswd\":");
  puts_text(&r, number);
  char *const no_arguments[] = {NULL};
  snprintf(number, sizeof number, "%ld", answer_of(execve("/", no_arguments, no_arguments)));
  puts_text(&r, ",\"exec\":");
  puts_text(&r, number);
  int sock = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
  struct sockaddr_in any = {.sin_family = AF_INET};
  long bound = sock < 0 ? answer_of(sock) : answer_of(bind(sock, (struct sockaddr *)&any, sizeof any));
  if (sock >= 0) close(sock);
  snprintf(number, sizeof number, "%ld", bound);
  puts_text(&r, ",\"bind\":");
  puts_text(&r, number);
  char link[256];
  snprintf(number, sizeof number, "%ld", answer_of(syscall(SYS_readlink, "/proc/self/exe", link, sizeof link)));
  puts_text(&r, ",\"readlink\":");
  puts_text(&r, number);
  snprintf(number, sizeof number, "%ld",
           answer_of(syscall(SYS_readlinkat, AT_FDCWD, "/proc/self/exe", link, sizeof link)));
  puts_text(&r, ",\"readlinkat\":");
  puts_text(&r, number);
  puts_text(&r, "}");
  send_result(id, false, &r);
  free(r.bytes);
}

// Serves one frame. A frame that is not a request or cancel of ipc-v1.json ends the helper with status 2: the
// supervisor sees its channel end.
static void serve(const char *body, size_t length) {
  struct json *frame = json_parse(body, length);
  static const char *const members[] = {"v", "kind", "id", "generation", "payload", NULL};
  uint64_t version, id, generation;
  size_t kind_length;
  const char *kind = json_string(frame, "kind", &kind_length);
  const struct json *payload = json_member(frame, "payload");
  if (frame == NULL || !json_has_only(frame, members) || !json_integer(frame, "v", 1, &version) || version != 1 ||
      !json_counter(frame, "id", &id) || !json_counter(frame, "generation", &generation) || generation != 0 ||
      kind == NULL || payload == NULL || payload->kind != JSON_OBJECT) {
    quit(2, "a frame that is not the internal protocol's");
  }
  if (strcmp(kind, "cancel") == 0) {
    struct transfer *t = transfer_of(id);
    if (t != NULL) {
      stop(t, "NETWORK_ERROR", "the request was cancelled");
      finish(t, CURLE_ABORTED_BY_CALLBACK);
    }
  } else if (strcmp(kind, "request") == 0) {
    const struct json *only = payload->first;
    if (only == NULL || only->next != NULL || transfer_of(id) != NULL) {
      quit(2, "a request must have one operation and a fresh id");
    }
    if (only->key_length == 5 && memcmp(only->key, "trust", 5) == 0) {
      serve_trust(id, only);
    } else if (only->key_length == 7 && memcmp(only->key, "resolve", 7) == 0) {
      serve_resolve(id, only);
    } else if (only->key_length == 8 && memcmp(only->key, "selfTest", 8) == 0) {
      serve_self_test(id);
    } else if (only->key_length == 5 && memcmp(only->key, "fetch", 5) == 0) {
      serve_fetch(id, only);
    } else {
      quit(2, "an operation that the helper does not know");
    }
  } else {
    quit(2, "a kind that the supervisor may not send it");
  }
  json_free(frame);
}

// ---------------------------------------------------------------------------------------------------------------
// The loop.

static struct text input;

int main(void) {
  // Hosts resolve through glibc's own files and DNS sources only. Any other source that a host's nsswitch.conf
  // names (mdns4_minimal, say) is a shared module that the static glibc would load: one built for the host's own
  // glibc, which fails glibc's start-up assertions and ends the helper.
  if (__nss_configure_lookup("hosts", "files dns") != 0) quit(4, "the resolver's sources could not be set");
  if (curl_global_init(CURL_GLOBAL_DEFAULT) != CURLE_OK || (multi = curl_multi_init()) == NULL) {
    fputs("flint-network: curl did not start\n", stderr);
    return 4;
  }
  curl_multi_setopt(multi, CURLMOPT_MAX_TOTAL_CONNECTIONS, (long)MAX_TRANSFERS);
  bool open = true;
  while (open) {
    int running = 0;
    curl_multi_perform(multi, &running);
    CURLMsg *message;
    int left;
    while ((message = curl_multi_info_read(multi, &left)) != NULL) {
      if (message->msg != CURLMSG_DONE) continue;
      for (int i = 0; i < MAX_TRANSFERS; i++) {
        if (transfers[i].used && transfers[i].easy == message->easy_handle) {
          finish(&transfers[i], message->data.result);
          break;
        }
      }
    }
    struct curl_waitfd standard_input = {.fd = 0, .events = CURL_WAIT_POLLIN};
    int ready = 0;
    if (curl_multi_poll(multi, &standard_input, 1, 1000, &ready) != CURLM_OK) {
      fputs("flint-network: waiting failed\n", stderr);
      return 4;
    }
    // curl reports only POLLIN of an extra descriptor, so the end of input (POLLHUP alone) is looked for here.
    struct pollfd own = {.fd = 0, .events = POLLIN};
    if (poll(&own, 1, 0) > 0 && (own.revents & (POLLIN | POLLHUP | POLLERR))) {
      char buffer[65536];
      ssize_t got = read(0, buffer, sizeof buffer);
      if (got < 0 && errno == EINTR) continue;
      if (got <= 0) {
        open = false;
      } else {
        put(&input, buffer, (size_t)got);
        serve_frames(&input, serve);
      }
    }
  }
  for (int i = 0; i < MAX_TRANSFERS; i++) {
    if (transfers[i].used) release(&transfers[i]);
  }
  curl_multi_cleanup(multi);
  curl_global_cleanup();
  return input.length == 0 ? 0 : 2;
}
