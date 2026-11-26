"""Helpers for writing draft translations.

  py tools/draft.py dump <path-prefix> [--all]   list rows to translate (compact, one per line)
  py tools/draft.py merge [--dry]                merge translation/draft/*.txt into texts.csv
  py tools/draft.py wrap <width> <text>          test the Japanese line wrapper

Draft file format (translation/draft/*.txt, UTF-8):
  <alias>#<id><TAB><translation>[<TAB><scale>]
  - optional third field: a text-size scale (e.g. 0.75), or "auto" = shrink until the widest
    line fits the original width (use with explicit \\n breaks for tiny boxes)
  - alias is a short file name (cb = CentralBoxesAll, burle = talk/burle.swf, ... see `dump` output)
  - a literal \\n in the translation forces line breaks (then no automatic wrapping is done)
  - otherwise the text is wrapped automatically to the row's max_chars_per_line,
    with Japanese line-breaking rules (kinsoku) and balanced line lengths
  - the translation {keep} deliberately leaves the row in English (status 原文のまま)
  - lines starting with // are comments
Merging only fills rows whose translation is empty or whose status is still 下訳 (draft);
rows edited by a person (any other status) are never overwritten.
"""
import csv, glob, os, re, sys, unicodedata
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config, ROOT, COLOR_RE, original, fill_sources

DRAFT_STATUS = '下訳'
# speaker name tags sit in a small tab above the bubble, not in the bubble itself
NAME_LABELS = {'Grimoire', 'Burle', 'Echo', 'Harper', 'Sally', 'Folder', 'VanDePeer', 'Weybridge', 'Little Girl',
               'Officer James'}


def is_name(row):
    """Speaker name tag of a dialogue file (English may be split over lines, e.g. 'Officer\\nJames')."""
    rel = row['key'].rsplit('#', 1)[0]
    return rel.startswith('talk/') and ' '.join(row['source'].split()) in NAME_LABELS


def is_bubble(row):
    """Dialogue lines are centred in a wide speech bubble: they may use the bubble's width."""
    rel = row['key'].rsplit('#', 1)[0]
    return rel.startswith('talk/') and not rel.endswith('TalkingTreeGraphic.swf') and not is_name(row)


_CHOICES = {}


def choice_keys(cfg):
    """Keys ('talk/x.swf#id') of texts shown on a reply-choice button (DefineButton2) in the dialogue files.
    Read from the game's own talk/*.swf (the button structure is the same before and after patching)."""
    gd = cfg.get('game_dir', '')
    if gd not in _CHOICES:
        from swflib import SWF
        from shapes import Library
        keys = set()
        for p in glob.glob(os.path.join(gd, 'assets', 'swf-dsk', 'talk', '*.swf')):
            rel = 'talk/' + os.path.basename(p)
            tags = SWF(original(p)).tags
            texts = {int.from_bytes(bytes(d[:2]), 'little') for c, d, _ in tags if c in (11, 33)}
            for c, d, _ in tags:
                if c == 34:
                    for pl in Library._button_up(bytes(d)).values():
                        if pl['char'] in texts:
                            keys.add('%s#%d' % (rel, pl['char']))
        _CHOICES[gd] = keys
    return _CHOICES[gd]


def is_choice(row, cfg):
    """The text (or a copy of it) is a reply choice: its button has room for the English line count only."""
    locs = set((row.get('locations') or '').split()) | {row['key']}
    return bool(locs & choice_keys(cfg))


def box_of(row, cfg):
    """(chars per line, max lines or 0) of the box the text is shown in, when the box is wider than the
    English lines (speech bubbles, the examine-text box); None = use the English line width."""
    if is_bubble(row):
        # a reply choice is also said in the bubble afterwards (same text), but its button is only as tall
        # as the English lines: the text grows downwards from the first line and would leave the button
        max_lines = int(row.get('source_lines') or 1) if is_choice(row, cfg) else 0
        return float(cfg.get('bubble_chars', 0)), max_lines
    rel = row['key'].rsplit('#', 1)[0]
    for b in cfg.get('text_boxes', []):
        if rel.startswith(b['prefix']):
            return float(b['chars']), int(b.get('max_lines', 0))
    if cfg.get('keep_line_count', True) and not is_name(row):
        # everything else (clue / profile pages, menus, minigames): paragraphs are stacked under each other or
        # sit in a fixed frame, so a translation must not take more lines than the English
        return 0.0, int(row.get('source_lines') or 1)
    return None


