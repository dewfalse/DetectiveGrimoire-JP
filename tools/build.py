"""Build patched SWFs from the translation CSV.

Usage:  py tools/build.py [--csv translation/texts.csv] [--out build] [--files talk/burle.swf ...]

Reads the original SWFs from the game folder (never modifies them) and writes patched copies to
<out>/assets/swf-dsk/... . Only files with at least one translated row are written.
A report with overflow warnings is written to <out>/report.txt.
"""
import argparse, csv, os, re, shutil, struct, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swflib import SWF, Font3, AlignZones, Text
from glyphs import TTGlyphSource, encode_shape, decode_shape, EM
from common import (load_config, SWF_SUBDIR, analyze_text, base_color, parse_markup, parse_matrix, game_swf, code_key,
                    fill_sources)
from edittext import EditText
from abcpool import ABC
from shape_text import build_shape
from bitmap_text import replace_bitmap
from photo_text import replace_photo, JPEG_TAGS
from draft import box_of, is_name, is_bubble


def replace_sprite_phrase(swf, sprite_id, anchor, text, ctx, rep, rel):
    """A phrase built from one sprite per letter (e.g. TAP TO CREATE NEW SAVE FILE):
    draw the whole Japanese phrase inside the anchor letter's shape, blank the other letters."""
    from shapes import Library, Shape, IDENT, mul, apply
    from shape_text import text_in_box, empty_shape, first_solid_color
    lib = Library(swf)
    frame = {}
    for pl in lib.all_children.get(sprite_id, []):  # every letter, even ones that appear on later frames
        if pl['char'] is not None and pl['depth'] not in frame:
            frame[pl['depth']] = pl
    if not frame:
        rep.warn('%s: スプライト %d が見つからない' % (rel, sprite_id)); return
    letters = []  # (shape id, matrix from shape to sprite space)
    for d in sorted(frame):
        pl = frame[d]
        ch, m = pl['char'], pl['matrix'] or IDENT
        while ch in lib.sprites and ch not in lib.shapes:
            inner = lib.sprites[ch]
            if not inner:
                break
            ipl = inner[sorted(inner)[0]]
            ch, m = ipl['char'], mul(m, ipl['matrix'] or IDENT)
        if ch in lib.shapes:
            letters.append((ch, m))
    if not any(c == anchor for c, _ in letters):
        rep.warn('%s: 基準の文字 %d がスプライト %d にない' % (rel, anchor, sprite_id)); return
    # union box of all letters in sprite space
    xs, ys = [], []
    for c, m in letters:
        b = Shape(*lib.shapes[c]).bounds
        for x in (b[0], b[1]):
            for y in (b[2], b[3]):
                X, Y = apply(m, x, y); xs.append(X); ys.append(Y)
    U = (min(xs), max(xs), min(ys), max(ys))
    am = next(m for c, m in letters if c == anchor)
    sx, r0, r1, sy, tx, ty = am
    det = sx * sy - r1 * r0

    def inv(X, Y):
        X, Y = X - tx, Y - ty
        return ((sy * X - r1 * Y) / det, (-r0 * X + sx * Y) / det)
    cs = [inv(x, y) for x in (U[0], U[1]) for y in (U[2], U[3])]
    box = (min(c[0] for c in cs), max(c[0] for c in cs), min(c[1] for c in cs), max(c[1] for c in cs))
    # letter shapes must not be used anywhere outside this phrase
    used_elsewhere = set()
    phrase_sprites = {pl['char'] for pl in frame.values()}
    for sid, pls in lib.all_children.items():
        if sid in phrase_sprites or sid == sprite_id:
            continue
        for pl in pls:
            if pl['char'] in {c for c, _ in letters}:
                used_elsewhere.add(pl['char'])
    letter_ids = {c for c, _ in letters}
    for tag in swf.tags:
        if tag[0] in SHAPE_TAGS:
            sid = struct.unpack('<H', tag[1][:2])[0]
            if sid == anchor:
                color = first_solid_color(Shape(tag[0], tag[1]))
                tag[1] = text_in_box(tag[0], sid, text, ctx['gsrc'], box, color, ctx['weight'])
            elif sid in letter_ids and sid not in used_elsewhere:
                tag[1] = empty_shape(tag[0], sid)
    if used_elsewhere:
        rep.warn('%s: 他でも使われている文字の図形は残した: %s' % (rel, sorted(used_elsewhere)))
    rep.info('  文字ごとの部品でできた文 (スプライト %d): %d 文字を1つにまとめた' % (sprite_id, len(letters)))


