"""Replace English text printed on JPEG bitmaps (DefineBitsJPEG2 / JPEG3), e.g. the museum claw poster.

One bitmap_texts.csv row per text block. The key carries the block's bounds in image pixels:
    minigames/HandsMinigameGraphic.swf#157@290,215,648,505
The bounds may be generous, but must not cut through the text; dark or coloured marks that cross the
bounds (pointer lines, drawings) are kept. kind: 'paint:<align>[,i][,s=<k>]'
    align  left / right / center — left/right follow the slant of the original line edges
    i      italic (slanted) lettering
    s=<k>  letter size as k times the original line height (default 1.15; paragraphs keep the line pitch)
The English ink is erased by blending the surrounding paper in, and the Japanese lines (translation,
lines separated by \\n) are drawn in the colour of the original ink.
"""
import io, struct, zlib
import numpy as np
from PIL import Image, ImageDraw, ImageFont

JPEG_TAGS = (21, 35)


def _lum(a):
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114


def decode_jpeg(code, data):
    """-> (id, RGB image, alpha bytes still zlib-compressed or None)."""
    cid = struct.unpack('<H', data[:2])[0]
    if code == 35:
        off = struct.unpack('<I', data[2:6])[0]
        img, alpha = data[6:6 + off], data[6 + off:]
    elif code == 21:
        img, alpha = data[2:], None
    else:
        raise ValueError('not a JPEG bitmap tag: %d' % code)
    if img[:4] == b'\xff\xd9\xff\xd8':  # old Flash IDE prefix (an empty JPEG before the real one)
        img = img[4:]
    im = Image.open(io.BytesIO(img))
    if im.format != 'JPEG':
        raise ValueError('bitmap %d is %s, not JPEG' % (cid, im.format))
    return cid, im.convert('RGB'), alpha


def encode_jpeg(code, cid, im, alpha):
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=94, subsampling=0)  # baseline, 4:4:4 keeps the new lettering sharp
    jpg = buf.getvalue()
    if code == 35:
        return struct.pack('<HI', cid, len(jpg)) + jpg + alpha
    return struct.pack('<H', cid) + jpg


# --- small image filters (numpy only, so the tool needs no SciPy; same results as scipy.ndimage)
def _gaussian_filter(a, sigma, truncate=4.0):
    """scipy.ndimage.gaussian_filter for a 2-D array: separable, mode 'reflect' (= numpy 'symmetric')."""
    radius = int(truncate * float(sigma) + 0.5)
    x = np.arange(-radius, radius + 1)
    k = np.exp(-0.5 / (sigma * sigma) * x ** 2)
    k = k / k.sum()
    out = a
    for axis in (0, 1):
        p = np.pad(np.asarray(out, np.float64), [(radius, radius) if ax == axis else (0, 0) for ax in (0, 1)],
                   mode='symmetric')
        if axis == 0:
            p = p.T
        res = np.empty((p.shape[0], p.shape[1] - 2 * radius))
        for i, row in enumerate(p):
            res[i] = np.convolve(row, k, mode='valid')  # k is symmetric: convolution == correlation
        out = (res.T if axis == 0 else res).astype(a.dtype)
    return out


def _dilate(m, iterations=1, diagonal=True):
    """scipy.ndimage.binary_dilation with a 3x3 (diagonal=True) or cross-shaped structure."""
    for _ in range(iterations):
        d = m.copy()
        d[1:] |= m[:-1]; d[:-1] |= m[1:]; d[:, 1:] |= m[:, :-1]; d[:, :-1] |= m[:, 1:]
        if diagonal:
            d[1:, 1:] |= m[:-1, :-1]; d[1:, :-1] |= m[:-1, 1:]; d[:-1, 1:] |= m[1:, :-1]; d[:-1, :-1] |= m[1:, 1:]
        m = d
    return m


def _touching_edge(m):
    """Pixels of m 8-connected to the array's border (what labelling + 'label on the border' gave)."""
    edge = np.zeros_like(m)
    edge[0], edge[-1], edge[:, 0], edge[:, -1] = m[0], m[-1], m[:, 0], m[:, -1]
    cur = edge
    while True:
        nxt = _dilate(cur) & m
        if (nxt == cur).all():
            return cur
        cur = nxt


def _fill_holes(a, keep, sigma=6.0):
    """Normalised convolution: pixels where keep is False become a smooth blend of the kept pixels."""
    out = a.copy()
    todo = ~keep
    s = sigma
    while todo.any() and s < 400:
        w = _gaussian_filter(keep.astype(np.float32), s)
        for c in range(a.shape[2]):
            v = _gaussian_filter(a[..., c] * keep, s)
            out[..., c] = np.where(todo & (w > 0.05), v / np.maximum(w, 1e-6), out[..., c])
        todo = todo & (w <= 0.05)
        s *= 2
    return out


def text_ink(a, box, delta=45):
    """Ink of the text inside box: dark or coloured components that do not touch the box edge.
    Returns (mask of the whole image, ink bbox, ink colour, [(top, bottom, left, right) per original line])."""
    x0, y0, x1, y1 = box
    sub = a[y0:y1, x0:x1]
    L = _lum(sub)
    bg = np.percentile(L, 75)
    chroma = sub.max(axis=2) - sub.min(axis=2)
    ink = (L < bg - delta) | (chroma > np.percentile(chroma, 50) + 60)
    keep = ink & ~_touching_edge(ink)
    if not keep.any():
        raise ValueError('no text inside %s' % (box,))
    ys, xs = np.nonzero(keep)
    bbox = (x0 + xs.min(), y0 + ys.min(), x0 + xs.max() + 1, y0 + ys.max() + 1)
    strong = keep & (L < np.percentile(L[keep], 30) + 1)
    col = tuple(int(v) for v in np.median(sub[strong], axis=0))
    full = np.zeros(a.shape[:2], bool)
    full[y0:y1, x0:x1] = keep
    runs, start = [], None
    for y, v in enumerate(list(keep.any(axis=1)) + [False]):
        if v and start is None:
            start = y
        elif not v and start is not None:
            runs.append([start, y])
            start = None
    merged = []
    for r in runs:  # bridge tiny gaps (dots, accents) inside one line
        if merged and r[0] - merged[-1][1] <= 3:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    lines = []
    for r0, r1 in (r for r in merged if r[1] - r[0] >= 6):
        cols = np.nonzero(keep[r0:r1].any(axis=0))[0]
        lines.append((y0 + r0, y0 + r1, x0 + cols.min(), x0 + cols.max() + 1))
    return full, bbox, col, lines


