"""DefineEditText (dynamic text field) parsing / serialisation, plus an inspector.

Usage:  py tools/edittext.py <swf> [<swf> ...]      print every DefineEditText with its flags and font
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swflib import SWF, Font3, BitReader, BitWriter, read_rect, write_rect


class EditText:
    FLAG_NAMES1 = ['HasText', 'WordWrap', 'Multiline', 'Password', 'ReadOnly', 'HasTextColor', 'HasMaxLength', 'HasFont']
    FLAG_NAMES2 = ['HasFontClass', 'AutoSize', 'HasLayout', 'NoSelect', 'Border', 'WasStatic', 'HTML', 'UseOutlines']

    def __init__(self, data):
        self.cid = struct.unpack('<H', data[:2])[0]
        r = BitReader(data, 2)
        self.bounds = read_rect(r)
        p = r.p
        self.f1, self.f2 = data[p], data[p + 1]
        p += 2
        self.font_id = self.font_class = self.font_height = self.color = self.max_len = self.layout = None
        if self.flag('HasFont'):
            self.font_id = struct.unpack('<H', data[p:p + 2])[0]; p += 2
        if self.flag('HasFontClass'):
            e = data.index(b'\0', p); self.font_class = data[p:e]; p = e + 1
        if self.flag('HasFont') or self.flag('HasFontClass'):
            self.font_height = struct.unpack('<H', data[p:p + 2])[0]; p += 2
        if self.flag('HasTextColor'):
            self.color = data[p:p + 4]; p += 4
        if self.flag('HasMaxLength'):
            self.max_len = struct.unpack('<H', data[p:p + 2])[0]; p += 2
        if self.flag('HasLayout'):
            self.layout = data[p:p + 9]; p += 9
        e = data.index(b'\0', p)
        self.var = data[p:e]; p = e + 1
        self.text = None
        if self.flag('HasText'):
            e = data.index(b'\0', p); self.text = data[p:e].decode('utf-8', 'replace'); p = e + 1

    def flag(self, name):
        if name in self.FLAG_NAMES1:
            return bool(self.f1 & (0x80 >> self.FLAG_NAMES1.index(name)))
        return bool(self.f2 & (0x80 >> self.FLAG_NAMES2.index(name)))

    def set_flag(self, name, on):
        if name in self.FLAG_NAMES1:
            bit = 0x80 >> self.FLAG_NAMES1.index(name)
            self.f1 = (self.f1 | bit) if on else (self.f1 & ~bit)
        else:
            bit = 0x80 >> self.FLAG_NAMES2.index(name)
            self.f2 = (self.f2 | bit) if on else (self.f2 & ~bit)

    def serialize(self):
        self.set_flag('HasText', self.text is not None)
        out = bytearray(struct.pack('<H', self.cid))
        w = BitWriter(); write_rect(w, *self.bounds); out += w.bytes()
        out += bytes([self.f1 & 0xff, self.f2 & 0xff])
        if self.flag('HasFont'):
            out += struct.pack('<H', self.font_id)
        if self.flag('HasFontClass'):
            out += self.font_class + b'\0'
        if self.flag('HasFont') or self.flag('HasFontClass'):
            out += struct.pack('<H', self.font_height)
        if self.flag('HasTextColor'):
            out += self.color
        if self.flag('HasMaxLength'):
            out += struct.pack('<H', self.max_len)
        if self.flag('HasLayout'):
            out += self.layout
        out += self.var + b'\0'
        if self.text is not None:
            out += self.text.encode('utf-8') + b'\0'
        return bytes(out)


def main():
    for path in sys.argv[1:]:
        swf = SWF(path)
        fonts = {}
        for code, data, _ in swf.tags:
            if code == 75:
                f = Font3(data); fonts[f.fid] = f
        for code, data, _ in swf.tags:
            if code == 37:
                e = EditText(data)
                assert e.serialize() == data, 'roundtrip failed'
                flags = [n for n in EditText.FLAG_NAMES1 + EditText.FLAG_NAMES2 if e.flag(n)]
                f = fonts.get(e.font_id)
                w = (e.bounds[1] - e.bounds[0]) / 20
                h = (e.bounds[3] - e.bounds[2]) / 20
                print(os.path.basename(path), 'EditText', e.cid, 'size %.0fx%.0f px' % (w, h), 'fontHeight', e.font_height / 20 if e.font_height else None,
                      'font', e.font_id, f.name.rstrip(b'\0') if f else e.font_class, 'glyphs', len(f.codes) if f else '-',
                      'layout', f.has_layout if f else '-', flags)
                print('   text:', (e.text or '')[:160])


if __name__ == '__main__':
    main()
