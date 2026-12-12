# Halim Jarrar, 2026. GPL-3.0-or-later.
"""gbawiki's emulator tests: the real ROM in mGBA on gbaSD's cart models with
an edition made by tools/build_wiki.py (checked against tools/read_wiki.py).

    python3 tests/test_app.py --edition DIR [--name simplewiki] [--work DIR] [--only a,b]

TEST ONLY, not hardware proof."""
import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import common
from common import SCR
import read_wiki

RESULTS = []


def check(name, ok, info=''):
    RESULTS.append((name, bool(ok)))
    print(('ok   ' if ok else 'FAIL ') + name + ('' if ok else f'  ({info})'), flush=True)


L0 = {'U': 'abc', 'R': 'hij', 'D': 'nop', 'L': 'tuw'}
L1 = {'U': 'def', 'R': 'klm', 'D': 'qrs', 'L': 'xyz'}
DIRS = {'U': 'UP', 'R': 'RIGHT', 'D': 'DOWN', 'L': 'LEFT'}
TAP = ['B', 'A', 'R']


def typeable(s):
    return all(c == ' ' or any(c in v for v in list(L0.values()) + list(L1.values())) for c in s.lower())


def type_keys(s):
    """gbawriter typing: hold a direction (+L for the second set), tap B / A / R; A alone: space."""
    ev = []
    for c in s.lower():
        if c == ' ':
            ev.append('+12:A')
            continue
        for layer, tab in ((0, L0), (1, L1)):
            for d, letters in tab.items():
                if c in letters:
                    ev.append(f'+12:{DIRS[d]}{"+L" if layer else ""}+{TAP[letters.index(c)]}:6')
    return ev


def keys(*parts):
    out = []
    for p in parts:
        out.extend(p if isinstance(p, list) else [p])
    return ';'.join(out)


class Ctx:
    def __init__(self, work, edition, name):
        self.work = Path(work)
        self.work.mkdir(parents=True, exist_ok=True)
        self.edition, self.name = edition, name
        self.rom, _ = common.build_app()
        self.runners = common.build_runners(self.work)
        self.wiki = read_wiki.Wiki(edition, name)
        self.imgs = {}

    def card(self, fs='exfat'):
        if fs not in self.imgs:
            img = self.work / f'card-{fs}.img'
            if not img.exists():
                common.make_card(img, self.work, editions=[(self.edition, self.name)], fs=fs)
            self.imgs[fs] = img
        return self.imgs[fs]

    def run(self, k, model='supercard', fs='exfat', shots=None, burst=0, max_frames=30000):
        env = {'BURST': str(burst)} if burst else None
        return common.run_app(self.runners, model, self.rom, self.card(fs), k, stop='events', extra_env=env,
                              max_frames=max_frames, shots=shots)

    def aid(self, title):
        for key, t, aid, redirect in self.wiki.find(read_wiki.fold(title), 8):
            if t == title:
                return aid
        return None

    def resolves(self, target):
        q = read_wiki.fold(target)
        return any(k == q for k, *_ in self.wiki.find(q, 4))


def boot(c, model='supercard', fs='exfat'):
    d = c.run('+60:', model=model, fs=fs)
    check(f'{model}/{fs}: starts, finds the edition ({c.wiki.articles} articles), search lists titles',
          d['wiki_ok'] == 1 and d['articles'] == c.wiki.articles and d['screen'] == SCR['SEARCH'] and d['results'] > 0,
          f"ok {d['wiki_ok']} articles {d['articles']} screen {d['screen']} results {d['results']} err {d['error']}")


def pick_article(c):
    """A typeable article with a section list whose summary's first link is in the edition."""
    for key, title, aid, redirect in c.wiki.find('a', 3000):
        if redirect or not typeable(title) or len(title) > 12:
            continue
        t, links, secs = c.wiki.record(aid)
        if len(secs) < 4 or c.aid(title) != aid:
            continue
        s = c.wiki.text(secs[0])
        i = s.find(b'\x01')
        if i < 0:
            continue
        k, = struct.unpack_from('<H', s, i + 1)
        if c.resolves(links[k]):
            return title, aid, secs
    return None


