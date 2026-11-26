"""Glyph shape encode/decode for DefineFont3 (SWF EM square = 1024 * 20 = 20480 units),
and a TrueType glyph source based on fontTools."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swflib import BitReader, BitWriter, sbits

EM = 20480


def decode_shape(b):
    """Decode a glyph SHAPE into contours: [('m',x,y), ('l',x,y) | ('q',cx,cy,x,y), ...]."""
    r = BitReader(b, 0)
    nfill = r.ub(4)
    nline = r.ub(4)
    x = y = 0
    contours = []
    cur = None
    styles = []
    while True:
        if r.ub(1) == 0:  # style change / end
            flags = r.ub(5)
            if flags == 0:
                break
            new_styles, line_s, fill1, fill0, move = [(flags >> i) & 1 for i in (4, 3, 2, 1, 0)]
            if move:
                n = r.ub(5)
                x, y = r.sb(n), r.sb(n)
                cur = [('m', x, y)]
                contours.append(cur)
            st = {}
            if fill0: st['fill0'] = r.ub(nfill)
            if fill1: st['fill1'] = r.ub(nfill)
            if line_s: st['line'] = r.ub(nline)
            styles.append(st)
            if new_styles:
                raise ValueError('new styles in glyph')
        else:
            straight = r.ub(1)
            n = r.ub(4) + 2
            if straight:
                if r.ub(1):
                    dx, dy = r.sb(n), r.sb(n)
                elif r.ub(1):
                    dx, dy = 0, r.sb(n)
                else:
                    dx, dy = r.sb(n), 0
                x += dx; y += dy
                cur.append(('l', x, y))
            else:
                cdx, cdy, adx, ady = r.sb(n), r.sb(n), r.sb(n), r.sb(n)
                cx, cy = x + cdx, y + cdy
                x, y = cx + adx, cy + ady
                cur.append(('q', cx, cy, x, y))
    return contours, styles


def signed_area(contour):
    pts = [(seg[-2], seg[-1]) for seg in contour]
    a = 0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        a += x1 * y2 - x2 * y1
    return a / 2


def reverse_contour(c):
    sx, sy = c[0][1], c[0][2]
    segs = list(c[1:])
    if not segs or (segs[-1][-2], segs[-1][-1]) != (sx, sy):
        segs.append(('l', sx, sy))
    pts = [(sx, sy)] + [(s[-2], s[-1]) for s in segs]
    out = [('m', sx, sy)]
    for i in range(len(segs) - 1, -1, -1):
        s = segs[i]
        to = pts[i]
        if s[0] == 'l':
            out.append(('l',) + to)
        else:
            out.append(('q', s[1], s[2]) + to)
    return out


def encode_shape(contours):
    """Encode contours (absolute SWF coords) as a glyph SHAPE using FillStyle0 = 1, like the game's fonts."""
    w = BitWriter()
    w.ub(4, 1)  # NumFillBits
    w.ub(4, 0)  # NumLineBits
    first = True
    for c in contours:
        _, sx, sy = c[0]
        # StyleChangeRecord: TypeFlag 0, NewStyles 0, LineStyle 0, FillStyle1 0, FillStyle0 (first only), MoveTo 1
        w.ub(1, 0); w.ub(1, 0); w.ub(1, 0); w.ub(1, 0)
        w.ub(1, 1 if first else 0)
        w.ub(1, 1)
        n = sbits(sx, sy)
        w.ub(5, n); w.sb(n, sx); w.sb(n, sy)
        if first:
            w.ub(1, 1)
        first = False
        x, y = sx, sy
        segs = list(c[1:])
        if not segs or (segs[-1][-2], segs[-1][-1]) != (sx, sy):
            segs.append(('l', sx, sy))
        for s in segs:
            if s[0] == 'l':
                dx, dy = s[1] - x, s[2] - y
                if dx == 0 and dy == 0:
                    continue
                n = max(2, sbits(dx, dy))
                w.ub(1, 1); w.ub(1, 1); w.ub(4, n - 2)
                w.ub(1, 1)  # general line
                w.sb(n, dx); w.sb(n, dy)
                x, y = s[1], s[2]
            else:
                cdx, cdy = s[1] - x, s[2] - y
                adx, ady = s[3] - s[1], s[4] - s[2]
                n = max(2, sbits(cdx, cdy, adx, ady))
                w.ub(1, 1); w.ub(1, 0); w.ub(4, n - 2)
                w.sb(n, cdx); w.sb(n, cdy); w.sb(n, adx); w.sb(n, ady)
                x, y = s[3], s[4]
    w.ub(1, 0); w.ub(5, 0)  # EndShapeRecord
    return w.bytes()


class TTGlyphSource:
    """Glyph outlines from a TrueType/OpenType font (TTC index supported) via fontTools.
    Contours are returned already reversed to match the game's fonts (outer contour = negative area)."""

    def __init__(self, path, font_number=0, location=None):
        from fontTools.ttLib import TTFont
        self.font = TTFont(path, fontNumber=font_number, lazy=True)
        self.upm = self.font['head'].unitsPerEm
        self.cmap = self.font.getBestCmap()
        self.gs = self.font.getGlyphSet(location=location) if location else self.font.getGlyphSet()
        self.cache = {}

    def has(self, ch):
        return ord(ch) in self.cmap

    def glyph(self, ch):
        """Return (contours in SWF EM coords, advance / unitsPerEm)."""
        if ch in self.cache:
            return self.cache[ch]
        from fontTools.pens.recordingPen import RecordingPen
        from fontTools.pens.cu2quPen import Cu2QuPen
        gname = self.cmap[ord(ch)]
        rec = RecordingPen()
        self.gs[gname].draw(Cu2QuPen(rec, max_err=1.0, reverse_direction=False))
        sc = EM / self.upm

        def P(pt):
            return (round(pt[0] * sc), round(-pt[1] * sc))

        def mid(a, b):
            return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)

        contours = []
        cur = None
        for op, args in rec.value:
            if op == 'moveTo':
                cur = [('m',) + P(args[0])]
                contours.append(cur)
            elif op == 'lineTo':
                cur.append(('l',) + P(args[0]))
            elif op == 'qCurveTo':
                pts = list(args)
                if pts[-1] is None:  # closed contour made only of off-curve points
                    offs = pts[:-1]
                    start = mid(offs[-1], offs[0])
                    cur = [('m',) + P(start)]
                    contours.append(cur)
                    end = start
                else:
                    offs, end = pts[:-1], pts[-1]
                for i, off in enumerate(offs):
                    on = mid(off, offs[i + 1]) if i + 1 < len(offs) else end
                    cur.append(('q',) + P(off) + P(on))
            elif op == 'curveTo':
                raise ValueError('cubic segment left after cu2qu')
            elif op in ('closePath', 'endPath'):
                cur = None
        contours = [reverse_contour(c) for c in contours if len(c) > 1]
        res = (contours, self.gs[gname].width / self.upm)
        self.cache[ch] = res
        return res
