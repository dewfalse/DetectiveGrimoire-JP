"""Build a replacement DefineShape that draws Japanese text in place of an English text shape.

The new shape keeps the original id, tag type, bounds and (first) solid colour; the text is
laid out from font outlines, never larger than the original letters, centred in the original box.
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swflib import BitWriter, sbits, write_rect
from shapes import Shape
from glyphs import EM, signed_area

LINE_GAP = 1.12  # line advance in "ink heights"


def original_rows(shape, edges=None):
    """Estimate how many text rows the original shape has (cluster sub-path y ranges)."""
    spans = []
    cur = None
    last = None
    for e in (shape.edges if edges is None else edges):
        if last is None or (e[4], e[5]) != last:
            if cur:
                spans.append(cur)
            cur = [min(e[5], e[7]), max(e[5], e[7])]
        else:
            cur = [min(cur[0], e[5], e[7]), max(cur[1], e[5], e[7])]
        last = (e[6], e[7])
    if cur:
        spans.append(cur)
    spans = [s for s in spans if s[1] - s[0] > 0]
    if not spans:
        return 1, 0, []
    spans.sort()
    rows = [list(spans[0])]
    for a, b in spans[1:]:
        r = rows[-1]
        overlap = min(r[1], b) - max(r[0], a)
        if overlap > 0.3 * min(r[1] - r[0], b - a):
            r[0], r[1] = min(r[0], a), max(r[1], b)
        else:
            rows.append([a, b])
    rows = [r for r in rows if r[1] - r[0] > 0.25 * max(x[1] - x[0] for x in rows)]  # ignore dots etc.
    return max(1, len(rows)), max(r[1] - r[0] for r in rows), rows


def first_solid_color(shape):
    for fills, _ in shape.groups:
        for f in fills:
            if f[0] == 'solid':
                return f[1]
    return (0, 0, 0, 255)


def layout(text, gsrc):
    """Return list of lines: each (contours_in_em_units_list_with_offsets, ink_bounds) at 1 em = EM."""
    lines = []
    for line in text.split('\n'):
        pen = 0.0
        contours = []
        for ch in line:
            if ch == ' ':
                pen += EM * 0.3
                continue
            if not gsrc.has(ch):
                continue
            cs, adv = gsrc.glyph(ch)
            for c in cs:
                contours.append([(s[0],) + tuple(v + (pen if k % 2 == 0 else 0) for k, v in enumerate(s[1:])) for s in c])
            pen += adv * EM
        xs = [s[-2] for c in contours for s in c] or [0]
        ys = [s[-1] for c in contours for s in c] or [0]
        lines.append((contours, (min(xs), max(xs), min(ys), max(ys)), pen))
    return lines


def transform(contours, sc, dx, dy):
    out = []
    for c in contours:
        o = []
        for s in c:
            vals = s[1:]
            nv = tuple(int(round(v * sc + (dx if k % 2 == 0 else dy))) for k, v in enumerate(vals))
            o.append((s[0],) + nv)
        out.append(o)
    return out


def encode_records(contours, stroke=False):
    """Shape records with one solid fill (index 1) put on the correct side of every edge,
    optionally outlined with line style 1 (same colour) to make the letters bolder."""
    w = BitWriter()
    w.ub(4, 1)                     # NumFillBits
    w.ub(4, 1 if stroke else 0)    # NumLineBits
    write_contours(w, contours, 1, 1 if stroke else 0, None, stroke)
    w.ub(1, 0); w.ub(5, 0)
    return w.bytes()


def text_style_bytes(code, colors, stroke_w):
    """FILLSTYLEARRAY + LINESTYLEARRAY for a text layer: one solid fill per colour, and (stroke_w > 0)
    one line style per colour, so style index i draws colour i."""
    out = bytearray([len(colors)])
    for c in colors:
        out += bytes([0x00]) + bytes(c[:4] if code in (32, 83) else c[:3])
    if stroke_w > 0:
        out.append(len(colors))
        for c in colors:
            out += struct.pack('<H', min(stroke_w, 65535)) + (bytes([0, 0]) if code == 83 else b'')
            out += bytes(c[:4] if code in (32, 83) else c[:3])
    else:
        out.append(0)
    return bytes(out)


def write_contours(w, contours, fb, lb, styles=None, stroke=False):
    """Edge records for glyph contours: fill style styles[i] (default 1) on the inner side of contour i,
    and the same line style index when stroke is set. fb / lb: NumFillBits / NumLineBits of the layer."""
    for i, c in enumerate(contours):
        if len(c) < 2:
            continue
        st = styles[i] if styles else 1
        outer = signed_area(c) < 0   # negative area in y-down coords = counter-clockwise on screen
        f0, f1 = (st, 0) if outer else (0, st)
        _, sx, sy = c[0]
        # StyleChangeRecord: TypeFlag 0, NewStyles 0, LineStyle, FillStyle1, FillStyle0, MoveTo
        w.ub(1, 0); w.ub(1, 0); w.ub(1, 1 if stroke else 0); w.ub(1, 1); w.ub(1, 1); w.ub(1, 1)
        n = sbits(sx, sy); w.ub(5, n); w.sb(n, sx); w.sb(n, sy)
        w.ub(fb, f0)
        w.ub(fb, f1)
        if stroke:
            w.ub(lb, st)
        x, y = sx, sy
        segs = list(c[1:])
        if (segs[-1][-2], segs[-1][-1]) != (sx, sy):
            segs.append(('l', sx, sy))
        for s in segs:
            if s[0] == 'l':
                dx, dy = s[1] - x, s[2] - y
                if dx == 0 and dy == 0:
                    continue
                n = max(2, sbits(dx, dy))
                w.ub(1, 1); w.ub(1, 1); w.ub(4, n - 2); w.ub(1, 1); w.sb(n, dx); w.sb(n, dy)
                x, y = s[1], s[2]
            else:
                cdx, cdy = s[1] - x, s[2] - y
                adx, ady = s[3] - s[1], s[4] - s[2]
                n = max(2, sbits(cdx, cdy, adx, ady))
                w.ub(1, 1); w.ub(1, 0); w.ub(4, n - 2)
                w.sb(n, cdx); w.sb(n, cdy); w.sb(n, adx); w.sb(n, ady)
                x, y = s[3], s[4]


def split_paths(edges):
    """Group consecutive connected edges (same style group) into sub-paths."""
    paths, cur, last = [], [], None
    for e in edges:
        if cur and ((e[4], e[5]) != last or e[0] != cur[-1][0]):
            paths.append(cur); cur = []
        cur.append(e)
        last = (e[6], e[7])
    if cur:
        paths.append(cur)
    return paths


def edges_bbox(edges):
    xs = [v for e in edges for v in (e[4], e[6])]
    ys = [v for e in edges for v in (e[5], e[7])]
    return (min(xs), max(xs), min(ys), max(ys)) if xs else None


def select_edges(shape, keep=None, drop=None):
    """Split the original edges into (kept decoration edges, removed text edges).
    keep: list of (x0, x1) fractions of the shape width whose sub-paths are kept (same-colour decorations);
          sub-paths wider than half the shape (frames, banners) are always kept.
    drop: (r, g, b) — edges touching a fill of this colour are the text (different-colour composites)."""
    if drop is not None:
        def colour(g, f):
            fills = shape.groups[g][0]
            return tuple(fills[f - 1][1][:3]) if 0 < f <= len(fills) and fills[f - 1][0] == 'solid' else None
        W = max(1, shape.bounds[1] - shape.bounds[0])
        # a panel / banner wider than half the shape stays even when it has the text colour
        wide = {id(e) for p in split_paths(shape.edges) if (lambda b: b[1] - b[0] >= 0.5 * W)(edges_bbox(p))
                for e in p}
        hit = lambda e: (colour(e[0], e[1]) == drop or colour(e[0], e[2]) == drop) and id(e) not in wide
        return [e for e in shape.edges if not hit(e)], [e for e in shape.edges if hit(e)]
    if isinstance(keep, tuple) and keep[0] == 'layers':  # ('layers', {3, 4}): the letters are these style layers
        return ([e for e in shape.edges if e[0] not in keep[1]], [e for e in shape.edges if e[0] in keep[1]])
    if keep is not None:  # [] = keep only the wide sub-paths (plates / buttons behind the text)
        xmin, xmax = shape.bounds[0], shape.bounds[1]
        W = max(1, xmax - xmin)
        kept, removed = [], []
        for path in split_paths(shape.edges):
            b = edges_bbox(path)
            cx = ((b[0] + b[1]) / 2 - xmin) / W
            wide = (b[1] - b[0]) >= 0.5 * W
            (kept if wide or any(a <= cx <= c for a, c in keep) else removed).extend(path)
        return kept, removed
    return [], list(shape.edges)


def fill_bytes(fills, code):
    out = bytearray()
    n = len(fills)
    if n >= 255:
        out += bytes([0xff]) + struct.pack('<H', n)
    else:
        out.append(n)
    for f in fills:
        if f[0] != 'solid':
            raise ValueError('only solid fills can be kept')
        out.append(0x00)
        out += bytes(f[1][:4] if code in (32, 83) else f[1][:3])
    return bytes(out)


def line_bytes(lines, code):
    out = bytearray()
    n = len(lines)
    if n >= 255:
        out += bytes([0xff]) + struct.pack('<H', n)
    else:
        out.append(n)
    for wdt, col in lines:
        out += struct.pack('<H', wdt)
        if code == 83:
            out += bytes([0, 0]) + bytes(col[:4])
        else:
            out += bytes(col[:4] if code == 32 else col[:3])
    return bytes(out)


def nbits(n):
    return max(1, n.bit_length()) if n else 0


def write_edge(w, e, pos):
    """Write one original edge record; returns the new pen position."""
    x, y = pos
    if e[8] is None:
        dx, dy = e[6] - x, e[7] - y
        n = max(2, sbits(dx, dy))
        w.ub(1, 1); w.ub(1, 1); w.ub(4, n - 2); w.ub(1, 1); w.sb(n, dx); w.sb(n, dy)
    else:
        cx, cy = e[8]
        cdx, cdy, adx, ady = cx - x, cy - y, e[6] - cx, e[7] - cy
        n = max(2, sbits(cdx, cdy, adx, ady))
        w.ub(1, 1); w.ub(1, 0); w.ub(4, n - 2)
        w.sb(n, cdx); w.sb(n, cdy); w.sb(n, adx); w.sb(n, ady)
    return (e[6], e[7])


def build_shape(code, data, text, gsrc, align='center', size=1.0, weight=0.0, keep=None, drop=None,
                color=None, outline=None, row_sizes=False):
    """Return (new tag code, new tag data, info). weight = outline width as a fraction of the letter height
    (0 = plain font weight; ~0.05 makes it look bold). keep / drop: see select_edges().
    color: (r, g, b) of the text (default: the colour of the replaced letters, per line when the lines differ).
    outline: ((r, g, b), width as a fraction of the letter height) drawn behind the text (dark backing / rim).
    row_sizes: each line takes the height of its own original row (a big title over a small subtitle)."""
    shape = Shape(code, data)
    kept, removed = select_edges(shape, keep, drop)
    if kept or color or outline:
        return build_layered(code, shape, kept, removed, text, gsrc, align, size, weight, drop, color, outline,
                             row_sizes)
    return (code,) + build_plain(code, shape, text, gsrc, align, size, weight)


def place_text(shape, text, gsrc, area, removed, align, size, line_of=None, row_sizes=False):
    """Lay out Japanese text into area (xmin, xmax, ymin, ymax); returns contours in twips.
    line_of: optional list that receives the line number of every returned contour."""
    xmin, xmax, ymin, ymax = area
    bw, bh = xmax - xmin, ymax - ymin
    rows, row_h, row_spans = original_rows(shape, removed)
    lines = layout(text, gsrc)
    ink_h = max((b[3] - b[2]) for _, b, _ in lines) or EM
    widest = max((b[1] - b[0]) for _, b, _ in lines) or EM
    n = len(lines)
    target_h = (row_h or bh / rows) * size
    sc = target_h / ink_h
    same_rows = n > 1 and n == len(row_spans)
    block_h = lambda s: ink_h * s * (1 + (n - 1) * LINE_GAP)
    if not same_rows and block_h(sc) > bh:
        sc = bh / (ink_h * (1 + (n - 1) * LINE_GAP))
    if widest * sc > bw:
        sc = bw / widest
    top = ymin + (bh - block_h(sc)) / 2
    # rows of clearly different heights (a title over a small subtitle): each line gets its own row's size
    heights = [r1 - r0 for r0, r1 in row_spans] if same_rows else []
    per_line = row_sizes and bool(heights) and min(heights) > 0
    out = []
    letter_h = ink_h * sc
    for i, (contours, b, pen) in enumerate(lines):
        lsc = sc
        if per_line:
            lsc = heights[i] * size / max(1, b[3] - b[2])
            lsc = min(lsc, bw / max(1, b[1] - b[0]))
        lw = (b[1] - b[0]) * lsc
        x0 = xmin if align == 'left' else xmax - lw if align == 'right' else xmin + (bw - lw) / 2
        if same_rows:
            r0, r1 = row_spans[i]
            line_top = (r0 + r1) / 2 - (b[3] - b[2]) * lsc / 2
        else:
            line_top = top + i * ink_h * sc * LINE_GAP
        placed = transform(contours, lsc, x0 - b[0] * lsc, line_top - b[2] * lsc)
        out += placed
        if line_of is not None:
            line_of += [i] * len(placed)
        if per_line and i == 0:
            letter_h = (b[3] - b[2]) * lsc
    return out, letter_h


def styles_bytes(shape, g, code):
    """FILLSTYLEARRAY + LINESTYLEARRAY of style group g: the original bytes (DefineShape1 styles are also
    valid in DefineShape2, the only upgrade build_layered makes); re-encoded only if they are unavailable."""
    raw = getattr(shape, 'style_raw', None)
    if raw and g < len(raw):
        return raw[g]
    fills, lines = shape.groups[g]
    return fill_bytes(fills, code) + line_bytes(lines, code)


def removed_color(shape, removed):
    """Most common solid fill colour of the removed (text) edges, weighted by edge count
    (the average colour of a gradient when the letters have no solid fill)."""
    count, grad = {}, {}
    for e in removed:
        fills = shape.groups[e[0]][0]
        for f in (e[1], e[2]):
            if 0 < f <= len(fills):
                c = tuple(fills[f - 1][1])
                d = count if fills[f - 1][0] == 'solid' else grad
                d[c] = d.get(c, 0) + 1
    count = count or grad
    return max(count, key=count.get) if count else None


def new_styles_record(w, fb, lb):
    """StyleChangeRecord that starts a new style layer, written the way the Flash IDE writes it: the selected
    fill0 / fill1 / line styles are reset to 0 (with the current layer's bit widths) and the pen moves to (0, 0).
    The player keeps the previously selected styles across NewStyles; a stale index pointing past the new
    layer's style arrays made the game quit (save-slot screen, CHALLENGES band)."""
    w.ub(1, 0); w.ub(1, 1); w.ub(1, 1); w.ub(1, 1); w.ub(1, 1); w.ub(1, 1)
    w.ub(5, 1); w.sb(1, 0); w.sb(1, 0)
    w.ub(fb, 0); w.ub(fb, 0); w.ub(lb, 0)
    w.align()


def build_layered(code, shape, kept, removed, text, gsrc, align, size, weight, drop, color=None, outline=None,
                  row_sizes=False):
    """Keep decoration/banner edges (original styles, layer by layer) and draw the text on a new top layer."""
    if code == 2:
        code = 22  # NewStyles layers need DefineShape2 or later
    area = edges_bbox(removed) or tuple(shape.bounds)
    line_of = []
    contours, letter_h = place_text(shape, text, gsrc, area, removed, align, size, line_of, row_sizes)
    ow = 0
    if outline:
        # the rim must stay inside the original box (the game turns shapes into textures of that size)
        ow = max(1, int(round(outline[1] * letter_h)))
        x0, x1, y0, y1 = area
        ix, iy = min(ow / 2, (x1 - x0) / 4), min(ow / 2, (y1 - y0) / 4)
        line_of = []
        contours, letter_h = place_text(shape, text, gsrc, (x0 + ix, x1 - ix, y0 + iy, y1 - iy), removed,
                                        align, size, line_of, row_sizes)
        ow = max(1, int(round(outline[1] * letter_h)))
    n_lines = len(text.split('\n'))
    if color:
        line_cols = [tuple(color[:3]) + (255,)] * n_lines
    elif drop is not None:
        line_cols = [tuple(drop) + (255,)] * n_lines
    else:
        base = removed_color(shape, removed) or first_solid_color(shape)
        line_cols = [base] * n_lines
        _, _, spans = original_rows(shape, removed)
        if n_lines > 1 and n_lines == len(spans):  # e.g. a title and a subtitle in different colours
            for i, (r0, r1) in enumerate(spans):
                c = removed_color(shape, [e for e in removed if r0 <= (e[5] + e[7]) / 2 <= r1])
                if c:
                    line_cols[i] = c
    colors = list(dict.fromkeys(line_cols))
    styles = [colors.index(line_cols[li]) + 1 for li in line_of] if len(colors) > 1 else None
    color = colors[0]
    stroke_w = int(round(weight * letter_h))
    body = bytearray(struct.pack('<H', shape.sid))
    w = BitWriter(); write_rect(w, *shape.bounds); body += w.bytes()
    if code == 83:
        w = BitWriter(); write_rect(w, *shape.bounds); body += w.bytes()
        body.append(0)
    fills0, lines0 = shape.groups[0]
    body += styles_bytes(shape, 0, code)
    w = BitWriter()
    fb, lb = nbits(len(fills0)), nbits(len(lines0))
    w.ub(4, fb); w.ub(4, lb)
    by_group = {}
    for e in kept:
        by_group.setdefault(e[0], []).append(e)
    for g in range(len(shape.groups)):
        if g > 0 and not by_group.get(g):
            continue  # a style layer with nothing left in it (e.g. all its letters dropped) is not written
        if g > 0:
            fills, lines = shape.groups[g]
            new_styles_record(w, fb, lb)
            w.out += styles_bytes(shape, g, code)
            fb, lb = nbits(len(fills)), nbits(len(lines))
            w.ub(4, fb); w.ub(4, lb)
        style = None
        pos = None
        for e in by_group.get(g, []):
            st = (e[1], e[2], e[3])
            if pos != (e[4], e[5]) or st != style:
                # StyleChange: LineStyle, FillStyle1, FillStyle0, MoveTo (only the bits the group can hold)
                w.ub(1, 0); w.ub(1, 0); w.ub(1, 1 if lb else 0); w.ub(1, 1 if fb else 0); w.ub(1, 1 if fb else 0); w.ub(1, 1)
                n = sbits(e[4], e[5]); w.ub(5, n); w.sb(n, e[4]); w.sb(n, e[5])
                if fb:
                    w.ub(fb, e[1]); w.ub(fb, e[2])
                if lb:
                    w.ub(lb, e[3])
                style, pos = st, (e[4], e[5])
            pos = write_edge(w, e, pos)
    if outline:
        # backing layer: the same letters filled and stroked (wide, round joins) in the outline colour
        new_styles_record(w, fb, lb)
        w.out += text_style_bytes(code, [tuple(outline[0][:3]) + (255,)], ow)
        fb, lb = 1, 1
        w.ub(4, fb); w.ub(4, lb)
        write_contours(w, contours, fb, lb, None, True)
    # text layer (style arrays are whole bytes, so the NumFillBits/NumLineBits nibbles start on a byte boundary)
    new_styles_record(w, fb, lb)
    w.out += text_style_bytes(code, colors, stroke_w)
    tfb = nbits(len(colors))
    tlb = tfb if stroke_w > 0 else 0
    w.ub(4, tfb); w.ub(4, tlb)
    write_contours(w, contours, tfb, tlb, styles, stroke_w > 0)
    w.ub(1, 0); w.ub(5, 0)
    body += w.bytes()
    return code, bytes(body), {'kept': len(kept), 'removed': len(removed), 'color': colors, 'stroke': stroke_w,
                               'outline': ow}


def empty_shape(code, sid):
    """A DefineShape that draws nothing (keeps the id so placements stay valid)."""
    body = bytearray(struct.pack('<H', sid))
    w = BitWriter(); write_rect(w, 0, 1, 0, 1); body += w.bytes()
    if code == 83:
        w = BitWriter(); write_rect(w, 0, 1, 0, 1); body += w.bytes()
        body.append(0)
    body += bytes([0, 0])          # no fills, no lines
    w = BitWriter(); w.ub(4, 0); w.ub(4, 0); w.ub(1, 0); w.ub(5, 0)
    body += w.bytes()
    return bytes(body)


def text_in_box(code, sid, text, gsrc, box, color, weight=0.0):
    """A single-colour text shape whose letters fill box (xmin, xmax, ymin, ymax) in local coordinates."""
    xmin, xmax, ymin, ymax = box
    bw, bh = xmax - xmin, ymax - ymin
    lines = layout(text, gsrc)
    ink_h = max((b[3] - b[2]) for _, b, _ in lines) or EM
    widest = max((b[1] - b[0]) for _, b, _ in lines) or EM
    n = len(lines)
    sc = bh / (ink_h * (1 + (n - 1) * LINE_GAP))
    if widest * sc > bw:
        sc = bw / widest
    top = ymin + (bh - ink_h * sc * (1 + (n - 1) * LINE_GAP)) / 2
    out = []
    for i, (contours, b, pen) in enumerate(lines):
        lw = (b[1] - b[0]) * sc
        x0 = xmin + (bw - lw) / 2
        out += transform(contours, sc, x0 - b[0] * sc, top + i * ink_h * sc * LINE_GAP - b[2] * sc)
    xs = [s[-2] for c in out for s in c] or [0]
    ys = [s[-1] for c in out for s in c] or [0]
    bounds = (min(xs), max(xs), min(ys), max(ys))
    col = bytes(color[:4] if code in (32, 83) else color[:3])
    stroke_w = int(round(weight * ink_h * sc))
    body = bytearray(struct.pack('<H', sid))
    w = BitWriter(); write_rect(w, *bounds); body += w.bytes()
    if code == 83:
        w = BitWriter(); write_rect(w, *bounds); body += w.bytes()
        body.append(0)
    body += bytes([1, 0x00]) + col
    if stroke_w > 0:
        body += bytes([1]) + struct.pack('<H', stroke_w) + (bytes([0, 0]) if code == 83 else b'') + col
    else:
        body.append(0)
    body += encode_records(out, stroke=stroke_w > 0)
    return bytes(body)


def build_plain(code, data_shape, text, gsrc, align='center', size=1.0, weight=0.0):
    shape = data_shape
    xmin, xmax, ymin, ymax = shape.bounds
    bw, bh = xmax - xmin, ymax - ymin
    rows, row_h, row_spans = original_rows(shape)
    color = first_solid_color(shape)
    lines = layout(text, gsrc)
    ink_h = max((b[3] - b[2]) for _, b, _ in lines) or EM
    widest = max((b[1] - b[0]) for _, b, _ in lines) or EM
    n = len(lines)
    # letter height: like the original letters, but the whole block must fit the box
    target_h = (row_h or bh / rows) * size
    sc = target_h / ink_h
    same_rows = n > 1 and n == len(row_spans)
    block_h = lambda s: ink_h * s * (1 + (n - 1) * LINE_GAP)
    if not same_rows and block_h(sc) > bh:
        sc = bh / (ink_h * (1 + (n - 1) * LINE_GAP))
    if widest * sc > bw:
        sc = bw / widest
    total_h = block_h(sc)
    top = ymin + (bh - total_h) / 2
    out = []
    for i, (contours, b, pen) in enumerate(lines):
        lw = (b[1] - b[0]) * sc
        if align == 'left':
            x0 = xmin
        elif align == 'right':
            x0 = xmax - lw
        else:
            x0 = xmin + (bw - lw) / 2
        if same_rows:  # keep each line on its original row (e.g. labels next to sliders)
            r0, r1 = row_spans[i]
            line_top = (r0 + r1) / 2 - (b[3] - b[2]) * sc / 2
        else:
            line_top = top + i * ink_h * sc * LINE_GAP
        dx = x0 - b[0] * sc
        dy = line_top - b[2] * sc
        out += transform(contours, sc, dx, dy)
    # tag body
    body = bytearray(struct.pack('<H', shape.sid))
    w = BitWriter(); write_rect(w, xmin, xmax, ymin, ymax); body += w.bytes()
    if code == 83:
        w = BitWriter(); write_rect(w, xmin, xmax, ymin, ymax); body += w.bytes()
        body.append(0)
    col = bytes(color[:4] if code in (32, 83) else color[:3])
    body.append(1)  # one fill style
    body.append(0x00)
    body += col
    stroke_w = int(round(weight * ink_h * sc))
    if stroke_w > 0:
        body.append(1)  # one line style
        body += struct.pack('<H', min(stroke_w, 65535))
        if code == 83:
            body += bytes([0, 0])  # LINESTYLE2 flags: round caps / round joins, no fill
        body += col
    else:
        body.append(0)  # no line styles
    body += encode_records(out, stroke=stroke_w > 0)
    return bytes(body), {'rows': rows, 'scale': sc / (row_h / ink_h if row_h else 1), 'color': color, 'stroke': stroke_w}
