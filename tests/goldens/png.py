"""Reads and writes 8-bit PNG images with the standard library alone, for the golden tests.

    read(path)                     (width, height, channels, rows): channels 3 (RGB) or 4 (RGBA), rows of bytes
    write(path, width, height, rgb) writes an RGB image of `rgb`, rows top to bottom

Only what the goldens use is read: bit depth 8, color type 2 or 6, no interlacing. Anything else is refused.
"""

import struct
import zlib

SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _predict(left, up, corner):
    """The Paeth predictor (PNG §9.4)."""
    estimate = left + up - corner
    to_left, to_up, to_corner = abs(estimate - left), abs(estimate - up), abs(estimate - corner)
    if to_left <= to_up and to_left <= to_corner:
        return left
    return up if to_up <= to_corner else corner


def _unfilter(kind, line, previous, channels):
    """Undoes a scanline's filter (PNG §9.2), in place."""
    for x in range(len(line)):
        left = line[x - channels] if x >= channels else 0
        up = previous[x]
        corner = previous[x - channels] if x >= channels else 0
        if kind == 0:
            continue
        if kind == 1:
            line[x] = (line[x] + left) & 255
        elif kind == 2:
            line[x] = (line[x] + up) & 255
        elif kind == 3:
            line[x] = (line[x] + (left + up) // 2) & 255
        elif kind == 4:
            line[x] = (line[x] + _predict(left, up, corner)) & 255
        else:
            raise ValueError("a scanline has filter type %d" % kind)


def read(path):
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(SIGNATURE):
        raise ValueError(path + " is not a PNG")
    at, header, compressed = len(SIGNATURE), None, []
    while at + 8 <= len(data):
        (length,) = struct.unpack(">I", data[at:at + 4])
        kind, body = data[at + 4:at + 8], data[at + 8:at + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            compressed.append(body)
        elif kind == b"IEND":
            break
        at += 12 + length
    if header is None:
        raise ValueError(path + " has no IHDR chunk")
    width, height, depth, color, _, _, interlace = header
    if depth != 8 or color not in (2, 6) or interlace != 0:
        raise ValueError(path + ": only 8-bit RGB or RGBA PNGs without interlacing are read")
    channels = 3 if color == 2 else 4
    raw = zlib.decompress(b"".join(compressed))
    stride = width * channels
    if len(raw) != height * (stride + 1):
        raise ValueError(path + ": the image data does not hold %dx%d pixels" % (width, height))
    rows, previous = [], bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        line = bytearray(raw[start + 1:start + 1 + stride])
        _unfilter(raw[start], line, previous, channels)
        rows.append(bytes(line))
        previous = line
    return width, height, channels, rows


def write(path, width, height, rgb):
    if len(rgb) != width * height * 3:
        raise ValueError("%s: %d bytes are not %dx%d RGB pixels" % (path, len(rgb), width, height))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    stride = width * 3
    raw = b"".join(b"\x00" + bytes(rgb[y * stride:(y + 1) * stride]) for y in range(height))
    with open(path, "wb") as f:
        f.write(SIGNATURE
                + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9))
                + chunk(b"IEND", b""))
