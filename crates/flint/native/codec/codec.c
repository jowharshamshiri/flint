// flint's codec and font helper (docs/specification.md §4, §5, §8.3, F11): the adapter over libpng, libjpeg-turbo,
// Little CMS, FreeType, HarfBuzz, FriBidi and woff2, with no browser semantics.
//
// The launcher starts it isolated (its own user, PID, network, mount, IPC and UTS namespaces, a read-only root that
// holds only the bundled fonts in /fonts, a seccomp filter that refuses every socket) with the supervisor's frames
// on standard input and its own on standard output; its one argument is the folder of the bundled fonts. It reads
// nothing but those fonts and the bytes that the jobs carry, and every input is bounded before it is decoded. It
// decides nothing: which font a text uses, where lines break and how runs are ordered are layout's, in Rattle.
//
// Each renderJob (schemas/ipc-v1.json) is answered by one renderReply, in the order the jobs came: on success
// {"ok":true,"streamed","result":{NAME:{...}}}, the result's one member named in the list below, and otherwise
// {"ok":false,"error":{"code","message"}}. The jobs and the results' names:
//
//   selfTest {}                                   → selfTest, what the helper sees of its isolation (--self-test)
//   part {bytes}                                  → part, the first bytes of the file of the next decodeImage or loadFont
//   decodeImage {mime, bytes}                     → image, a PNG or JPEG as premultiplied sRGB RGBA8, streamed
//   encodePng {width, height, bytes}              → rows, while rows of the picture are to come in jobs after it, then png,
//                                                   premultiplied RGBA8 as a PNG, streamed
//   loadFont {bytes}                              → font, a TrueType, OpenType or WOFF2 font's fontId
//   unloadFont {fontId}                           → font, forgetting a loaded font
//   fontMetrics {fontId, size, variations}        → metrics, the font's metrics at a size
//   fontFeatures {fontId}                         → features, the GSUB feature tags the font lists
//   fontAxes {fontId}                             → axes, the variation axis tags the font's fvar lists
//   covers {fontId, codePoints}                   → covers, which code points the font has a glyph for, a variation
//                                                   selector with the one before it
//   shapeText {fontId, size, codePoints, before, after, direction, script, language, features, variations}
//                                                 → glyphs, HarfBuzz's glyphs for a run of one font and direction
//   rasterGlyph {fontId, glyphId, size, x, variations}
//                                                 → mask, one glyph's 8-bit coverage, its pen x/64 px right of a
//                                                    pixel corner, its outline grid-fitted vertically
//   bidiLevels {codePoints, direction}            → bidi, one paragraph's embedding levels (UAX #9, FriBidi)
//
// Lengths, sizes and positions are integers in 1/64 px (FreeType's 26.6), at 1 px per CSS px. A job whose bytes do
// not decode is answered with UNSUPPORTED, one over a limit with RESOURCE_LIMIT; a frame that is not the protocol's
// ends the helper with status 2, as the supervisor sees its channel end.

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <setjmp.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_OUTLINE_H
#include FT_MULTIPLE_MASTERS_H
#include <fribidi.h>
#include <harfbuzz/hb-ft.h>
#include <harfbuzz/hb-ot.h>
#include <harfbuzz/hb.h>
#include <jpeglib.h>
#include <lcms2.h>
#include <math.h>
#include <png.h>

#include "frames.h"
#include "json.h"
#include "woff2_decode.h"

const char program_name[] = "flint_codec";

// Limits (§11: a decoded resource is at most 16 MiB; §8.3: a chunk at most 1 MiB, a stream at most 32 MiB).
#define DECODED_BYTES (16u * 1024 * 1024)
#define CHUNK_BYTES (1024u * 1024)
#define STREAM_BYTES (32u * 1024 * 1024)
#define LOADED_FONTS 64
#define LOADED_FONT_BYTES (64u * 1024 * 1024)
// A size is at most 4096 px; a glyph's coverage at most 4 MiB; a run at most 65536 code points, and a
// paragraph whose directions are asked for 262144.
#define MAX_SIZE (4096 * 64)
#define MASK_BYTES (4u * 1024 * 1024)
#define MAX_CODE_POINTS 65536
#define MAX_PARAGRAPH 262144
#define MAX_LANGUAGE 64
#define MAX_FEATURES 64
#define MAX_CONTEXT 16
// A job sets at most 16 variation axes, each at most 32768 units (an axis value is a 16.16 number) either way; a
// font has at most 64 axes that the helper reads.
#define MAX_VARIATIONS 16
#define MAX_AXIS_VALUE 32768000u
#define MAX_AXES 64

// ---------------------------------------------------------------------------------------------------------------
// Replies.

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

// Replies to job `id` with `result`, the text of one JSON member: "name":{...}. If `streamed`, chunks follow.
static void send_result(uint64_t id, bool streamed, const struct text *result) {
  struct text p = {0};
  puts_text(&p, streamed ? "{\"ok\":true,\"streamed\":true,\"result\":{"
                         : "{\"ok\":true,\"streamed\":false,\"result\":{");
  put(&p, result->bytes, result->length);
  puts_text(&p, "}}");
  send_frame("renderReply", id, &p);
  free(p.bytes);
}

static void send_error(uint64_t id, const char *code, const char *message) {
  struct text p = {0};
  puts_text(&p, "{\"ok\":false,\"error\":{\"code\":\"");
  puts_text(&p, code);
  puts_text(&p, "\",\"message\":");
  put_string(&p, message, strlen(message));
  puts_text(&p, "}}");
  send_frame("renderReply", id, &p);
  free(p.bytes);
}

// Streams `n` bytes as the chunks of job `id`, at most 1 MiB each, the last with eof true. An empty stream is one
// empty chunk.
static void send_chunks(uint64_t id, const unsigned char *bytes, size_t n) {
  uint64_t sequence = 0;
  size_t at = 0;
  do {
    size_t part = n - at < CHUNK_BYTES ? n - at : CHUNK_BYTES;
    struct text p = {0};
    puts_text(&p, "{\"sequence\":\"");
    put_u64(&p, sequence++);
    puts_text(&p, "\",\"bytes\":");
    put_base64(&p, bytes + at, part);
    puts_text(&p, at + part == n ? ",\"eof\":true}" : ",\"eof\":false}");
    send_frame("chunk", id, &p);
    free(p.bytes);
    at += part;
  } while (at < n);
}

// ---------------------------------------------------------------------------------------------------------------
// Reading jobs. A job's members are checked exactly; anything else is a frame that is not the protocol's.

static _Noreturn void malformed(const char *what) { quit(2, what); }

static void only(const struct json *object, const char *const *names, const char *job) {
  if (object == NULL || object->kind != JSON_OBJECT || !json_has_only(object, names)) {
    char what[96];
    snprintf(what, sizeof what, "a %s job with other members than its own", job);
    malformed(what);
  }
}

static uint64_t natural(const struct json *object, const char *name, uint64_t low, uint64_t high) {
  uint64_t value;
  if (!json_integer(object, name, high, &value) || value < low) {
    char what[96];
    snprintf(what, sizeof what, "%s is not an integer from %llu to %llu", name, (unsigned long long)low,
             (unsigned long long)high);
    malformed(what);
  }
  return value;
}

static uint64_t counter(const struct json *object, const char *name) {
  uint64_t value;
  if (!json_counter(object, name, &value)) {
    char what[64];
    snprintf(what, sizeof what, "%s is not a counter", name);
    malformed(what);
  }
  return value;
}

// A base64 member's bytes (to free), at most `limit` of them; NULL if there are more.
static unsigned char *bytes_of(const struct json *object, const char *name, size_t limit, size_t *length) {
  size_t text_length;
  const char *text = json_string(object, name, &text_length);
  if (text == NULL) malformed("a job's bytes are not a string");
  if (text_length / 4 * 3 > limit + 2) return NULL;
  unsigned char *bytes;
  if (!base64_decode(text, text_length, &bytes, length)) malformed("a job's bytes are not canonical base64");
  if (*length > limit) {
    free(bytes);
    return NULL;
  }
  return bytes;
}

// The bytes that `part` jobs brought, which the next job with a file takes: a file may be longer than a frame has room for as text.
static struct text parts;

static void serve_part(uint64_t id, const struct json *job) {
  static const char *const names[] = {"bytes", NULL};
  only(job, names, "part");
  size_t length;
  unsigned char *bytes = bytes_of(job, "bytes", DECODED_BYTES, &length);
  if (bytes == NULL || parts.length + length > DECODED_BYTES) {
    free(bytes);
    free(parts.bytes);
    parts = (struct text){0};
    send_error(id, "RESOURCE_LIMIT", "a file's bytes are more than 16 MiB");
    return;
  }
  put(&parts, bytes, length);
  free(bytes);
  struct text r = {0};
  puts_text(&r, "\"part\":{}");
  send_result(id, false, &r);
  free(r.bytes);
}

// The bytes of a job's file (to free): those of the parts before it, and its own; NULL if they are more than DECODED_BYTES.
static unsigned char *file_of(const struct json *job, size_t *length) {
  unsigned char *own = bytes_of(job, "bytes", DECODED_BYTES, length);
  if (parts.length == 0) return own;
  struct text whole = parts;
  parts = (struct text){0};
  if (own == NULL || whole.length + *length > DECODED_BYTES) {
    free(own);
    free(whole.bytes);
    return NULL;
  }
  put(&whole, own, *length);
  free(own);
  *length = whole.length;
  return (unsigned char *)whole.bytes;
}