def downs(secs, to):
    """Down presses from Summary to section TO (heading-only rows are skipped)."""
    return ['+8:DOWN'] * sum(1 for i in range(1, to + 1) if secs[i][4])


def open_article(title):
    return type_keys(title) + ['+30:START', f'w{SCR["ARTICLE"]}:']


def t_search(c):
    d = c.run(keys('+60:', open_article('abba'), '+20:'))
    t, links, secs = c.wiki.record(c.aid('ABBA'))
    check('typing "abba" (gbawriter keys) opens ABBA with its sections',
          d['typed_len'] == 4 and d['screen'] == SCR['ARTICLE'] and d['article'] == c.aid('ABBA') and d['sections'] == len(secs),
          f"typed {d['typed_len']} screen {d['screen']} article {d['article']} (want {c.aid('ABBA')}) sections {d['sections']}/{len(secs)}")
    d = c.run(keys('+60:', type_keys('ab'), '+30:START+DOWN', '+12:START+DOWN', '+30:START', f'w{SCR["ARTICLE"]}:', '+20:'))
    want = c.wiki.find(read_wiki.fold('ab'), 3)[2]
    aid = want[2] if not want[3] else None
    check('START+Down twice picks the 3rd result', d['screen'] == SCR['ARTICLE'] and (aid is None or d['article'] == aid),
          f"screen {d['screen']} article {d['article']} want {want}")


def t_reader(c):
    t, links, secs = c.wiki.record(c.aid('ABBA'))
    facts = next(i for i, s in enumerate(secs) if s[2] == 'Facts')
    d = c.run(keys('+60:', open_article('abba'), *downs(secs, facts), '+10:A', f'w{SCR["READER"]}:', '+20:'))
    check('the Facts section opens as rows', d['screen'] == SCR['READER'] and d['section'] == facts and d['lines'] > 3,
          f"screen {d['screen']} section {d['section']} lines {d['lines']}")
    big = max(range(len(secs)), key=lambda i: secs[i][4])
    k = keys('+60:', open_article('abba'), *downs(secs, big), '+10:A', f'w{SCR["READER"]}:', *(['+6:DOWN'] * 5))
    d1 = c.run(keys(k, '+20:'))
    d2 = c.run(keys(k, '+10:L', f'w{SCR["ARTICLE"]}:', '+20:UP', '+10:UP', '+20:L', f'w{SCR["READER"]}:', '+20:'))
    check('L closes the reader and opens the same section again at the same line',
          d1['line_top'] > 0 and d2['screen'] == SCR['READER'] and d2['section'] == big and d2['line_top'] == d1['line_top'] and d2['reopened'] >= 1,
          f"top {d1['line_top']} -> {d2['line_top']} section {d2['section']} reopened {d2['reopened']}")
    d3 = c.run(keys(k, '+10:B', f'w{SCR["ARTICLE"]}:', '+20:A', f'w{SCR["READER"]}:', '+20:'))
    check('B goes to the sections; A on the same section keeps the place too',
          d3['screen'] == SCR['READER'] and d3['line_top'] == d1['line_top'], f"top {d3['line_top']}")


def t_links(c):
    p = pick_article(c)
    if not p:
        check('links: an article to test with', False, 'none found')
        return
    title, aid, secs = p
    k = keys('+60:', open_article(title), '+10:A', f'w{SCR["READER"]}:', '+20:R')
    d1 = c.run(keys(k, '+20:'))
    d2 = c.run(keys(k, '+20:A', '+60:'))
    check(f'R picks a link ({title}), A follows it to another article',
          d1['link_sel'] != 0xFFFF and d2['links_followed'] == 1 and d2['history'] == 1 and d2['article'] != aid,
          f"sel {d1['link_sel']} followed {d2['links_followed']} misses {d2['link_misses']} history {d2['history']} article {d2['article']}")
    d3 = c.run(keys(k, '+20:A', f'w{SCR["ARTICLE"]}:', '+30:B', f'w{SCR["READER"]}:', '+30:'))
    check('B on the linked article\'s sections returns to the previous article\'s reader, same line',
          d3['article'] == aid and d3['screen'] == SCR['READER'] and d3['history'] == 0 and d3['line_top'] == d1['line_top'],
          f"article {d3['article']} screen {d3['screen']} history {d3['history']} top {d3['line_top']}/{d1['line_top']}")


