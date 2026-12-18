#!/usr/bin/env python3
"""gbawiki 3DS build (.3dsx) in Azahar. Usage:
  tests/3ds/test_3ds.py 3ds/gbawiki.3dsx EDITION_DIR [workdir]
EDITION_DIR holds an edition's files (they go in /gbawiki/ on the SD card,
linked, not copied). AZAHAR=path to Azahar; AZAHAR_CONFIG=an Azahar .config
folder with the default keyboard map. Azahar has no lid.
Checks:
1. The search on the bottom screen (320 wide), the top one dark.
2. An article opens (its sections), a section opens in the reader, 320 wide.
3. L+R sleeps (both screens dark); START held 1 s wakes it, the same page.
4. Hold X 1 s: the top screen; the section laid out again 400 wide; saved in
   /gbawiki/SCREEN.3DS and after a restart.
5. "Large" at first (the picture drawn 1.5 / 1.33 times bigger over the
   whole screen); hold Y 1 s: "Normal", smaller text, saved too.
6. Hold X again: the bottom screen.
"""
import os
import shutil
import sys
from pathlib import Path
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent))
import azahar  # noqa: E402

FAILS = []


def check(name, ok, info=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  ({info})' if info else ''))
    if not ok:
        FAILS.append(name)


def screens(png):
    """(top 400x240, bottom 320x240)"""
    im = Image.open(png).convert('RGB')
    return im.crop((0, 0, 400, 240)), im.crop((40, 240, 360, 480))


def lum(im):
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


def first_line(im):
    """The first text row's pixels (the line at the top of the page)."""
    return im.crop((0, 20, 120, 36))


def title_height(im):
    """where the title bar's grey line is (its height)"""
    w = im.size[0]
    for y in range(4, 60):
        grey = sum(1 for x in range(w) if 150 < sum(im.getpixel((x, y))) < 650)
        if grey > 0.8 * w:
            return y
    return 0


def main():
    app = Path(sys.argv[1]).resolve()
    ed = Path(sys.argv[2]).resolve()
    work = Path(sys.argv[3] if len(sys.argv) > 3 else '/tmp/gbawiki-3ds-test').resolve()
    work.mkdir(parents=True, exist_ok=True)
    home = work / 'home'
    conf = os.environ.get('AZAHAR_CONFIG')
    if conf and not (home / '.config').exists():
        shutil.copytree(conf, home / '.config')
    sd = azahar.make_sd(home, {})
    (sd / 'gbawiki').mkdir()
    for f in ed.iterdir():
        if f.is_file():
            (sd / 'gbawiki' / f.name).symlink_to(f)

    out = work / 'a'
    s = ['wait 7000', 'shot search', 'hold START+A 300', 'wait 2500', 'shot article', 'tap A', 'wait 2000',
         'shot reader', 'hold L+R 300', 'wait 1500', 'shot sleep', 'hold START 1400', 'wait 1500', 'shot wake',
         'hold X 1400', 'wait 2000', 'shot top']
    azahar.run(app, home, s, out)
    t, b = screens(out / 'search.png')
    check('the search on the bottom screen, top dark', lum(b) > 150 and lum(t) < 5, f'{lum(t):.0f}/{lum(b):.0f}')
    _, b1 = screens(out / 'article.png')
    _, b2 = screens(out / 'reader.png')
    check('an article opens (its sections)', lum(b1) > 150 and not same(b1, screens(out / 'search.png')[1]))
    check('a section in the reader, laid out 320 wide', lum(b2) > 150 and text_right(b2) > 300,
          f'text to x={text_right(b2)}')
    t, b = screens(out / 'sleep.png')
    check('L+R: sleep, both screens dark', lum(b) < 5 and lum(t) < 5, f'{lum(t):.0f}/{lum(b):.0f}')
    _, b = screens(out / 'wake.png')
    check('START held 1 s: awake, the same page', same(b, b2))
    t, b = screens(out / 'top.png')
    check('hold X 1 s: the top screen, bottom dark', lum(t) > 150 and lum(b) < 5, f'{lum(t):.0f}/{lum(b):.0f}')
    check('the top screen: the section laid out 400 wide', text_right(t) > 380, f'text to x={text_right(t)}')
    saved = (sd / 'gbawiki/SCREEN.3DS')
    saved = saved.read_bytes() if saved.exists() else None
    check('the top screen saved in /gbawiki/SCREEN.3DS (Large)', saved == b'top\nlarge\n', repr(saved))

    out = work / 'b'
    azahar.run(app, home, ['wait 7000', 'shot boot', 'hold Y 1400', 'wait 2000', 'shot normal', 'hold X 1400', 'wait 2000',
                           'shot bottom'], out)
    t, b = screens(out / 'boot.png')
    check('restart: the top screen again, 400 wide', lum(t) > 150 and lum(b) < 5 and t.size[0] == 400,
          f'{lum(t):.0f}/{lum(b):.0f}')
    tn, _ = screens(out / 'normal.png')
    big, small = title_height(t), title_height(tn)
    check('hold Y 1 s: Normal, the title bar 1.5 times lower', 1.3 < big / max(small, 1) < 1.7, f'{big} / {small} px')
    t, b = screens(out / 'bottom.png')
    check('hold X again: the bottom screen', lum(b) > 150 and lum(t) < 5, f'{lum(t):.0f}/{lum(b):.0f}')
    saved = (sd / 'gbawiki/SCREEN.3DS').read_bytes()
    check('the bottom screen and Normal saved', saved == b'bottom\nnormal\n', repr(saved))

    print(f'{len(FAILS)} failed' if FAILS else 'all passed')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