// A member that is an array of Unicode scalar values (to free), with at most `most` of them; NULL if there are more.
static uint32_t *code_points_named(const struct json *object, const char *name, size_t most, size_t *count) {
  const struct json *array = json_member(object, name);
  if (array == NULL || array->kind != JSON_ARRAY) malformed("a list of code points is not an array");
  size_t n = 0;
  for (const struct json *v = array->first; v != NULL; v = v->next) n++;
  if (n > most) return NULL;
  uint32_t *points = malloc((n == 0 ? 1 : n) * sizeof *points);
  if (points == NULL) quit(4, "out of memory");
  size_t i = 0;
  for (const struct json *v = array->first; v != NULL; v = v->next) {
    uint64_t c;
    if (!json_natural(v, 0x10ffff, &c) || (c >= 0xd800 && c <= 0xdfff)) {
      malformed("a list of code points holds what is not a Unicode scalar value");
    }
    points[i++] = (uint32_t)c;
  }
  *count = n;
  return points;
}

static uint32_t *code_points_of(const struct json *object, size_t *count) {
  return code_points_named(object, "codePoints", MAX_CODE_POINTS, count);
}

// ---------------------------------------------------------------------------------------------------------------
// Images.

// The helper's memory is bounded (native/launcher), and what a page's file asks for is no reason to end.
static const char no_room[] = "there is no memory left to decode it with";

static uint8_t premultiply(uint8_t c, uint8_t a) { return (uint8_t)(((unsigned)c * a + 127) / 255); }

// Sends `pixels` (premultiplied RGBA8, width × height) as job `id`'s image.
static void send_image(uint64_t id, unsigned width, unsigned height, const unsigned char *pixels) {
  struct text r = {0};
  puts_text(&r, "\"image\":{\"width\":");
  put_u64(&r, width);
  puts_text(&r, ",\"height\":");
  put_u64(&r, height);
  puts_text(&r, ",\"stride\":");
  put_u64(&r, (uint64_t)width * 4);
  puts_text(&r, "}");
  send_result(id, true, &r);
  free(r.bytes);
  send_chunks(id, pixels, (size_t)width * height * 4);
}

// Whether an image of width × height fits the decoded budget, as RGBA8.
static bool fits(uint64_t width, uint64_t height) {
  return width > 0 && height > 0 && width <= DECODED_BYTES / 4 && height * width * 4 <= DECODED_BYTES;
}

// --- Color management (CSS Color 4 §4.2, §4.3). ------------------------------------------------------------------
//
// A tagged image is converted to sRGB, the color space Flint paints in, with the relative colorimetric intent: from
// its ICC profile (PNG's iCCP, JPEG's APP2 ICC_PROFILE), its PNG cICP code points, or its PNG gAMA and cHRM. An
// untagged image, an sRGB one (PNG's sRGB chunk, or a gAMA of 45455, PNG 3's sRGB value, with no cHRM or sRGB's),
// and one whose tag is invalid or not supported, are taken as sRGB unchanged. A PNG's tags take precedence in the
// order PNG 3 §4.3 gives: cICP, iCCP, sRGB, then gAMA and cHRM.

static void cms_quiet(cmsContext context, cmsUInt32Number code, const char *text) {
  (void)context, (void)code, (void)text;
}

// The transform from `profile` (taken) to sRGB of pixels laid out as `format`, or NULL if the profile does not
// describe such pixels or Little CMS cannot transform from it.
static cmsHTRANSFORM to_srgb(cmsHPROFILE profile, cmsUInt32Number format, cmsUInt32Number output) {
  if (profile == NULL) return NULL;
  cmsHPROFILE srgb = cmsCreate_sRGBProfile();
  cmsHTRANSFORM t = NULL;
  if (srgb != NULL) t = cmsCreateTransform(profile, format, srgb, output, INTENT_RELATIVE_COLORIMETRIC, 0);
  if (srgb != NULL) cmsCloseProfile(srgb);
  cmsCloseProfile(profile);
  return t;
}

// The transform for an ICC profile's bytes on RGBA8 pixels (whose R holds the gray of a gray image) of the kind
// `kind` (cmsSigRgbData or cmsSigGrayData), or NULL if the profile is invalid or of another color space.
static cmsHTRANSFORM icc_transform(const unsigned char *profile_bytes, size_t length, cmsColorSpaceSignature kind) {
  if (length == 0 || length > DECODED_BYTES) return NULL;
  cmsHPROFILE profile = cmsOpenProfileFromMem(profile_bytes, (cmsUInt32Number)length);
  if (profile == NULL) return NULL;
  if (cmsGetColorSpace(profile) != kind) {
    cmsCloseProfile(profile);
    return NULL;
  }
  cmsUInt32Number format = kind == cmsSigGrayData
                               ? (COLORSPACE_SH(PT_GRAY) | CHANNELS_SH(1) | BYTES_SH(1) | EXTRA_SH(3))
                               : TYPE_RGBA_8;
  return to_srgb(profile, format, TYPE_RGB_8);
}

// Converts `count` RGBA8 pixels through `t` in place, keeping their alpha.
static void apply_rgba(cmsHTRANSFORM t, unsigned char *pixels, size_t count) {
  unsigned char row[3 * 1024];
  for (size_t at = 0; at < count;) {
    size_t n = count - at < 1024 ? count - at : 1024;
    cmsDoTransform(t, pixels + at * 4, row, (cmsUInt32Number)n);
    for (size_t i = 0; i < n; i++) memcpy(pixels + (at + i) * 4, row + i * 3, 3);
    at += n;
  }
}

// A transfer function of ITU-T H.273's table 3 (its code), from a nonlinear signal to linear light where 1 is the
// SDR white, applied to an RGB triple: SDR curves per channel; PQ (16) and HLG (18) as ITU-R BT.2100 gives them,
// with ITU-R BT.2408's reference white of 203 cd/m² as 1 and HLG's nominal peak of 1000 cd/m², what is brighter
// clipped. BT.709's curve (1, 6, 14, 15) is taken as BT.1886's display gamma of 2.4.
static void to_linear(int transfer, double rgb[3]) {
  if (transfer == 18) {
    const double a = 0.17883277, b = 1 - 4 * a, c = 0.5 - a * log(4 * a);
    double scene[3];
    for (int k = 0; k < 3; k++) {
      double e = rgb[k] < 0 ? 0 : rgb[k];
      scene[k] = e <= 0.5 ? e * e / 3 : (exp((e - c) / a) + b) / 12;
    }
    double ys = 0.2627 * scene[0] + 0.6780 * scene[1] + 0.0593 * scene[2];
    double scale = ys > 0 ? 1000 * pow(ys, 0.2) / 203 : 0;
    for (int k = 0; k < 3; k++) rgb[k] = scene[k] * scale;
  } else {
    for (int k = 0; k < 3; k++) {
      double e = rgb[k] < 0 ? 0 : rgb[k] > 1 ? 1 : rgb[k];
      switch (transfer) {
        case 13: rgb[k] = e <= 0.04045 ? e / 12.92 : pow((e + 0.055) / 1.055, 2.4); break;
        case 8: rgb[k] = e; break;
        case 4: rgb[k] = pow(e, 2.2); break;
        case 5: rgb[k] = pow(e, 2.8); break;
        case 16: {
          const double m1 = 2610.0 / 16384, m2 = 2523.0 / 4096 * 128, c1 = 3424.0 / 4096, c2 = 2413.0 / 4096 * 32,
                       c3 = 2392.0 / 4096 * 32;
          double p = pow(e, 1 / m2);
          double n = p - c1 > 0 ? p - c1 : 0;
          rgb[k] = pow(n / (c2 - c3 * p), 1 / m1) * 10000 / 203;
          break;
        }
        default: rgb[k] = pow(e, 2.4); break;
      }
    }
  }
  for (int k = 0; k < 3; k++) rgb[k] = rgb[k] < 0 ? 0 : rgb[k] > 1 ? 1 : rgb[k];
}

static bool known_transfer(int transfer) {
  switch (transfer) {
    case 1: case 4: case 5: case 6: case 8: case 13: case 14: case 15: case 16: case 18: return true;
    default: return false;
  }
}

// The transform from linear light of the given white point and primaries to sRGB, on float RGB.
static cmsHTRANSFORM linear_transform(const cmsCIExyY *white, const cmsCIExyYTRIPLE *primaries) {
  cmsToneCurve *linear = cmsBuildGamma(NULL, 1.0);
  if (linear == NULL) return NULL;
  cmsToneCurve *curves[3] = {linear, linear, linear};
  cmsHPROFILE profile = cmsCreateRGBProfile(white, primaries, curves);
  cmsFreeToneCurve(linear);
  return to_srgb(profile, TYPE_RGB_FLT, TYPE_RGB_8);
}

