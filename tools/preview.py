"""Render texts to a PNG to check layout without launching the game.

Usage:  py tools/preview.py <file#id> [<file#id> ...] [--out preview.png] [--orig] [--build build]
  e.g.  py tools/preview.py talk/burle.swf#94 centralboxes/CentralBoxesAll.swf#9

Reads the built SWF (falls back to the original when the file was not built, or with --orig).
Each panel shows the text on a light background; the red frame is the text's bounds and the
blue frame is the original text's bounds (to spot overflow).
"""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageChops
from swflib import SWF, Font3, Text
from glyphs import decode_shape, EM
from common import load_config, original, SWF_SUBDIR, parse_matrix

SCALE = 1 / 20  # twips -> px


def load(path):
    swf = SWF(path)
    fonts, texts = {}, {}
    for code, data, _ in swf.tags:
        if code == 75:
            f = Font3(data); fonts[f.fid] = f
        elif code in (11, 33):
            t = Text(code, data); texts[t.cid] = t
    return fonts, texts


def flatten(contour, h, ox, oy, xf):
    pts = []
    px = py = 0
    for s in contour:
        if s[0] in ('m', 'l'):
            px, py = s[1], s[2]
            pts.append((px, py))
        else:
            cx, cy, ax, ay = s[1:]
            for k in range(1, 7):
                u = k / 6
                pts.append(((1 - u) ** 2 * px + 2 * (1 - u) * u * cx + u * u * ax,
                            (1 - u) ** 2 * py + 2 * (1 - u) * u * cy + u * u * ay))
            px, py = ax, ay
    return [xf(ox + x * h / EM, oy + y * h / EM) for x, y in pts]


def render(fonts, t, frame_other=None):
    xf = parse_matrix(t.matrix_raw)
    polys = []
    fid = h = None
    x = y = 0
    color = (20, 20, 20)
    for rec in t.records:
        if rec['font'] is not None:
            fid, h = rec['font'], rec['height']
        if rec['x'] is not None:
            x = rec['x']
        if rec['y'] is not None:
            y = rec['y']
        if rec['color'] is not None:
            color = tuple(rec['color'][:3])
        for gi, adv in rec['glyphs']:
            cs, _ = decode_shape(fonts[fid].shapes[gi])
            polys.append((color, [flatten(c, h, x, y, xf) for c in cs]))
            x += adv
    boxes = [t.bounds] + ([frame_other] if frame_other else [])
    xmin = min(b[0] for b in boxes); xmax = max(b[1] for b in boxes)
    ymin = min(b[2] for b in boxes); ymax = max(b[3] for b in boxes)
    W = int((xmax - xmin) * SCALE) + 20
    H = int((ymax - ymin) * SCALE) + 20
    T = lambda a, b: ((a - xmin) * SCALE + 10, (b - ymin) * SCALE + 10)
    img = Image.new('RGB', (W, H), (150, 150, 140))
    for col, contours in polys:
        mask = Image.new('1', (W, H), 0)
        for c in contours:
            m = Image.new('1', (W, H), 0)
            if len(c) >= 3:
                ImageDraw.Draw(m).polygon([T(a, b) for a, b in c], fill=1)
            mask = ImageChops.logical_xor(mask, m)
        img.paste(col, mask=mask)
    d = ImageDraw.Draw(img)
    if frame_other:
        d.rectangle([*T(frame_other[0], frame_other[2]), *T(frame_other[1], frame_other[3])], outline=(60, 90, 220))
    d.rectangle([*T(t.bounds[0], t.bounds[2]), *T(t.bounds[1], t.bounds[3])], outline=(220, 60, 60))
    return img


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument('locs', nargs='+')
    ap.add_argument('--out', default=os.path.join(cfg['build_dir'], 'preview.png'))
    ap.add_argument('--build', default=cfg['build_dir'])
    ap.add_argument('--orig', action='store_true')
    args = ap.parse_args()
    panels = []
    cache = {}
    for loc in args.locs:
        rel, cid = loc.rsplit('#', 1)
        cid = int(cid)
        orig_path = original(os.path.join(cfg['game_dir'], SWF_SUBDIR, rel))
        built_path = os.path.join(args.build, SWF_SUBDIR, rel)
        path = orig_path if args.orig or not os.path.exists(built_path) else built_path
        for p in (orig_path, path):
            if p not in cache:
                cache[p] = load(p)
        fonts, texts = cache[path]
        ofonts, otexts = cache[orig_path]
        panels.append(render(fonts, texts[cid], None if path == orig_path else otexts[cid].bounds))
    W = max(p.width for p in panels)
    H = sum(p.height + 8 for p in panels)
    out = Image.new('RGB', (W, H), (255, 255, 255))
    yy = 0
    for p in panels:
        out.paste(p, (0, yy)); yy += p.height + 8
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    out.save(args.out)
    print('saved', args.out)


if __name__ == '__main__':
    main()
