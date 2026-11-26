"""Read / rewrite the string constant pool of the main SWF's ActionScript (DoABC2).

Only string *values* are replaced; every reference in the bytecode is an index into the pool,
so changing a string's length is safe. Strings that are also used as identifiers
(namespace / multiname names, i.e. class, method or property names) are refused, because
renaming them would break the code.
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def u30(b, p):
    r = s = 0
    while True:
        x = b[p]; p += 1
        r |= (x & 0x7f) << s; s += 7
        if not (x & 0x80) or s >= 35:
            return r, p


def enc_u30(v):
    out = bytearray()
    while True:
        x = v & 0x7f; v >>= 7
        if v:
            out.append(x | 0x80)
        else:
            out.append(x)
            return bytes(out)


class ABC:
    def __init__(self, data):
        """data = DoABC2 tag body."""
        self.flags = data[:4]
        e = data.index(b'\0', 4)
        self.name = data[4:e]
        abc = data[e + 1:]
        p = 4  # minor, major
        n, p = u30(abc, p)
        for _ in range(max(0, n - 1)): _, p = u30(abc, p)
        n, p = u30(abc, p)
        for _ in range(max(0, n - 1)): _, p = u30(abc, p)
        n, p = u30(abc, p)
        p += 8 * max(0, n - 1)
        self.head = abc[:p]
        n, p = u30(abc, p)
        self.strings = [None]
        for _ in range(max(0, n - 1)):
            ln, p = u30(abc, p)
            self.strings.append(abc[p:p + ln].decode('utf-8'))
            p += ln
        self.tail = abc[p:]
        self._identifier_ids = self._identifiers(self.tail)

    @staticmethod
    def _identifiers(t):
        """String indices used by namespaces and multinames."""
        ids = set()
        p = 0
        n, p = u30(t, p)
        for _ in range(max(0, n - 1)):
            p += 1
            s, p = u30(t, p); ids.add(s)
        n, p = u30(t, p)
        for _ in range(max(0, n - 1)):
            c, p = u30(t, p)
            for _ in range(c): _, p = u30(t, p)
        n, p = u30(t, p)
        for _ in range(max(0, n - 1)):
            kind = t[p]; p += 1
            if kind in (0x07, 0x0D):          # QName(A): ns, name
                _, p = u30(t, p); s, p = u30(t, p); ids.add(s)
            elif kind in (0x0F, 0x10):        # RTQName(A): name
                s, p = u30(t, p); ids.add(s)
            elif kind in (0x11, 0x12):        # RTQNameL(A)
                pass
            elif kind in (0x09, 0x0E):        # Multiname(A): name, ns_set
                s, p = u30(t, p); ids.add(s); _, p = u30(t, p)
            elif kind in (0x1B, 0x1C):        # MultinameL(A): ns_set
                _, p = u30(t, p)
            elif kind == 0x1D:                # TypeName: qname, count, params
                _, p = u30(t, p); c, p = u30(t, p)
                for _ in range(c): _, p = u30(t, p)
            else:
                raise ValueError('unknown multiname kind 0x%02x' % kind)
        ids.discard(0)
        return ids

    def code_ranges(self):
        """(start, end) offsets of every method body's bytecode inside self.tail."""
        t = self.tail
        p = 0
        n, p = u30(t, p)                      # namespaces
        for _ in range(max(0, n - 1)):
            p += 1; _, p = u30(t, p)
        n, p = u30(t, p)                      # ns sets
        for _ in range(max(0, n - 1)):
            c, p = u30(t, p)
            for _ in range(c): _, p = u30(t, p)
        n, p = u30(t, p)                      # multinames
        for _ in range(max(0, n - 1)):
            kind = t[p]; p += 1
            if kind in (0x07, 0x0D, 0x09, 0x0E):
                _, p = u30(t, p); _, p = u30(t, p)
            elif kind in (0x0F, 0x10, 0x1B, 0x1C):
                _, p = u30(t, p)
            elif kind == 0x1D:
                _, p = u30(t, p); c, p = u30(t, p)
                for _ in range(c): _, p = u30(t, p)
        n, p = u30(t, p)                      # methods
        for _ in range(n):
            pc, p = u30(t, p); _, p = u30(t, p)
            for _ in range(pc): _, p = u30(t, p)
            _, p = u30(t, p)
            flags = t[p]; p += 1
            if flags & 0x08:
                oc, p = u30(t, p)
                for _ in range(oc):
                    _, p = u30(t, p); p += 1
            if flags & 0x80:
                for _ in range(pc): _, p = u30(t, p)
        n, p = u30(t, p)                      # metadata
        for _ in range(n):
            _, p = u30(t, p); c, p = u30(t, p)
            for _ in range(2 * c): _, p = u30(t, p)

        def traits(p, consts):
            c, p = u30(t, p)
            for _ in range(c):
                _, p = u30(t, p)
                kind = t[p]; p += 1
                k = kind & 0x0f
                if k in (0, 6):
                    _, p = u30(t, p); _, p = u30(t, p)
                    vpos = p
                    vi, p = u30(t, p)
                    if vi:
                        if t[p] == 0x01:
                            consts.append((vpos, p, vi))
                        p += 1
                else:
                    _, p = u30(t, p); _, p = u30(t, p)
                if kind & 0x40:
                    mc, p = u30(t, p)
                    for _ in range(mc): _, p = u30(t, p)
            return p

        self.string_consts = []
        n, p = u30(t, p)                      # instances
        for _ in range(n):
            _, p = u30(t, p); _, p = u30(t, p)
            flags = t[p]; p += 1
            if flags & 0x08:
                _, p = u30(t, p)
            ic, p = u30(t, p)
            for _ in range(ic): _, p = u30(t, p)
            _, p = u30(t, p)
            p = traits(p, self.string_consts)
        for _ in range(n):                    # classes
            _, p = u30(t, p)
            p = traits(p, self.string_consts)
        sc, p = u30(t, p)                     # scripts
        for _ in range(sc):
            _, p = u30(t, p)
            p = traits(p, self.string_consts)
        bc, p = u30(t, p)                     # method bodies
        ranges = []
        for _ in range(bc):
            for _ in range(5): _, p = u30(t, p)
            cl, p = u30(t, p)
            ranges.append((p, p + cl))
            p += cl
            ec, p = u30(t, p)
            for _ in range(5 * ec): _, p = u30(t, p)
            p = traits(p, [])
        if p != len(t):
            raise ValueError('ABC parse did not reach the end (%d of %d)' % (p, len(t)))
        return ranges

    def clone_for_display(self, i, new_text):
        """For a string that is also an identifier: add a new pool entry and point the
        `pushstring i` instructions at it (same encoded length, so no offsets move).
        Returns the number of instructions changed."""
        old = enc_u30(i)
        j = len(self.strings)
        new = enc_u30(j)
        if len(new) != len(old):
            raise ValueError('index width differs; cannot patch in place')
        self.strings.append(new_text)
        pat = bytes([0x2C]) + old
        t = bytearray(self.tail)
        count = 0
        for a, b in self.code_ranges():
            k = t.find(pat, a, b)
            while k != -1:
                t[k + 1:k + 1 + len(old)] = new
                count += 1
                k = t.find(pat, k + 1, b)
        self.tail = bytes(t)
        return count

    def index_of(self, s):
        try:
            return self.strings.index(s)
        except ValueError:
            return None

    def is_identifier(self, i):
        return i in self._identifier_ids

    def serialize(self):
        out = bytearray(self.flags + self.name + b'\0' + self.head)
        out += enc_u30(len(self.strings))
        for s in self.strings[1:]:
            b = s.encode('utf-8')
            out += enc_u30(len(b)) + b
        out += self.tail
        return bytes(out)