// Converts `count` RGBA8 pixels in place: each sample a signal of `transfer` (an H.273 code, or 0 for a pure power
// of `gamma`), of the narrow range 16–235 unless `full`, to linear light, then through `t` to sRGB.
static void apply_linear(cmsHTRANSFORM t, int transfer, double gamma, bool full, unsigned char *pixels,
                         size_t count) {
  float row[3 * 256];
  unsigned char out[3 * 256];
  for (size_t at = 0; at < count;) {
    size_t n = count - at < 256 ? count - at : 256;
    for (size_t i = 0; i < n; i++) {
      double rgb[3];
      for (int k = 0; k < 3; k++) {
        double v = pixels[(at + i) * 4 + k];
        rgb[k] = full ? v / 255 : (v - 16) / 219;
      }
      if (transfer == 0) {
        for (int k = 0; k < 3; k++) rgb[k] = pow(rgb[k] < 0 ? 0 : rgb[k] > 1 ? 1 : rgb[k], gamma);
      } else {
        to_linear(transfer, rgb);
      }
      for (int k = 0; k < 3; k++) row[i * 3 + k] = (float)rgb[k];
    }
    cmsDoTransform(t, row, out, (cmsUInt32Number)n);
    for (size_t i = 0; i < n; i++) memcpy(pixels + (at + i) * 4, out + i * 3, 3);
    at += n;
  }
}

static const cmsCIExyY D65 = {0.3127, 0.3290, 1.0};

// The primaries of ITU-T H.273's table 2 that cICP may name, and their white point; false for any other.
static bool cicp_primaries(int code, cmsCIExyY *white, cmsCIExyYTRIPLE *primaries) {
  *white = D65;
  switch (code) {
    case 1: *primaries = (cmsCIExyYTRIPLE){{0.640, 0.330, 1}, {0.300, 0.600, 1}, {0.150, 0.060, 1}}; return true;
    case 9: *primaries = (cmsCIExyYTRIPLE){{0.708, 0.292, 1}, {0.170, 0.797, 1}, {0.131, 0.046, 1}}; return true;
    case 11:
      *white = (cmsCIExyY){0.314, 0.351, 1.0};
      *primaries = (cmsCIExyYTRIPLE){{0.680, 0.320, 1}, {0.265, 0.690, 1}, {0.150, 0.060, 1}};
      return true;
    case 12: *primaries = (cmsCIExyYTRIPLE){{0.680, 0.320, 1}, {0.265, 0.690, 1}, {0.150, 0.060, 1}}; return true;
    default: return false;
  }
}

// --- PNG. ----------------------------------------------------------------------------------------------------------

struct png_source {
  const unsigned char *bytes;
  size_t length, at;
};

static void png_from_memory(png_structp png, png_bytep out, size_t count) {
  struct png_source *source = png_get_io_ptr(png);
  if (count > source->length - source->at) png_error(png, "truncated");
  memcpy(out, source->bytes + source->at, count);
  source->at += count;
}

static void png_failed(png_structp png, png_const_charp message) {
  (void)message;
  png_longjmp(png, 1);
}

static void png_quiet(png_structp png, png_const_charp message) { (void)png, (void)message; }

// Converts a decoded PNG's straight RGBA8 pixels to sRGB as its tags say.
static void png_to_srgb(png_structp png, png_infop info, bool gray, unsigned char *pixels, size_t count) {
  png_byte primaries, transfer, matrix, full;
  if (png_get_cICP(png, info, &primaries, &transfer, &matrix, &full)) {
    cmsCIExyY white;
    cmsCIExyYTRIPLE xy;
    // PNG 3 §11.3.2.6: RGB only (matrix 0); full range or narrow.
    if (matrix == 0 && full <= 1 && known_transfer(transfer) && cicp_primaries(primaries, &white, &xy)) {
      if (primaries == 1 && transfer == 13 && full == 1) return;
      cmsHTRANSFORM t = linear_transform(&white, &xy);
      if (t != NULL) {
        apply_linear(t, transfer, 1, full == 1, pixels, count);
        cmsDeleteTransform(t);
        return;
      }
    }
  }
  png_charp name;
  int compression;
  png_bytep profile;
  png_uint_32 profile_length;
  if (png_get_iCCP(png, info, &name, &compression, &profile, &profile_length)) {
    cmsHTRANSFORM t = icc_transform(profile, profile_length, gray ? cmsSigGrayData : cmsSigRgbData);
    if (t != NULL) {
      apply_rgba(t, pixels, count);
      cmsDeleteTransform(t);
      return;
    }
  }
  int intent;
  if (png_get_sRGB(png, info, &intent)) return;
  png_fixed_point gamma;
  if (!png_get_gAMA_fixed(png, info, &gamma) || gamma <= 0) return;
  png_fixed_point wx, wy, rx, ry, gx, gy, bx, by;
  bool chromaticities = png_get_cHRM_fixed(png, info, &wx, &wy, &rx, &ry, &gx, &gy, &bx, &by) != 0;
  bool srgb_chromaticities = !chromaticities || (wx == 31270 && wy == 32900 && rx == 64000 && ry == 33000 &&
                                                 gx == 30000 && gy == 60000 && bx == 15000 && by == 6000);
  if (gamma == 45455 && srgb_chromaticities) return;
  cmsCIExyY white = D65;
  cmsCIExyYTRIPLE xy = {{0.640, 0.330, 1}, {0.300, 0.600, 1}, {0.150, 0.060, 1}};
  if (chromaticities && wy > 0 && ry > 0 && gy > 0 && by > 0) {
    white = (cmsCIExyY){wx / 100000.0, wy / 100000.0, 1.0};
    xy = (cmsCIExyYTRIPLE){{rx / 100000.0, ry / 100000.0, 1}, {gx / 100000.0, gy / 100000.0, 1},
                           {bx / 100000.0, by / 100000.0, 1}};
  }
  cmsHTRANSFORM t = linear_transform(&white, &xy);
  if (t == NULL) return;
  // gAMA holds the encoding exponent ×100000: linear light is the sample to its reciprocal.
  apply_linear(t, 0, 100000.0 / gamma, true, pixels, count);
  cmsDeleteTransform(t);
}

static void decode_png(uint64_t id, const unsigned char *bytes, size_t length) {
  struct png_source source = {bytes, length, 0};
  png_structp png = png_create_read_struct(PNG_LIBPNG_VER_STRING, NULL, png_failed, png_quiet);
  png_infop info = png == NULL ? NULL : png_create_info_struct(png);
  if (info == NULL) {
    png_destroy_read_struct(&png, NULL, NULL);
    send_error(id, "RESOURCE_LIMIT", no_room);
    return;
  }
  unsigned char *volatile pixels = NULL;
  png_bytep *volatile rows = NULL;
  if (setjmp(png_jmpbuf(png))) {
    png_destroy_read_struct(&png, &info, NULL);
    free(pixels);
    free(rows);
    send_error(id, "UNSUPPORTED", "the bytes are not a PNG image, or it is corrupt");
    return;
  }
  png_set_read_fn(png, &source, png_from_memory);
  // An invalid profile or other ancillary chunk is dropped, not an error; a chunk is at most the decoded limit.
  png_set_benign_errors(png, 1);
  png_set_chunk_malloc_max(png, DECODED_BYTES);
  png_set_user_limits(png, DECODED_BYTES / 4, DECODED_BYTES / 4);
  png_read_info(png, info);
  png_uint_32 width = png_get_image_width(png, info), height = png_get_image_height(png, info);
  if (!fits(width, height)) {
    png_destroy_read_struct(&png, &info, NULL);
    send_error(id, "RESOURCE_LIMIT", "the image decodes to more than 16 MiB");
    return;
  }
  int color = png_get_color_type(png, info);
  bool gray = (color & PNG_COLOR_MASK_COLOR) == 0;
  // Straight RGBA8 of the stored samples, no gamma applied: 16-bit samples keep their high byte.
  png_set_expand(png);
  png_set_strip_16(png);
  if (gray) png_set_gray_to_rgb(png);
  png_set_add_alpha(png, 0xff, PNG_FILLER_AFTER);
  png_set_interlace_handling(png);
  png_read_update_info(png, info);
  if (png_get_rowbytes(png, info) != (size_t)width * 4) png_error(png, "unexpected row layout");
  size_t size = (size_t)width * height * 4;
  pixels = malloc(size);
  rows = malloc(height * sizeof *rows);
  if (pixels == NULL || rows == NULL) {
    png_destroy_read_struct(&png, &info, NULL);
    free(pixels);
    free(rows);
    send_error(id, "RESOURCE_LIMIT", no_room);
    return;
  }
  for (png_uint_32 y = 0; y < height; y++) rows[y] = pixels + (size_t)y * width * 4;
  png_read_image(png, rows);
  png_to_srgb(png, info, gray, pixels, (size_t)width * height);
  png_destroy_read_struct(&png, &info, NULL);
  free(rows);
  for (size_t i = 0; i < size; i += 4) {
    uint8_t a = pixels[i + 3];
    pixels[i] = premultiply(pixels[i], a);
    pixels[i + 1] = premultiply(pixels[i + 1], a);
    pixels[i + 2] = premultiply(pixels[i + 2], a);
  }
  send_image(id, width, height, pixels);
  free(pixels);
}

struct jpeg_failure {
  struct jpeg_error_mgr manager;
  jmp_buf back;
};

static void jpeg_failed(j_common_ptr info) { longjmp(((struct jpeg_failure *)info->err)->back, 1); }
static void jpeg_quiet(j_common_ptr info, int level) { (void)info, (void)level; }