def alias_of(rel):
    d, f = rel.split('/', 1)
    base = f[:-4]
    if d == 'centralboxes':
        return 'cb'
    if d == 'talk':
        return 'tree' if base == 'TalkingTreeGraphic' else base.lower()
    if d == 'menus':
        return base.replace('Graphic', '').lower()
    if d == 'minds':
        return 'minds'
    if d == 'minigames':
        return 'mg_' + base.replace('MinigameGraphic', '').lower()
    if d == 'chalgames':
        return 'chal_' + base.lower()
    if d == 'sideInfo':
        return 'side'
    return base.lower()


# ------------------------------------------------------------------ wrapping
NO_BREAK_KANJI_AFTER_KANA = set('物者方')
# common word boundaries inside long hiragana runs (used only when the normal break points are not enough)
BREAK_BEFORE = {'わけ', 'ない', 'こと', 'もの', 'よう', 'ため', 'とき', 'ところ'[:2], 'だろ', 'でしょ'[:2], 'かも',
                'けど', 'から', 'ので', 'のに', 'じゃ', 'くれ', 'もら', 'しま', 'みた'}
BREAK_AFTER = {'たり', 'して', 'って', 'から', 'けど', 'ので', 'のに', 'のか', 'ても', 'では', 'には', 'とは',
               'でも', 'なら', 'たら', 'まま', 'だけ', 'しか', 'ほど', 'より', 'まで'}
NO_START = set('、。，．,.！？!?…‥ー〜～っゃゅょぁぃぅぇぉゎッャュョァィゥェォヮヵヶ」』）)】〕・：:；;”’')
NO_END = set('「『（(【〔“‘')
AFTER_PUNCT = set('、。，．！？!?…‥」』）)】〕・')


def cw(ch):
    return 1.0 if unicodedata.east_asian_width(ch) in ('F', 'W', 'A') else 0.55


def is_hira(c):
    return 'ぁ' <= c <= 'ゟ'


def is_latin(c):
    return c.isascii() and (c.isalnum() or c in "'-&.")


def is_kata(c):
    return 'ァ' <= c <= 'ヺ'


def is_kanji(c):
    return '一' <= c <= '鿿' or c in '々〆'


def opportunities(cs, loose=False, particles=False):
    """Indices j (1..n-1) where a line may start.
    particles=True also allows breaks after particles inside long hiragana runs (を, and は/が/に/も/へ
    right after a kanji/katakana word or after こと/もの/ため/とき)."""
    res = []
    for j in range(1, len(cs)):
        a, b = cs[j - 1], cs[j]
        if b in NO_START or a in NO_END:
            continue
        if is_hira(a) and b in NO_BREAK_KANJI_AFTER_KANA:  # 生き|物, 働き|者, やり|方 are one word
            continue
        if loose:
            if not (is_latin(a) and is_latin(b)):
                res.append(j)
            continue
        if particles and is_hira(a) and is_hira(b):
            prev = cs[j - 2] if j >= 2 else ''
            prev2 = ''.join(cs[max(0, j - 3):j - 1])
            before2 = ''.join(cs[j:j + 2])
            after2 = ''.join(cs[max(0, j - 2):j])
            if (a == 'を' or (a in 'はがにもへ' and prev and (is_kanji(prev) or is_kata(prev) or prev == 'ー'
                                                        or prev2 in ('こと', 'もの', 'ため', 'とき')))
                    or before2 in BREAK_BEFORE or after2 in BREAK_AFTER):
                res.append(j)
                continue
        if (a in AFTER_PUNCT or a == ' ' or b == ' ' or b in NO_END
                or (is_hira(a) and not is_hira(b))
                or (is_kata(a) and is_kanji(b)) or (is_kanji(a) and is_kata(b))
                or (is_latin(a) != is_latin(b))):
            res.append(j)
    return res


def text_width(s):
    return sum(cw(c) for c in COLOR_RE.sub('', s))


