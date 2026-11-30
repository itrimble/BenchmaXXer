"""Image comparisons for the ComfyUI benchmarks (stdlib only). Images are png.Image; masks are gray png.Image
where > 127 means "inside" (editable)."""


def _check(a, b):
    if (a.width, a.height) != (b.width, b.height):
        raise ValueError(f"size mismatch {a.width}x{a.height} vs {b.width}x{b.height}")


def dilate(mask, r):
    """Square dilation by r pixels (separable max filter), returns a bytearray of 0/1 per pixel."""
    w, h = mask.width, mask.height
    m = bytearray(1 if v > 127 else 0 for v in mask.pixels)
    if r <= 0:
        return m
    tmp = bytearray(w * h)
    for y in range(h):
        row = m[y * w:(y + 1) * w]
        ones = [i for i, v in enumerate(row) if v]
        line = bytearray(w)
        for i in ones:
            line[max(0, i - r):min(w, i + r + 1)] = b"\x01" * (min(w, i + r + 1) - max(0, i - r))
        tmp[y * w:(y + 1) * w] = line
    out = bytearray(w * h)
    for x in range(w):
        col = tmp[x::w]
        ones = [i for i, v in enumerate(col) if v]
        line = bytearray(h)
        for i in ones:
            line[max(0, i - r):min(h, i + r + 1)] = b"\x01" * (min(h, i + r + 1) - max(0, i - r))
        out[x::w] = line
    return out


def diff_stats(a, b, select=None, threshold=24):
    """Mean absolute difference over RGB (0-255) and the fraction of pixels whose largest channel difference exceeds
    threshold. select: optional bytearray of 0/1 per pixel choosing which pixels count."""
    _check(a, b)
    a, b = a.rgb().pixels, b.rgb().pixels
    total = big = n = 0
    for i in range(0, len(a), 3):
        if select is not None and not select[i // 3]:
            continue
        d0, d1, d2 = abs(a[i] - b[i]), abs(a[i + 1] - b[i + 1]), abs(a[i + 2] - b[i + 2])
        total += d0 + d1 + d2
        big += max(d0, d1, d2) > threshold
        n += 1
    return {"mad": total / (3 * n) if n else 0.0, "big_frac": big / n if n else 0.0, "pixels": n}


def outside(mask, band):
    """Selector for pixels outside the mask, ignoring a band of `band` pixels around its edge."""
    d = dilate(mask, band)
    return bytearray(0 if v else 1 for v in d)


def inside(mask):
    return bytearray(1 if v > 127 else 0 for v in mask.pixels)


def union(*sels):
    out = bytearray(len(sels[0]))
    for s in sels:
        for i, v in enumerate(s):
            if v:
                out[i] = 1
    return out


def coverage(img, rgb, tol=40):
    """Fraction of pixels within Euclidean RGB distance tol of colour rgb."""
    p = img.rgb().pixels
    r0, g0, b0 = rgb
    t2 = tol * tol
    hit = 0
    for i in range(0, len(p), 3):
        dr, dg, db = p[i] - r0, p[i + 1] - g0, p[i + 2] - b0
        hit += dr * dr + dg * dg + db * db <= t2
    return hit / (len(p) // 3)


def thumb(img, tw=64, th=36):
    """Box-average downscale to tw x th (RGB), for coarse layout comparisons."""
    img = img.rgb()
    w, h, p = img.width, img.height, img.pixels
    out = []
    for ty in range(th):
        y0, y1 = ty * h // th, max(ty * h // th + 1, (ty + 1) * h // th)
        for tx in range(tw):
            x0, x1 = tx * w // tw, max(tx * w // tw + 1, (tx + 1) * w // tw)
            s = [0, 0, 0]
            for y in range(y0, y1, 2):
                for x in range(x0, x1, 2):
                    i = (y * w + x) * 3
                    s[0] += p[i]; s[1] += p[i + 1]; s[2] += p[i + 2]
            n = len(range(y0, y1, 2)) * len(range(x0, x1, 2))
            out.append((s[0] / n, s[1] / n, s[2] / n))
    return out


def thumb_distance(a, b):
    return sum(abs(x - y) for pa, pb in zip(a, b) for x, y in zip(pa, pb)) / (3 * len(a))
