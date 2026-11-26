"""Find vector shapes that look like text (wide, single solid colour, many small sub-paths)
and render them to contact sheets for visual review.

Usage: py tools/find_text_shapes.py <out_dir> [swf-relative-path ...]
"""
import glob, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swflib import SWF
from shapes import Library, Shape, raster, bounds_of
from common import load_config, original, SWF_SUBDIR


def candidates(lib):
    out = []
    for cid, (code, data) in lib.shapes.items():
        try:
            s = Shape(code, data)
        except Exception:
            continue
        moves = 0
        last = None
        for e in s.edges:
            if last is None or (e[4], e[5]) != last:
                moves += 1
            last = (e[6], e[7])
        fills = {(e[0], e[1]) for e in s.edges if e[1]} | {(e[0], e[2]) for e in s.edges if e[2]}
        kinds = set()
        for g, f in fills:
            fl = s.groups[g][0]
            if 0 < f <= len(fl):
                kinds.add(fl[f - 1][0])
        w = s.bounds[1] - s.bounds[0]
        h = s.bounds[3] - s.bounds[2]
        if h <= 0 or w <= 0:
            continue
        colors = set()
        for g, f in fills:
            fl = s.groups[g][0]
            if 0 < f <= len(fl):
                colors.add(fl[f - 1][1])
        one_colour = len(colors) == 1
        if moves >= 4 and (len(fills) <= 2 or one_colour) and kinds <= {'solid'} and w / h >= float(os.environ.get("MINASPECT", "1.8")) and 150 <= h <= 4000:
            out.append(cid)
    return out


def main():
    cfg = load_config()
    out_dir = sys.argv[1]
    os.makedirs(out_dir, exist_ok=True)
    root = os.path.join(cfg['game_dir'], SWF_SUBDIR)
    rels = sys.argv[2:] or sorted(os.path.relpath(p, root).replace('\\', '/') for p in glob.glob(root + '/**/*.swf', recursive=True))
    from PIL import Image, ImageDraw
    for rel in rels:
        main = cfg.get('main_swf', 'DetectiveGrimoireDesktopSteam.swf')
        path = os.path.join(cfg['game_dir'], main) if rel.endswith(main) else os.path.join(root, rel)
        lib = Library(SWF(original(path)))
        ids = sorted(candidates(lib))
        if not ids:
            continue
        panels = []
        for cid in ids:
            L = lib.layers(cid)
            b = bounds_of(L)
            scale = min(300 / max(1, b[1] - b[0]), 60 / max(1, b[3] - b[2]))
            img = raster(L, b, scale, bg=(60, 60, 70))
            lab = Image.new('RGB', (img.width + 46, max(img.height, 16)), (255, 255, 255))
            lab.paste(img, (46, 0))
            ImageDraw.Draw(lab).text((2, 2), str(cid), fill=(200, 0, 0))
            panels.append(lab)
        cols = 3
        W = max(p.width for p in panels); H = max(p.height for p in panels)
        sheet = Image.new('RGB', (cols * (W + 6), ((len(panels) + cols - 1) // cols) * (H + 6)), 'white')
        for i, p in enumerate(panels):
            sheet.paste(p, ((i % cols) * (W + 6), (i // cols) * (H + 6)))
        name = rel.replace('/', '_').replace('.swf', '.png')
        sheet.save(os.path.join(out_dir, name))
        print(rel, len(ids), 'candidates ->', name)


if __name__ == '__main__':
    main()
