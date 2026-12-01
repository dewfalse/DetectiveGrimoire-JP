"""Make the publishable repository folder and/or the release package (folder + zip).

Neither contains any file of the game: no SWF / images / sound / video, and the translation tables are written
without the game's English text (texts.csv without 'source', image/bitmap tables without 'english', and
code_strings.csv keyed by a hash of the English string instead of the string itself).

    py tools/make_dist.py --repo ../repo --release ../release      (from the work folder that has publish/)
    py tools/make_dist.py --release release                         (from the repository)
    ... --release release --exe          also build tools/build.py into bin/dgjp-build.exe (PyInstaller), so players
                                         need no Python; needs a Python with PyInstaller, numpy, pillow, fonttools
                                         (default .buildenv/Scripts/python.exe, see docs/DEVELOPMENT.md)

Templates (README, LICENSE, scripts, ...) come from publish/ when it exists (the work folder), else from the
project root (the repository itself).
"""
import argparse, csv, glob, io, os, re, shutil, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, code_key

PUBLISH = os.path.join(ROOT, 'publish')
TEMPLATE_ROOT = PUBLISH if os.path.isdir(PUBLISH) else ROOT
GAME_EXT = {'.swf', '.orig', '.mp4', '.mp3', '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.ttf', '.ttc', '.otf', '.exe',
            '.dll', '.xml', '.acf'}
TABLES = ['texts.csv', 'code_strings.csv', 'image_texts.csv', 'bitmap_texts.csv']
ENGLISH_COLUMNS = {'source', 'english'}
# text that must never appear in a published file (personal paths etc.)
# (written split up so that this file does not match itself)
FORBIDDEN = [re.compile(p, re.I) for p in (r'[A-Z]:[\\/]+' r'Users[\\/]', 'Steam' 'Library', '@' r'gmail\.', 'DG' '-test',
                                            'koh' 'ki')]
# the bundled exe and third-party license files (which name their own authors) must not carry the maintainer's
# user name, e.g. in a build path
FORBIDDEN_BINARY = [re.compile(p.encode(), re.I) for p in ('koh' 'ki',)]
EXE_NAME = 'dgjp-build'
PYI_EXCLUDES = ['scipy', 'tkinter', 'unittest', 'pydoc', 'PIL.AvifImagePlugin', 'PIL._avif', 'ssl', '_ssl', '_hashlib']
LICENSED = ['numpy', 'pillow', 'fonttools', 'pyinstaller']


def read_table(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        rd = csv.DictReader(f)
        return list(rd.fieldnames), list(rd)


def strip_table(name, src):
    """CSV text of a translation table without the game's English."""
    fields, rows = read_table(src)
    if name == 'code_strings.csv':
        for r in rows:
            if r.get('source'):
                r['key'] = code_key(r['source'])
        if 'key' not in fields:
            fields.insert(0, 'key')
    fields = [f for f in fields if f not in ENGLISH_COLUMNS]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction='ignore', lineterminator='\r\n')
    w.writeheader()
    w.writerows(rows)
    return '﻿' + buf.getvalue()


def public_config():
    """config.json for players: no personal game path; fonts as candidates found on any Japanese Windows."""
    with open(os.path.join(ROOT, 'config.json'), encoding='utf-8') as f:
        text = f.read()
    if TEMPLATE_ROOT == ROOT:  # already the public one (repository)
        return text
    import json
    cfg = json.loads(text)
    cfg['game_dir'] = ''
    cfg['font_path'] = [['%WINDIR%/Fonts/BIZ-UDGothicB.ttc', 1],
                        ['%LOCALAPPDATA%/Microsoft/Windows/Fonts/BIZUDPGothic-Bold.ttf', 0],
                        ['%WINDIR%/Fonts/BIZUDPGothic-Bold.ttf', 0],
                        ['fonts/BIZUDPGothic-Bold.ttf', 0]]
    cfg['font_index'] = 0
    cfg['shape_font_path'] = [['%WINDIR%/Fonts/yumindb.ttf', 0], ['%WINDIR%/Fonts/BIZ-UDMinchoM.ttc', 1]]
    cfg['shape_font_index'] = 0
    return json.dumps(cfg, ensure_ascii=False, indent=2) + '\n'


def template(rel):
    return os.path.join(TEMPLATE_ROOT, rel)