static void decode_jpeg(uint64_t id, const unsigned char *bytes, size_t length) {
  struct jpeg_decompress_struct info;
  struct jpeg_failure failure;
  unsigned char *volatile pixels = NULL;
  info.err = jpeg_std_error(&failure.manager);
  failure.manager.error_exit = jpeg_failed;
  failure.manager.emit_message = jpeg_quiet;
  JOCTET *volatile profile = NULL;
  if (setjmp(failure.back)) {
    jpeg_destroy_decompress(&info);
    free(pixels);
    free(profile);
    send_error(id, "UNSUPPORTED", "the bytes are not a JPEG image, or it is corrupt");
    return;
  }
  jpeg_create_decompress(&info);
  info.mem->max_memory_to_use = 2 * DECODED_BYTES;
  jpeg_mem_src(&info, bytes, (unsigned long)length);
  jpeg_save_markers(&info, JPEG_APP0 + 2, 0xffff);
  jpeg_read_header(&info, TRUE);
  if (!fits(info.image_width, info.image_height)) {
    jpeg_destroy_decompress(&info);
    send_error(id, "RESOURCE_LIMIT", "the image decodes to more than 16 MiB");
    return;
  }
  bool cmyk = info.jpeg_color_space == JCS_CMYK || info.jpeg_color_space == JCS_YCCK;
  bool gray = info.jpeg_color_space == JCS_GRAYSCALE;
  info.out_color_space = cmyk ? JCS_CMYK : JCS_EXT_RGBA;
  // Its ICC profile, if it has one: an invalid one, or one of another color space, leaves the image sRGB.
  unsigned profile_length = 0;
  {
    JOCTET *read = NULL;
    if (jpeg_read_icc_profile(&info, &read, &profile_length)) profile = read;
  }
  jpeg_start_decompress(&info);
  size_t stride = (size_t)info.output_width * 4;
  pixels = malloc(stride * info.output_height);
  if (pixels == NULL) {
    jpeg_destroy_decompress(&info);
    free(profile);
    send_error(id, "RESOURCE_LIMIT", no_room);
    return;
  }
  while (info.output_scanline < info.output_height) {
    JSAMPROW row = pixels + stride * info.output_scanline;
    jpeg_read_scanlines(&info, &row, 1);
  }
  // Adobe's CMYK JPEGs store the inks inverted, as nearly all CMYK JPEGs are Adobe's.
  bool converted = false;
  if (profile != NULL) {
    size_t count = (size_t)info.output_width * info.output_height;
    if (cmyk) {
      cmsHPROFILE p = cmsOpenProfileFromMem(profile, profile_length);
      if (p != NULL && cmsGetColorSpace(p) != cmsSigCmykData) {
        cmsCloseProfile(p);
        p = NULL;
      }
      cmsHTRANSFORM t = to_srgb(p, info.saw_Adobe_marker ? TYPE_CMYK_8_REV : TYPE_CMYK_8, TYPE_RGBA_8);
      if (t != NULL) {
        unsigned char *rgba = malloc(stride * info.output_height);
        if (rgba == NULL) {
          cmsDeleteTransform(t);
          jpeg_destroy_decompress(&info);
          free(pixels);
          free(profile);
          send_error(id, "RESOURCE_LIMIT", no_room);
          return;
        }
        cmsDoTransform(t, pixels, rgba, (cmsUInt32Number)count);
        cmsDeleteTransform(t);
        for (size_t i = 0; i < count; i++) rgba[i * 4 + 3] = 255;
        free(pixels);
        pixels = rgba;
        converted = true;
      }
    } else {
      cmsHTRANSFORM t = icc_transform(profile, profile_length, gray ? cmsSigGrayData : cmsSigRgbData);
      if (t != NULL) {
        apply_rgba(t, pixels, count);
        cmsDeleteTransform(t);
      }
    }
    free(profile);
    profile = NULL;
  }
  if (cmyk && !converted) {
    bool inverted = info.saw_Adobe_marker;
    for (size_t i = 0; i < stride * info.output_height; i += 4) {
      unsigned c = pixels[i], m = pixels[i + 1], y = pixels[i + 2], k = pixels[i + 3];
      if (!inverted) c = 255 - c, m = 255 - m, y = 255 - y, k = 255 - k;
      pixels[i] = (uint8_t)((c * k + 127) / 255);
      pixels[i + 1] = (uint8_t)((m * k + 127) / 255);
      pixels[i + 2] = (uint8_t)((y * k + 127) / 255);
      pixels[i + 3] = 255;
    }
  }
  unsigned width = info.output_width, height = info.output_height;
  jpeg_finish_decompress(&info);
  jpeg_destroy_decompress(&info);
  send_image(id, width, height, pixels);
  free(pixels);
}

static void serve_decode_image(uint64_t id, const struct json *job) {
  static const char *const names[] = {"mime", "bytes", NULL};
  only(job, names, "decodeImage");
  size_t mime_length, length;
  const char *mime = json_string(job, "mime", &mime_length);
  bool png = mime != NULL && strcmp(mime, "image/png") == 0;
  bool jpeg = mime != NULL && strcmp(mime, "image/jpeg") == 0;
  if (!png && !jpeg) malformed("decodeImage's mime is neither image/png nor image/jpeg");
  cmsSetLogErrorHandler(cms_quiet);
  unsigned char *bytes = file_of(job, &length);
  if (bytes == NULL) {
    send_error(id, "RESOURCE_LIMIT", "the image's bytes are more than 16 MiB");
    return;
  }
  if (png) decode_png(id, bytes, length);
  else decode_jpeg(id, bytes, length);
  free(bytes);
}

// Where encodePng's PNG goes: a buffer that grows as libpng writes, and no further than a stream's limit.
struct png_sink {
  unsigned char *bytes;
  size_t length, capacity;
  bool over;
};

static void png_to_memory(png_structp png, png_bytep data, size_t count) {
  struct png_sink *sink = png_get_io_ptr(png);
  if (sink->over) return;
  if (count > STREAM_BYTES - sink->length) {
    sink->over = true;
    return;
  }
  if (sink->length + count > sink->capacity) {
    size_t capacity = sink->capacity * 2;
    if (capacity < sink->length + count) capacity = sink->length + count;
    if (capacity > STREAM_BYTES) capacity = STREAM_BYTES;
    unsigned char *grown = realloc(sink->bytes, capacity);
    if (grown == NULL) quit(4, "out of memory");
    sink->bytes = grown;
    sink->capacity = capacity;
  }
  memcpy(sink->bytes + sink->length, data, count);
  sink->length += count;
}

static void png_flush_nothing(png_structp png) { (void)png; }

// The picture that encodePng is being given, its rows in jobs one after another: libpng writes each as it comes. None while png is NULL.
static struct {
  png_structp png;
  png_infop info;
  struct png_sink sink;
  uint64_t width, height, given;
} picture;

static void drop_picture(void) {
  png_destroy_write_struct(&picture.png, &picture.info);
  free(picture.sink.bytes);
  memset(&picture, 0, sizeof picture);
}

// PNG takes straight alpha; an opaque pixel is the same either way.
static void straighten(unsigned char *pixels, size_t length) {
  for (size_t i = 0; i < length; i += 4) {
    unsigned a = pixels[i + 3];
    if (a == 255) continue;
    for (int c = 0; c < 3; c++) {
      unsigned v = pixels[i + (size_t)c];
      if (v > a) malformed("encodePng's pixels are not premultiplied");
      pixels[i + (size_t)c] = a == 0 ? 0 : (uint8_t)((v * 255 + a / 2) / a);
    }
  }
}

static void serve_encode_png(uint64_t id, const struct json *job) {
  static const char *const names[] = {"width", "height", "bytes", NULL};
  only(job, names, "encodePng");
  uint64_t width = natural(job, "width", 1, 1920), height = natural(job, "height", 1, 4096);
  if (picture.png != NULL && (width != picture.width || height != picture.height)) malformed("encodePng's rows are of another picture");
  size_t length;
  unsigned char *volatile pixels = bytes_of(job, "bytes", (size_t)((height - picture.given) * width * 4), &length);
  if (pixels == NULL || length == 0 || length % (width * 4) != 0) malformed("encodePng's bytes are not rows that the picture has left");
  straighten(pixels, length);
  bool begins = picture.png == NULL;
  if (begins) {
    picture.width = width;
    picture.height = height;
    picture.png = png_create_write_struct(PNG_LIBPNG_VER_STRING, NULL, png_failed, png_quiet);
    if (picture.png == NULL) quit(4, "out of memory");
    picture.info = png_create_info_struct(picture.png);
    if (picture.info == NULL) quit(4, "out of memory");
  }
  if (setjmp(png_jmpbuf(picture.png))) {
    drop_picture();
    free(pixels);
    send_error(id, "INTERNAL", "libpng could not encode the image");
    return;
  }
  if (begins) {
    // One pass, at zlib's fastest level with the Sub filter: page content is flat, and the PNG stays lossless.
    png_set_write_fn(picture.png, &picture.sink, png_to_memory, png_flush_nothing);
    png_set_compression_level(picture.png, 1);
    png_set_filter(picture.png, PNG_FILTER_TYPE_BASE, PNG_FILTER_SUB);
    png_set_IHDR(picture.png, picture.info, (png_uint_32)width, (png_uint_32)height, 8, PNG_COLOR_TYPE_RGB_ALPHA, PNG_INTERLACE_NONE,
                 PNG_COMPRESSION_TYPE_BASE, PNG_FILTER_TYPE_BASE);
    png_write_info(picture.png, picture.info);
  }
  for (size_t at = 0; at < length; at += (size_t)width * 4) png_write_row(picture.png, pixels + at);
  picture.given += length / (width * 4);
  bool whole = picture.given == height;
  if (whole) png_write_end(picture.png, picture.info);
  free(pixels);
  struct text r = {0};
  if (!whole) {
    puts_text(&r, "\"rows\":{}");
    send_result(id, false, &r);
    free(r.bytes);
    return;
  }
  if (picture.sink.over) {
    drop_picture();
    send_error(id, "RESOURCE_LIMIT", "the PNG would be more than 32 MiB");
    return;
  }
  puts_text(&r, "\"png\":{}");
  send_result(id, true, &r);
  free(r.bytes);
  send_chunks(id, picture.sink.bytes, picture.sink.length);
  drop_picture();
}