def _edge_fit(lines, idx):
    """x = p*y + q through one edge of the original lines (idx 2: left ends, 3: right ends)."""
    ys = np.array([(l[0] + l[1]) / 2 for l in lines], float)
    xs = np.array([l[idx] for l in lines], float)
    if len(lines) < 2:
        return 0.0, xs[0]
    return tuple(np.polyfit(ys, xs, 1))


def paint_region(im, box, lines, font_path, font_index, align='center', italic=False, size=None):
    """Erase the English block inside box and draw the Japanese lines. Returns (new image, info)."""
    a = np.asarray(im.convert('RGB')).astype(np.float32).copy()
    mask, bbox, col, olines = text_ink(a, box)
    if not olines:
        raise ValueError('no text lines inside %s' % (box,))
    # JPEG ringing reaches a few pixels past the ink (both darker and brighter than the paper)
    erase = _dilate(mask, iterations=6)
    pad = 40
    X0, Y0 = max(0, box[0] - pad), max(0, box[1] - pad)
    X1, Y1 = min(a.shape[1], box[2] + pad), min(a.shape[0], box[3] + pad)
    sub = a[Y0:Y1, X0:X1]
    e = erase[Y0:Y1, X0:X1]
    L = _lum(sub)
    paper = np.median(L[~e])
    near = _dilate(np.abs(L - paper) > 18, iterations=2, diagonal=False)  # lines/drawings stay out of the blend
    filled = _fill_holes(sub.copy(), ~e & ~near)
    sub[e] = filled[e]
    out = Image.fromarray(np.clip(a + 0.5, 0, 255).astype(np.uint8))

    pitch = float(np.median([olines[i + 1][0] - olines[i][0] for i in range(len(olines) - 1)])) if len(olines) > 1 else 0
    oh = float(np.median([l[1] - l[0] for l in olines]))
    n = len(lines)
    px = int(round((size or 1.15) * oh))
    if pitch:
        px = min(px, int(pitch / 1.2))
    room = (bbox[2] - bbox[0]) + (60 if len(olines) > 1 else 0)  # paragraphs may run a little wider

    def font_of(sz):
        f = ImageFont.truetype(font_path, sz, index=font_index)
        return f, max(f.getbbox(t)[2] - f.getbbox(t)[0] for t in lines)
    f, w = font_of(px)
    while w > room and px > 8:
        px -= 1
        f, w = font_of(px)
    step = max(pitch, px * 1.22) if n > 1 else 0
    cy = (bbox[1] + bbox[3]) / 2
    top = cy - (step * (n - 1) + px) / 2
    pl, ql = _edge_fit(olines, 2)
    pr, qr = _edge_fit(olines, 3)
    layer = Image.new('L', out.size, 0)
    d = ImageDraw.Draw(layer)
    ref = f.getbbox('口')
    for i, t in enumerate(lines):
        yc = top + i * step + px / 2
        tb = f.getbbox(t)
        tw = tb[2] - tb[0]
        if align == 'left':
            x = pl * yc + ql
        elif align == 'right':
            x = pr * yc + qr - tw
        else:
            x = (bbox[0] + bbox[2]) / 2 - tw / 2
        d.text((x - tb[0], yc - (ref[1] + ref[3]) / 2), t, font=f, fill=255)
    if italic:
        k = 0.2
        layer = layer.transform(layer.size, Image.AFFINE, (1, k, -k * cy, 0, 1, 0), resample=Image.BICUBIC)
    out.paste(Image.new('RGB', out.size, col), (0, 0), layer)
    return out, dict(bbox=bbox, col=col, lines=olines, size=px)


def parse_kind(kind):
    """'paint:left,i,s=1.3' -> dict(align='left', italic=True, size=1.3)."""
    head, _, opts = kind.partition(':')
    if head != 'paint':
        raise ValueError('kind %r is not supported for JPEG bitmaps (use paint:...)' % kind)
    res = dict(align='center', italic=False, size=None)
    for o in filter(None, (x.strip() for x in opts.split(','))):
        if o in ('left', 'right', 'center'):
            res['align'] = o
        elif o == 'i':
            res['italic'] = True
        elif o.startswith('s='):
            res['size'] = float(o[2:])
        else:
            raise ValueError('unknown paint option %r' % o)
    return res


def replace_photo(code, data, regions, font_path, font_index):
    """regions: [(box string 'x0,y0,x1,y1', kind, translation)]. Returns (new tag data, new image)."""
    cid, im, alpha = decode_jpeg(code, data)
    for box, kind, translation in regions:
        b = tuple(int(v) for v in box.split(','))
        if len(b) != 4 or b[2] > im.width or b[3] > im.height:
            raise ValueError('bad bounds %s for a %dx%d image' % (box, im.width, im.height))
        im, _ = paint_region(im, b, translation.replace('\\n', '\n').split('\n'), font_path, font_index,
                             **parse_kind(kind))
    return encode_jpeg(code, cid, im, alpha), im
