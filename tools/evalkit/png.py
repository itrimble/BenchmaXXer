"""Minimal PNG decoder/encoder, Python standard library only (no PIL in the scoring sandbox).

decode(data) -> Image(width, height, channels=3 or 1, pixels=bytearray RGB or gray, text={keyword: value})
Supports bit depth 8 (and 16, reduced to 8) for colour types 0, 2, 3, 4, 6, non-interlaced; alpha is dropped
(composited on black). Sizes are capped and decompression is bounded, because candidate files are untrusted.
"""
import struct
import zlib

MAX_SIDE = 8192
MAX_PIXELS = 40_000_000
SIG = b"\x89PNG\r\n\x1a\n"


class PNGError(ValueError):
    pass


class Image:
    __slots__ = ("width", "height", "channels", "pixels", "text")

    def __init__(self, width, height, channels, pixels, text=None):
        self.width, self.height, self.channels, self.pixels = width, height, channels, pixels
        self.text = text or {}

    def rgb(self):
        if self.channels == 3:
            return self
        out = bytearray(self.width * self.height * 3)
        out[0::3] = out[1::3] = out[2::3] = self.pixels
        return Image(self.width, self.height, 3, out, self.text)

    def gray(self):
        if self.channels == 1:
            return self
        p = self.pixels
        out = bytearray((p[i] * 299 + p[i + 1] * 587 + p[i + 2] * 114) // 1000 for i in range(0, len(p), 3))
        return Image(self.width, self.height, 1, out, self.text)


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def decode(data):
    if not data.startswith(SIG):
        raise PNGError("not a PNG")
    pos, idat, text, palette, ihdr = 8, [], {}, None, None
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        if len(chunk) != length:
            raise PNGError("truncated chunk")
        pos += 12 + length
        if ctype == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", chunk)
        elif ctype == b"PLTE":
            palette = chunk
        elif ctype == b"IDAT":
            idat.append(chunk)
        elif ctype == b"tEXt" and b"\x00" in chunk:
            k, v = chunk.split(b"\x00", 1)
            text[k.decode("latin-1")] = v.decode("latin-1")
        elif ctype == b"iTXt":
            try:
                k, rest = chunk.split(b"\x00", 1)
                comp, _method, rest = rest[0], rest[1], rest[2:]
                _lang, rest = rest.split(b"\x00", 1)
                _tkey, val = rest.split(b"\x00", 1)
                text[k.decode("latin-1")] = (zlib.decompress(val) if comp else val).decode("utf-8", "replace")
            except (ValueError, zlib.error, IndexError):
                pass
        elif ctype == b"IEND":
            break
    if ihdr is None:
        raise PNGError("no IHDR")
    w, h, depth, ctype, _c, _f, interlace = ihdr
    if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE and w * h <= MAX_PIXELS):
        raise PNGError(f"size {w}x{h} out of bounds")
    if interlace:
        raise PNGError("interlaced PNG not supported")
    if depth not in (8, 16) or ctype not in (0, 2, 3, 4, 6) or (ctype == 3 and depth != 8):
        raise PNGError(f"unsupported depth {depth} / colour type {ctype}")
    spp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    bpp = spp * depth // 8
    stride = w * bpp
    need = h * (stride + 1)
    d = zlib.decompressobj()
    raw = d.decompress(b"".join(idat), need + 1)
    if len(raw) < need:
        raise PNGError("image data too short")
    out = bytearray(h * stride)
    prev = bytearray(stride)
    for y in range(h):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        if f == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                line[i] = (line[i] + ((line[i - bpp] if i >= bpp else 0) + prev[i]) // 2) & 255
        elif f == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                c = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(a, prev[i], c)) & 255
        elif f != 0:
            raise PNGError(f"bad filter {f}")
        out[y * stride:(y + 1) * stride] = line
        prev = line
    if depth == 16:
        out = out[0::2]
    n = w * h
    if ctype == 0:
        return Image(w, h, 1, out, text)
    if ctype == 2:
        return Image(w, h, 3, out, text)
    if ctype == 3:
        if palette is None:
            raise PNGError("palette missing")
        rgb = bytearray(n * 3)
        for i, idx in enumerate(out):
            rgb[i * 3:i * 3 + 3] = palette[idx * 3:idx * 3 + 3]
        return Image(w, h, 3, rgb, text)
    if ctype == 4:
        g, a = out[0::2], out[1::2]
        return Image(w, h, 1, bytearray(gv * av // 255 for gv, av in zip(g, a)), text)
    rgb = bytearray(n * 3)
    a = out[3::4]
    for c in range(3):
        rgb[c::3] = bytes(v * av // 255 for v, av in zip(out[c::4], a))
    return Image(w, h, 3, rgb, text)


def read(path):
    with open(path, "rb") as f:
        return decode(f.read())


def encode(img, text=None):
    """8-bit gray (channels 1) or RGB (channels 3), filter 0, optional tEXt chunks."""
    ctype = {1: 0, 3: 2}[img.channels]
    stride = img.width * img.channels
    raw = bytearray()
    for y in range(img.height):
        raw.append(0)
        raw += img.pixels[y * stride:(y + 1) * stride]

    def chunk(t, body):
        return struct.pack(">I", len(body)) + t + body + struct.pack(">I", zlib.crc32(t + body) & 0xFFFFFFFF)

    out = SIG + chunk(b"IHDR", struct.pack(">IIBBBBB", img.width, img.height, 8, ctype, 0, 0, 0))
    for k, v in (text or {}).items():
        out += chunk(b"tEXt", k.encode("latin-1") + b"\x00" + v.encode("latin-1", "replace"))
    out += chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")
    return out


def write(path, img, text=None):
    with open(path, "wb") as f:
        f.write(encode(img, text))
