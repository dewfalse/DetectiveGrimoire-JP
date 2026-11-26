"""Shared helpers: config, file categories, static-text line analysis, color markup."""
import json, os, re, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swflib import BitReader

if getattr(sys, 'frozen', False):
    # built as an exe (PyInstaller, bin\dgjp-build.exe): the mod folder is the parent of bin\
    ROOT = os.environ.get('DGJP_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SWF_SUBDIR = os.path.join('assets', 'swf-dsk')


FONT_KEYS = (('font_path', 'font_index'), ('shape_font_path', 'shape_font_index'), ('photo_font_path', 'photo_font_index'))


def _expand(p):
    p = os.path.expandvars(os.path.expanduser(p))
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def _pick_font(value, index):
    """A font setting is a path or a list of candidates ([path, index] or path); the first existing file wins."""
    cands = value if isinstance(value, list) else [[value, index]]
    tried = []
    for c in cands:
        path, idx = (c[0], c[1]) if isinstance(c, (list, tuple)) else (c, index)
        p = _expand(path)
        tried.append(p)
        if os.path.exists(p):
            return p, idx or 0
    raise SystemExit('フォントが見つかりません: %s' % ', '.join(tried))


def load_config(game_dir=None):
    """config.json with paths made absolute. Fonts may be lists of candidates (see _pick_font);
    %WINDIR% etc. are expanded. game_dir (e.g. from --game-dir) overrides the file."""
    with open(os.path.join(ROOT, 'config.json'), encoding='utf-8') as f:
        cfg = json.load(f)
    for k in ('csv', 'build_dir', 'backup_dir', 'code_csv', 'image_csv', 'bitmap_csv'):
        if k in cfg and not os.path.isabs(cfg[k]):
            cfg[k] = os.path.join(ROOT, cfg[k])
    if game_dir:
        cfg['game_dir'] = game_dir
    cfg['game_dir'] = os.path.expandvars(cfg.get('game_dir') or '')
    for pk, ik in FONT_KEYS:
        if pk in cfg:
            cfg[pk], cfg[ik] = _pick_font(cfg[pk], cfg.get(ik, 0))
    return cfg


def original(path):
    """The unmodified game file: install.ps1 keeps it beside the installed one as '<name>.orig'."""
    return path + '.orig' if os.path.exists(path + '.orig') else path


def game_swf(cfg, rel):
    """Path of the original SWF 'rel' (relative to assets/swf-dsk, or the main SWF name) in the game folder."""
    rel = rel.replace('\\', '/')
    if rel == cfg.get('main_swf'):
        return original(os.path.join(cfg['game_dir'], rel))
    return original(os.path.join(cfg['game_dir'], SWF_SUBDIR, rel))


def fill_sources(rows, cfg):
    """Published translation tables carry no English (the game's text is not redistributed). Rows without a
    'source' get it from the player's own game files, read the same way export_csv.py does."""
    need = defaultdict(set)
    for r in rows:
        if not (r.get('source') or '').strip():
            rel, cid = r['key'].rsplit('#', 1)
            need[rel].add(int(cid))
    if not need:
        return rows
    if not os.path.exists(os.path.join(cfg.get('game_dir') or '', cfg.get('main_swf', ''))):
        raise SystemExit('英語の原文をゲームから読み取るため、ゲームのフォルダを config.json の game_dir '
                         '（または --game-dir）で指定してください。')
    from swflib import SWF, Font3, Text
    found = {}
    for rel, cids in need.items():
        path = game_swf(cfg, rel)
        if not os.path.exists(path):
            continue
        fonts, texts = {}, []
        for code, data, _ in SWF(path).tags:
            if code == 75:
                f = Font3(data); fonts[f.fid] = f
            elif code in (11, 33):
                t = Text(code, data)
                if t.cid in cids:
                    texts.append(t)
        for t in texts:
            lines, _ = analyze_text(t, fonts)
            found['%s#%d' % (rel, t.cid)] = lines_to_markup(lines)
    for r in rows:
        if not (r.get('source') or '').strip():
            r['source'] = found.get(r['key'], '')
    return rows


# ---------------------------------------------------------------- categories
TALK_NAMES = {
    'burle': 'Burle', 'echo': 'Echo', 'folder': 'Folder', 'grimoire': 'Grimoire', 'harper': 'Harper',
    'james': 'James', 'littleGirl': 'Little Girl', 'sally': 'Sally', 'vanDePeer': 'Van De Peer',
    'weybridge': 'Weybridge', 'TalkingTreeGraphic': '話題ツリー',
}
MENU_NAMES = {
    'AreaNotesGraphic': 'エリアメモ', 'ClueGraphic': '手がかり', 'DialogueBoxGraphic': 'ダイアログ',
    'HeadphonesGraphic': '起動時の注意', 'MainMenuGraphic': 'メインメニュー', 'MapGraphic': 'マップ',
    'OptionsGraphic': 'オプション', 'ProfileGraphic': '人物ファイル', 'ProfileSelectGraphic': '人物選択',
    'TitleScreenGraphic': 'タイトル/クレジット',
}
ORDER = ['menus/HeadphonesGraphic', 'menus/TitleScreenGraphic', 'menus/MainMenuGraphic', 'menus/OptionsGraphic',
         'centralboxes/', 'talk/', 'minds/', 'chalgames/', 'menus/', 'minigames/', 'sideInfo/']


def category(rel):
    rel = rel.replace('\\', '/')
    d, f = rel.split('/', 1)
    base = f[:-4]
    if d == 'talk':
        return '会話: ' + TALK_NAMES.get(base, base)
    if d == 'centralboxes':
        return '調べる'
    if d == 'menus':
        return MENU_NAMES.get(base, base)
    if d == 'minds':
        return '推理(Minds)'
    if d == 'minigames':
        return 'ミニゲーム'
    if d == 'chalgames':
        return 'チャレンジ: ' + base
    if d == 'sideInfo':
        return 'サイド情報'
    return d


def file_order(rel):
    rel = rel.replace('\\', '/')
    for i, p in enumerate(ORDER):
        if rel.startswith(p):
            return (i, rel)
    return (len(ORDER), rel)


# ---------------------------------------------------------------- matrix
def parse_matrix(raw):
    r = BitReader(raw, 0)
    sx = sy = 1.0
    r0 = r1 = 0.0
    if r.ub(1):
        n = r.ub(5); sx = r.sb(n) / 65536; sy = r.sb(n) / 65536
    if r.ub(1):
        n = r.ub(5); r0 = r.sb(n) / 65536; r1 = r.sb(n) / 65536
    n = r.ub(5)
    tx, ty = r.sb(n), r.sb(n)
    return lambda x, y: (x * sx + y * r1 + tx, x * r0 + y * sy + ty)


# ---------------------------------------------------------------- line analysis
def analyze_text(t, fonts):
    """Split a DefineText into visual lines.
    Each line: dict(y, start, end, vis_start, vis_end, chars=[(ch, adv, color_bytes)], font, height).
    Also returns style flags (mixed fonts / heights)."""
    lines = []
    x = 0
    y = None
    font = color = height = None
    fonts_used, heights_used = set(), set()
    for rec in t.records:
        if rec['font'] is not None:
            font, height = rec['font'], rec['height']
            fonts_used.add(font); heights_used.add(height)
        if rec['color'] is not None:
            color = rec['color']
        if rec['x'] is not None:
            x = rec['x']
        newline = rec['y'] is not None and rec['y'] != y
        if rec['y'] is not None:
            y = rec['y']
        if newline or not lines:
            lines.append({'y': y, 'start': x, 'end': x, 'chars': [], 'font': font, 'height': height})
        codes = fonts[font].codes
        for gi, adv in rec['glyphs']:
            lines[-1]['chars'].append((chr(codes[gi]) if gi < len(codes) else '�', adv, color))
            x += adv
        lines[-1]['end'] = x
    for ln in lines:
        cs = ln['chars']
        i, j = 0, len(cs)
        while i < j and cs[i][0].isspace():
            i += 1
        while j > i and cs[j - 1][0].isspace():
            j -= 1
        ln['vis_start'] = ln['start'] + sum(c[1] for c in cs[:i])
        ln['vis_end'] = ln['vis_start'] + sum(c[1] for c in cs[i:j])
        ln['vis_chars'] = cs[i:j]
    lines = [ln for ln in lines]  # keep empty lines (they still take vertical space)
    return lines, {'mixed_fonts': len(fonts_used) > 1, 'mixed_heights': len(heights_used) > 1}


def detect_align(lines):
    """Return 'left' / 'center' / 'right', or None when undecidable (single line)."""
    ls = [ln for ln in lines if ln['vis_chars']]
    if len(ls) < 2:
        return None
    h = max(ln['height'] or 0 for ln in ls) or 600
    tol = max(40, h * 0.15)
    starts = [ln['vis_start'] for ln in ls]
    ends = [ln['vis_end'] for ln in ls]
    centers = [(a + b) / 2 for a, b in zip(starts, ends)]
    if max(starts) - min(starts) <= tol:
        return 'left'
    if max(centers) - min(centers) <= tol:
        return 'center'
    if max(ends) - min(ends) <= tol:
        return 'right'
    return 'left?'


# ---------------------------------------------------------------- markup
COLOR_RE = re.compile(r'\[c=([0-9a-fA-F]{6}|[0-9a-fA-F]{8})\]|\[/c\]')


def base_color(lines):
    """The text's main color = the color used by the most visible characters (first one on ties)."""
    count, first = {}, {}
    for ln in lines:
        for i, (ch, adv, col) in enumerate(ln['chars']):
            if col is None or ch.isspace():
                continue
            k = bytes(col)
            count[k] = count.get(k, 0) + 1
            first.setdefault(k, len(first))
    if not count:
        for ln in lines:
            for ch, adv, col in ln['chars']:
                if col is not None:
                    return bytes(col)
        return None
    return max(count, key=lambda k: (count[k], -first[k]))


def lines_to_markup(lines):
    """Visible text with newlines; color runs different from the base color become [c=RRGGBB]...[/c]."""
    base = base_color(lines)
    out = []
    for ln in lines:
        s = ''
        open_ = False
        for ch, adv, col in ln['vis_chars']:
            want = col is not None and base is not None and col[:3] != base[:3]
            if want and (not open_ or open_ != col[:3]):
                if open_:
                    s += '[/c]'
                s += '[c=%s]' % col[:3].hex()
                open_ = col[:3]
            elif not want and open_:
                s += '[/c]'
                open_ = False
            s += ch
        if open_:
            s += '[/c]'
        out.append(s)
    return '\n'.join(out)


def parse_markup(text):
    """Return lines: [[(char, color_hex_or_None), ...], ...]. Accepts real newlines or a literal '\\n'."""
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\\n', '\n')
    lines = [[]]
    color = None
    pos = 0
    for m in COLOR_RE.finditer(text):
        for ch in text[pos:m.start()]:
            if ch == '\n':
                lines.append([])
            else:
                lines[-1].append((ch, color))
        color = m.group(1).lower() if m.group(1) else None
        pos = m.end()
    for ch in text[pos:]:
        if ch == '\n':
            lines.append([])
        else:
            lines[-1].append((ch, color))
    return lines


def plain(text):
    return COLOR_RE.sub('', text)


def code_key(s):
    """Key of a string in the game code (code_strings.csv): a hash, so the published table holds no English."""
    import hashlib
    return 'sha1:' + hashlib.sha1(s.encode('utf-8')).hexdigest()[:16]