// ---------------------------------------------------------------------------------------------------------------
// Fonts. The bundled fonts have the fontIds 0 to BUNDLED - 1, in this order, and are read when first used; loaded
// fonts have the fontIds from BUNDLED up, each new one the next.

static const char *const bundled_files[] = {
    "NotoSans-Regular.ttf",  "NotoSans-Bold.ttf",       "NotoSans-Italic.ttf",    "NotoSans-BoldItalic.ttf",
    "NotoSerif-Regular.ttf", "NotoSerif-Bold.ttf",      "NotoSerif-Italic.ttf",   "NotoSerif-BoldItalic.ttf",
    "NotoSansMono-Regular.ttf", "NotoSansMono-Bold.ttf",
    "NotoSansArabic-Regular.ttf", "NotoSansArabic-Bold.ttf",
    "NotoNaskhArabic-Regular.ttf", "NotoNaskhArabic-Bold.ttf",
    "NotoSansHebrew-Regular.ttf", "NotoSansHebrew-Bold.ttf",
    "NotoSerifHebrew-Regular.ttf", "NotoSerifHebrew-Bold.ttf",
};
#define BUNDLED (sizeof bundled_files / sizeof bundled_files[0])

struct font {
  bool used;
  unsigned char *bytes;
  size_t length;
  FT_Face face;
  hb_font_t *shaper;
};

static FT_Library library;
static const char *fonts_folder;
static struct font bundled[BUNDLED];
static struct font loaded[LOADED_FONTS];
static uint64_t next_loaded = BUNDLED;
static uint64_t loaded_ids[LOADED_FONTS];
static size_t loaded_bytes;

// Sets `f`'s variation axes in HarfBuzz and FreeType alike; false if FreeType refuses the font's variation tables.
static bool vary(struct font *f, const hb_variation_t *variations, unsigned count) {
  hb_font_set_variations(f->shaper, variations, count);
  if (!FT_HAS_MULTIPLE_MASTERS(f->face)) return true;
  // FreeType draws at HarfBuzz's normalized coordinates (after avar), 2.14 numbers as 16.16 ones; none for the
  // default instance.
  unsigned length;
  const int *normalized = hb_font_get_var_coords_normalized(f->shaper, &length);
  FT_Fixed coordinates[MAX_AXES];
  if (length > MAX_AXES) length = MAX_AXES;
  for (unsigned k = 0; k < length; k++) coordinates[k] = (FT_Fixed)normalized[k] * 4;
  return FT_Set_Var_Blend_Coordinates(f->face, length, length > 0 ? coordinates : NULL) == 0;
}

// Sets `f`'s size to `size` (26.6) in both FreeType and HarfBuzz; false if FreeType refuses it for the font.
static bool set_size(struct font *f, uint64_t size) {
  if (FT_Set_Char_Size(f->face, 0, (FT_F26Dot6)size, 72, 72) != 0) return false;
  hb_font_set_scale(f->shaper, (int)size, (int)size);
  hb_font_set_ptem(f->shaper, (float)size / 64.0f);
  return true;
}

static void close_font(struct font *f) {
  hb_font_destroy(f->shaper);
  FT_Done_Face(f->face);
  free(f->bytes);
  *f = (struct font){0};
}

// Makes `f` a font of `bytes` (which it takes); false if FreeType or HarfBuzz cannot read them, or if FreeType can draw it at no
// size or not even at its default instance, as where its variation tables are broken.
static bool open_font(struct font *f, unsigned char *bytes, size_t length) {
  FT_Face face;
  if (FT_New_Memory_Face(library, bytes, (FT_Long)length, 0, &face) != 0) {
    free(bytes);
    return false;
  }
  if (!FT_IS_SCALABLE(face)) {
    FT_Done_Face(face);
    free(bytes);
    return false;
  }
  // HarfBuzz reads the font's tables through FreeType, which decodes a WOFF font's compressed tables; read from the
  // bytes themselves, a WOFF font would have none that HarfBuzz knows.
  hb_face_t *hb_face = hb_ft_face_create_referenced(face);
  hb_font_t *shaper = hb_font_create(hb_face);
  hb_face_destroy(hb_face);
  hb_ot_font_set_funcs(shaper);
  *f = (struct font){.used = true, .bytes = bytes, .length = length, .face = face, .shaper = shaper};
  // FreeType reads the tables of a variable font's outlines once it knows its axes and is given a place on each: here each one's default.
  bool sound = true;
  if (FT_HAS_MULTIPLE_MASTERS(face)) {
    FT_MM_Var *axes;
    sound = FT_Get_MM_Var(face, &axes) == 0;
    if (sound) {
      FT_Fixed defaults[MAX_AXES] = {0};
      sound = FT_Set_Var_Blend_Coordinates(face, axes->num_axis < MAX_AXES ? axes->num_axis : MAX_AXES, defaults) == 0;
      FT_Done_MM_Var(library, axes);
    }
  }
  if (!sound || !vary(f, NULL, 0) || !set_size(f, 16 * 64)) {
    close_font(f);
    return false;
  }
  return true;
}

// Reads a whole bundled font file (to free); NULL if it cannot.
static unsigned char *read_file(const char *path, size_t *length) {
  int fd = open(path, O_RDONLY | O_CLOEXEC);
  if (fd < 0) return NULL;
  struct stat st;
  if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) || st.st_size <= 0 || (uint64_t)st.st_size > DECODED_BYTES) {
    close(fd);
    return NULL;
  }
  unsigned char *bytes = malloc((size_t)st.st_size);
  if (bytes == NULL) quit(4, "out of memory");
  size_t at = 0;
  while (at < (size_t)st.st_size) {
    ssize_t got = read(fd, bytes + at, (size_t)st.st_size - at);
    if (got < 0 && errno == EINTR) continue;
    if (got <= 0) {
      free(bytes);
      close(fd);
      return NULL;
    }
    at += (size_t)got;
  }
  close(fd);
  *length = at;
  return bytes;
}

// The font of `id`; NULL if there is none. A bundled font that cannot be read ends the helper: the package is
// broken.
static struct font *font_of(uint64_t id) {
  if (id < BUNDLED) {
    struct font *f = &bundled[id];
    if (!f->used) {
      char path[4096];
      snprintf(path, sizeof path, "%s/%s", fonts_folder, bundled_files[id]);
      size_t length;
      unsigned char *bytes = read_file(path, &length);
      if (bytes == NULL || !open_font(f, bytes, length)) {
        fprintf(stderr, "%s: the bundled font %s cannot be read\n", program_name, bundled_files[id]);
        _exit(4);
      }
    }
    return f;
  }
  for (size_t i = 0; i < LOADED_FONTS; i++) {
    if (loaded[i].used && loaded_ids[i] == id) return &loaded[i];
  }
  return NULL;
}

// A four-character tag member of U+20 to U+7E, as HarfBuzz's tag.
static hb_tag_t tag_of(const struct json *object, const char *what) {
  size_t length;
  const char *tag = json_string(object, "tag", &length);
  if (tag == NULL || length != 4) malformed(what);
  for (size_t k = 0; k < 4; k++) {
    if ((unsigned char)tag[k] < 0x20 || (unsigned char)tag[k] > 0x7e) malformed(what);
  }
  return HB_TAG(tag[0], tag[1], tag[2], tag[3]);
}

// Sets `f`'s variation axes to a job's variations, each a tag and its value in thousandths of the axis's unit, in
// HarfBuzz and FreeType alike; an axis the job does not name takes its default, and HarfBuzz clamps each value to
// the font's range (CSS Fonts 4 §7.2: clamped to the values that are supported by the font). An axis the font
// does not have is ignored. A font whose tables are broken at these values alone is drawn at its default instance; false if not even so.
static bool set_variations(struct font *f, const struct json *job) {
  const struct json *list = json_member(job, "variations");
  if (list == NULL || list->kind != JSON_ARRAY) malformed("a job's variations are not an array");
  hb_variation_t variations[MAX_VARIATIONS];
  unsigned count = 0;
  for (const struct json *item = list->first; item != NULL; item = item->next) {
    static const char *const variation_names[] = {"tag", "value", NULL};
    only(item, variation_names, "variation");
    hb_tag_t tag = tag_of(item, "a variation's tag is not four ASCII characters");
    const struct json *number = json_member(item, "value");
    bool negative = number != NULL && number->kind == JSON_NUMBER && number->length > 1 && number->text[0] == '-';
    struct json magnitude = number != NULL ? *number : (struct json){0};
    if (negative) {
      magnitude.text++;
      magnitude.length--;
    }
    uint64_t value;
    if (number == NULL || !json_natural(&magnitude, MAX_AXIS_VALUE, &value)) {
      malformed("a variation's value is not an integer from -32768000 to 32768000");
    }
    if (count == MAX_VARIATIONS) malformed("more than 16 variations");
    variations[count++] = (hb_variation_t){.tag = tag, .value = (negative ? -(float)value : (float)value) / 1000.0f};
  }
  return vary(f, variations, count) || vary(f, NULL, 0);
}

