# halimj, 2026. GPL-3.0-or-later.
"""Helpers of gbawiki's emulator tests (after gbatime's tests/common.py):
building the ROM and the mGBA runner per cart model, making SD card images,
running the ROM with a key script, reading screenshots."""
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

R = Path(__file__).resolve().parent.parent
GBASD = R / 'gbasd'
CARD_PY = GBASD / 'tests' / 'large_cards' / 'card.py'
sys.path.insert(0, str(R / 'app'))

MODELS = {   # name: (runner, environment)
    'supercard': ('supercard', {'SDHC': '1'}),
    'omega': ('omega', {}),
    'omega-blue': ('omega', {'EZFO_BLUE': '1'}),   # Omega DE B: game at PSRAM page 0x0400
    'everdrive': ('everdrive', {'SDHC': '1'}),
    'everdrive-pro': ('everdrive-pro', {}),
}
RUNNER_DEFS = {'supercard': [], 'omega': ['-DEZFO_MODEL'], 'everdrive': ['-DEDGBA_MODEL'], 'everdrive-pro': ['-DEDGBA_MODEL', '-DEDGBA_PRO_MODEL']}

# stats.h screens
SCR = dict(LIST=1, CHOICE=7, MESSAGE=10, SEARCH=40, ARTICLE=41, READER=42, EDITION=43, MENU=44, ABOUT=45, BOOKMARKS=46, CONFIRM=47, CONTROLS=48, HISTORY=49)
FPS = 16777216 / 280896      # refreshes a second


def run(cmd, **kw):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f'{" ".join(map(str, cmd))} failed ({r.returncode}):\n{r.stdout[-3000:]}{r.stderr[-3000:]}')
    return r.stdout


def build_app(defines=(), out='gbawiki_test'):
    import build
    rom, layout = build.build(defines, out, quiet=True)
    return rom, layout


def build_runners(work):
    exes = {}
    for name, defs in RUNNER_DEFS.items():
        exe = Path(work) / f'app-runner-{name}'
        run(['cc', '-O2', *defs, R / 'tests' / 'emu' / 'app_runner.c', '-lmgba', '-o', exe])
        exes[name] = exe
    return exes


def make_card(img, work, editions=(), fs='exfat', extra=None, resume=False):
    """A sparse exFAT (64 GiB) or FAT32 (32 GiB) card: editions: [(folder made by
    tools/build_wiki.py, name)] copied into /gbawiki; extra: {card path: bytes}.
    resume: False (the tests' default) starts one fact file with Settings > Resume last article Off
    (its GBAWIKI.SYS), so each run starts on the search; t_resume tests it On."""
    if not resume and len(editions) == 1:
        extra = dict(extra or {})
        extra.setdefault('/gbawiki/GBAWIKI.SYS', editions[0][1].encode() + b'\0\0\1')
    tree = Path(work) / ('tree-' + hashlib.md5(str(img).encode()).hexdigest()[:8])
    if tree.exists():
        shutil.rmtree(tree)
    tree.mkdir(parents=True)
    allf = []
    for d, name in editions:
        (tree / 'gbawiki').mkdir(exist_ok=True)
        for f in sorted(Path(d).glob(name + '*')):
            if f.name == name + '.inf' or f.name.startswith(name + '.') or f.name.startswith(name + '-'):
                shutil.copy(f, tree / 'gbawiki' / f.name)
                allf.append(f)
    for path, data in (extra or {}).items():
        q = tree / path.strip('/')
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_bytes(data)
    env = dict(os.environ, LARGE_CARDS_BUILD=str(Path(work) / 'card-build'))
    size = '64G' if fs == 'exfat' else '32G'
    tail = max(64 << 20, (sum(Path(f).stat().st_size for f in allf) * 3 + (16 << 20)) & ~((1 << 20) - 1))
    run([sys.executable, CARD_PY, 'make', img, '--size', size, '--fs', fs, '--tree', f'{tree}:/', '--end',
         '--tail', str(tail)], env=env)
    shutil.rmtree(tree)
    return img


def card_read(img, path, work):
    """A file from the card image (gbaSD's card.py), or None."""
    out = Path(work) / ('read-' + hashlib.md5((str(img) + path).encode()).hexdigest()[:8])
    env = dict(os.environ, LARGE_CARDS_BUILD=str(Path(work) / 'card-build'))
    r = subprocess.run([sys.executable, str(CARD_PY), 'tool', str(img), 'get', path, str(out)], capture_output=True, text=True, env=env)
    if r.returncode or not out.exists():
        return None
    b = out.read_bytes()
    out.unlink()
    return b


def run_app(runners, model, rom, img, keys, stop='events', extra_env=None, max_frames=400000, shots=None):
    runner, env0 = MODELS[model]
    env = dict(os.environ, SD_IMAGE=str(img), SD_ALLOW_INDEX_WRITES='1', KEYS=keys, STOP=stop, **env0, **(extra_env or {}))
    if shots:
        Path(shots).mkdir(parents=True, exist_ok=True)
        env.update(SHOTS=str(shots))
    r = subprocess.run([str(runners[runner]), str(rom), str(max_frames)], capture_output=True, text=True, env=env)
    try:
        d = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        raise RuntimeError(f'runner {model} exit {r.returncode}: {r.stdout[-2000:]} {r.stderr[-2000:]}')
    d['model_name'] = model
    d['runner_exit'] = r.returncode
    return d


def read_shot(path):
    """(width, height, rgb bytes) of a runner's .ppm screenshot."""
    b = Path(path).read_bytes()
    parts = b.split(b'\n', 3)
    w, h = map(int, parts[1].split())
    return w, h, parts[3]


def fnv(b, h=2166136261):
    for x in b:
        h = ((h ^ x) * 16777619) & 0xFFFFFFFF
    return h


