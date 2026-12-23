#!/usr/bin/env python3
"""gbawiki NDS build in melonDS (DS mode, the SD card on an emulated flashcart
through DLDI). Usage:
  tests/nds/test_nds.py nds/gbawiki.nds EDITION_DIR [workdir]
EDITION_DIR holds an edition's files (NAME-000.dat, .art, .blk, .idx, .inf),
which go in /gbawiki/ on the card. MELONDS=path to melonDS.
melonDS's flashcart driver runs on the ARM9; most real ones run on the ARM7:
test a build with EXTRA_DEFS=-DCARD_ON_ARM7 as well.
Checks:
1. The search on the bottom screen, the top one dark.
2. An article opens (its sections), a section opens in the reader, 256 wide.
3. L+R sleeps (both screens dark); START held 1 s wakes it, the same page.
4. The lid closed: both screens dark; opened: the same page again.
5. Hold X 1 s: the top screen, saved in /gbawiki/SCREEN.NDS and after a
   restart; hold X again: the bottom.
   A Mac's ._NAME.inf is ignored; a broken fact file leads to the list.
6. The files on the card are the GBA ones (nothing new is written but the
   screen choice and the GBA app's own files).
"""
import sys
from pathlib import Path
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent))
import melon  # noqa: E402

FAILS = []


def check(name, ok, info=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  ({info})' if info else ''))
    if not ok:
        FAILS.append(name)


def screens(png):
    im = Image.open(png).convert('RGB')
    return im.crop((0, 0, 256, 192)), im.crop((0, 192, 256, 384))


def lum(im, box=None):
    if box:
        im = im.crop(box)
    px = list(im.get_flattened_data())
    return sum(sum(p) for p in px) / (3 * im.size[0] * im.size[1])


def same(a, b):
    return list(a.get_flattened_data()) == list(b.get_flattened_data())


def text_right(im):
    """The rightmost column with dark text pixels (below the title row)."""
    w, h = im.size
    for x in range(w - 1, -1, -1):
        if any(sum(im.getpixel((x, y))) < 200 for y in range(20, h)):
            return x
    return -1


def main():
    rom = Path(sys.argv[1]).resolve()
    ed = Path(sys.argv[2]).resolve()
    work = Path(sys.argv[3] if len(sys.argv) > 3 else '/tmp/gbawiki-nds-test').resolve()
    work.mkdir(parents=True, exist_ok=True)
    files = {'/gbawiki/' + f.name: f.read_bytes() for f in ed.iterdir() if f.is_file()}
    name = next(ed.glob('*.inf')).stem
    files[f'/gbawiki/._{name}.inf'] = b'\0\5\x16\7' + b'\0' * 508      # (a Mac's own file: not a fact file)
    mb = max(64, (sum(len(v) for v in files.values()) >> 20) + 64)
    img = work / 'card.img'
    melon.make_card(img, files, mb=mb)
    out = work / 'a'
    # (the lid shot waits past melonDS's "Lid closed" note on the top screen)
    s = ['wait 6000', 'shot search', 'hold START+A 300', 'wait 2500', 'shot article', 'tap A', 'wait 2000',
         'shot reader', 'hold L+R 300', 'wait 1500', 'shot sleep', 'hold START 1400', 'wait 1000', 'shot wake',
         'tap LID', 'wait 5000', 'shot lid', 'tap LID', 'wait 5000', 'shot open', 'hold X 1400', 'wait 1500',
         'shot top']
    melon.run(rom, img, s, out)
    t, b = screens(out / 'search.png')
    check('the search on the bottom screen, top dark', lum(b) > 150 and lum(t) < 20, f'{lum(t):.0f}/{lum(b):.0f}')
    _, b1 = screens(out / 'article.png')
    _, b2 = screens(out / 'reader.png')
    check('an article opens (its sections)', lum(b1) > 150 and not same(b1, screens(out / 'search.png')[1]))
    check('a section in the reader, laid out 256 wide', lum(b2) > 150 and text_right(b2) > 240,
          f'text to x={text_right(b2)}')
    t, b = screens(out / 'sleep.png')
    check('L+R: sleep, both screens dark', lum(b) < 5 and lum(t) < 5, f'{lum(t):.0f}/{lum(b):.0f}')
    _, b = screens(out / 'wake.png')
    check('START held 1 s: awake, the same page', same(b, b2))
    t, b = screens(out / 'lid.png')
    check('lid closed: both screens dark', lum(b) < 5 and lum(t) < 5, f'{lum(t):.0f}/{lum(b):.0f}')
    _, b = screens(out / 'open.png')
    check('lid opened: the same page', same(b, b2))
    t, b = screens(out / 'top.png')
    check('hold X 1 s: the top screen, bottom dark', lum(t) > 150 and lum(b) < 5, f'{lum(t):.0f}/{lum(b):.0f}')
    check('the top screen: the same page', same(t, b2))
    saved = melon.read_card(img, '/gbawiki/SCREEN.NDS')
    check('the top screen saved in /gbawiki/SCREEN.NDS', saved == b'top\n', repr(saved))

    out = work / 'b'
    melon.run(rom, img, ['wait 6000', 'shot boot', 'hold X 1400', 'wait 1500', 'shot bottom'], out)
    t, b = screens(out / 'boot.png')
    check('restart: the top screen again', lum(t) > 150 and lum(b) < 5, f'{lum(t):.0f}/{lum(b):.0f}')
    t, b = screens(out / 'bottom.png')
    check('hold X again: the bottom screen', lum(b) > 150 and lum(t) < 5, f'{lum(t):.0f}/{lum(b):.0f}')
    saved = melon.read_card(img, '/gbawiki/SCREEN.NDS')
    check('the bottom screen saved', saved == b'bottom\n', repr(saved))
    names = set(melon.list_card(img, '/gbawiki'))
    new = sorted({n.rstrip('/').split('/')[-1] for n in names} - {k.split('/')[-1] for k in files})
    check('the edition files untouched', all(melon.read_card(img, k) == v for k, v in files.items() if len(v) < 4 << 20))
    print('     files the app wrote:', ', '.join(new))

    # a broken fact file chosen before: not the end, the list comes and the good one opens and is saved
    files['/gbawiki/aaa.inf'] = b'\0' * 512
    files['/gbawiki/GBAWIKI.SYS'] = b'aaa\0\0\0\0'
    melon.make_card(img, files, mb=mb)
    out = work / 'c'
    melon.run(rom, img, ['wait 6000', 'shot broken', 'tap A', 'wait 1500', 'shot list', 'tap DOWN', 'wait 500', 'tap A',
                         'wait 3000', 'shot search'], out)
    check('a broken fact file: a list to choose from, the good one opens',
          same(screens(out / 'search.png')[1], screens(work / 'a' / 'search.png')[1]))
    saved = melon.read_card(img, '/gbawiki/GBAWIKI.SYS')
    check('the good one is saved', saved.startswith(name.encode() + b'\0'), repr(saved))

    print(f'{len(FAILS)} failed' if FAILS else 'all passed')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
