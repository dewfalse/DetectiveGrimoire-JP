"""Replace English text painted into DefineBitsLossless2 bitmaps.

kinds:
  onoff  — a toggle with a light "ON" and a dark "OFF" on a dark pill; translation "オン|オフ"
  label  — dark/coloured text on a transparent background; translation lines separated by newlines
  tab    — light lettering on a solid dark plate ('tab:<k>': new text up to k times the old letter height)
  outlined — light lettering with a dark rim on a transparent background, an end dot on each side
  plate  — lettering in the middle of a plate with ornaments at both ends (challenge start / complete banners)
  arch   — like plate, but the letters follow an arc (the PROFILE tab)
  glow   — light lettering with a dark rim on a transparent background (notes area labels, profile names)
  sign:<id> — notes-screen header on a fixed sign plate; <id> is a bitmap in the same file whose letters sit
           inside the plate (the clean plate is made from it)
"""
import os, struct, sys, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont


def decode(data):
    cid = struct.unpack('<H', data[:2])[0]
    fmt, w, h = data[2], *struct.unpack('<HH', data[3:7])
    if fmt != 5:
        raise ValueError('only 32-bit bitmaps are supported')
    im = Image.frombytes('RGBA', (w, h), zlib.decompress(data[7:]), 'raw', 'ARGB')
    px = im.load()
    for y in range(h):  # un-premultiply
        for x in range(w):
            r, g, b, a = px[x, y]
            if 0 < a < 255:
                px[x, y] = (min(255, r * 255 // a), min(255, g * 255 // a), min(255, b * 255 // a), a)
    return cid, im


def encode(cid, im):
    im = im.convert('RGBA')
    w, h = im.size
    px = im.load()
    raw = bytearray()
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 255:
                r, g, b = r * a // 255, g * a // 255, b * a // 255
            raw += bytes((a, r, g, b))
    return struct.pack('<HBHH', cid, 5, w, h) + zlib.compress(bytes(raw), 9)


def lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def median_color(cols):
    if not cols:
        return (0, 0, 0)
    return tuple(sorted(c[k] for c in cols)[len(cols) // 2] for k in range(3))


def fit_font(path, index, text, box_w, box_h, bold=0.05):
    """Largest font whose rendered ink (including the bold stroke) fits (box_w, box_h)."""
    size = max(6, int(box_h * 1.6))
    while size > 6:
        f = ImageFont.truetype(path, size, index=index)
        b = f.getbbox(text, stroke_width=max(0, int(round(size * bold))))
        if b[2] - b[0] <= box_w and b[3] - b[1] <= box_h:
            return f
        size -= 1
    return ImageFont.truetype(path, 6, index=index)


def draw_centered(im, font, text, cx, cy, color, bold=0.05):
    """Draw text centred at (cx, cy); a same-colour stroke makes it as heavy as the original lettering."""
    d = ImageDraw.Draw(im)
    sw = max(0, int(round(font.size * bold)))
    b = font.getbbox(text, stroke_width=sw)
    d.text((cx - (b[0] + b[2]) / 2, cy - (b[1] + b[3]) / 2), text, font=font, fill=color,
           stroke_width=sw, stroke_fill=color)


def replace_onoff(im, texts, font_path, font_index):
    w, h = im.size
    px = im.load()
    x0, x1, y0, y1 = int(w * 0.12), int(w * 0.88), int(h * 0.2), int(h * 0.8)
    inner = [px[x, y] for y in range(y0, y1) for x in range(x0, x1) if px[x, y][3] == 255]
    bg = median_color(inner)
    bl = lum(bg)
    light = [(x, y, px[x, y]) for y in range(y0, y1) for x in range(x0, x1)
             if px[x, y][3] == 255 and lum(px[x, y]) > bl + 60]
    # the dark word sits on the same text band as the light one, to its right
    ly0 = min(p[1] for p in light) - 3 if light else y0
    ly1 = max(p[1] for p in light) + 3 if light else y1
    lx1 = max(p[0] for p in light) if light else x0
    dx1 = int(w * 0.93)
    dark = [(x, y, px[x, y]) for y in range(max(y0, ly0), min(y1, ly1 + 1)) for x in range(lx1 + 1, dx1)
            if px[x, y][3] == 255 and lum(px[x, y]) < bl - 12]
    out = im.copy()
    d = ImageDraw.Draw(out)
    for pts, text in ((light, texts[0]), (dark, texts[1])):
        if not pts:
            continue
        bx0, bx1 = min(p[0] for p in pts), max(p[0] for p in pts)
        by0, by1 = min(p[1] for p in pts), max(p[1] for p in pts)
        col = median_color([p[2] for p in pts])
        d.rectangle([bx0 - 2, by0 - 2, bx1 + 2, by1 + 2], fill=bg + (255,))
        f = fit_font(font_path, font_index, text, (bx1 - bx0) * 1.25, (by1 - by0) * 1.05)
        draw_centered(out, f, text, (bx0 + bx1) / 2, (by0 + by1) / 2, col + (255,))
    return out


def replace_label(im, lines, font_path, font_index):
    w, h = im.size
    px = im.load()
    opaque = [(x, y) for y in range(h) for x in range(w) if px[x, y][3] > 128]
    col = median_color([px[x, y] for x, y in opaque])
    # text rows of the original
    rows, cur = [], None
    for y in range(h):
        has = any(px[x, y][3] > 128 for x in range(w))
        if has and cur is None:
            cur = y
        if not has and cur is not None:
            rows.append((cur, y - 1)); cur = None
    if cur is not None:
        rows.append((cur, h - 1))
    out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    n = len(lines)
    if len(rows) == n:
        bands = rows
    else:
        bands = [(int(i * h / n), int((i + 1) * h / n) - 1) for i in range(n)]
    for text, (a, b) in zip(lines, bands):
        f = fit_font(font_path, font_index, text, w * 0.98, (b - a + 1) * 0.95)
        draw_centered(out, f, text, w / 2, (a + b) / 2, col + (255,))
    return out


def replace_tab(im, lines, font_path, font_index, scale=0.95):
    """Light lettering on a solid dark plate (e.g. the clue-category tabs): paint the letters over with the
    plate colour (only where the plate is opaque) and draw the new lines in the letter colour, in the same box."""
    w, h = im.size
    px = im.load()
    opaque = [(x, y) for y in range(h) for x in range(w) if px[x, y][3] == 255]
    bg = median_color([px[x, y] for x, y in opaque])
    bl = lum(bg)
    bright = [(x, y) for x, y in opaque if lum(px[x, y]) > bl + 60]
    if not bright:
        return im
    # the letters are the brightest marks; dimmer details (screws, rims) stay
    top = sorted(lum(px[x, y]) for x, y in bright)[len(bright) * 3 // 4]
    cut = (bl + top) / 2
    letters = [(x, y) for x, y in bright if lum(px[x, y]) > cut]
    col = median_color([px[x, y] for x, y in letters])
    bx0, bx1 = min(p[0] for p in letters), max(p[0] for p in letters)
    by0, by1 = min(p[1] for p in letters), max(p[1] for p in letters)
    out = im.copy()
    po = out.load()
    for y in range(max(0, by0 - 2), min(h, by1 + 3)):
        for x in range(max(0, bx0 - 2), min(w, bx1 + 3)):
            if po[x, y][3] > 0:
                po[x, y] = bg + (po[x, y][3],)
    n = len(lines)
    band = (by1 - by0 + 1) / n
    for i, text in enumerate(lines):
        f = fit_font(font_path, font_index, text, (bx1 - bx0) * 1.05, band * scale)
        draw_centered(out, f, text, (bx0 + bx1) / 2, by0 + band * (i + 0.5), col + (255,))
    return out


def replace_outlined(im, text, font_path, font_index):
    """Light lettering with a dark rim on a transparent background, with a dot at each end (the area name
    labels): keep the two end dots, draw the new text between them with the same fill and rim colours."""
    w, h = im.size
    px = im.load()
    solid = [(x, y) for y in range(h) for x in range(w) if px[x, y][3] > 200]
    light = [px[x, y] for x, y in solid if lum(px[x, y]) > 150]
    dark = [px[x, y] for x, y in solid if lum(px[x, y]) < 90]
    fill = median_color(light) if light else (240, 240, 230)
    rim = median_color(dark) if dark else (30, 30, 30)
    cols = [any(px[x, y][3] > 40 for y in range(h)) for x in range(w)]
    # end dots: the first / last run of non-empty columns, if a gap follows / precedes them
    def run(xs):
        start = next((x for x in xs if cols[x]), None)
        if start is None:
            return None
        end = start
        for x in xs[xs.index(start):]:
            if not cols[x]:
                break
            end = x
        return (min(start, end), max(start, end))
    left = run(list(range(w)))
    right = run(list(range(w - 1, -1, -1)))
    out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    inner0, inner1 = 0, w
    for r in (left, right):
        if r and (r[1] - r[0]) < w * 0.12:  # a dot, not the lettering
            out.paste(im.crop((r[0], 0, r[1] + 1, h)), (r[0], 0))
    if left and (left[1] - left[0]) < w * 0.12:
        inner0 = left[1] + 1
    if right and (right[1] - right[0]) < w * 0.12:
        inner1 = right[0]
    pad = max(2, int(h * 0.12))
    box_w, box_h = (inner1 - inner0) - 2 * pad, h * 0.86
    size = max(6, int(box_h * 1.6))
    while size > 6:
        f = ImageFont.truetype(font_path, size, index=font_index)
        sw = max(1, int(round(size * 0.1)))
        b = f.getbbox(text, stroke_width=sw)
        if b[2] - b[0] <= box_w and b[3] - b[1] <= box_h:
            break
        size -= 1
    f = ImageFont.truetype(font_path, size, index=font_index)
    sw = max(1, int(round(size * 0.1)))
    b = f.getbbox(text, stroke_width=sw)
    cx, cy = (inner0 + inner1) / 2, h / 2
    ImageDraw.Draw(out).text((cx - (b[0] + b[2]) / 2, cy - (b[1] + b[3]) / 2), text, font=f, fill=fill + (255,),
                             stroke_width=sw, stroke_fill=rim + (255,))
    return out


def _grow(flags, centre, gap):
    """(first, last) index of the marks around `centre`, joining runs separated by at most `gap` empty slots."""
    marks = [i for i, f in enumerate(flags) if f]
    if not marks:
        return None
    lo = hi = min(marks, key=lambda i: abs(i - centre))
    while True:
        nxt = next((j for j in range(hi + 1, min(len(flags), hi + gap + 2)) if flags[j]), None)
        if nxt is None:
            break
        hi = nxt
    while True:
        prv = next((j for j in range(lo - 1, max(-1, lo - gap - 2), -1) if flags[j]), None)
        if prv is None:
            break
        lo = prv
    return lo, hi


def draw_tracked(im, font, text, cx, cy, color, spacing, bold=0.05):
    """Draw text with extra space between characters, its ink centred at (cx, cy)."""
    sw = max(0, int(round(font.size * bold)))
    adv = [font.getlength(ch) for ch in text]
    total = sum(adv) + spacing * (len(text) - 1)
    pad = font.size
    tmp = Image.new('RGBA', (int(total + 2 * pad), int(font.size * 2 + 2 * pad)), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    x = pad
    for ch, a in zip(text, adv):
        d.text((x, pad), ch, font=font, fill=color, stroke_width=sw, stroke_fill=color)
        x += a + spacing
    b = tmp.getbbox()
    if not b:
        return
    ink = tmp.crop(b)
    im.alpha_composite(ink, (int(round(cx - ink.width / 2)), int(round(cy - ink.height / 2))))


def _plate_letters(im, min_chroma=0):
    """Find lettering in the middle of a plate with ornaments at both ends: the marks that contrast with the plate,
    grown outwards from the centre while the gaps stay letter-sized, so ornaments beyond a wider gap stay.
    Returns None or a dict: bg (plate colour), col (letter colour), xr / yr (letter extent), runs (rows of each
    line), widths (ink width of each line), mark (x, y -> is a letter pixel). min_chroma > 0 also requires colourful
    pixels (max - min channel), which tells coloured letters from grey screws right next to them."""
    w, h = im.size
    px = im.load()
    core = [px[x, y][:3] for y in range(int(h * .3), int(h * .7)) for x in range(int(w * .4), int(w * .6))
            if px[x, y][3] == 255]
    bg = median_color(core)
    bl = lum(bg)

    def mark(x, y):
        p = px[x, y]
        return p[3] > 200 and abs(lum(p) - bl) > 70 and (not min_chroma or max(p[:3]) - min(p[:3]) >= min_chroma)
    gap = max(2, int(h * 0.07))
    ys = range(int(h * .2), int(h * .8))
    xr = _grow([any(mark(x, y) for y in ys) for x in range(w)], w // 2, gap)
    if not xr:
        return None
    rows = [any(mark(x, y) for x in range(xr[0], xr[1] + 1)) for y in range(h)]
    yr = _grow(rows, h // 2, gap)
    if not yr:
        return None
    runs = []
    for y in range(yr[0], yr[1] + 1):
        if rows[y]:
            if runs and runs[-1][1] == y - 1:
                runs[-1][1] = y
            else:
                runs.append([y, y])
    col = median_color([px[x, y] for y in range(yr[0], yr[1] + 1) for x in range(xr[0], xr[1] + 1) if mark(x, y)])
    widths = []
    for a, b in runs:
        xs = [x for x in range(xr[0], xr[1] + 1) if any(mark(x, y) for y in range(a, b + 1))]
        widths.append((max(xs) - min(xs) + 1) if xs else xr[1] - xr[0] + 1)
    return {'bg': bg, 'col': col, 'xr': xr, 'yr': yr, 'runs': runs, 'widths': widths, 'mark': mark}


def _paint_over(im, info):
    """Copy of im with the letter box painted in the plate colour (alpha kept)."""
    w, h = im.size
    out = im.copy()
    po = out.load()
    xr, yr, bg = info['xr'], info['yr'], info['bg']
    for y in range(max(0, yr[0] - 2), min(h, yr[1] + 3)):
        for x in range(max(0, xr[0] - 2), min(w, xr[1] + 3)):
            if po[x, y][3] > 0:
                po[x, y] = bg + (po[x, y][3],)
    return out


def replace_plate(im, lines, font_path, font_index):
    """Lettering in the middle of a plate with ornaments at both ends (the challenge start / complete banners:
    chains, screws, sparkles). The letters are painted over with the plate colour and each line is redrawn in its
    own row, spaced out towards the original line's width."""
    info = _plate_letters(im)
    if not info:
        return im
    xr, yr, runs, widths = info['xr'], info['yr'], info['runs'], info['widths']
    n = len(lines)
    if len(runs) != n:
        step = (yr[1] - yr[0] + 1) / n
        runs = [[int(yr[0] + i * step), int(yr[0] + (i + 1) * step) - 1] for i in range(n)]
        widths = [xr[1] - xr[0] + 1] * n
    out = _paint_over(im, info)
    cx = (xr[0] + xr[1]) / 2
    for text, (a, b), ow in zip(lines, runs, widths):
        f = fit_font(font_path, font_index, text, xr[1] - xr[0] + 1, (b - a + 1) * 0.95, bold=0.03)
        tw = f.getbbox(text)[2] - f.getbbox(text)[0]
        sp = 0.0
        if len(text) > 1 and tw < ow:
            sp = min((ow - tw) / (len(text) - 1), f.size * 0.35)
        draw_tracked(out, f, text, cx, (a + b) / 2, info['col'] + (255,), sp, bold=0.03)
    return out


def replace_arch(im, text, font_path, font_index, bold=0.04):
    """Lettering set on an arc on a plate (the PROFILE tab): found like 'plate', painted over, and the new text is
    set character by character along the same arc, each character turned to follow it."""
    import math
    import numpy as np
    info = _plate_letters(im, min_chroma=55)
    if not info:
        return im
    xr, yr, mark = info['xr'], info['yr'], info['mark']
    xs, mids, ext = [], [], []
    for x in range(xr[0], xr[1] + 1):
        ys = [y for y in range(yr[0], yr[1] + 1) if mark(x, y)]
        if ys:
            xs.append(x)
            mids.append((ys[0] + ys[-1]) / 2)
            ext.append(ys[-1] - ys[0] + 1)
    curve = np.polyfit(xs, mids, 2)
    slope = np.polyder(curve)
    letter_h = float(np.percentile(ext, 85))
    width = xr[1] - xr[0] + 1
    size = max(6, int(letter_h * 1.3))
    while size > 6:
        f = ImageFont.truetype(font_path, size, index=font_index)
        b = f.getbbox(text, stroke_width=max(0, int(round(size * bold))))
        if b[2] - b[0] <= width and b[3] - b[1] <= letter_h * 1.05:
            break
        size -= 1
    f = ImageFont.truetype(font_path, size, index=font_index)
    sw = max(0, int(round(size * bold)))
    adv = [f.getlength(ch) for ch in text]
    total = sum(adv)
    sp = min((width - total) / max(1, len(text) - 1), size * 0.15) if len(text) > 1 and total < width else 0.0
    ref = f.getbbox('口')
    ref_cy = (ref[1] + ref[3]) / 2
    out = _paint_over(im, info)
    col = info['col'] + (255,)
    x = (xr[0] + xr[1]) / 2 - (total + sp * (len(text) - 1)) / 2
    S = size * 2
    for ch, a in zip(text, adv):
        cx = x + a / 2
        cy = float(np.polyval(curve, cx))
        ang = math.degrees(math.atan(float(np.polyval(slope, cx))))
        tile = Image.new('RGBA', (2 * S, 2 * S), (0, 0, 0, 0))
        ImageDraw.Draw(tile).text((S - a / 2, S - ref_cy), ch, font=f, fill=col, stroke_width=sw, stroke_fill=col)
        tile = tile.rotate(-ang, resample=Image.BICUBIC, center=(S, S))
        layer = Image.new('RGBA', out.size, (0, 0, 0, 0))
        layer.paste(tile, (int(round(cx - S)), int(round(cy - S))))
        out.alpha_composite(layer)
        x += a + sp
    return out


def _letters_np(im, thr=None):
    """(rgba array, opaque mask, letter mask, letter colour, rim colour) of light lettering with a dark rim."""
    import numpy as np
    a = np.asarray(im.convert('RGBA')).astype(np.float32)
    L = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    op = a[..., 3] > 200
    if not op.any():
        return None
    lo, hi = np.percentile(L[op], 10), np.percentile(L[op], 97)
    if thr is None:
        thr = (lo + hi) / 2
    let = op & (L > thr)
    if not let.any():
        return None
    strong = op & (L > (thr + hi) / 2)
    col = tuple(int(v) for v in np.median(a[strong if strong.any() else let][:, :3], axis=0))
    dark = op & (L <= lo + (hi - lo) * 0.2)
    halo = tuple(int(v) for v in np.median(a[dark][:, :3], axis=0)) if dark.any() else (20, 20, 15)
    return a, op, let, col, halo


def _bands(let, n):
    """Rows for n new lines from the rows of the original lettering (tiny runs such as drips ignored)."""
    rows = let.sum(axis=1)
    total = rows.sum()
    runs, start = [], None
    for y, v in enumerate(list(rows) + [0]):
        if v and start is None:
            start = y
        elif not v and start is not None:
            if rows[start:y].sum() >= 0.06 * total:
                runs.append([start, y - 1])
            start = None
    if not runs:
        return None
    if len(runs) == n:
        return runs
    top, bot = runs[0][0], runs[-1][1]
    hmax = max(b - a + 1 for a, b in runs)
    if n == 1:
        c, half = (top + bot) / 2, min(bot - top + 1, hmax * 1.15) / 2
        return [[c - half, c + half]]
    step = (bot - top + 1) / n
    return [[top + i * step, top + (i + 1) * step - 1] for i in range(n)]


def _glow_lines(size, lines, bands, cx, box_w, font_path, font_index, fill, halo, halo_k=0.11, bold=0.03, cap=1.08):
    """Two layers (dark rim, letters) with each line centred at cx in its band, the rim kept inside the canvas."""
    from PIL import ImageFilter
    w, h = size
    lh = Image.new('RGBA', size, (0, 0, 0, 0))
    lf = Image.new('RGBA', size, (0, 0, 0, 0))
    for text, (a, b) in zip(lines, bands):
        bh = b - a + 1
        f = fit_font(font_path, font_index, text, box_w, bh * cap, bold=bold)
        while True:
            sw = max(0, int(round(f.size * bold)))
            hw = max(1, int(round(f.size * halo_k)))
            ib = f.getbbox(text, stroke_width=sw)
            fits = (ib[2] - ib[0]) + 2 * hw <= w - 2 and (ib[3] - ib[1]) + 2 * hw <= h - 2
            if fits or f.size <= 6:
                break
            f = ImageFont.truetype(font_path, f.size - 1, index=font_index)
        cy = (a + b) / 2
        half_h = (ib[3] - ib[1]) / 2 + hw + 1
        cy = min(max(cy, half_h), h - half_h)
        half_w = (ib[2] - ib[0]) / 2 + hw + 1
        x_c = min(max(cx, half_w), w - half_w)
        x, y = x_c - (ib[0] + ib[2]) / 2, cy - (ib[1] + ib[3]) / 2
        ImageDraw.Draw(lh).text((x, y), text, font=f, fill=halo + (255,), stroke_width=sw + hw,
                                stroke_fill=halo + (255,))
        ImageDraw.Draw(lf).text((x, y), text, font=f, fill=fill + (255,), stroke_width=sw, stroke_fill=fill + (255,))
    return lh.filter(ImageFilter.GaussianBlur(0.7)), lf


def replace_glow(im, lines, font_path, font_index):
    """Light lettering with a dark rim or glow on a transparent background (area labels on the notes screen,
    character names on the profile screens): redrawn on a clear canvas in the same colours and rows."""
    import numpy as np
    r = _letters_np(im)
    if not r:
        return im
    a, op, let, col, halo = r
    bands = _bands(let, len(lines))
    if not bands:
        return im
    xs = np.where(let.any(axis=0))[0]
    x0, x1 = int(xs.min()), int(xs.max())
    out = Image.new('RGBA', im.size, (0, 0, 0, 0))
    lh, lf = _glow_lines(im.size, lines, bands, (x0 + x1) / 2, (x1 - x0 + 1) * 1.04, font_path, font_index, col, halo)
    out.alpha_composite(lh)
    out.alpha_composite(lf)
    return out


def clean_sign(template):
    """The sign plate of a header whose letters sit inside the plate, with the letters painted out."""
    import numpy as np
    from PIL import ImageFilter
    r = _letters_np(template, thr=140)
    if not r:
        return template
    a, op, let, col, halo = r
    grow = Image.fromarray((let * 255).astype('uint8')).filter(ImageFilter.MaxFilter(7))
    m = np.asarray(grow) > 0
    out = a.copy()
    out[m, 0:3] = halo
    out[m, 3] = 255
    return Image.fromarray(out.astype('uint8'), 'RGBA')


def replace_sign(im, lines, template, font_path, font_index):
    """Notes-screen header: lettering on (and spilling over) a fixed sign plate. The plate is rebuilt from the
    clean template (located by its bottom rows, which the letters never cover) and the new lines are drawn with the
    same dark rim, centred on the plate."""
    import numpy as np
    plate = clean_sign(template)
    r = _letters_np(im, thr=140)
    if not r:
        return im
    a, op, let, col, halo = r
    pa = np.asarray(plate).astype(np.float32)
    ph, pw = pa.shape[:2]
    h, w = a.shape[:2]
    if pw > w or ph > h:
        return im
    k = 22
    best = None
    for dy in range(0, h - ph + 1):
        for dx in range(0, w - pw + 1):
            d = np.abs(a[dy + ph - k:dy + ph, dx:dx + pw] - pa[ph - k:]).mean()
            if best is None or d < best[0]:
                best = (d, dx, dy)
    _, dx, dy = best
    bands = _bands(let, len(lines))
    if not bands:
        return im
    out = Image.new('RGBA', im.size, (0, 0, 0, 0))
    out.alpha_composite(plate, (dx, dy))
    xs = np.where(let.any(axis=0))[0]
    box_w = max(int(xs.max() - xs.min() + 1), int(pw * 0.8))
    lh, lf = _glow_lines(im.size, lines, bands, dx + pw / 2, box_w, font_path, font_index, col, halo)
    out.alpha_composite(lh)
    out.alpha_composite(lf)
    return out


def replace_bitmap(data, kind, translation, font_path, font_index, lookup=None):
    """lookup: bitmap id -> original tag data of the same file (for kinds that borrow another bitmap)."""
    cid, im = decode(data)
    lines = translation.replace('\\n', '\n').split('\n')
    if kind.startswith('sign:'):
        src = lookup(int(kind.split(':', 1)[1])) if lookup else None
        if src is None:
            raise ValueError('template bitmap %s not found' % kind)
        new = replace_sign(im, lines, decode(src)[1], font_path, font_index)
    elif kind == 'glow':
        new = replace_glow(im, lines, font_path, font_index)
    elif kind == 'arch':
        new = replace_arch(im, translation, font_path, font_index)
    elif kind == 'onoff':
        new = replace_onoff(im, translation.split('|'), font_path, font_index)
    elif kind == 'tab' or kind.startswith('tab:'):
        scale = float(kind.split(':', 1)[1]) if ':' in kind else 0.95
        new = replace_tab(im, lines, font_path, font_index, scale)
    elif kind == 'outlined':
        new = replace_outlined(im, translation, font_path, font_index)
    elif kind == 'plate':
        new = replace_plate(im, translation.replace('\\n', '\n').split('\n'), font_path, font_index)
    else:
        new = replace_label(im, translation.replace('\\n', '\n').split('\n'), font_path, font_index)
    return encode(cid, new), new