def replace_bitmaps(swf, entries, ctx, rep, rel):
    """Repaint English text inside bitmaps. entries: {bitmap id: row}."""
    if not entries:
        return
    found = set()
    originals = {struct.unpack('<H', t[1][:2])[0]: bytes(t[1]) for t in swf.tags if t[0] == 36}
    for tag in swf.tags:
        if tag[0] in JPEG_TAGS:
            bid = struct.unpack('<H', tag[1][:2])[0]
            rows = entries.get(bid)
            if rows is None:
                continue
            if not isinstance(rows, list):
                rep.warn('%s: 画像 %d は写真形式なので、範囲付きの行（#ID@x0,y0,x1,y1）で指定してください' % (rel, bid))
                continue
            try:
                tag[1], _ = replace_photo(tag[0], bytes(tag[1]),
                                          [(r['key'].rsplit('@', 1)[1], r['kind'].strip(), r['translation']) for r in rows],
                                          ctx['photo_font_path'], ctx['photo_font_index'])
            except ValueError as ex:
                rep.warn('%s: 画像 %d を書き換えられない (%s)' % (rel, bid, ex))
                continue
            found.add(bid)
        elif tag[0] == 36:
            bid = struct.unpack('<H', tag[1][:2])[0]
            row = entries.get(bid)
            if row is None:
                continue
            if isinstance(row, list):
                rep.warn('%s: 画像 %d は範囲付きの行（写真形式の画像用）に対応していない' % (rel, bid))
                continue
            try:
                tag[1], _ = replace_bitmap(tag[1], row['kind'].strip(), row['translation'], ctx['font_path'], ctx['font_index'],
                                           lookup=originals.get)
            except ValueError as ex:
                rep.warn('%s: 画像 %d を書き換えられない (%s)' % (rel, bid, ex))
                continue
            found.add(bid)
    for bid in set(entries) - found:
        rep.warn('%s: 画像 %d が見つからない' % (rel, bid))
    rep.info('  文字入りの画像: %d 個を書き換え' % len(found))

HTML_TAG = re.compile(r'<[^>]*>')
SHAPE_TAGS = (2, 22, 32, 83)


