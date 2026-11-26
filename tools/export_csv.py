"""Export every static text (DefineText) of the game's SWFs to a translation CSV.

Usage:  py tools/export_csv.py [--out translation/texts.csv] [--force]

The CSV is UTF-8 with BOM (opens correctly in Excel). One row per unique source text;
identical texts in several places share one row (see `locations`).
If the output file already exists, existing translations are carried over by `key`
(or by identical source text) so re-exporting never loses work.
"""
import argparse, csv, glob, os, sys
from collections import Counter, OrderedDict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swflib import SWF, Font3, Text
from common import load_config, original, SWF_SUBDIR, category, file_order, analyze_text, detect_align, lines_to_markup

COLUMNS = ['key', 'context', 'source', 'translation', 'status', 'align', 'scale', 'max_chars_per_line',
           'source_lines', 'note', 'locations']


def collect(game_dir, default_scale, own_rows=()):
    """own_rows: locations that already have a row of their own in the existing CSV (split off a shared row,
    e.g. the same English said by two different speakers) — they are not merged into the shared row again."""
    root = os.path.join(game_dir, SWF_SUBDIR)
    files = sorted((os.path.relpath(p, root).replace('\\', '/') for p in glob.glob(root + '/**/*.swf', recursive=True)),
                   key=file_order)
    rows = OrderedDict()
    for rel in files:
        swf = SWF(original(os.path.join(root, rel)))
        fonts, items = {}, []
        for code, data, _ in swf.tags:
            if code == 75:
                f = Font3(data); fonts[f.fid] = f
            elif code in (11, 33):
                items.append(Text(code, data))
        analyzed = []
        for t in items:
            lines, flags = analyze_text(t, fonts)
            src = lines_to_markup(lines)
            if not any(c.isalpha() for c in src):
                continue  # digits, symbols, empty
            analyzed.append((t, lines, flags, src, detect_align(lines)))
        dominant = Counter(a for *_, a in analyzed if a in ('left', 'center', 'right'))
        dom = dominant.most_common(1)[0][0] if dominant else 'left'
        for t, lines, flags, src, align in sorted(analyzed, key=lambda x: x[0].cid):
            notes = []
            if align is None:
                align = dom
                notes.append('1行のため配置は推定')
            elif align == 'left?':
                align = 'left'
                notes.append('行頭がそろっていない')
            if flags['mixed_fonts']:
                notes.append('書体混在(訳では基本書体に統一)')
            if flags['mixed_heights']:
                notes.append('文字サイズ混在(訳では基本サイズに統一)')
            vis = src.replace('\n', '')
            if len([c for c in vis if c.isalpha()]) <= 1:
                notes.append('1文字(パズル/演出用の可能性、通常は訳さない)')
            widths = [ln['vis_end'] - ln['vis_start'] for ln in lines if ln['vis_chars']]
            h = max(ln['height'] or 0 for ln in lines) or 600
            max_chars = int(max(widths) / (h * default_scale)) if widths else 0
            loc = '%s#%d' % (rel, t.cid)
            dkey = (src, align)
            if dkey in rows and loc in own_rows:
                dkey = (src, align, loc)
            if dkey in rows:
                rows[dkey]['locations'].append(loc)
                continue
            rows[dkey] = {
                'key': loc, 'context': category(rel), 'source': src, 'translation': '', 'status': '',
                'align': align, 'scale': '', 'max_chars_per_line': max_chars,
                'source_lines': len([ln for ln in lines if ln['vis_chars']]),
                'note': ' / '.join(notes), 'locations': [loc],
            }
    return list(rows.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--game-dir', help='the game folder (default: config.json game_dir)')
    ap.add_argument('--out')
    ap.add_argument('--with-source', action='store_true',
                    help='write the English column even if the existing table has none (do not publish such a file)')
    args = ap.parse_args()
    cfg = load_config(args.game_dir)
    args.out = args.out or cfg['csv']
    old_by_key, old_by_src = {}, {}
    columns = list(COLUMNS)
    if os.path.exists(args.out):
        with open(args.out, encoding='utf-8-sig', newline='') as f:
            rd = csv.DictReader(f)
            if 'source' not in rd.fieldnames and not args.with_source:
                columns.remove('source')  # published table: keep it free of the game's English text
            for r in rd:
                old_by_key[r['key']] = r
                if r.get('translation') and r.get('source'):
                    old_by_src.setdefault(r['source'], r)
    rows = collect(cfg['game_dir'], cfg['default_scale'], own_rows=set(old_by_key))
    carried = 0
    for r in rows:
        old = old_by_key.get(r['key']) or old_by_src.get(r['source'])
        if old:
            for k in ('translation', 'status', 'align', 'scale'):
                if old.get(k):
                    r[k] = old[k]
            if old.get('translation'):
                carried += 1

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            r = dict(r)
            r['locations'] = ' '.join(r['locations'])
            w.writerow(r)
    nloc = sum(len(r['locations']) for r in rows)
    words = sum(len(r['source'].split()) for r in rows)
    print('wrote %s: %d rows (%d text locations, ~%d words), %d translations carried over'
          % (args.out, len(rows), nloc, words, carried))
    for ctx, n in Counter(r['context'] for r in rows).most_common():
        print('  %-22s %d' % (ctx, n))


if __name__ == '__main__':
    main()