static bool font_job(const struct json *job, struct font **f, uint64_t *size, uint64_t id) {
  *f = font_of(counter(job, "fontId"));
  *size = natural(job, "size", 1, MAX_SIZE);
  if (*f == NULL) {
    send_error(id, "INVALID_REQUEST", "no font has this fontId");
    return false;
  }
  if (!set_variations(*f, job) || !set_size(*f, *size)) {
    send_error(id, "UNSUPPORTED", "FreeType cannot draw the font at this size and variation");
    return false;
  }
  return true;
}

static void serve_load_font(uint64_t id, const struct json *job) {
  static const char *const names[] = {"bytes", NULL};
  only(job, names, "loadFont");
  size_t length;
  unsigned char *bytes = file_of(job, &length);
  if (bytes == NULL) {
    send_error(id, "RESOURCE_LIMIT", "the font's bytes are more than 16 MiB");
    return;
  }
  if (length >= 4 && memcmp(bytes, "wOF2", 4) == 0) {
    unsigned char *decoded;
    size_t decoded_length;
    int result = flint_woff2_decode(bytes, length, DECODED_BYTES, &decoded, &decoded_length);
    free(bytes);
    if (result == FLINT_WOFF2_TOO_LARGE) {
      send_error(id, "RESOURCE_LIMIT", "the WOFF2 font decodes to more than 16 MiB");
      return;
    }
    if (result != FLINT_WOFF2_DECODED) {
      send_error(id, "UNSUPPORTED", "the bytes are not a valid WOFF2 font");
      return;
    }
    bytes = decoded;
    length = decoded_length;
  }
  size_t slot = LOADED_FONTS;
  for (size_t i = 0; i < LOADED_FONTS && slot == LOADED_FONTS; i++) {
    if (!loaded[i].used) slot = i;
  }
  if (slot == LOADED_FONTS || loaded_bytes + length > LOADED_FONT_BYTES) {
    free(bytes);
    send_error(id, "RESOURCE_LIMIT", "64 fonts or 64 MiB of fonts are loaded already");
    return;
  }
  if (!open_font(&loaded[slot], bytes, length)) {
    send_error(id, "UNSUPPORTED", "the bytes are not a scalable TrueType, OpenType or WOFF2 font");
    return;
  }
  loaded_ids[slot] = next_loaded++;
  loaded_bytes += length;
  struct text r = {0};
  puts_text(&r, "\"font\":{\"fontId\":\"");
  put_u64(&r, loaded_ids[slot]);
  puts_text(&r, "\"}");
  send_result(id, false, &r);
  free(r.bytes);
}

static void serve_unload_font(uint64_t id, const struct json *job) {
  static const char *const names[] = {"fontId", NULL};
  only(job, names, "unloadFont");
  uint64_t font_id = counter(job, "fontId");
  for (size_t i = 0; i < LOADED_FONTS; i++) {
    if (loaded[i].used && loaded_ids[i] == font_id) {
      loaded_bytes -= loaded[i].length;
      close_font(&loaded[i]);
      struct text r = {0};
      puts_text(&r, "\"font\":{\"fontId\":\"");
      put_u64(&r, font_id);
      puts_text(&r, "\"}");
      send_result(id, false, &r);
      free(r.bytes);
      return;
    }
  }
  send_error(id, "INVALID_REQUEST", "no loaded font has this fontId");
}

static hb_position_t metric(hb_font_t *font, hb_ot_metrics_tag_t tag) {
  hb_position_t value = 0;
  hb_ot_metrics_get_position_with_fallback(font, tag, &value);
  return value;
}

static void put_member(struct text *t, const char *name, int64_t value, bool first) {
  if (!first) puts_text(t, ",");
  puts_text(t, "\"");
  puts_text(t, name);
  puts_text(t, "\":");
  put_i64(t, value);
}

// A baseline that the font's BASE table gives for its default script; nothing for a font that gives none.
static void put_baseline(struct text *t, const char *name, hb_font_t *font, hb_ot_layout_baseline_tag_t tag) {
  hb_position_t at;
  if (hb_ot_layout_get_baseline(font, tag, HB_DIRECTION_LTR, HB_OT_TAG_DEFAULT_SCRIPT, HB_OT_TAG_DEFAULT_LANGUAGE, &at)) put_member(t, name, at, false);
}

static void serve_font_metrics(uint64_t id, const struct json *job) {
  static const char *const names[] = {"fontId", "size", "variations", NULL};
  only(job, names, "fontMetrics");
  struct font *f;
  uint64_t size;
  if (!font_job(job, &f, &size, id)) return;
  hb_font_t *h = f->shaper;
  hb_codepoint_t zero, space;
  int64_t zero_advance = hb_font_get_nominal_glyph(h, '0', &zero) ? hb_font_get_glyph_h_advance(h, zero) : -1;
  int64_t space_advance = hb_font_get_nominal_glyph(h, ' ', &space) ? hb_font_get_glyph_h_advance(h, space) : -1;
  struct text r = {0};
  puts_text(&r, "\"metrics\":{");
  put_member(&r, "ascent", metric(h, HB_OT_METRICS_TAG_HORIZONTAL_ASCENDER), true);
  put_member(&r, "descent", -(int64_t)metric(h, HB_OT_METRICS_TAG_HORIZONTAL_DESCENDER), false);
  put_member(&r, "lineGap", metric(h, HB_OT_METRICS_TAG_HORIZONTAL_LINE_GAP), false);
  put_member(&r, "xHeight", metric(h, HB_OT_METRICS_TAG_X_HEIGHT), false);
  put_member(&r, "capHeight", metric(h, HB_OT_METRICS_TAG_CAP_HEIGHT), false);
  put_member(&r, "zeroAdvance", zero_advance, false);
  put_member(&r, "spaceAdvance", space_advance, false);
  put_member(&r, "underlinePosition", -(int64_t)metric(h, HB_OT_METRICS_TAG_UNDERLINE_OFFSET), false);
  put_member(&r, "underlineThickness", metric(h, HB_OT_METRICS_TAG_UNDERLINE_SIZE), false);
  put_member(&r, "strikeoutPosition", metric(h, HB_OT_METRICS_TAG_STRIKEOUT_OFFSET), false);
  put_member(&r, "strikeoutThickness", metric(h, HB_OT_METRICS_TAG_STRIKEOUT_SIZE), false);
  put_baseline(&r, "hangingBaseline", h, HB_OT_LAYOUT_BASELINE_TAG_HANGING);
  put_baseline(&r, "ideographicBaseline", h, HB_OT_LAYOUT_BASELINE_TAG_IDEO_EMBOX_BOTTOM_OR_LEFT);
  puts_text(&r, "}");
  send_result(id, false, &r);
  free(r.bytes);
}

// Appends `tag` as a JSON string, a character outside U+20 to U+7E (or a quote or backslash) as "?".
static void put_tag(struct text *r, hb_tag_t tag, bool first) {
  char text[5];
  hb_tag_to_string(tag, text);
  puts_text(r, first ? "\"" : ",\"");
  for (int c = 0; c < 4; c++) {
    char one[2] = {(text[c] >= 0x20 && text[c] <= 0x7e && text[c] != '"' && text[c] != '\\') ? text[c] : '?', 0};
    puts_text(r, one);
  }
  puts_text(r, "\"");
}

// The variation axes the font's fvar table lists, each a four-character tag.
static void serve_font_axes(uint64_t id, const struct json *job) {
  static const char *const names[] = {"fontId", NULL};
  only(job, names, "fontAxes");
  struct font *f = font_of(counter(job, "fontId"));
  if (f == NULL) {
    send_error(id, "INVALID_REQUEST", "no font has this fontId");
    return;
  }
  hb_face_t *face = hb_font_get_face(f->shaper);
  struct text r = {0};
  puts_text(&r, "\"axes\":[");
  hb_ot_var_axis_info_t axes[MAX_AXES];
  unsigned count = MAX_AXES;
  hb_ot_var_get_axis_infos(face, 0, &count, axes);
  for (unsigned k = 0; k < count; k++) put_tag(&r, axes[k].tag, k == 0);
  puts_text(&r, "]");
  send_result(id, false, &r);
  free(r.bytes);
}

// The OpenType features the font's GSUB table lists, each a four-character tag (CSS Fonts 4 §6.6: whether a
// feature is "available" is whether the font's feature list defines it).
static void serve_font_features(uint64_t id, const struct json *job) {
  static const char *const names[] = {"fontId", NULL};
  only(job, names, "fontFeatures");
  struct font *f = font_of(counter(job, "fontId"));
  if (f == NULL) {
    send_error(id, "INVALID_REQUEST", "no font has this fontId");
    return;
  }
  hb_face_t *face = hb_font_get_face(f->shaper);
  struct text r = {0};
  puts_text(&r, "\"features\":[");
  const hb_tag_t tables[] = {HB_OT_TAG_GSUB, HB_OT_TAG_GPOS};
  hb_tag_t tags[64];
  bool first = true;
  for (size_t t = 0; t < sizeof tables / sizeof tables[0]; t++) {
    unsigned start = 0;
    for (;;) {
      unsigned count = 64;
      unsigned total = hb_ot_layout_table_get_feature_tags(face, tables[t], start, &count, tags);
      for (unsigned k = 0; k < count; k++) {
        put_tag(&r, tags[k], first);
        first = false;
      }
      start += count;
      if (count == 0 || start >= total) break;
    }
  }
  puts_text(&r, "]");
  send_result(id, false, &r);
  free(r.bytes);
}