def fit(text, W, default, src_lines, bubble=False, max_lines=0, box_steps=False):
    """Decide line breaks and text scale for a draft translation.
    Returns (text_with_newlines, scale_string or '').
    Prefers: as is -> wrap at natural break points -> shrink a short line -> wrap at natural
    break points with slightly smaller text -> (last resort) break anywhere.
    bubble=True (speech bubbles): wrapping is preferred over shrinking, since the bubble has room for lines.
    max_lines: the box shows at most this many lines (0 = no limit); smaller text is used to stay within it."""
    def shrink_to(widest):
        s = max(0.5, default * (W + 0.5) / widest) if widest else default
        return '' if s >= default else '%.2f' % s

    if W <= 0:
        return text, ''
    if '\n' in text:
        if text_width(text.replace('\n', '')) <= W + 0.5:  # fits on one line after all
            return text.replace('\n', ''), ''
        return text, shrink_to(max(text_width(l) for l in text.split('\n')))
    width = text_width(text)
    if width <= W + 0.5:
        return text, ''
    plain = list(COLOR_RE.sub('', text))
    opps = opportunities(plain)
    opps_p = opportunities(plain, particles=True)
    shrink_one = default * (W + 0.5) / width
    # short one-liners (names, labels, short replies): shrink rather than break
    if not bubble and (src_lines <= 1 or W <= 4) and shrink_one >= 0.62:
        return text, '%.2f' % shrink_one
    # wrap at natural break points (then also after particles), allowing slightly smaller text
    if not max_lines:
        ks = (1.0, 1.12, 1.25, 1.4)
    elif box_steps:
        ks = (1.0, 1.08, 1.16, 1.25, 1.35, 1.5)
    else:
        ks = (1.0, 1.12, 1.25, 1.4, 1.6)
    for k in ks:
        found = [c for c in (best_breaks(plain, W * k, opps), best_breaks(plain, W * k, opps_p))
                 if c is not None and (not max_lines or len(c) < max_lines)]
        if max_lines and not found:
            # spread evenly over up to max_lines lines; take it if every line fits this width
            for L in range(2, max_lines + 1):
                for o in (opps, opps_p):
                    c = balanced_breaks(plain, o, L)
                    if c is not None and max(text_width(l) for l in apply_cuts(text, c).split('\n')) <= W * k + 0.5:
                        found.append(c)
                if found:
                    break
        if found:
            cuts = min(found, key=len)  # particle breaks only when they save a line
            return apply_cuts(text, cuts), ('' if k == 1.0 else '%.2f' % max(0.55, default / k))
    # tiny boxes: keep the original number of lines, break naturally, shrink (may overflow a little)
    top = max(1, src_lines) if not max_lines else max_lines
    for L in range(top, 0, -1):
        cuts = balanced_breaks(plain, opps, L) if L > 1 else []
        if cuts is not None:
            lines = apply_cuts(text, cuts)
            return lines, shrink_to(max(text_width(l) for l in lines.split('\n')))
    return text, shrink_to(width)


SYMBOLS = set('…‥―ー-—–・、。，．,.！？!?「」『』（）()〜～ ')


def seg_width(cs, i, j):
    """Width of a line; infinite for a line made only of punctuation (never leave '…' alone)."""
    while i < j and cs[i] == ' ':
        i += 1
    while j > i and cs[j - 1] == ' ':
        j -= 1
    if (i > 0 or j < len(cs)) and all(c in SYMBOLS for c in cs[i:j]):  # also catches empty lines
        return float('inf')
    return sum(cw(c) for c in cs[i:j])


def balanced_breaks(cs, opps, L):
    """Break into exactly L lines at the given opportunities, minimising the widest line."""
    n = len(cs)
    pts = [0] + opps + [n]
    best = {(0, 0): (0, None)}
    for k in range(1, len(pts)):
        for m in range(k):
            w = seg_width(cs, pts[m], pts[k])
            for l in range(L):
                if (m, l) in best:
                    v = max(best[(m, l)][0], w)
                    if (k, l + 1) not in best or v < best[(k, l + 1)][0]:
                        best[(k, l + 1)] = (v, m)
    if (len(pts) - 1, L) not in best or best[(len(pts) - 1, L)][0] == float('inf'):
        return None
    k, l, cuts = len(pts) - 1, L, []
    while k:
        m = best[(k, l)][1]
        cuts.append(pts[k])
        k, l = m, l - 1
    return sorted(cuts)[:-1]


