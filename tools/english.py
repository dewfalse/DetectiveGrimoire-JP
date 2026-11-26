"""Reference files with the game's English text next to the translations, read from YOUR copy of the game.

The published translation tables carry no English (the game's text is not redistributed). For translating, this
writes (never publish these files; translation/local/ is git-ignored):
    translation/local/texts_en.csv          key, source (English), translation, status, locations
    translation/local/code_strings_en.csv   key, source (English), translation

Usage:
    py tools/english.py [--game-dir DIR]
    py tools/english.py --code-key "English string"     -> the key of a game-code string for code_strings.csv
"""
import argparse, csv, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config, fill_sources, game_swf, code_key, ROOT
from swflib import SWF
from abcpool import ABC


def write(path, fields, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--game-dir')
    ap.add_argument('--code-key', help='print the code_strings.csv key of this English string and exit')
    args = ap.parse_args()
    if args.code_key is not None:
        print(code_key(args.code_key))
        return
    cfg = load_config(args.game_dir)
    out = os.path.join(ROOT, 'translation', 'local')

    with open(cfg['csv'], encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    fill_sources(rows, cfg)
    write(os.path.join(out, 'texts_en.csv'), ['key', 'source', 'translation', 'status', 'locations'], rows)

    with open(cfg['code_csv'], encoding='utf-8-sig', newline='') as f:
        code_rows = list(csv.DictReader(f))
    english = {}
    for code, data, _ in SWF(game_swf(cfg, cfg['main_swf'])).tags:
        if code == 82:
            for s in ABC(data).strings[1:]:
                english[code_key(s)] = s
    for r in code_rows:
        r['source'] = r.get('source') or english.get(r.get('key', ''), '')
        r['key'] = r.get('key') or code_key(r['source'])
    write(os.path.join(out, 'code_strings_en.csv'), ['key', 'source', 'translation', 'status', 'note'], code_rows)
    print('wrote %s (texts_en.csv: %d rows, code_strings_en.csv: %d rows) - do not publish these files'
          % (out, len(rows), len(code_rows)))


if __name__ == '__main__':
    main()
