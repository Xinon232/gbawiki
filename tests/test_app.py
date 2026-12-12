# halimj, 2026. GPL-3.0-or-later.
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

    def card(self, fs='exfat', second=None):
        k = (fs, second)
        if k not in self.imgs:
            img = self.work / f'card-{fs}{"-2" if second else ""}.img'
            eds = [(self.edition, self.name)] + ([second] if second else [])
            common.make_card(img, self.work, editions=eds, fs=fs)
            self.imgs[k] = img
        return self.imgs[k]

    def run(self, k, model='supercard', fs='exfat', shots=None, burst=0, max_frames=30000, img=None):
        env = {'BURST': str(burst)} if burst else None
        return common.run_app(self.runners, model, self.rom, img or self.card(fs), k, stop='events', extra_env=env,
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
    d2 = c.run(keys(k, '+10:B', f'w{SCR["ARTICLE"]}:', '+20:UP', '+10:UP', '+20:L', f'w{SCR["READER"]}:', '+20:'))
    check('B closes the reader; L on the sections opens the same section again at the same line',
          d1['line_top'] > 0 and d2['screen'] == SCR['READER'] and d2['section'] == big and d2['line_top'] == d1['line_top'] and d2['reopened'] >= 1,
          f"top {d1['line_top']} -> {d2['line_top']} section {d2['section']} reopened {d2['reopened']}")
    d3 = c.run(keys(k, '+10:B', f'w{SCR["ARTICLE"]}:', '+20:A', f'w{SCR["READER"]}:', '+20:'))
    check('B goes to the sections; A on the same section keeps the place too',
          d3['screen'] == SCR['READER'] and d3['line_top'] == d1['line_top'], f"top {d3['line_top']}")
    summ = next((i for i, s in enumerate(secs) if s[2] == 'Summary'), 0)
    d4 = c.run(keys(k, '+10:SELECT', '+60:'))
    check('SELECT while reading: the Summary, at its start', d4['screen'] == SCR['READER'] and d4['section'] == summ and d4['line_top'] == 0
          and d4['to_summary'] == 1, f"section {d4['section']}/{summ} top {d4['line_top']} screen {d4['screen']}")
    d5 = c.run(keys(k, '+10:SELECT', '+60:B', f'w{SCR["ARTICLE"]}:', '+20:SELECT', '+40:'))
    check('SELECT on the sections does nothing (no Settings)', d5['screen'] == SCR['ARTICLE'], f"screen {d5['screen']}")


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
    base = keys('+60:', open_article(title), '+10:A', f'w{SCR["READER"]}:')
    dl = c.run(keys(base, '+20:L', '+20:'))
    dll = c.run(keys(base, '+20:L', '+10:L', '+20:'))
    drl = c.run(keys(base, '+20:R', '+10:L', '+20:'))
    check('L picks the last link on the screen, L again the one before; R then L: none',
          dl['link_sel'] != 0xFFFF and (dl['links_shown'] == 1 or (dl['link_sel'] != d1['link_sel'] and dll['link_sel'] not in (0xFFFF, dl['link_sel'])))
          and drl['link_sel'] == 0xFFFF,
          f"L {dl['link_sel']} LL {dll['link_sel']} R {d1['link_sel']} RL {drl['link_sel']} shown {dl['links_shown']}")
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


SETTINGS = SCR['MENU']


def t_settings(c):
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+8:DOWN', '+10:A', '+80:'))
    check('START+B on the search: Settings; Random article opens an article',
          d['randoms'] == 1 and d['screen'] in (SCR['ARTICLE'], SCR['READER']), f"randoms {d['randoms']} screen {d['screen']}")
    d = c.run(keys('+60:START+SELECT', '+60:'))
    check('START+SELECT on the search: no Settings (only START+B)', d['screen'] == SCR['SEARCH'], f"screen {d['screen']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+8:DOWN', '+8:DOWN', '+10:A', f'w{SCR["CONTROLS"]}:', '+20:RIGHT', '+20:'))
    check('Settings > Controls (the search results first, then gbawriter\'s typing)', d['screen'] == SCR['CONTROLS'], f"screen {d['screen']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+8:DOWN', '+8:DOWN', '+8:DOWN', '+10:A', f'w{SCR["ABOUT"]}:', '+20:'))
    check('Settings > About', d['screen'] == SCR['ABOUT'], f"screen {d['screen']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:A', '+30:'))
    check('one fact file: Fact file says so', d['screen'] == SCR['MESSAGE'] and d['editions_switched'] == 0, f"screen {d['screen']}")


def t_editions(c, second):
    sw = read_wiki.Wiki(*second)
    img = c.card(second=second)
    d = c.run('+60:', img=img)
    check('two fact files: asked which one at the first start', d['screen'] == SCR['EDITION'], f"screen {d['screen']}")
    names = sorted([c.name, second[1]])
    pick = names.index(second[1])
    d = c.run(keys('+60:', *(['+8:DOWN'] * pick), '+10:A', f'w{SCR["SEARCH"]}:', '+30:'), img=img)
    check(f'the chosen one ({sw.label}) opens', d['screen'] == SCR['SEARCH'] and d['articles'] == sw.articles, f"articles {d['articles']}")
    d = c.run('+90:', img=img)
    check('next start: the chosen one again, without asking (GBAWIKI.SYS)', d['screen'] == SCR['SEARCH'] and d['articles'] == sw.articles,
          f"screen {d['screen']} articles {d['articles']}")
    other = 1 - pick
    d = c.run(keys('+90:START+B', f'w{SETTINGS}:', '+20:A', f'w{SCR["EDITION"]}:', '+20:' + ('DOWN' if other > pick else 'UP'), '+10:A',
                   f'w{SCR["SEARCH"]}:', '+30:'), img=img)
    check('Settings > Fact file switches to the other one', d['articles'] == c.wiki.articles and d['editions_switched'] == 1,
          f"articles {d['articles']} switched {d['editions_switched']}")
    d = c.run('+90:', img=img)
    check('and it is kept for the next start', d['articles'] == c.wiki.articles, f"articles {d['articles']}")


def t_results_cursor(c):
    d = c.run(keys('+60:', type_keys('a'), *(['+8:START+DOWN'] * 20), '+20:'))
    check('20 x START+Down in the results: the cursor stays on the screen (7 rows)',
          d['sel'] == 20 and 0 <= d['sel'] - d['top'] < 7, f"sel {d['sel']} top {d['top']}")


def t_bookmarks(c):
    img = c.card(fs='exfat', second=None)
    ab = c.aid('ABBA')
    # START in the reader and on the sections bookmarks the article (once); a second START says "already"
    c.run(keys('+60:', open_article('abba'), '+10:A', f'w{SCR["READER"]}:', '+20:START', f'w{SCR["MESSAGE"]}:', '+20:A',
               f'w{SCR["READER"]}:', '+20:B', f'w{SCR["ARTICLE"]}:', '+20:START', f'w{SCR["MESSAGE"]}:', '+20:A', '+30:'), img=img)
    bm = common.card_read(img, f'/gbawiki/{c.name}.bmk', c.work)
    check('START bookmarks the article (once; the second START: already bookmarked)', bm == b'ABBA\n', repr(bm))
    t = pick_article(c)[0]
    c.run(keys('+60:', open_article(t), '+20:START', f'w{SCR["MESSAGE"]}:', '+20:A', '+30:'), img=img)
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+10:A', f'w{SCR["BOOKMARKS"]}:', '+30:'), img=img)
    check('Settings > Bookmarks lists them (2)', d['screen'] == SCR['BOOKMARKS'] and d['count'] == 2 and d['bookmarks'] == 2,
          f"screen {d['screen']} count {d['count']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+10:A', f'w{SCR["BOOKMARKS"]}:', '+20:A', '+60:'), img=img)
    check('A on a bookmark opens the article', d['screen'] == SCR['ARTICLE'] and d['article'] == ab, f"screen {d['screen']} article {d['article']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+10:A', f'w{SCR["BOOKMARKS"]}:', '+20:A:10', '+0:A+DOWN:4', '+0:A:10', '+40:'), img=img)
    bm = common.card_read(img, f'/gbawiki/{c.name}.bmk', c.work)
    check('A held + Down moves the bookmark down (saved), the list stays open', d['screen'] == SCR['BOOKMARKS'] and d['sel'] == 1
          and d['bookmarks_moved'] == 1 and bm == f'{t}\nABBA\n'.encode(), f"screen {d['screen']} sel {d['sel']} file {bm!r}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+10:A', f'w{SCR["BOOKMARKS"]}:', '+20:DOWN', '+10:A:10', '+0:A+UP:4', '+0:A:10', '+40:'), img=img)
    bm = common.card_read(img, f'/gbawiki/{c.name}.bmk', c.work)
    check('A held + Up moves it back up', d['sel'] == 0 and bm == b'ABBA\n' + (t + '\n').encode(), f"sel {d['sel']} file {bm!r}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+10:A', f'w{SCR["BOOKMARKS"]}:', '+20:START', f'w{SCR["CONFIRM"]}:',
                   '+20:A', f'w{SCR["BOOKMARKS"]}:', '+30:'), img=img)
    check('START on a bookmark asks; No keeps it', d['count'] == 2 and d['bookmarks_deleted'] == 0, f"count {d['count']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+10:A', f'w{SCR["BOOKMARKS"]}:', '+20:START', f'w{SCR["CONFIRM"]}:',
                   '+20:DOWN', '+10:A', f'w{SCR["BOOKMARKS"]}:', '+30:'), img=img)
    bm = common.card_read(img, f'/gbawiki/{c.name}.bmk', c.work)
    check('Yes deletes it (saved on the card)', d['count'] == 1 and bm == (t + '\n').encode(), f"count {d['count']} file {bm!r}")
    common.make_card(img, c.work, editions=[(c.edition, c.name)])      # (a clean card for the other tests)


def t_fold(c):
    for typed, want in (('afc wimbledon', 'A.F.C. Wimbledon'), ('afcwimbledon', 'A.F.C. Wimbledon'), ('zurich', 'Zürich'),
                        ('abba', 'ABBA')):
        if c.aid(want) is None:
            continue
        d = c.run(keys('+60:', open_article(typed), '+20:'))
        check(f'typing "{typed}" finds {want} (accents, spaces, dots do not matter)', d['article'] == c.aid(want),
              f"article {d['article']} want {c.aid(want)}")


TESTS = dict(boot=lambda c: boot(c), search=t_search, cursor=t_results_cursor, fold=t_fold, reader=t_reader, links=t_links, display=t_display,
             settings=t_settings, bookmarks=t_bookmarks, models=t_models)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--edition', required=True)
    ap.add_argument('--name', default='simplewiki')
    ap.add_argument('--work', default='/tmp/gbawiki-test')
    ap.add_argument('--only', default='')
    ap.add_argument('--second', default='', help='DIR:NAME of a second edition (the fact file choice)')
    a = ap.parse_args()
    c = Ctx(a.work, a.edition, a.name)
    for n, f in TESTS.items():
        if not a.only or n in a.only.split(','):
            f(c)
    if a.second and (not a.only or 'editions' in a.only.split(',')):
        t_editions(c, tuple(a.second.rsplit(':', 1)))
    bad = [n for n, ok in RESULTS if not ok]
    print(f'{len(RESULTS) - len(bad)}/{len(RESULTS)} passed')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