def apply_cuts(text, cuts):
    """Insert newlines into marked-up text at plain-character positions."""
    out, k, cutset = '', 0, set(cuts)
    pos = 0
    for m in list(COLOR_RE.finditer(text)) + [None]:
        end = m.start() if m else len(text)
        for ch in text[pos:end]:
            if k in cutset:
                out = out.rstrip(' ') + '\n'
                if ch == ' ':
                    k += 1
                    continue
            out += ch
            k += 1
        if m:
            out += m.group(0)
            pos = m.end()
    return out


def best_breaks(cs, W, opps):
    n = len(cs)
    pts = [0] + opps + [n]
    idx = {p: k for k, p in enumerate(pts)}
    INF = (10 ** 9, 10 ** 9)
    # dp[k] = (lines, max_width) best for prefix ending at pts[k]; minimise lines, then max width
    dp = [INF] * len(pts)
    prev = [None] * len(pts)
    dp[0] = (0, 0)
    for k in range(1, len(pts)):
        for m in range(k):
            if dp[m] == INF:
                continue
            w = seg_width(cs, pts[m], pts[k])
            if w > W + 1e-9:
                continue
            cand = (dp[m][0] + 1, max(dp[m][1], w))
            if cand < dp[k]:
                dp[k], prev[k] = cand, m
    if dp[-1] == INF:
        return None
    # second pass: with the minimal number of lines, minimise the widest line (balance)
    L = dp[-1][0]
    best = {(0, 0): (0, None)}
    for k in range(1, len(pts)):
        for m in range(k):
            w = seg_width(cs, pts[m], pts[k])
            if w > W + 1e-9:
                continue
            for l in range(L):
                if (m, l) in best:
                    v = max(best[(m, l)][0], w)
                    if (k, l + 1) not in best or v < best[(k, l + 1)][0]:
                        best[(k, l + 1)] = (v, m)
    k, l = len(pts) - 1, L
    cuts = []
    while k:
        m = best[(k, l)][1]
        cuts.append(pts[k])
        k, l = m, l - 1
    return sorted(cuts)[:-1]


def wrap_plain(text, W):
    cs = list(text)
    if W <= 0 or sum(cw(c) for c in cs) <= W:
        return [text]
    for loose in (False, True):
        cuts = best_breaks(cs, W, opportunities(cs, loose))
        if cuts is not None:
            break
    else:
        cuts = best_breaks(cs, W, list(range(1, len(cs)))) or []
    out, i = [], 0
    for j in cuts + [len(cs)]:
        out.append(''.join(cs[i:j]).strip(' '))
        i = j
    return out


def wrap(text, W):
    """Wrap text that may contain [c=..] markup; returns text with '\\n'."""
    if '\n' in text:
        return text
    plain_chars, tags_before = [], []
    pos, pending = 0, ''
    for m in COLOR_RE.finditer(text):
        for ch in text[pos:m.start()]:
            plain_chars.append(ch); tags_before.append(pending); pending = ''
        pending += m.group(0)
        pos = m.end()
    for ch in text[pos:]:
        plain_chars.append(ch); tags_before.append(pending); pending = ''
    lines = wrap_plain(''.join(plain_chars), W)
    # re-insert tags: walk the original char sequence and the wrapped lines together
    out, k = [], 0
    for li, line in enumerate(lines):
        s = ''
        # skip spaces removed at the break
        while k < len(plain_chars) and plain_chars[k] == ' ' and (not line or line[0] != ' '):
            s += tags_before[k]; k += 1
        for ch in line:
            while plain_chars[k] != ch:  # spaces stripped at line end
                s += tags_before[k]; k += 1
            s += tags_before[k] + ch
            k += 1
        out.append(s)
    out[-1] += ''.join(tags_before[k:]) + pending
    return '\n'.join(out)


# ------------------------------------------------------------------ csv io
def read_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        r = csv.DictReader(f)
        return r.fieldnames, list(r)


def write_csv(path, fields, rows):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')  # e.g. 'source' filled from the game
        w.writeheader(); w.writerows(rows)
    os.replace(tmp, path)