// Whether a code point is a variation selector (Unicode 23.4).
static bool is_variation_selector(uint32_t point) {
  return (point >= 0xfe00 && point <= 0xfe0f) || (point >= 0xe0100 && point <= 0xe01ef);
}

// Which of the code points the font maps to a glyph: one byte each, 1 or 0. A variation selector after another code point is mapped
// where the font has a glyph for the two as a sequence (cmap format 14).
static void serve_covers(uint64_t id, const struct json *job) {
  static const char *const names[] = {"fontId", "codePoints", NULL};
  only(job, names, "covers");
  size_t count;
  uint32_t *points = code_points_of(job, &count);
  if (points == NULL) {
    send_error(id, "RESOURCE_LIMIT", "more than 65536 code points");
    return;
  }
  struct font *f = font_of(counter(job, "fontId"));
  if (f == NULL) {
    free(points);
    send_error(id, "INVALID_REQUEST", "no font has this fontId");
    return;
  }
  unsigned char *covered = malloc(count + 1);
  if (covered == NULL) quit(4, "out of memory");
  for (size_t i = 0; i < count; i++) {
    hb_codepoint_t glyph;
    if (i > 0 && is_variation_selector(points[i])) {
      covered[i] = hb_font_get_variation_glyph(f->shaper, points[i - 1], points[i], &glyph) ? 1 : 0;
    } else {
      covered[i] = hb_font_get_nominal_glyph(f->shaper, points[i], &glyph) ? 1 : 0;
    }
  }
  free(points);
  struct text r = {0};
  puts_text(&r, "\"covers\":{\"covered\":");
  put_base64(&r, covered, count);
  puts_text(&r, "}");
  free(covered);
  send_result(id, false, &r);
  free(r.bytes);
}

static hb_direction_t direction_of(const struct json *job, bool *ok) {
  size_t length;
  const char *d = json_string(job, "direction", &length);
  *ok = true;
  if (d != NULL && strcmp(d, "ltr") == 0) return HB_DIRECTION_LTR;
  if (d != NULL && strcmp(d, "rtl") == 0) return HB_DIRECTION_RTL;
  *ok = false;
  return HB_DIRECTION_INVALID;
}

static void serve_shape_text(uint64_t id, const struct json *job) {
  static const char *const names[] = {"fontId", "size", "codePoints", "before", "after", "direction", "script",
                                      "language", "features", "variations", NULL};
  only(job, names, "shapeText");
  // The OpenType features set over the whole run: each a four-character tag of U+20 to U+7E and a value.
  const struct json *feature_list = json_member(job, "features");
  if (feature_list == NULL || feature_list->kind != JSON_ARRAY) malformed("shapeText's features are not an array");
  hb_feature_t features[MAX_FEATURES];
  unsigned feature_count = 0;
  for (const struct json *item = feature_list->first; item != NULL; item = item->next) {
    static const char *const feature_names[] = {"tag", "value", NULL};
    only(item, feature_names, "shapeText feature");
    hb_tag_t tag = tag_of(item, "a feature's tag is not four ASCII characters");
    if (feature_count == MAX_FEATURES) malformed("more than 64 features");
    features[feature_count++] = (hb_feature_t){
        .tag = tag,
        .value = (uint32_t)natural(item, "value", 0, 65535),
        .start = HB_FEATURE_GLOBAL_START,
        .end = HB_FEATURE_GLOBAL_END,
    };
  }
  bool ok;
  hb_direction_t direction = direction_of(job, &ok);
  if (!ok) malformed("shapeText's direction is neither ltr nor rtl");
  // The run's script: an ISO 15924 code, four ASCII letters.
  size_t script_length;
  const char *script_code = json_string(job, "script", &script_length);
  if (script_code == NULL || script_length != 4) malformed("shapeText's script is not four letters");
  for (size_t k = 0; k < 4; k++) {
    unsigned char c = (unsigned char)script_code[k];
    if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z'))) malformed("shapeText's script is not four letters");
  }
  hb_script_t script = hb_script_from_string(script_code, 4);
  size_t language_length;
  const char *language = json_string(job, "language", &language_length);
  if (language == NULL || language_length > MAX_LANGUAGE) malformed("shapeText's language is not a short string");
  size_t count, before_count, after_count;
  uint32_t *points = code_points_of(job, &count);
  // The text around the run, which shapes it (joining forms, contextual lookups) but gives no glyphs: at most
  // MAX_CONTEXT code points on each side.
  uint32_t *before = code_points_named(job, "before", MAX_CODE_POINTS, &before_count);
  uint32_t *after = code_points_named(job, "after", MAX_CODE_POINTS, &after_count);
  if (points == NULL || before == NULL || after == NULL) {
    free(points);
    free(before);
    free(after);
    send_error(id, "RESOURCE_LIMIT", "a run of more than 65536 code points");
    return;
  }
  if (before_count > MAX_CONTEXT || after_count > MAX_CONTEXT) malformed("shapeText's context is longer than 16 code points");
  struct font *f;
  uint64_t size;
  if (!font_job(job, &f, &size, id)) {
    free(points);
    free(before);
    free(after);
    return;
  }
  size_t total = before_count + count + after_count;
  uint32_t *all = malloc((total == 0 ? 1 : total) * sizeof *all);
  if (all == NULL) quit(4, "out of memory");
  memcpy(all, before, before_count * sizeof *all);
  memcpy(all + before_count, points, count * sizeof *all);
  memcpy(all + before_count + count, after, after_count * sizeof *all);
  free(points);
  free(before);
  free(after);
  hb_buffer_t *buffer = hb_buffer_create();
  hb_buffer_add_codepoints(buffer, all, (int)total, (unsigned)before_count, (int)count);
  free(all);
  hb_buffer_set_direction(buffer, direction);
  hb_buffer_set_script(buffer, script);
  if (language_length > 0) hb_buffer_set_language(buffer, hb_language_from_string(language, (int)language_length));
  hb_shape(f->shaper, buffer, features, feature_count);
  unsigned n;
  hb_glyph_info_t *info = hb_buffer_get_glyph_infos(buffer, &n);
  hb_glyph_position_t *position = hb_buffer_get_glyph_positions(buffer, &n);
  // A font's tables may name glyphs that it has none of, each .notdef then, and may make thousands of glyphs of one.
  uint32_t glyphs = f->face->num_glyphs > 0 ? (uint32_t)f->face->num_glyphs : 0;
  struct text r = {0};
  puts_text(&r, "\"glyphs\":[");
  for (unsigned i = 0; i < n; i++) {
    if (r.length > MAX_FRAME - 4096) {
      free(r.bytes);
      hb_buffer_destroy(buffer);
      send_error(id, "RESOURCE_LIMIT", "the run's glyphs are more than a frame may hold");
      return;
    }
    puts_text(&r, i == 0 ? "{\"glyphId\":\"" : ",{\"glyphId\":\"");
    put_u64(&r, info[i].codepoint < glyphs ? info[i].codepoint : 0);
    puts_text(&r, "\",\"cluster\":\"");
    put_u64(&r, info[i].cluster - before_count);
    puts_text(&r, "\",\"advance\":");
    put_i64(&r, position[i].x_advance);
    puts_text(&r, ",\"x\":");
    put_i64(&r, position[i].x_offset);
    puts_text(&r, ",\"y\":");
    put_i64(&r, position[i].y_offset);
    puts_text(&r, (hb_glyph_info_get_glyph_flags(&info[i]) & HB_GLYPH_FLAG_UNSAFE_TO_BREAK) != 0 ? ",\"unsafe\":true}" : "}");
  }
  puts_text(&r, "]");
  hb_buffer_destroy(buffer);
  send_result(id, false, &r);
  free(r.bytes);
}

