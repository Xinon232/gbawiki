#!/usr/bin/env python3
# halimj, 2026. GPL-3.0-or-later.
"""The manual's screenshots (docs/screens/NAME.png, 480x320) from the emulator, with an edition built by
tools/build_wiki.py (Simple English) and a second, small one for the fact file choice.

  python3 tools/manual_screens.py EDITION_DIR NAME SECOND_DIR:SECOND_NAME WORK"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tests'))
import test_app as T, common  # noqa: E402
from PIL import Image  # noqa: E402

edition, name, second, work = Path(sys.argv[1]), sys.argv[2], sys.argv[3].rsplit(':', 1), Path(sys.argv[4])
out = Path(__file__).resolve().parent.parent / 'docs' / 'screens'
out.mkdir(parents=True, exist_ok=True)
c = T.Ctx(work, edition, name)
SC, SET = T.SCR, T.SETTINGS
img = common.make_card(work / 'card.img', work, editions=[(edition, name)])


def shot(fname, k, card=None):
    d = work / ('sh-' + fname)
    d.mkdir(exist_ok=True)
    for f in d.glob('*.ppm'):
        f.unlink()
    c.run(T.keys(*k, '+30:SHOT', '+5:'), shots=d, img=card or img)
    f = sorted(d.glob('*.ppm'))[-1]
    Image.open(f).convert('RGB').resize((480, 320), Image.NEAREST).save(out / f'{fname}.png')


sat = c.aid('Saturn')
t, links, secs = c.wiki.record(sat)
facts = next(i for i, s in enumerate(secs) if s[0] == 1)
for q in ('tokyo', 'moon', 'abba'):                    # (the history and bookmarks have something in them)
    c.run(T.keys('+60:', T.open_article(q), '+20:START', f'w{SC["MESSAGE"]}:', '+20:A', '+20:'), img=img)
shot('01-start', ['+60:'])
shot('02-search', ['+60:'] + T.type_keys('saturn') + ['+20:'])
shot('03-sections', ['+60:', T.open_article('saturn'), '+20:'])
shot('04-reader', ['+60:', T.open_article('saturn'), '+10:A', f'w{SC["READER"]}:', '+20:'])
shot('05-link', ['+60:', T.open_article('saturn'), '+10:A', f'w{SC["READER"]}:', '+20:R', '+10:R', '+20:'])
shot('06-facts', ['+60:', T.open_article('saturn'), *T.downs(secs, facts), '+10:A', f'w{SC["READER"]}:', '+20:'])
shot('07-settings', ['+60:START+B', f'w{SET}:', '+20:'])
shot('08-bookmarks', ['+60:START+B', f'w{SET}:', '+20:A', f'w{SC["BOOKMARKS"]}:', '+20:'])
shot('09-delete', ['+60:START+B', f'w{SET}:', '+20:A', f'w{SC["BOOKMARKS"]}:', '+20:START', f'w{SC["CONFIRM"]}:', '+20:'])
shot('10-history', ['+60:START+B', f'w{SET}:', '+20:DOWN', '+10:A', f'w{SC["HISTORY"]}:', '+20:'])
shot('11-controls', ['+60:START+B', f'w{SET}:', '+20:DOWN', '+8:DOWN', '+8:DOWN', '+8:DOWN', '+10:A', f'w{SC["CONTROLS"]}:', '+20:'])
shot('12-controls-letters', ['+60:START+B', f'w{SET}:', '+20:DOWN', '+8:DOWN', '+8:DOWN', '+8:DOWN', '+10:A', f'w{SC["CONTROLS"]}:',
                             '+20:RIGHT', '+20:'])
shot('13-about', ['+60:START+B', f'w{SET}:'] + ['+8:DOWN'] * 6 + ['+10:A', f'w{SC["ABOUT"]}:', '+20:'])
shot('15-reading', ['+60:START+B', f'w{SET}:'] + ['+8:DOWN'] * 3 + ['+10:A', '+20:'])   # (last: the card is in page mode after it)
img2 = common.make_card(work / 'card2.img', work, editions=[(edition, name), (Path(second[0]), second[1])])
shot('14-fact-file', ['+60:', f'w{SC["EDITION"]}:', '+20:'], card=img2)
print('screens in', out)