def cmd_dump(prefix, show_all):
    cfg = load_config()
    _, rows = read_csv(cfg['csv'])
    fill_sources([r for r in rows if r['key'].startswith(prefix)], cfg)
    n = 0
    for r in rows:
        rel = r['key'].rsplit('#', 1)[0]
        if not rel.startswith(prefix):
            continue
        if not show_all and (r['translation'] or '1文字' in r['note']):
            continue
        al = alias_of(rel) + '#' + r['key'].rsplit('#', 1)[1]
        src = r['source'].replace('\n', ' ')
        src = re.sub(' +', ' ', src)
        print('%s\tW%s\t%s' % (al, r['max_chars_per_line'], src))
        n += 1
    print('// %d rows' % n)


def cmd_merge(dry):
    cfg = load_config()
    fields, rows = read_csv(cfg['csv'])
    fill_sources(rows, cfg)  # published tables carry no English; line fitting needs it
    if 'status' not in fields:
        fields.insert(fields.index('translation') + 1, 'status')
    by_loc = {}
    for r in rows:
        for loc in r['locations'].split():
            rel, cid = loc.rsplit('#', 1)
            by_loc['%s#%s' % (alias_of(rel), cid)] = r
    applied = skipped = unknown = 0
    seen = set()
    for path in sorted(glob.glob(os.path.join(ROOT, 'translation', 'draft', '*.txt'))):
        for ln, line in enumerate(open(path, encoding='utf-8-sig'), 1):
            line = line.rstrip('\n').rstrip('\r')
            if not line.strip() or line.startswith('//'):
                continue
            if '\t' not in line:
                print('%s:%d: no TAB: %s' % (os.path.basename(path), ln, line[:40])); unknown += 1
                continue
            parts = line.split('\t')
            k, text = parts[0].strip(), parts[1]
            scale = parts[2].strip() if len(parts) > 2 else ''
            r = by_loc.get(k)
            if r is None:
                print('%s:%d: unknown key %s' % (os.path.basename(path), ln, k)); unknown += 1
                continue
            if id(r) in seen:
                continue
            seen.add(id(r))
            if r['translation'] and r.get('status', '') != DRAFT_STATUS:
                skipped += 1
                continue
            text = text.strip().replace('\\n', '\n')
            if text == '{keep}':  # deliberately left in English
                r['translation'], r['scale'], r['status'] = '', '', '原文のまま'
                applied += 1
                continue
            W = int(r['max_chars_per_line'] or 0)
            box = box_of(r, cfg)
            if box:
                W = max(W, int(box[0]))
            default = cfg['default_scale']
            src_lines = int(r.get('source_lines') or 1)
            if is_name(r) and (not scale or scale == 'auto'):
                # name tags: one centred line in the tab above the bubble, shrunk to the tab's width
                text = text.replace('\n', '')
                W = max(W, float(cfg.get('name_chars', 5)))
                r['translation'], r['align'] = text, 'center'
                s = default * (W + 0.5) / max(text_width(text), 1)
                r['scale'] = '' if s >= default else '%.2f' % s
                r['status'] = DRAFT_STATUS
                applied += 1
                continue
            if scale and scale != 'auto':
                W = W * default / float(scale)
                plain = list(COLOR_RE.sub('', text))
                cuts = None
                if '\n' not in text and text_width(text) > W + 0.5:
                    cuts = best_breaks(plain, W, opportunities(plain))
                r['translation'] = apply_cuts(text, cuts) if cuts else text
            else:  # automatic (also for "auto"): fit by wrapping and/or shrinking
                r['translation'], scale = fit(text, W, default, src_lines, bubble=is_bubble(r),
                                              max_lines=box[1] if box else 0, box_steps=bool(box and box[0]))
            r['scale'] = scale
            r['status'] = DRAFT_STATUS
            applied += 1
    print('merged %d rows, skipped %d human-edited rows, %d problems' % (applied, skipped, unknown))
    if not dry:
        write_csv(cfg['csv'], fields, rows)


if __name__ == '__main__':
    if sys.argv[1] == 'dump':
        cmd_dump(sys.argv[2], '--all' in sys.argv)
    elif sys.argv[1] == 'merge':
        cmd_merge('--dry' in sys.argv)
    elif sys.argv[1] == 'wrap':
        print(wrap(sys.argv[3], float(sys.argv[2])))
