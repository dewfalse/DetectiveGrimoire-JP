"""Self-test: fill every row with dummy Japanese, build into a scratch folder, then decode every
patched SWF and check that (a) translated texts read back exactly and (b) all other texts are unchanged.

Usage:  py tools/selftest.py [--out build_selftest]
"""
import argparse, csv, glob, os, random, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swflib import SWF, Font3, Text
from glyphs import TTGlyphSource
from common import load_config, original, SWF_SUBDIR, ROOT, analyze_text, plain, parse_markup, COLOR_RE

KANA = 'あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをんがぎぐげござじずぜぞだでどばびぶべぼぱぴぷぺぽゃゅょっアイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワヲンガギグゲゴザジズゼゾダヂヅデドバビブベボパピプペポャュョッー'
PUNCT = '。、…！？「」（）・'
LATIN_EXTRA = 'QZXKqzxk'  # likely missing from some subset fonts -> forces code-table reordering


def fake_rows(rows, cfg):
    g = TTGlyphSource(cfg['font_path'], font_number=cfg.get('font_index', 0))
    kanji = [chr(c) for c in sorted(g.cmap) if 0x4E00 <= c <= 0x9FFF]
    kanji = kanji[::max(1, len(kanji) // 1800)][:1800]
    rnd = random.Random(1234)
    pool = list(KANA) * 3 + kanji
    out = []
    for r in rows:
        r = dict(r)
        if '1文字' in r['note']:
            out.append(r); continue
        lines = []
        for sl in r['source'].split('\n'):
            n = max(1, round(len(plain(sl)) * 0.55))
            s = ''.join(rnd.choice(pool) for _ in range(n - 1)) + rnd.choice(PUNCT)
            if rnd.random() < 0.03:
                s = rnd.choice(LATIN_EXTRA) + s
            m = COLOR_RE.search(sl)
            if m and m.group(1):
                cut = len(s) // 2
                s = s[:cut] + '[c=%s]' % m.group(1) + s[cut:] + '[/c]'
            lines.append(s)
        r['translation'] = '\n'.join(lines)
        out.append(r)
    return out


def decode_all(path):
    swf = SWF(path)
    fonts, res = {}, {}
    for code, data, _ in swf.tags:
        if code == 75:
            f = Font3(data); fonts[f.fid] = f
        elif code in (11, 33):
            t = Text(code, data)
            lines, _ = analyze_text(t, fonts)
            res[t.cid] = [''.join(c[0] for c in ln['chars']) for ln in lines]
    return res


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(ROOT, 'build_selftest'))
    args = ap.parse_args()
    with open(cfg['csv'], encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    fake = fake_rows(rows, cfg)
    test_csv = os.path.join(args.out, 'selftest.csv')
    os.makedirs(args.out, exist_ok=True)
    with open(test_csv, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(fake)
    subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build.py'), '--csv', test_csv, '--out', args.out], check=True)

    expected = {}
    for r in fake:
        if r['translation'].strip():
            want = [''.join(ch for ch, _ in ln) for ln in parse_markup(r['translation'])]
            for loc in r['locations'].split():
                expected[loc] = want
    bad = checked = unchanged = 0
    for p in glob.glob(os.path.join(args.out, SWF_SUBDIR, '**', '*.swf'), recursive=True):
        rel = os.path.relpath(p, os.path.join(args.out, SWF_SUBDIR)).replace('\\', '/')
        new = decode_all(p)
        old = decode_all(original(os.path.join(cfg['game_dir'], SWF_SUBDIR, rel)))
        for cid in old:
            loc = '%s#%d' % (rel, cid)
            if loc in expected:
                checked += 1
                if new[cid] != expected[loc]:
                    bad += 1
                    if bad <= 10:
                        print('MISMATCH', loc, new[cid], expected[loc])
            else:
                unchanged += 1
                if new[cid] != old[cid]:
                    bad += 1
                    if bad <= 10:
                        print('CHANGED (should be untouched)', loc, old[cid], new[cid])
    print('selftest: %d translated texts checked, %d untouched texts checked, %d problems' % (checked, unchanged, bad))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