static void serve_raster_glyph(uint64_t id, const struct json *job) {
  static const char *const names[] = {"fontId", "glyphId", "size", "x", "variations", NULL};
  only(job, names, "rasterGlyph");
  uint64_t glyph = counter(job, "glyphId");
  uint64_t x = natural(job, "x", 0, 63);
  struct font *f;
  uint64_t size;
  if (!font_job(job, &f, &size, id)) return;
  if (glyph >= (uint64_t)f->face->num_glyphs) {
    send_error(id, "INVALID_REQUEST", "the font has no glyph of this glyphId");
    return;
  }
  FT_GlyphSlot slot = f->face->glyph;
  // Light hinting snaps the outline to the pixel grid vertically only (FreeType's FT_LOAD_TARGET_LIGHT), so that
  // its horizontal edges meet the whole-pixel baseline paint draws from and the pixel-snapped boxes beside it;
  // its advances stay HarfBuzz's.
  if (FT_Load_Glyph(f->face, (FT_UInt)glyph, FT_LOAD_TARGET_LIGHT | FT_LOAD_NO_BITMAP) != 0 ||
      slot->format != FT_GLYPH_FORMAT_OUTLINE) {
    send_error(id, "UNSUPPORTED", "the glyph has no outline");
    return;
  }
  FT_Outline_Translate(&slot->outline, (FT_Pos)x, 0);
  FT_BBox box;
  FT_Outline_Get_CBox(&slot->outline, &box);
  uint64_t width = (uint64_t)((((box.xMax + 63) & -64) - (box.xMin & -64)) / 64);
  uint64_t height = (uint64_t)((((box.yMax + 63) & -64) - (box.yMin & -64)) / 64);
  if (width * height > MASK_BYTES) {
    send_error(id, "RESOURCE_LIMIT", "the glyph's coverage would be more than 4 MiB");
    return;
  }
  if (FT_Render_Glyph(slot, FT_RENDER_MODE_NORMAL) != 0) {
    send_error(id, "UNSUPPORTED", "FreeType could not render the glyph");
    return;
  }
  FT_Bitmap *bitmap = &slot->bitmap;
  size_t w = bitmap->width, h = bitmap->rows;
  // FreeType gives a bitmap without a column or a row no buffer.
  if (w * h > 0 && bitmap->buffer == NULL) {
    send_error(id, "UNSUPPORTED", "FreeType could not render the glyph");
    return;
  }
  unsigned char *alpha = malloc(w * h + 1);
  if (alpha == NULL) {
    send_error(id, "RESOURCE_LIMIT", "there is no memory left for the glyph's coverage");
    return;
  }
  for (size_t row = 0; w > 0 && row < h; row++) {
    const unsigned char *from = bitmap->pitch >= 0 ? bitmap->buffer + row * (size_t)bitmap->pitch
                                                   : bitmap->buffer + (h - 1 - row) * (size_t)-bitmap->pitch;
    memcpy(alpha + row * w, from, w);
  }
  struct text r = {0};
  puts_text(&r, "\"mask\":{\"width\":");
  put_u64(&r, w);
  puts_text(&r, ",\"height\":");
  put_u64(&r, h);
  puts_text(&r, ",\"left\":");
  put_i64(&r, slot->bitmap_left);
  puts_text(&r, ",\"top\":");
  put_i64(&r, slot->bitmap_top);
  puts_text(&r, ",\"alpha\":");
  put_base64(&r, alpha, w * h);
  puts_text(&r, "}");
  free(alpha);
  send_result(id, false, &r);
  free(r.bytes);
}

// ---------------------------------------------------------------------------------------------------------------
// Bidi.

static void serve_bidi_levels(uint64_t id, const struct json *job) {
  static const char *const names[] = {"codePoints", "direction", NULL};
  only(job, names, "bidiLevels");
  size_t length;
  const char *d = json_string(job, "direction", &length);
  FriBidiParType base;
  if (d != NULL && strcmp(d, "ltr") == 0) base = FRIBIDI_PAR_LTR;
  else if (d != NULL && strcmp(d, "rtl") == 0) base = FRIBIDI_PAR_RTL;
  else if (d != NULL && strcmp(d, "auto") == 0) base = FRIBIDI_PAR_ON;
  else malformed("bidiLevels' direction is not ltr, rtl or auto");
  size_t count;
  uint32_t *points = code_points_named(job, "codePoints", MAX_PARAGRAPH, &count);
  if (points == NULL) {
    send_error(id, "RESOURCE_LIMIT", "a paragraph of more than 262144 code points");
    return;
  }
  size_t n = count == 0 ? 1 : count;
  FriBidiCharType *types = malloc(n * sizeof *types);
  FriBidiBracketType *brackets = malloc(n * sizeof *brackets);
  FriBidiLevel *levels = malloc(n * sizeof *levels);
  unsigned char *bytes = malloc(n);
  if (types == NULL || brackets == NULL || levels == NULL || bytes == NULL) quit(4, "out of memory");
  fribidi_get_bidi_types(points, (FriBidiStrIndex)count, types);
  fribidi_get_bracket_types(points, (FriBidiStrIndex)count, types, brackets);
  FriBidiLevel most = count == 0 ? 1
                                 : fribidi_get_par_embedding_levels_ex(types, brackets, (FriBidiStrIndex)count, &base,
                                                                       levels);
  free(points);
  free(types);
  free(brackets);
  if (most == 0) {
    free(levels);
    free(bytes);
    send_error(id, "INTERNAL", "FriBidi could not resolve the paragraph");
    return;
  }
  for (size_t i = 0; i < count; i++) bytes[i] = (unsigned char)levels[i];
  free(levels);
  struct text r = {0};
  puts_text(&r, "\"bidi\":{\"paragraphLevel\":");
  put_u64(&r, FRIBIDI_DIR_TO_LEVEL(base));
  puts_text(&r, ",\"levels\":");
  put_base64(&r, bytes, count);
  puts_text(&r, "}");
  free(bytes);
  send_result(id, false, &r);
  free(r.bytes);
}

// ---------------------------------------------------------------------------------------------------------------
// The self-test.

// flint --self-test: what the helper sees of its isolation, each a system call's answer (a negative error number
// for a refusal), and how many of the bundled fonts it can read. Executing "/" fails whatever the filter says, so
// the check never replaces the helper.
static long answer_of(long result) { return result < 0 ? -(long)errno : result; }

static void serve_self_test(uint64_t id, const struct json *job) {
  static const char *const names[] = {NULL};
  only(job, names, "selfTest");
  struct text r = {0};
  puts_text(&r, "\"selfTest\":{");
  put_member(&r, "pid", getpid(), true);
  put_member(&r, "parentPid", getppid(), false);
  put_member(&r, "uid", getuid(), false);
  put_member(&r, "noNewPrivs", answer_of(prctl(PR_GET_NO_NEW_PRIVS, 0, 0, 0, 0)), false);
  put_member(&r, "dumpable", answer_of(prctl(PR_GET_DUMPABLE, 0, 0, 0, 0)), false);
  int opened = open("/etc/passwd", O_RDONLY | O_CLOEXEC);
  put_member(&r, "openPasswd", answer_of(opened), false);
  if (opened >= 0) close(opened);
  // Opening a bundled font for writing changes nothing even where it is allowed: it neither creates nor truncates.
  char path[4096];
  snprintf(path, sizeof path, "%s/%s", fonts_folder, bundled_files[0]);
  int written = open(path, O_WRONLY | O_CLOEXEC);
  put_member(&r, "openWrite", answer_of(written), false);
  if (written >= 0) close(written);
  int sock = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
  put_member(&r, "socket", answer_of(sock), false);
  if (sock >= 0) close(sock);
  char *const no_arguments[] = {NULL};
  put_member(&r, "exec", answer_of(execve("/", no_arguments, no_arguments)), false);
  int fonts = 0;
  for (size_t i = 0; i < BUNDLED; i++) {
    snprintf(path, sizeof path, "%s/%s", fonts_folder, bundled_files[i]);
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd >= 0) fonts++, close(fd);
  }
  put_member(&r, "fonts", fonts, false);
  puts_text(&r, "}");
  send_result(id, false, &r);
  free(r.bytes);
}

// ---------------------------------------------------------------------------------------------------------------
// The loop.

// Serves one frame. A frame that is not a renderJob or cancel of ipc-v1.json ends the helper with status 2.
static uint64_t last_id;
static bool any_id;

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
    malformed("a frame that is not the internal protocol's");
  }
  if (strcmp(kind, "cancel") == 0) {
    // Jobs are served one at a time, in order, so a cancelled job has been answered already.
    if (payload->first != NULL || !any_id || id > last_id) malformed("a cancel of no job sent");
  } else if (strcmp(kind, "renderJob") == 0) {
    const struct json *job = payload->first;
    if (job == NULL || job->next != NULL || (any_id && id <= last_id)) {
      malformed("a job must have one operation and a fresh id");
    }
    last_id = id;
    any_id = true;
    static const struct {
      const char *name;
      void (*serve)(uint64_t, const struct json *);
    } jobs[] = {
        {"part", serve_part},
        {"selfTest", serve_self_test},       {"decodeImage", serve_decode_image}, {"encodePng", serve_encode_png},
        {"loadFont", serve_load_font},       {"unloadFont", serve_unload_font},   {"fontMetrics", serve_font_metrics},
        {"fontFeatures", serve_font_features},
        {"fontAxes", serve_font_axes},
        {"covers", serve_covers},            {"shapeText", serve_shape_text},     {"rasterGlyph", serve_raster_glyph},
        {"bidiLevels", serve_bidi_levels},
    };
    size_t i = 0;
    while (i < sizeof jobs / sizeof jobs[0] &&
           !(job->key_length == strlen(jobs[i].name) && memcmp(job->key, jobs[i].name, job->key_length) == 0)) {
      i++;
    }
    if (i == sizeof jobs / sizeof jobs[0]) malformed("a job that the helper does not know");
    jobs[i].serve(id, job);
  } else {
    malformed("a kind that the supervisor may not send it");
  }
  json_free(frame);
}

int main(int argc, char **argv) {
  // From here on it leaves no core dump, which would hold a page's data.
  if (prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0) quit(4, "it could not be kept from leaving a core dump");
  if (argc != 2) quit(2, "usage: flint_codec FONTS");
  fonts_folder = argv[1];
  if (FT_Init_FreeType(&library) != 0) quit(4, "FreeType did not start");
  struct text input = {0};
  for (;;) {
    char buffer[65536];
    ssize_t got = read(0, buffer, sizeof buffer);
    if (got < 0 && errno == EINTR) continue;
    if (got < 0) quit(4, "reading standard input failed");
    if (got == 0) break;
    put(&input, buffer, (size_t)got);
    serve_frames(&input, serve);
  }
  return input.length == 0 ? 0 : 2;
}