def burst_pictures(d, below=0):
    """[picture, refreshes shown] in order; below: only rows from there down count
    (the typing hint "abc" at the top right shows while a key is held)."""
    out = []
    for f in sorted(d.glob('burst-*.ppm')):
        w, h, b = common.read_shot(f)
        b = b[below * w * 3:]
        if out and out[-1][0] == b:
            out[-1][1] += 1
        else:
            out.append([b, 1])
    return out


def t_display(c):
    from PIL import Image
    d = c.work / 'blackstart'
    d.mkdir(exist_ok=True)
    for f in d.glob('*'):
        f.unlink()
    c.run('+1:SHOT;+130:', shots=d, burst=120)
    dark = [f.name for f in sorted(d.glob('burst-*.ppm'))
            if sum(1 for v in Image.open(f).convert('L').get_flattened_data() if v < 40) > 240 * 160 // 2]
    check('start: no black frame (first 120 refreshes)', not dark and any(d.glob('burst-*.ppm')), f'{dark[:4]} ({len(dark)})')
    t, links, secs = c.wiki.record(c.aid('ABBA'))
    big = max(range(len(secs)), key=lambda i: secs[i][4])
    for what, ev in (('scrolling', ['+1:SHOT'] + ['+4:DOWN'] * 20), ('typing in the search', None)):
        for f in d.glob('*'):
            f.unlink()
        if ev:
            k = keys('+60:', open_article('abba'), *downs(secs, big), '+10:A', f'w{SCR["READER"]}:', '+20:', ev, '+20:')
        else:
            k = keys('+60:SHOT', type_keys('abba'), '+20:')
        c.run(k, shots=d, burst=110)
        pics = burst_pictures(d, 0 if ev else 17)
        half = [n for _, n in pics[1:-1] if n < 2]
        check(f'Mode 4: no half-drawn picture while {what} ({len(pics)} pictures)', len(pics) > 2 and not half, f'{half}')


def t_models(c):
    for m in ('omega', 'everdrive'):
        boot(c, m)
        d = c.run(keys('+60:', open_article('abba'), '+10:A', f'w{SCR["READER"]}:', '+20:'), model=m)
        check(f'{m}: an article opens and reads', d['screen'] == SCR['READER'] and d['lines'] > 0 and d['inflate_errors'] == 0,
              f"screen {d['screen']} lines {d['lines']} errors {d['inflate_errors']}")
    boot(c, 'supercard', 'fat32')


def t_random(c):
    d = c.run(keys('+60:START+SELECT', f'w{SCR["MENU"]}:', '+20:A', '+80:'))
    check('menu: Random article opens an article', d['randoms'] == 1 and d['screen'] in (SCR['ARTICLE'], SCR['READER']),
          f"randoms {d['randoms']} screen {d['screen']}")


TESTS = dict(boot=lambda c: boot(c), search=t_search, reader=t_reader, links=t_links, display=t_display,
             random=t_random, models=t_models)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--edition', required=True)
    ap.add_argument('--name', default='simplewiki')
    ap.add_argument('--work', default='/tmp/gbawiki-test')
    ap.add_argument('--only', default='')
    a = ap.parse_args()
    c = Ctx(a.work, a.edition, a.name)
    for n, f in TESTS.items():
        if not a.only or n in a.only.split(','):
            f(c)
    bad = [n for n, ok in RESULTS if not ok]
    print(f'{len(RESULTS) - len(bad)}/{len(RESULTS)} passed')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
