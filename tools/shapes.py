"""DefineShape(1-4) parsing and a simple rasteriser, plus sprite/placement inspection.

Usage:
  py tools/shapes.py names <swf>                       instance names placed in sprites -> character ids
  py tools/shapes.py tree <swf> <character id>         what a sprite/button contains (recursive)
  py tools/shapes.py render <swf> <id,id,...> <out.png> render shapes/sprites to a contact sheet
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swflib import SWF, BitReader

SHAPE_CODES = {2: 1, 22: 2, 32: 3, 83: 4}


def read_matrix(r):
    sx = sy = 1.0; r0 = r1 = 0.0
    if r.ub(1):
        n = r.ub(5); sx = r.sb(n) / 65536; sy = r.sb(n) / 65536
    if r.ub(1):
        n = r.ub(5); r0 = r.sb(n) / 65536; r1 = r.sb(n) / 65536
    n = r.ub(5); tx = r.sb(n); ty = r.sb(n)
    r.align()
    return (sx, r0, r1, sy, tx, ty)


def apply(m, x, y):
    sx, r0, r1, sy, tx, ty = m
    return x * sx + y * r1 + tx, x * r0 + y * sy + ty


def mul(a, b):
    """a applied after b (child matrix b inside parent a)."""
    asx, ar0, ar1, asy, atx, aty = a
    bsx, br0, br1, bsy, btx, bty = b
    return (asx * bsx + ar1 * br0, ar0 * bsx + asy * br0,
            asx * br1 + ar1 * bsy, ar0 * br1 + asy * bsy,
            asx * btx + ar1 * bty + atx, ar0 * btx + asy * bty + aty)


IDENT = (1.0, 0.0, 0.0, 1.0, 0, 0)


def read_color(d, p, rgba):
    if rgba:
        return tuple(d[p:p + 4]), p + 4
    return tuple(d[p:p + 3]) + (255,), p + 3


def read_fills(d, p, ver):
    n = d[p]; p += 1
    if n == 0xff and ver >= 2:
        n = struct.unpack('<H', d[p:p + 2])[0]; p += 2
    fills = []
    for _ in range(n):
        t = d[p]; p += 1
        if t == 0x00:
            c, p = read_color(d, p, ver >= 3)
            fills.append(('solid', c))
        elif t in (0x10, 0x12, 0x13):
            r = BitReader(d, p); m = read_matrix(r); p = r.p
            r = BitReader(d, p); r.ub(2); r.ub(2); ng = r.ub(4); p = r.p
            stops = []
            for _ in range(ng):
                ratio = d[p]; p += 1
                c, p = read_color(d, p, ver >= 3)
                stops.append((ratio, c))
            if t == 0x13:
                p += 2
            avg = tuple(sum(s[1][k] for s in stops) // max(1, len(stops)) for k in range(4))
            fills.append(('gradient', avg, m, stops))
        elif t in (0x40, 0x41, 0x42, 0x43):
            bid = struct.unpack('<H', d[p:p + 2])[0]; p += 2
            r = BitReader(d, p); m = read_matrix(r); p = r.p
            fills.append(('bitmap', (128, 128, 128, 255), bid, m))
        else:
            raise ValueError('fill type 0x%02x' % t)
    return fills, p


def read_lines(d, p, ver):
    n = d[p]; p += 1
    if n == 0xff:
        n = struct.unpack('<H', d[p:p + 2])[0]; p += 2
    lines = []
    for _ in range(n):
        w = struct.unpack('<H', d[p:p + 2])[0]; p += 2
        if ver == 4:
            r = BitReader(d, p)
            r.ub(2); join = r.ub(2); has_fill = r.ub(1); r.ub(1); r.ub(1); r.ub(1); r.ub(5); r.ub(1); r.ub(2)
            p = r.p
            if join == 2:
                p += 2
            if has_fill:
                f, p = read_fills(bytes([1]) + d[p:], 0, 4)
                # read_fills consumed relative to the slice; recompute p
                raise ValueError('line fill styles not supported')
            c, p = read_color(d, p, True)
        else:
            c, p = read_color(d, p, ver >= 3)
        lines.append((w, c))
    return lines, p


class Shape:
    def __init__(self, code, data):
        self.code = code
        ver = SHAPE_CODES[code]
        self.ver = ver
        self.sid = struct.unpack('<H', data[:2])[0]
        r = BitReader(data, 2)
        n = r.ub(5); self.bounds = [r.sb(n) for _ in range(4)]; r.align()
        p = r.p
        if ver == 4:
            r = BitReader(data, p); n = r.ub(5); [r.sb(n) for _ in range(4)]; r.align(); p = r.p + 1
        p0 = p
        fills, p = read_fills(data, p, ver)
        lines, p = read_lines(data, p, ver)
        self.groups = [(fills, lines)]
        # raw FILLSTYLEARRAY + LINESTYLEARRAY bytes of every style group (re-used verbatim when edges are kept,
        # so gradients and line-style flags survive exactly)
        self.style_raw = [data[p0:p]]
        r = BitReader(data, p)
        nf, nl = r.ub(4), r.ub(4)
        x = y = 0
        g = 0
        f0 = f1 = ln = 0
        self.edges = []  # (group, fill0, fill1, line, x0, y0, x1, y1, ctrl or None)
        while True:
            if r.ub(1) == 0:
                flags = r.ub(5)
                if flags == 0:
                    break
                new, sl, sf1, sf0, mv = [(flags >> i) & 1 for i in (4, 3, 2, 1, 0)]
                if mv:
                    n = r.ub(5); x, y = r.sb(n), r.sb(n)
                if sf0: f0 = r.ub(nf)
                if sf1: f1 = r.ub(nf)
                if sl: ln = r.ub(nl)
                if new:
                    r.align()
                    q0 = r.p
                    fills, q = read_fills(data, r.p, ver)
                    lines, q = read_lines(data, q, ver)
                    self.groups.append((fills, lines)); g = len(self.groups) - 1
                    self.style_raw.append(data[q0:q])
                    r = BitReader(data, q)
                    nf, nl = r.ub(4), r.ub(4)
                    f0 = f1 = ln = 0
            else:
                straight = r.ub(1); n = r.ub(4) + 2
                if straight:
                    if r.ub(1):
                        dx, dy = r.sb(n), r.sb(n)
                    elif r.ub(1):
                        dx, dy = 0, r.sb(n)
                    else:
                        dx, dy = r.sb(n), 0
                    self.edges.append((g, f0, f1, ln, x, y, x + dx, y + dy, None))
                    x += dx; y += dy
                else:
                    cx, cy = x + r.sb(n), y + r.sb(n)
                    ax, ay = cx + r.sb(n), cy + r.sb(n)
                    self.edges.append((g, f0, f1, ln, x, y, ax, ay, (cx, cy)))
                    x, y = ax, ay

    def segments(self, m=IDENT):
        """Flattened line segments per fill key: {(group, fillindex): [(x0,y0,x1,y1)], ...}, color map."""
        segs, colors = {}, {}
        for g, f0, f1, ln, x0, y0, x1, y1, c in self.edges:
            if c is None:
                pts = [(x0, y0), (x1, y1)]
            else:
                pts = [((1 - t) ** 2 * x0 + 2 * (1 - t) * t * c[0] + t * t * x1,
                        (1 - t) ** 2 * y0 + 2 * (1 - t) * t * c[1] + t * t * y1) for t in [k / 8 for k in range(9)]]
            pts = [apply(m, *pt) for pt in pts]
            for f in {f0, f1}:
                if f and f0 != f1:
                    key = (g, f)
                    fills = self.groups[g][0]
                    if f - 1 < len(fills):
                        colors[key] = fills[f - 1][1]
                    s = segs.setdefault(key, [])
                    for a, b in zip(pts, pts[1:]):
                        s.append((a[0], a[1], b[0], b[1]))
        return segs, colors


def raster(layers, bounds, scale, bg=(235, 230, 215)):
    """layers: list of (segments, colour) painted in order with even-odd fill."""
    from PIL import Image
    xmin, xmax, ymin, ymax = bounds
    W = max(1, int((xmax - xmin) * scale) + 4)
    H = max(1, int((ymax - ymin) * scale) + 4)
    img = Image.new('RGBA', (W, H), bg + (255,))
    px = img.load()
    for layer in layers:
        segs, col = layer[0], layer[1]
        if len(layer) == 3:  # stroke: (segments, colour, width in twips)
            from PIL import ImageDraw
            d = ImageDraw.Draw(img)
            wpx = max(1, int(round(layer[2] * scale)))
            c = tuple(col[:3]) + (255,)
            for x0, y0, x1, y1 in segs:
                p0 = ((x0 - xmin) * scale + 2, (y0 - ymin) * scale + 2)
                p1 = ((x1 - xmin) * scale + 2, (y1 - ymin) * scale + 2)
                d.line([p0, p1], fill=c, width=wpx)
                r = wpx / 2
                d.ellipse([p1[0] - r, p1[1] - r, p1[0] + r, p1[1] + r], fill=c)
            px = img.load()
            continue
        rows = {}
        for x0, y0, x1, y1 in segs:
            X0, Y0 = (x0 - xmin) * scale + 2, (y0 - ymin) * scale + 2
            X1, Y1 = (x1 - xmin) * scale + 2, (y1 - ymin) * scale + 2
            if Y0 == Y1:
                continue
            if Y0 > Y1:
                X0, Y0, X1, Y1 = X1, Y1, X0, Y0
            for yy in range(max(0, int(Y0 + 0.5)), min(H, int(Y1 + 0.5))):
                yc = yy + 0.5
                if Y0 <= yc < Y1:
                    rows.setdefault(yy, []).append(X0 + (yc - Y0) * (X1 - X0) / (Y1 - Y0))
        a = col[3] / 255
        for yy, xs in rows.items():
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                for xx in range(max(0, int(xs[i] + 0.5)), min(W, int(xs[i + 1] + 0.5))):
                    o = px[xx, yy]
                    px[xx, yy] = tuple(int(o[k] * (1 - a) + col[k] * a) for k in range(3)) + (255,)
    return img


# ------------------------------------------------------------------ sprites
def parse_place(code, d):
    """PlaceObject2/3 -> dict(depth, char, matrix, name)."""
    f = d[0]; p = 1
    f2 = 0
    if code == 70:
        f2 = d[1]; p = 2
    depth = struct.unpack('<H', d[p:p + 2])[0]; p += 2
    if code == 70 and (f2 & 0x08 or (f2 & 0x10 and f & 0x02)):
        e = d.index(b'\0', p); p = e + 1  # class name
    ch = None
    if f & 0x02:
        ch = struct.unpack('<H', d[p:p + 2])[0]; p += 2
    m = None
    if f & 0x04:
        r = BitReader(d, p); m = read_matrix(r); p = r.p
    if f & 0x08:  # colour transform with alpha
        r = BitReader(d, p); ha, hm = r.ub(1), r.ub(1); n = r.ub(4)
        for _ in range((4 if hm else 0) + (4 if ha else 0)): r.sb(n)
        r.align(); p = r.p
    if f & 0x10:
        p += 2
    name = None
    if f & 0x20:
        e = d.index(b'\0', p); name = d[p:e].decode('utf-8', 'replace'); p = e + 1
    return {'depth': depth, 'char': ch, 'matrix': m, 'name': name, 'move': bool(f & 0x01)}


def iter_tags(body):
    pos = 0
    while pos < len(body):
        tc = struct.unpack('<H', body[pos:pos + 2])[0]; pos += 2
        code, ln = tc >> 6, tc & 0x3f
        if ln == 0x3f:
            ln = struct.unpack('<I', body[pos:pos + 4])[0]; pos += 4
        yield code, body[pos:pos + ln]
        pos += ln
        if code == 0:
            break


class Library:
    def __init__(self, swf):
        self.shapes, self.sprites, self.other = {}, {}, {}
        self.all_children = {}  # sprite id -> every placement in any frame
        for code, data, _ in swf.tags:
            if code in SHAPE_CODES:
                cid = struct.unpack('<H', data[:2])[0]
                self.shapes[cid] = (code, data)
            elif code == 39:
                sid = struct.unpack('<H', data[:2])[0]
                frames = []
                cur = {}
                first = None
                allc = self.all_children.setdefault(sid, [])
                for c, d in iter_tags(data[4:]):
                    if c in (26, 70):
                        pl = parse_place(c, d)
                        if pl['char'] is not None:
                            allc.append(pl)
                        if pl['char'] is not None or pl['depth'] not in cur:
                            cur[pl['depth']] = pl
                    elif c == 28:
                        cur.pop(struct.unpack('<H', d[:2])[0], None)
                    elif c == 1:
                        if first is None:
                            first = dict(cur)
                        frames.append(dict(cur))
                self.sprites[sid] = first if first is not None else cur
            elif code == 34:
                bid = struct.unpack('<H', data[:2])[0]
                self.sprites[bid] = self._button_up(data)
            elif code in (11, 33, 37, 7):
                self.other[struct.unpack('<H', data[:2])[0]] = code

    @staticmethod
    def _button_up(d):
        """DefineButton2 -> placements of the Up state (as a pseudo sprite frame)."""
        p = 5
        frame = {}
        while p < len(d):
            f = d[p]
            if f == 0:
                break
            p += 1
            ch, depth = struct.unpack('<HH', d[p:p + 4]); p += 4
            r = BitReader(d, p); m = read_matrix(r); p = r.p
            r = BitReader(d, p); ha, hm = r.ub(1), r.ub(1); n = r.ub(4)
            for _ in range((4 if hm else 0) + (4 if ha else 0)): r.sb(n)
            r.align(); p = r.p
            if f & 0x10:  # filter list: not needed, stop parsing further records safely
                break
            if f & 0x20:
                p += 1
            if f & 0x01:  # Up state
                frame[depth] = {'depth': depth, 'char': ch, 'matrix': m, 'name': None, 'move': False}
        return frame

    def layers(self, cid, m=IDENT, depth=0, strokes=False):
        """Paint layers in drawing order. strokes=True also returns line styles as (segments, colour, width)
        after the fills of their style group (for previews; the default keeps the fill-only output)."""
        out = []
        if depth > 12:
            return out
        if cid in self.shapes:
            s = Shape(*self.shapes[cid])
            segs, colors = s.segments(m)
            if not strokes:
                for key in sorted(segs):
                    out.append((segs[key], colors.get(key, (100, 100, 100, 255))))
            else:
                sx = (abs(apply(m, 1000, 0)[0] - apply(m, 0, 0)[0]) + abs(apply(m, 0, 1000)[1] - apply(m, 0, 0)[1])) / 2000
                lines = {}
                for g, f0, f1, ln, x0, y0, x1, y1, c in s.edges:
                    if not ln or ln > len(s.groups[g][1]):
                        continue
                    if c is None:
                        pts = [(x0, y0), (x1, y1)]
                    else:
                        pts = [((1 - t) ** 2 * x0 + 2 * (1 - t) * t * c[0] + t * t * x1,
                                (1 - t) ** 2 * y0 + 2 * (1 - t) * t * c[1] + t * t * y1) for t in [k / 8 for k in range(9)]]
                    pts = [apply(m, *pt) for pt in pts]
                    lines.setdefault((g, ln), []).extend((a[0], a[1], b[0], b[1]) for a, b in zip(pts, pts[1:]))
                for g in range(len(s.groups)):
                    for key in sorted(k for k in segs if k[0] == g):
                        out.append((segs[key], colors.get(key, (100, 100, 100, 255))))
                    for key in sorted(k for k in lines if k[0] == g):
                        wdt, col = s.groups[g][1][key[1] - 1]
                        out.append((lines[key], col, wdt * sx))
        elif cid in self.sprites:
            for d in sorted(self.sprites[cid]):
                pl = self.sprites[cid][d]
                if pl['char'] is None:
                    continue
                out += self.layers(pl['char'], mul(m, pl['matrix'] or IDENT), depth + 1, strokes)
        return out

    def names(self):
        res = []
        for sid, frame in self.sprites.items():
            for d, pl in frame.items():
                if pl['name']:
                    res.append((sid, pl['name'], pl['char']))
        return res

    def tree(self, cid, indent=0, depth=0):
        kind = 'shape' if cid in self.shapes else 'sprite' if cid in self.sprites else 'other(%s)' % self.other.get(cid)
        print('  ' * indent + '%d %s' % (cid, kind))
        if cid in self.sprites and depth < 6:
            for d in sorted(self.sprites[cid]):
                pl = self.sprites[cid][d]
                if pl['char'] is not None:
                    print('  ' * (indent + 1) + 'depth %d name=%s' % (d, pl['name']))
                    self.tree(pl['char'], indent + 2, depth + 1)


def bounds_of(layers):
    xs = [v for L in layers for s in L[0] for v in (s[0], s[2])]
    ys = [v for L in layers for s in L[0] for v in (s[1], s[3])]
    if not xs:
        return [0, 1, 0, 1]
    return [min(xs), max(xs), min(ys), max(ys)]


def render_ids(lib, ids, out, target=260):
    from PIL import Image, ImageDraw
    panels = []
    for cid in ids:
        L = lib.layers(cid)
        b = bounds_of(L)
        scale = min(target / max(1, b[1] - b[0]), target / max(1, b[3] - b[2]), 0.25)
        img = raster(L, b, scale)
        ImageDraw.Draw(img).text((2, 2), str(cid), fill=(200, 0, 0, 255))
        panels.append(img)
    cols = 5
    W = max(p.width for p in panels); H = max(p.height for p in panels)
    sheet = Image.new('RGB', (cols * (W + 6), ((len(panels) + cols - 1) // cols) * (H + 6)), 'white')
    for i, p in enumerate(panels):
        sheet.paste(p, ((i % cols) * (W + 6), (i // cols) * (H + 6)))
    sheet.save(out)


def main():
    cmd, path = sys.argv[1], sys.argv[2]
    lib = Library(SWF(path))
    if cmd == 'names':
        for sid, name, ch in lib.names():
            print(sid, name, ch)
    elif cmd == 'tree':
        lib.tree(int(sys.argv[3]))
    elif cmd == 'render':
        render_ids(lib, [int(x) for x in sys.argv[3].split(',')], sys.argv[4])


if __name__ == '__main__':
    main()