def text_of(path):
    with open(path, encoding='utf-8-sig') as f:
        return f.read()


LICENSE_PROBE = r'''
import importlib.metadata as md, json, os, re, sys
res = {'python': [[os.path.join(sys.base_prefix, 'LICENSE.txt'), 'LICENSE.txt']]}
for n in sys.argv[1:]:
    d = md.distribution(n)
    res[n] = [[str(d.locate_file(f)), str(f)] for f in (d.files or [])
              if re.search(r'(^|/)(licen[cs]es?|copying|notice)[^/]*$|/licenses/', str(f), re.I)]
print(json.dumps(res))
'''


def build_exe(python):
    """tools/build.py as a PyInstaller one-folder program -> [(bin/..., bytes)] + [(licenses/..., bytes)]."""
    import json, subprocess, tempfile
    work = tempfile.mkdtemp(prefix='dgjp-pyi-')
    try:
        cmd = [python, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir', '--console', '--name', EXE_NAME,
               '--distpath', os.path.join(work, 'dist'), '--workpath', os.path.join(work, 'work'), '--specpath', work,
               '--paths', os.path.join(ROOT, 'tools'), '--collect-submodules', 'fontTools.ttLib.tables']
        for m in PYI_EXCLUDES:
            cmd += ['--exclude-module', m]
        cmd.append(os.path.join(ROOT, 'tools', 'build.py'))
        r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
        if r.returncode != 0:
            raise SystemExit('PyInstaller failed:\n' + r.stderr[-3000:])
        out = []
        dist = os.path.join(work, 'dist', EXE_NAME)
        for root, _, files in os.walk(dist):
            for fn in files:
                p = os.path.join(root, fn)
                with open(p, 'rb') as f:
                    out.append(('bin/' + os.path.relpath(p, dist).replace(os.sep, '/'), f.read()))
        # license texts of everything bundled into the program
        r = subprocess.run([python, '-c', LICENSE_PROBE] + LICENSED, capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit('license lookup failed:\n' + r.stderr[-2000:])
        for name, paths in json.loads(r.stdout).items():
            for p, rel in paths:
                if os.path.isfile(p):
                    with open(p, 'rb') as f:
                        out.append(('licenses/%s/%s' % (name, rel.replace(os.sep, '/')), f.read()))
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


def plan_files(kind, version, exe_files=None):
    """[(published path, content str|bytes)]. kind: 'repo' or 'release'. exe_files: build_exe() output for the
    release (the Python sources and requirements are then left out: players run bin/dgjp-build.exe)."""
    out = []

    def add_text(dst, text, bom=False, crlf=False, versioned=False):
        text = text.replace('\r\n', '\n')
        if versioned:  # the guide's title line: 'v{VERSION}' in the template, 'v1.2.3' when made from the repository
            first, _, rest = text.partition('\n')
            text = re.sub(r'v(\{VERSION\}|\d+(\.\d+)+)', 'v' + version, first, count=1) + '\n' + rest
        if crlf:
            text = text.replace('\n', '\r\n')
        out.append((dst, (('﻿' if bom else '') + text).encode('utf-8')))

    add_text('install.bat', text_of(template('install.bat')), crlf=True)
    add_text('uninstall.bat', text_of(template('uninstall.bat')), crlf=True)
    for p in sorted(glob.glob(template('scripts/*.ps1'))):
        # Windows PowerShell 5.1 reads scripts without a BOM as the ANSI code page: keep the BOM
        add_text('scripts/' + os.path.basename(p), text_of(p), bom=True, crlf=True)
    add_text('VERSION', version + '\n')
    add_text('config.json', public_config())
    if exe_files:
        out.extend(exe_files)
    else:
        add_text('requirements.txt', text_of(template('requirements.txt')), crlf=True)
        for p in sorted(glob.glob(os.path.join(ROOT, 'tools', '*.py'))):
            add_text('tools/' + os.path.basename(p), text_of(p))
    for name in TABLES:
        out.append(('translation/' + name, strip_table(name, os.path.join(ROOT, 'translation', name)).encode('utf-8')))
    if kind == 'repo':
        for rel in ('README.md', 'INSTALL.txt', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'CHANGELOG.md', '.gitignore',
                    '.gitattributes'):
            add_text(rel, text_of(template(rel)), versioned=(rel == 'INSTALL.txt'))
        for p in sorted(glob.glob(template('docs/*'))):
            add_text('docs/' + os.path.basename(p), text_of(p))
        add_text('translation/glossary.md', text_of(os.path.join(ROOT, 'translation', 'glossary.md')))
        for p in sorted(glob.glob(os.path.join(ROOT, 'translation', 'draft', '*.txt'))):
            add_text('translation/draft/' + os.path.basename(p), text_of(p))
    else:
        add_text('README.txt', text_of(template('INSTALL.txt')), bom=True, crlf=True, versioned=True)
        add_text('LICENSE.txt', text_of(template('LICENSE')), crlf=True)
        add_text('THIRD_PARTY_NOTICES.txt', text_of(template('THIRD_PARTY_NOTICES.md')), bom=True, crlf=True)
        add_text('CHANGELOG.txt', text_of(template('CHANGELOG.md')), bom=True, crlf=True)
    return out


def check(files):
    """Refuse to publish game files, English columns or personal paths."""
    problems = []
    for dst, data in files:
        ext = os.path.splitext(dst)[1].lower()
        if dst.startswith(('bin/', 'licenses/')):  # our program and third-party license texts
            for rx in FORBIDDEN_BINARY:
                if rx.search(data) or rx.search(data.replace(b'\0', b'')):  # also UTF-16 strings
                    problems.append('%s: contains %r' % (dst, rx.pattern))
            continue
        if ext in GAME_EXT:
            problems.append('%s: game-type file' % dst)
        text = data.decode('utf-8', 'replace')
        for rx in FORBIDDEN:
            if rx.search(text):
                problems.append('%s: contains %r' % (dst, rx.pattern))
        if dst.startswith('translation/') and dst.endswith('.csv'):
            header = text.lstrip('﻿').split('\n', 1)[0].strip().split(',')
            bad = ENGLISH_COLUMNS & set(header)
            if bad:
                problems.append('%s: English column %s' % (dst, sorted(bad)))
    if problems:
        raise SystemExit('公開できないものが含まれています:\n  ' + '\n  '.join(problems))


def write_tree(root, files, keep=('.git',)):
    """Make root contain exactly these files (anything else is removed, except .git)."""
    os.makedirs(root, exist_ok=True)
    wanted = {os.path.normpath(os.path.join(root, d)) for d, _ in files}
    for dirpath, dirnames, filenames in os.walk(root, topdown=True):
        dirnames[:] = [d for d in dirnames if not (dirpath == root and d in keep)]
        for fn in filenames:
            p = os.path.normpath(os.path.join(dirpath, fn))
            if p not in wanted:
                os.remove(p)
    for dirpath, dirnames, filenames in sorted(os.walk(root, topdown=False), key=lambda x: -len(x[0])):
        if dirpath != root and not os.listdir(dirpath) and '.git' not in os.path.relpath(dirpath, root).split(os.sep):
            os.rmdir(dirpath)
    for dst, data in files:
        p = os.path.join(root, dst)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', help='repository folder to create / update (its .git is kept)')
    ap.add_argument('--release', help='folder to put the release package folder and zip in')
    ap.add_argument('--exe', nargs='?', const=os.path.join(ROOT, '.buildenv', 'Scripts', 'python.exe'),
                    help='build bin/dgjp-build.exe into the release with this Python (it needs PyInstaller)')
    args = ap.parse_args()
    if not (args.repo or args.release):
        ap.error('--repo and/or --release')
    version = text_of(template('VERSION')).strip()
    if args.repo:
        files = plan_files('repo', version)
        check(files)
        write_tree(os.path.abspath(args.repo), files)
        print('repo: %s (%d files)' % (os.path.abspath(args.repo), len(files)))
    if args.release:
        exe_files = build_exe(args.exe) if args.exe else None
        files = plan_files('release', version, exe_files)
        check(files)
        name = 'DetectiveGrimoire-JP-v%s' % version
        rel_root = os.path.abspath(args.release)
        folder = os.path.join(rel_root, name)
        if os.path.isdir(folder):
            shutil.rmtree(folder)
        write_tree(folder, files)
        zpath = os.path.join(rel_root, name + '.zip')
        with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
            for dst, data in sorted(files):
                z.writestr(name + '/' + dst, data)
        print('release: %s (%d files), %s (%d bytes)' % (folder, len(files), zpath, os.path.getsize(zpath)))


if __name__ == '__main__':
    main()