def replace_shapes(swf, entries, ctx, rep, rel):
    """Swap English text shapes for Japanese ones. entries: {shape id: row}."""
    if not entries:
        return
    for key, row in list(entries.items()):
        if isinstance(key, str) and key.startswith('sprite'):  # phrase made of per-letter sprites
            replace_sprite_phrase(swf, int(key[6:]), int(row['anchor']), row['translation'].replace('\\n', '\n'),
                                  ctx, rep, rel)
    entries = {k: v for k, v in entries.items() if not isinstance(k, str)}
    found = set()
    for tag in swf.tags:
        if tag[0] in SHAPE_TAGS:
            sid = struct.unpack('<H', tag[1][:2])[0]
            row = entries.get(sid)
            if row is None:
                continue
            weight = float(row.get('weight') or ctx['weight'])
            row_sizes = (row.get('size') or '').strip() == 'rows'  # each line as tall as its original row
            size = 1.0 if row_sizes else float(row.get('size') or 1.0)
            text = row['translation'].replace('\\n', '\n')
            keep = None
            kv = (row.get('keep') or '').strip()
            if kv == 'wide':
                keep = []  # keep only the plate / button behind the text
            elif kv.startswith('text:'):  # the letters are these style layers; everything else stays
                keep = ('layers', {int(v) for v in kv[5:].split(',')})
            elif kv:
                keep = [tuple(float(v) for v in part.split('-')) for part in kv.split(',')]
            rgb = lambda h: (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
            drop = rgb(row['drop'].strip().lstrip('#')) if (row.get('drop') or '').strip() else None
            color = rgb(row['color'].strip().lstrip('#')) if (row.get('color') or '').strip() else None
            outline = None
            if (row.get('outline') or '').strip():  # RRGGBB[:width as a fraction of the letter height]
                oc, _, ow = row['outline'].strip().lstrip('#').partition(':')
                outline = (rgb(oc), float(ow or 0.12))
            try:
                tag[0], tag[1], info = build_shape(tag[0], tag[1], text, ctx['gsrc'],
                                                   (row.get('align') or 'center').strip() or 'center',
                                                   size, weight, keep, drop, color, outline, row_sizes)
            except ValueError as ex:
                rep.warn('%s: 図形 %d を作れない (%s)' % (rel, sid, ex))
                continue
            found.add(sid)
    for sid in set(entries) - found:
        rep.warn('%s: 図形 %d が見つからない' % (rel, sid))
    rep.info('  文字の図形: %d 個を差し替え' % len(found))

EMPTY_ZONE = bytes.fromhex('02000000000000000000')


def iter_glyph_refs(t):
    """Yield (record, index_in_record, font_id, height) for every glyph of a text."""
    fid = h = None
    for rec in t.records:
        if rec['font'] is not None:
            fid, h = rec['font'], rec['height']
        for i in range(len(rec['glyphs'])):
            yield rec, i, fid, h


class Report:
    def __init__(self):
        self.lines = []
        self.warnings = 0

    def info(self, s):
        self.lines.append(s)

    def warn(self, s):
        self.lines.append('  [警告] ' + s)
        self.warnings += 1


def color_bytes(hexstr, code, base):
    b = bytes.fromhex(hexstr)
    if code == 33:  # DefineText2: RGBA
        if len(b) == 3:
            b += bytes([base[3] if base and len(base) == 4 else 255])
    else:
        b = b[:3]
    return b


def patch_main_swf(src, dst, rows, rep, shape_entries=None, shape_ctx=None):
    """Replace on-screen strings in the game code (ABC string pool) and text shapes."""
    swf = SWF(src)
    replace_shapes(swf, shape_entries, shape_ctx, rep, os.path.basename(src))
    done = 0
    for tag in swf.tags:
        if tag[0] != 82:
            continue
        abc = ABC(tag[1])
        by_hash = {code_key(s): i for i, s in enumerate(abc.strings) if s is not None}
        for r in rows:
            label = r.get('source') or r.get('key') or ''
            i = abc.index_of(r['source']) if r.get('source') else by_hash.get(r.get('key', ''))
            if i is None:
                rep.warn('コード内に見つからない文字列: %r' % label[:40])
                continue
            if abc.is_identifier(i):
                n = abc.clone_for_display(i, r['translation'])
                if n == 0:
                    rep.warn('識別子と共用で、表示箇所も見つからない: %r' % label[:40])
                    continue
                rep.info('  識別子と共用の文字列 %r は表示用に複製 (%d か所)' % (label[:40], n))
            else:
                abc.strings[i] = r['translation']
            done += 1
        tag[1] = abc.serialize()
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    swf.save(dst)
    return done


def patch_file(src, dst, entries, gsrc, cfg, rep, extra_chars=None, edit_overrides=None,
               shape_entries=None, shape_ctx=None, bitmap_entries=None):
    swf = SWF(src)
    replace_shapes(swf, shape_entries, shape_ctx, rep, os.path.basename(src))
    replace_bitmaps(swf, bitmap_entries, {'font_path': cfg['shape_font_path'], 'font_index': cfg.get('shape_font_index', 0),
                                          'photo_font_path': cfg.get('photo_font_path', cfg['font_path']),
                                          'photo_font_index': cfg.get('photo_font_index', cfg.get('font_index', 0))},
                    rep, os.path.basename(src))
    fonts, font_tag, zones, texts, text_tag = {}, {}, {}, {}, {}
    for i, (code, data, _) in enumerate(swf.tags):
        if code == 75:
            f = Font3(data); fonts[f.fid] = f; font_tag[f.fid] = i
        elif code == 73:
            z = AlignZones(data); zones[z.fid] = (i, z)
        elif code in (11, 33):
            t = Text(code, data); texts[t.cid] = t; text_tag[t.cid] = i

    # advance/height ratios actually used by the game's texts, per (font, char)
    observed = defaultdict(list)
    for t in texts.values():
        for rec, i, fid, h in iter_glyph_refs(t):
            gi, adv = rec['glyphs'][i]
            if h and fid in fonts and gi < len(fonts[fid].codes):
                observed[(fid, chr(fonts[fid].codes[gi]))].append(adv / h)

    # ---- plan jobs and collect needed characters per font
    jobs = []
    need = defaultdict(set)
    for cid, row in sorted(entries.items()):
        if cid not in texts:
            rep.warn('%s: テキストID %d が見つからない' % (row['key'], cid))
            continue
        t = texts[cid]
        fid = t.records[0]['font']
        if fid not in fonts:
            rep.warn('%s: フォント %s が DefineFont3 ではない' % (row['key'], fid))
            continue
        tl = parse_markup(row['translation'].strip('\n'))
        for line in tl:
            for ch, col in line:
                need[fid].add(ch)
        jobs.append((t, fid, tl, row))
    # characters needed by dynamic text (strings set from the game code at run time)
    for fid, chars in (extra_chars or {}).items():
        if fid in fonts:
            need[fid].update(chars)
        else:
            rep.warn('動的テキスト用フォント %d が見つからない' % fid)

    # ---- dynamic text field overrides (e.g. smaller font size so Japanese fits)
    for i, (code, data, _) in enumerate(swf.tags):
        if code == 37:
            e = EditText(data)
            ov = (edit_overrides or {}).get(e.cid)
            if ov and 'font_px' in ov:
                px = int(ov['font_px'])
                e.font_height = px * 20
                if e.text:
                    e.text = re.sub(r'size="\d+"', 'size="%d"' % px, e.text)
                swf.tags[i][1] = e.serialize()
                rep.info('  動的テキスト %d: 文字サイズ %dpx' % (e.cid, px))

    # ---- add glyphs (keeping the code table sorted) and remap existing texts if needed
    new_ratio = {}
    for fid, chars in need.items():
        f = fonts[fid]
        have = set(f.codes)
        missing = []
        for c in sorted(chars):
            if ord(c) in have:
                continue
            if not gsrc.has(c):
                rep.warn('フォントに無い文字 %r (U+%04X) は表示されません' % (c, ord(c)))
                continue
            missing.append(c)
        if not missing:
            continue
        shape_by_code = dict(zip(f.codes, f.shapes))
        if f.has_layout:  # fonts also used by dynamic text carry advance/bounds tables
            adv_by_code = dict(zip(f.codes, f.advances))
            bounds_by_code = dict(zip(f.codes, f.bounds))
        zi, z = zones.get(fid, (None, None))
        zone_by_code = dict(zip(f.codes, z.records)) if z is not None and len(z.records) == len(f.codes) else None
        if z is not None and zone_by_code is None:
            rep.warn('font %d: AlignZones の数が字形数と一致しないため作り直します' % fid)
        for c in missing:
            contours, ratio = gsrc.glyph(c)
            shape_by_code[ord(c)] = encode_shape(contours)
            new_ratio[(fid, c)] = ratio
            if f.has_layout:
                adv_by_code[ord(c)] = int(round(ratio * EM))
                xs = [s[-2] for cn in contours for s in cn] or [0]
                ys = [s[-1] for cn in contours for s in cn] or [0]
                bounds_by_code[ord(c)] = [min(xs), max(xs), min(ys), max(ys)]
        old_codes = list(f.codes)
        all_codes = sorted(shape_by_code)
        if len(all_codes) > 65535:
            raise SystemExit('font %d: too many glyphs' % fid)
        f.codes = all_codes
        f.shapes = [shape_by_code[c] for c in all_codes]
        if f.has_layout:
            f.advances = [adv_by_code[c] for c in all_codes]
            f.bounds = [bounds_by_code[c] for c in all_codes]
        swf.tags[font_tag[fid]][1] = f.serialize()
        if z is not None:
            z.records = [(zone_by_code or {}).get(c, EMPTY_ZONE) for c in all_codes]
            swf.tags[zi][1] = z.serialize()
        index_of = {c: i for i, c in enumerate(all_codes)}
        remap = [index_of[c] for c in old_codes]
        reordered = any(i != j for i, j in enumerate(remap))
        if reordered:
            for cid, t in texts.items():
                touched = False
                for rec, i, rfid, h in iter_glyph_refs(t):
                    if rfid == fid:
                        gi, adv = rec['glyphs'][i]
                        rec['glyphs'][i] = (remap[gi], adv)
                        touched = True
                if touched:
                    swf.tags[text_tag[cid]][1] = t.serialize()
        rep.info('  font %d: +%d 字 (計 %d 字)%s' % (fid, len(missing), len(all_codes), '、並べ替えあり' if reordered else ''))

    def ratio_of(fid, c):
        if (fid, c) in new_ratio:
            return new_ratio[(fid, c)]
        o = observed.get((fid, c))
        if o:
            o = sorted(o)
            return o[len(o) // 2]
        if gsrc.has(c):
            return gsrc.glyph(c)[1]
        return 0.5

    bbox_cache = {}

    def glyph_bbox(fid, gi):
        k = (fid, gi)
        if k not in bbox_cache:
            cs, _ = decode_shape(fonts[fid].shapes[gi])
            xs = [s[-2] for c in cs for s in c] + [s[1] for c in cs for s in c if s[0] == 'q']
            ys = [s[-1] for c in cs for s in c] + [s[2] for c in cs for s in c if s[0] == 'q']
            bbox_cache[k] = (min(xs), max(xs), min(ys), max(ys)) if xs else None
        return bbox_cache[k]

    # ---- rebuild translated texts
    for t, fid, tl, row in jobs:
        f = fonts[fid]
        index_of = {c: i for i, c in enumerate(f.codes)}
        lines, _ = analyze_text(t, fonts)
        vlines = [ln for ln in lines if ln['vis_chars']] or lines
        base_h = t.records[0]['height']
        scale = float(row.get('scale') or cfg['default_scale'])
        h = int(round(base_h * scale))
        base = base_color(lines)
        if base is None:
            base = b'\x00\x00\x00\xff' if t.code == 33 else b'\x00\x00\x00'
        align = (row.get('align') or 'left').strip().lower()
        ys = [ln['y'] for ln in lines]
        step = (ys[1] - ys[0]) if len(ys) > 1 else int(round(base_h * 1.36))
        n = len(tl)
        # Always start on the original first line and grow downwards: speech bubbles reveal / clip the
        # text from a fixed top edge, so moving the first line up (vertical centring) cuts it off.
        ys_new = [ys[i] if i < len(ys) else ys[-1] + step * (i - len(ys) + 1) for i in range(n)]
        orig_top = t.bounds[2]  # ink top of the original text (after the text matrix)
        left = min(ln['vis_start'] for ln in vlines)
        right = max(ln['vis_end'] for ln in vlines)
        center = sum((ln['vis_start'] + ln['vis_end']) / 2 for ln in vlines) / len(vlines)
        orig_w = max(ln['vis_end'] - ln['vis_start'] for ln in vlines) or 1
        box = box_of(row, cfg)
        if is_name(row):  # speaker name tag: the tab above the bubble is wider than most English names
            orig_w = max(orig_w, cfg.get('name_chars', 5) * base_h * cfg['default_scale'])
        if box:
            # speech bubble / examine box: the limit is the box width, not the English line's width
            orig_w = max(orig_w, box[0] * base_h * cfg['default_scale'])
            if box[1] and len(tl) > box[1]:
                rep.warn('%s: %d行 (この枠は%d行まで。はみ出し注意)' % (row['key'], len(tl), box[1]))
        xf = parse_matrix(t.matrix_raw)
        records = []
        xs_b, ys_b = [], []
        laid = []
        for li, line in enumerate(tl):
            line = [(ch, col) for ch, col in line if ord(ch) in index_of]
            # unchanged prefix of the original line keeps its original size and spacing
            orig = vlines[li]['vis_chars'] if li < len(vlines) else []
            k = 0
            while k < len(line) and k < len(orig) and line[k][0] == orig[k][0]:
                k += 1
            runs = []  # (chars, color_bytes, height, advances)
            for i, (ch, col) in enumerate(line):
                if i < k:
                    hh, adv = base_h, orig[i][1]
                    cb = color_bytes(col, t.code, base) if col else base
                else:
                    hh, adv = h, int(round(ratio_of(fid, ch) * h))
                    cb = color_bytes(col, t.code, base) if col else base
                if runs and runs[-1][1] == cb and runs[-1][2] == hh and len(runs[-1][0]) < 255:
                    runs[-1][0].append(ch); runs[-1][3].append(adv)
                else:
                    runs.append(([ch], cb, hh, [adv]))
            laid.append((runs, sum(sum(r[3]) for r in runs)))
        # Speech bubbles (and reply buttons) are centred on the text block: the English lines are often
        # left-aligned with each other inside a block centred by hand. Keep the block's centre, so a wider
        # translation grows to both sides instead of running past the bubble's right (left) edge.
        block_w = max((w for _, w in laid), default=0)
        block_mid = (left + right) / 2 if is_bubble(row) and align in ('left', 'right') else None
        for li, (runs, width) in enumerate(laid):
            if block_mid is not None:
                x0 = block_mid - block_w / 2
                x = int(round(x0 if align == 'left' else x0 + block_w - width))
            elif align == 'right':
                x = int(round(right - width))
            elif align == 'center':
                x = int(round(center - width / 2))
            else:
                x = int(round(left))
            if width > orig_w * cfg.get('overflow_warn_ratio', 1.08):
                rep.warn('%s %d行目: 元の最大行幅の %d%% (はみ出し注意)' % (row['key'], li + 1, width * 100 // orig_w))
            y = ys_new[li]
            pen = x
            for ri, (chs, cb, hh, advs) in enumerate(runs):
                records.append({'font': fid, 'color': cb, 'x': x if ri == 0 else None, 'y': y if ri == 0 else None,
                                'height': hh, 'glyphs': [(index_of[ord(c)], a) for c, a in zip(chs, advs)]})
                for c, a in zip(chs, advs):
                    bb = glyph_bbox(fid, index_of[ord(c)])
                    if bb:
                        for gx in (bb[0], bb[1]):
                            for gy in (bb[2], bb[3]):
                                X, Y = xf(pen + gx * hh / EM, y + gy * hh / EM)
                                xs_b.append(X); ys_b.append(Y)
                    pen += a
        # Japanese glyphs are taller than Latin capitals: never let the first line's ink start
        # above the original ink top (it would be clipped by the bubble's top edge)
        if ys_b and min(ys_b) < orig_top:
            dy_unit = (xf(0, 1)[1] - xf(0, 0)[1]) or 1
            shift = int(-(-(orig_top - min(ys_b)) // dy_unit))
            for rec in records:
                if rec['y'] is not None:
                    rec['y'] += shift
            ys_b = [v + shift * dy_unit for v in ys_b]
        if len(tl) > len(vlines) + 1:
            rep.info('  [情報] %s: 行数 %d → %d' % (row['key'], len(vlines), len(tl)))
        if not records:
            records = [{'font': fid, 'color': base, 'x': 0, 'y': ys[0], 'height': h, 'glyphs': []}]
        t.records = records
        if xs_b:
            t.bounds = [int(min(xs_b)) - 20, int(max(xs_b)) + 20, int(min(ys_b)) - 20, int(max(ys_b)) + 20]
        swf.tags[text_tag[t.cid]][1] = t.serialize()
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    swf.save(dst)
    return len(jobs)


def main():
    # the report is Japanese: write UTF-8 when the output goes to a file (install.ps1's log), never fail on it
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace', **({} if stream.isatty() else {'encoding': 'utf-8'}))
    ap = argparse.ArgumentParser()
    ap.add_argument('--game-dir', help='the game folder to read the original files from (default: config.json game_dir). '
                                       'Files installed by install.ps1 are read from their "<name>.orig" backups.')
    ap.add_argument('--csv')
    ap.add_argument('--out')
    ap.add_argument('--files', nargs='*', help='limit to these SWFs (relative to assets/swf-dsk)')
    args = ap.parse_args()
    cfg = load_config(args.game_dir)
    args.csv = args.csv or cfg['csv']
    args.out = args.out or cfg['build_dir']
    if not os.path.exists(os.path.join(cfg['game_dir'], cfg['main_swf'])):
        raise SystemExit('ゲームフォルダが見つかりません: %r（--game-dir か config.json の game_dir を指定してください）'
                         % cfg['game_dir'])

    with open(args.csv, encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    # speaker name tags are recognised by their English text (published tables carry none: read it from the game)
    fill_sources([r for r in rows if r['key'].startswith('talk/')], cfg)
    plan = defaultdict(dict)
    for r in rows:
        if not (r.get('translation') or '').strip():
            continue
        for loc in r['locations'].split():
            rel, cid = loc.rsplit('#', 1)
            plan[rel][int(cid)] = r
    want = None
    if args.files:
        want = set(x.replace('\\', '/') for x in args.files)
        plan = {k: v for k, v in plan.items() if k in want}

    # strings inside the game code (main SWF)
    code_rows = []
    code_csv = cfg.get('code_csv')
    if code_csv and os.path.exists(code_csv):
        with open(code_csv, encoding='utf-8-sig', newline='') as f:
            code_rows = [r for r in csv.DictReader(f) if (r.get('translation') or '').strip()]
    code_chars = set()
    for r in code_rows:
        code_chars.update(HTML_TAG.sub('', r['translation']))
    extra = defaultdict(dict)  # rel -> {font_id: chars}
    if code_chars:
        for rel, fid in cfg.get('dynamic_fonts', []):
            extra[rel][fid] = code_chars
            if want is None or rel in want:
                plan.setdefault(rel, {})
    overrides = defaultdict(dict)  # rel -> {cid: {...}}
    for loc, ov in cfg.get('edittext_overrides', {}).items():
        rel, cid = loc.rsplit('#', 1)
        overrides[rel][int(cid)] = ov
        if want is None or rel in want:
            plan.setdefault(rel, {})

    # text drawn as vector shapes (title buttons, clue tiles, ...)
    main_name = cfg.get('main_swf', 'DetectiveGrimoireDesktopSteam.swf')
    images = defaultdict(dict)  # rel -> {shape id: row}
    image_csv = cfg.get('image_csv')
    if image_csv and os.path.exists(image_csv):
        with open(image_csv, encoding='utf-8-sig', newline='') as f:
            for r in csv.DictReader(f):
                if (r.get('translation') or '').strip():
                    rel, cid = r['key'].rsplit('#', 1)
                    images[rel][cid if cid.startswith('sprite') else int(cid)] = r
    for rel in images:
        if rel != main_name and (want is None or rel in want):
            plan.setdefault(rel, {})
    bitmaps = defaultdict(dict)  # rel -> {bitmap id: row}
    bitmap_csv = cfg.get('bitmap_csv')
    if bitmap_csv and os.path.exists(bitmap_csv):
        with open(bitmap_csv, encoding='utf-8-sig', newline='') as f:
            for r in csv.DictReader(f):
                if (r.get('translation') or '').strip():
                    rel, cid = r['key'].rsplit('#', 1)
                    if '@' in cid:  # one text block of a JPEG bitmap: #<id>@x0,y0,x1,y1
                        bitmaps[rel].setdefault(int(cid.split('@', 1)[0]), []).append(r)
                    else:
                        bitmaps[rel][int(cid)] = r
    for rel in bitmaps:
        if want is None or rel in want:
            plan.setdefault(rel, {})
    shape_ctx = None
    if images:
        shape_ctx = {'gsrc': TTGlyphSource(cfg['shape_font_path'], font_number=cfg.get('shape_font_index', 0)),
                     'weight': cfg.get('shape_weight', 0.0)}

    out_swf = os.path.join(args.out, SWF_SUBDIR)
    main_out = os.path.join(args.out, main_name)
    write_main = bool(code_rows or images.get(main_name)) and want is None
    if want is None:  # full build: start from a clean output folder
        if os.path.isdir(out_swf):
            shutil.rmtree(out_swf)
        if os.path.exists(main_out):
            os.remove(main_out)
    gsrc = TTGlyphSource(cfg['font_path'], font_number=cfg.get('font_index', 0))
    rep = Report()
    translated = sum(1 for r in rows if (r.get('translation') or '').strip())
    rep.info('翻訳済み %d / %d 行' % (translated, len(rows)))
    total = 0
    for rel in sorted(plan):
        src = game_swf(cfg, rel)
        dst = os.path.join(out_swf, rel)
        rep.info('%s' % rel)
        n = patch_file(src, dst, plan[rel], gsrc, cfg, rep, extra.get(rel), overrides.get(rel),
                       images.get(rel), shape_ctx, bitmaps.get(rel))
        total += n
        rep.info('  %d テキスト, %d → %d bytes' % (n, os.path.getsize(src), os.path.getsize(dst)))
    if write_main:
        src = game_swf(cfg, cfg['main_swf'])
        rep.info('%s（ゲーム本体のコード）' % cfg['main_swf'])
        n = patch_main_swf(src, main_out, code_rows, rep, images.get(main_name), shape_ctx)
        rep.info('  %d 個の文字列, %d → %d bytes' % (n, os.path.getsize(src), os.path.getsize(main_out)))
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, 'report.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(rep.lines) + '\n')
    print('\n'.join(l for l in rep.lines if not l.startswith('  [')))
    print('built %d files (+%s), %d texts, %d code strings, %d warnings -> %s'
          % (len(plan), 'main SWF' if write_main else 'no main SWF', total, len(code_rows) if write_main else 0, rep.warnings,
             os.path.join(args.out, 'report.txt')))


if __name__ == '__main__':
    main()
