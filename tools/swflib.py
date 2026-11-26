"""Minimal SWF read/write helpers for DefineFont3 / DefineFontAlignZones / DefineText editing."""
import struct, zlib, lzma

# ---------------- container ----------------
LONG_TAGS = {2, 6, 20, 21, 22, 32, 35, 36, 83, 90}


class SWF:
    def __init__(self, path):
        d = open(path, 'rb').read()
        self.sig = d[:3]
        self.version = d[3]
        if self.sig == b'FWS':
            body = d[8:]
        elif self.sig == b'CWS':
            body = zlib.decompress(d[8:])
        elif self.sig == b'ZWS':
            props = d[12:17]
            ds = struct.unpack('<I', props[1:5])[0]
            f = {'id': lzma.FILTER_LZMA1, 'dict_size': ds,
                 'lc': props[0] % 9, 'lp': (props[0] // 9) % 5, 'pb': props[0] // 45}
            body = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[f]).decompress(d[17:])
        else:
            raise ValueError('not a swf')
        nbits = body[0] >> 3
        hl = (5 + nbits * 4 + 7) // 8 + 4
        self.header = body[:hl]
        self.tags = []
        pos = hl
        while pos < len(body):
            tc = struct.unpack('<H', body[pos:pos + 2])[0]
            pos += 2
            code, ln = tc >> 6, tc & 0x3f
            longform = False
            if ln == 0x3f:
                ln = struct.unpack('<I', body[pos:pos + 4])[0]
                pos += 4
                longform = True
            self.tags.append([code, body[pos:pos + ln], longform])
            pos += ln
            if code == 0:
                break

    def save(self, path):
        out = bytearray(self.header)
        for code, data, longform in self.tags:
            if len(data) >= 0x3f or longform or code in LONG_TAGS:
                out += struct.pack('<HI', (code << 6) | 0x3f, len(data))
            else:
                out += struct.pack('<H', (code << 6) | len(data))
            out += data
        flen = 8 + len(out)
        # Always write zlib (CWS): readable by every Flash/AIR version.
        data = b'CWS' + bytes([self.version]) + struct.pack('<I', flen) + zlib.compress(bytes(out), 9)
        open(path, 'wb').write(data)


# ---------------- bit io ----------------
class BitReader:
    def __init__(self, b, p=0):
        self.b, self.p, self.bit = b, p, 0

    def ub(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | ((self.b[self.p] >> (7 - self.bit)) & 1)
            self.bit += 1
            if self.bit == 8:
                self.bit = 0
                self.p += 1
        return v

    def sb(self, n):
        v = self.ub(n)
        if n and v & (1 << (n - 1)):
            v -= 1 << n
        return v

    def align(self):
        if self.bit:
            self.bit = 0
            self.p += 1


class BitWriter:
    def __init__(self):
        self.out = bytearray()
        self.cur = 0
        self.n = 0

    def ub(self, n, v):
        for i in range(n - 1, -1, -1):
            self.cur = (self.cur << 1) | ((v >> i) & 1)
            self.n += 1
            if self.n == 8:
                self.out.append(self.cur)
                self.cur = 0
                self.n = 0

    def sb(self, n, v):
        self.ub(n, v & ((1 << n) - 1))

    def align(self):
        if self.n:
            self.out.append(self.cur << (8 - self.n))
            self.cur = 0
            self.n = 0

    def bytes(self):
        self.align()
        return bytes(self.out)


def sbits(*vals):
    n = 1
    for v in vals:
        need = (v.bit_length() if v >= 0 else (-v - 1).bit_length()) + 1
        n = max(n, need)
    return n


def ubits(*vals):
    return max([1] + [v.bit_length() for v in vals])


def read_rect(r):
    n = r.ub(5)
    v = [r.sb(n) for _ in range(4)]
    r.align()
    return v


def write_rect(w, xmin, xmax, ymin, ymax):
    n = sbits(xmin, xmax, ymin, ymax)
    w.ub(5, n)
    for v in (xmin, xmax, ymin, ymax):
        w.sb(n, v)
    w.align()


def read_matrix_raw(b, p):
    r = BitReader(b, p)
    if r.ub(1):
        n = r.ub(5); r.ub(n); r.ub(n)
    if r.ub(1):
        n = r.ub(5); r.ub(n); r.ub(n)
    n = r.ub(5); r.ub(n); r.ub(n)
    r.align()
    return b[p:r.p], r.p


# ---------------- DefineFont3 ----------------
class Font3:
    def __init__(self, data):
        d = data
        self.fid, self.flags, self.lang = struct.unpack('<HBB', d[:4])
        nl = d[4]
        self.name = d[5:5 + nl]
        p = 5 + nl
        ng = struct.unpack('<H', d[p:p + 2])[0]
        p += 2
        wide = self.flags & 0x08
        base = p
        fmt, sz = ('<I', 4) if wide else ('<H', 2)
        offs = [struct.unpack(fmt, d[p + sz * i:p + sz * i + sz])[0] for i in range(ng)]
        cto = struct.unpack(fmt, d[p + sz * ng:p + sz * ng + sz])[0] if ng else 0
        self.shapes = [d[base + offs[i]: base + (offs[i + 1] if i + 1 < ng else cto)] for i in range(ng)]
        cp = base + cto
        self.codes = [struct.unpack('<H', d[cp + 2 * i:cp + 2 * i + 2])[0] for i in range(ng)]
        p = cp + 2 * ng
        self.has_layout = bool(self.flags & 0x80)
        if self.has_layout:
            self.ascent, self.descent, self.leading = struct.unpack('<hhh', d[p:p + 6])
            p += 6
            self.advances = list(struct.unpack('<%dh' % ng, d[p:p + 2 * ng]))
            p += 2 * ng
            r = BitReader(d, p)
            self.bounds = [read_rect(r) for _ in range(ng)]
            p = r.p
            self.kerning_raw = d[p:]

    def serialize(self):
        ng = len(self.shapes)
        shape_bytes = b''.join(self.shapes)
        wide = (2 * (ng + 1) + len(shape_bytes)) > 0xffff
        self.flags = (self.flags | 0x08) if wide else (self.flags & ~0x08)
        sz, fmt = (4, '<I') if wide else (2, '<H')
        offs = []
        o = sz * (ng + 1)
        for s in self.shapes:
            offs.append(o)
            o += len(s)
        out = bytearray(struct.pack('<HBB', self.fid, self.flags, self.lang))
        out += bytes([len(self.name)]) + self.name + struct.pack('<H', ng)
        for x in offs:
            out += struct.pack(fmt, x)
        out += struct.pack(fmt, o)
        out += shape_bytes
        for c in self.codes:
            out += struct.pack('<H', c)
        if self.has_layout:
            out += struct.pack('<hhh', self.ascent, self.descent, self.leading)
            for a in self.advances:
                out += struct.pack('<h', max(-32768, min(32767, a)))
            w = BitWriter()
            for b in self.bounds:
                write_rect(w, *b)
            out += w.bytes()
            out += self.kerning_raw
        return bytes(out)


# ---------------- DefineFontAlignZones ----------------
class AlignZones:
    def __init__(self, data):
        self.fid = struct.unpack('<H', data[:2])[0]
        self.hint = data[2]
        self.records = []
        p = 3
        while p < len(data):
            n = data[p]
            ln = 1 + 4 * n + 1
            self.records.append(data[p:p + ln])
            p += ln

    def serialize(self):
        return struct.pack('<HB', self.fid, self.hint) + b''.join(self.records)


# ---------------- DefineText / DefineText2 ----------------
class Text:
    def __init__(self, code, data):
        self.code = code
        self.cid = struct.unpack('<H', data[:2])[0]
        r = BitReader(data, 2)
        self.bounds = read_rect(r)
        self.matrix_raw, p = read_matrix_raw(data, r.p)
        gb, ab = data[p], data[p + 1]
        p += 2
        self.records = []
        r = BitReader(data, p)
        while True:
            f = data[r.p]
            if f == 0:
                break
            r.p += 1
            rec = {'font': None, 'color': None, 'x': None, 'y': None, 'height': None, 'glyphs': []}
            if f & 0x08:
                rec['font'] = struct.unpack('<H', data[r.p:r.p + 2])[0]; r.p += 2
            if f & 0x04:
                cl = 4 if code == 33 else 3
                rec['color'] = data[r.p:r.p + cl]; r.p += cl
            if f & 0x01:
                rec['x'] = struct.unpack('<h', data[r.p:r.p + 2])[0]; r.p += 2
            if f & 0x02:
                rec['y'] = struct.unpack('<h', data[r.p:r.p + 2])[0]; r.p += 2
            if f & 0x08:
                rec['height'] = struct.unpack('<H', data[r.p:r.p + 2])[0]; r.p += 2
            n = data[r.p]
            r.p += 1
            r.bit = 0
            for _ in range(n):
                rec['glyphs'].append((r.ub(gb), r.sb(ab)))
            r.align()
            self.records.append(rec)
        self.gb, self.ab = gb, ab

    def serialize(self, keep_bits=False):
        out = bytearray(struct.pack('<H', self.cid))
        w = BitWriter()
        write_rect(w, *self.bounds)
        out += w.bytes()
        out += self.matrix_raw
        allg = [g for rec in self.records for g in rec['glyphs']]
        gb = ubits(*[g[0] for g in allg]) if allg else 1
        ab = sbits(*[g[1] for g in allg]) if allg else 1
        if keep_bits:
            gb, ab = self.gb, self.ab
        out += bytes([gb, ab])
        for rec in self.records:
            f = 0x80
            if rec['font'] is not None: f |= 0x08
            if rec['color'] is not None: f |= 0x04
            if rec['y'] is not None: f |= 0x02
            if rec['x'] is not None: f |= 0x01
            out.append(f)
            if rec['font'] is not None: out += struct.pack('<H', rec['font'])
            if rec['color'] is not None: out += rec['color']
            if rec['x'] is not None: out += struct.pack('<h', rec['x'])
            if rec['y'] is not None: out += struct.pack('<h', rec['y'])
            if rec['font'] is not None: out += struct.pack('<H', rec['height'])
            glyphs = rec['glyphs']
            assert len(glyphs) <= 255
            out.append(len(glyphs))
            w = BitWriter()
            for gi, adv in glyphs:
                w.ub(gb, gi)
                w.sb(ab, adv)
            out += w.bytes()
        out.append(0)
        return bytes(out)
