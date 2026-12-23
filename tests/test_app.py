# halimj, 2026. GPL-3.0-or-later.
"""gbawiki's emulator tests: the real ROM in mGBA on gbaSD's cart models with
an edition made by tools/build_wiki.py (checked against tools/read_wiki.py).

    python3 tests/test_app.py --edition DIR [--name simplewiki] [--work DIR] [--only a,b]

TEST ONLY, not hardware proof."""
import argparse
import os
import struct
import subprocess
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

    for hold in (2, 12):
        d = c.run(keys('+60:', open_article('abba'), '+20:', f'+1:B:{hold}', f'w{SCR["SEARCH"]}:', '+30:'))
        check(f'B ({hold} frames) back to the search keeps "abba" (no letter deleted)',
              d['screen'] == SCR['SEARCH'] and d['typed_len'] == 4, f"screen {d['screen']} typed {d['typed_len']}")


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
    d4 = c.run(keys(k, '+10:SELECT', f'w{SCR["MENU"]}:', '+30:'))
    check('SELECT while reading: Settings', d4['screen'] == SCR['MENU'] and d4['settings_from_article'] == 1, f"screen {d4['screen']}")
    d4 = c.run(keys(k, '+10:SELECT', f'w{SCR["MENU"]}:', '+20:DOWN', '+20:B', f'w{SCR["READER"]}:', '+30:'))
    check('... B there: back in the reader, same section, same line', d4['screen'] == SCR['READER'] and d4['section'] == big
          and d4['line_top'] == d1['line_top'], f"screen {d4['screen']} section {d4['section']} top {d4['line_top']}/{d1['line_top']}")
    d5 = c.run(keys(k, '+10:B', f'w{SCR["ARTICLE"]}:', '+20:UP', '+10:SELECT', f'w{SCR["MENU"]}:', '+20:B', f'w{SCR["ARTICLE"]}:', '+30:'))
    check('SELECT on the sections: Settings; B there: back on the sections, same row', d5['screen'] == SCR['ARTICLE']
          and d5['settings_from_article'] == 1 and d5['sel'] == big - 1, f"screen {d5['screen']} sel {d5['sel']}/{big - 1}")
    d6 = c.run(keys(k, '+10:SELECT', f'w{SCR["MENU"]}:', '+20:DOWN', '+8:DOWN', '+10:A', '+80:'))
    check('SELECT while reading, Random article: opens another article', d6['randoms'] == 1
          and d6['screen'] in (SCR['ARTICLE'], SCR['READER']) and d6['article'] != c.aid('ABBA'), f"article {d6['article']} screen {d6['screen']}")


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


def first_link(c, aid):
    """The article the summary's first link leads to (no redirect), or None."""
    t, links, secs = c.wiki.record(aid)
    if not secs:
        return None
    s = c.wiki.text(secs[0])
    i = s.find(b'\x01')
    if i < 0:
        return None
    k, = struct.unpack_from('<H', s, i + 1)
    q = read_wiki.fold(links[k])
    for key, _, b, redirect in c.wiki.find(q, 4):
        if key == q:
            return None if redirect else b
    return None


def t_backlink(c):
    """29: a link to an article already in the back history goes back to it (A > B > A: history 0)."""
    for key, title, aid, redirect in c.wiki.find('a', 3000):
        if redirect or not typeable(title) or len(title) > 12 or c.aid(title) != aid:
            continue
        b = first_link(c, aid)
        if b is None or b == aid or first_link(c, b) != aid:
            continue
        break
    else:
        check('backlink: an article whose first link links back', False, 'none found')
        return
    k = keys('+60:', open_article(title), '+10:A', f'w{SCR["READER"]}:', '+20:R', '+20:A', f'w{SCR["ARTICLE"]}:',
             '+20:A', f'w{SCR["READER"]}:', '+20:R', '+20:A', '+60:')
    d = c.run(k)
    check(f'link back to {title} (A > B > A): back at A, back history empty, not a second copy',
          d['article'] == aid and d['history'] == 0 and d['links_followed'] == 2,
          f"article {d['article']}/{aid} history {d['history']} followed {d['links_followed']}")
    d2 = c.run(keys(k, f'w{SCR["ARTICLE"]}:', '+30:B', '+60:'))
    check('... one B then: the search', d2['screen'] == SCR['SEARCH'], f"screen {d2['screen']}")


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


def t_glyphs(c, shots=None):
    """Letters the font lacks (minus sign, Chinese...) never draw the missing-letter box."""
    aid = c.aid('0')
    if aid is None:
        check('glyphs: the article "0" in this edition', True, 'not in this edition, skipped')
        return
    t, links, secs = c.wiki.record(aid)
    for i, sec in enumerate(secs):
        raw = c.wiki.text(sec).decode('utf-8', 'replace')
        if not sec[4] or not any(ord(ch) > 0x24f and not 0x370 <= ord(ch) <= 0x4ff for ch in raw):
            continue
        d = c.run(keys('+60:', open_article('zero'), *downs(secs, i), '+10:A', f'w{SCR["READER"]}:', '+20:', *(['+4:DOWN'] * 40), '+20:'),
                  shots=shots and f'{shots}/s{i}')
        check(f'"0", {sec[2]}: no missing-letter boxes drawn', d['screen'] == SCR['READER'] and d['section'] == i
              and d['missing_glyphs'] == 0, f"screen {d['screen']} section {d['section']} missing {d['missing_glyphs']}")


def t_arabic(c, shots=None):
    """Arabic is shaped and drawn right to left: no missing-letter boxes, no raw letters left."""
    for title, q in (('Halal', 'halal'), ('Alexandria', 'alexandria')):
        aid = c.aid(title)
        if aid is None:
            check(f'arabic: "{title}" in this edition', True, 'not in this edition, skipped')
            continue
        t, links, secs = c.wiki.record(aid)
        i = next((k for k, s in enumerate(secs) if s[2] == 'Summary'), 0)
        d = c.run(keys('+60:', open_article(q), *downs(secs, i), '+10:A', f'w{SCR["READER"]}:', '+30:SHOT'),
                  shots=shots and f'{shots}/{q}')
        check(f'"{title}": Arabic drawn without missing-letter boxes', d['screen'] == SCR['READER'] and d['section'] == i
              and d['missing_glyphs'] == 0, f"screen {d['screen']} section {d['section']} missing {d['missing_glyphs']}")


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
    for m in ('omega', 'omega-blue', 'everdrive'):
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
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+8:DOWN', '+8:DOWN', '+8:DOWN', '+10:A', f'w{SCR["CONTROLS"]}:', '+20:RIGHT', '+20:'))
    check('Settings > Controls (the search results first, then gbawriter\'s typing)', d['screen'] == SCR['CONTROLS'], f"screen {d['screen']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:UP', '+10:A', f'w{SCR["ABOUT"]}:', '+20:'))
    check('Settings > Credits', d['screen'] == SCR['ABOUT'], f"screen {d['screen']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+8:DOWN', '+8:DOWN', '+8:DOWN', '+8:DOWN', '+10:A', '+30:'))
    check('one fact file: Fact file says so', d['screen'] == SCR['MESSAGE'] and d['editions_switched'] == 0, f"screen {d['screen']}")


def t_listnav(c):
    """gbavocab-style lists: a fresh press past either end wraps, holding stops there."""
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:UP', '+20:'))
    n = d['count']
    check('Settings: Up on the first row wraps to the last', d['sel'] == n - 1, f"sel {d['sel']} count {n}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:UP', '+20:DOWN', '+20:'))
    check('Settings: Down on the last row wraps to the first', d['sel'] == 0, f"sel {d['sel']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN:240', '+20:'))
    check('Settings: holding Down stops on the last row (no wrap)', d['sel'] == n - 1, f"sel {d['sel']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN:40', '+2:'))
    check('Settings: held Down repeats every 8 frames after 24 (40 frames = 3 rows)', d['sel'] == 3, f"sel {d['sel']}")
    d = c.run(keys('+60:', open_article('abba'), '+20:UP', '+20:'))
    check('Section list: Up on Summary wraps to the last section', d['sel'] == d['count'] - 1 and d['count'] > 2, f"sel {d['sel']} count {d['count']}")
    d = c.run(keys('+60:', open_article('abba'), '+20:UP', '+20:DOWN', '+20:'))
    check('Section list: Down on the last section wraps to Summary', d['sel'] == 0, f"sel {d['sel']}")
    d = c.run(keys('+60:', open_article('abba'), '+20:A', f'w{SCR["READER"]}:', '+20:SELECT+DOWN:70', '+10:'))
    check('Settings opened with Down still held: the cursor stays', d['screen'] == SETTINGS and d['sel'] == 0, f"screen {d['screen']} sel {d['sel']}")


def t_resume(c):
    """2.4: the start opens the article read last, its sections with the cursor on the one opened last
    (/gbawiki/NAME.res); Settings > Resume last article (above Credits, On at first) Off: the search."""
    img = common.make_card(c.work / 'card-resume.img', c.work, editions=[(c.edition, c.name)], resume=True)
    ab = c.aid('ABBA')
    t, links, secs = c.wiki.record(ab)
    big = max(range(1, len(secs)), key=lambda i: secs[i][4])
    d = c.run('+90:', img=img)
    check('resume: a new card starts on the search', d['screen'] == SCR['SEARCH'] and d['resumed'] == 0, f"screen {d['screen']}")
    d = c.run(keys('+60:', open_article('abba'), *downs(secs, big), '+10:A', f'w{SCR["READER"]}:', '+20:DOWN', '+10:B',
                   f'w{SCR["ARTICLE"]}:', '+20:B', f'w{SCR["SEARCH"]}:', '+30:'), img=img)
    r = common.card_read(img, f'/gbawiki/{c.name}.res', c.work)
    check('opening the article and a section saves the place (one 512-byte block)',
          d['resume_saves'] == 2 and d['resume_sec'] == big and r is not None and len(r) == 512 and r[:4] == b'GWR1'
          and r[8:8 + len(b'ABBA') + 1] == b'ABBA\0', f"saves {d['resume_saves']} sec {d['resume_sec']} file {r[:16] if r else None}")
    d = c.run('+90:', img=img)
    check('the next start: ABBA\'s sections, the cursor on the section opened last',
          d['resumed'] == 1 and d['screen'] == SCR['ARTICLE'] and d['article'] == ab and d['sel'] == big,
          f"resumed {d['resumed']} screen {d['screen']} article {d['article']} sel {d['sel']} (want {big})")
    check('... and nothing is written for it', d['resume_saves'] == 0, f"saves {d['resume_saves']}")
    d = c.run(keys('+60:', f'w{SCR["ARTICLE"]}:', '+20:L', f'w{SCR["READER"]}:', '+20:'), img=img)
    check('L there opens that section', d['screen'] == SCR['READER'] and d['section'] == big, f"screen {d['screen']} section {d['section']}")
    d = c.run(keys('+60:', f'w{SCR["ARTICLE"]}:', '+20:B', f'w{SCR["SEARCH"]}:', '+20:'), img=img)
    check('B there goes to the search', d['screen'] == SCR['SEARCH'], f"screen {d['screen']}")
    other = pick_article(c)[0]
    d = c.run(keys('+60:', f'w{SCR["ARTICLE"]}:', '+20:B', f'w{SCR["SEARCH"]}:', '+20:', open_article(other), '+30:'), img=img)
    d = c.run('+90:', img=img)
    check('an article opened without a section: the start opens it on its first row',
          d['resumed'] == 1 and d['article'] == c.aid(other) and d['sel'] == 0, f"article {d['article']} sel {d['sel']}")
    d = c.run(keys('+60:', f'w{SCR["ARTICLE"]}:', '+20:SELECT', f'w{SETTINGS}:', '+20:UP', '+10:UP', '+20:'), img=img)
    check('Settings: Resume last article is the row above Credits, On', d['sel'] == d['count'] - 2, f"sel {d['sel']} count {d['count']}")
    d = c.run(keys('+60:', f'w{SCR["ARTICLE"]}:', '+20:SELECT', f'w{SETTINGS}:', '+20:UP', '+10:UP', '+10:A', '+30:'), img=img)
    sysf = common.card_read(img, '/gbawiki/GBAWIKI.SYS', c.work)
    check('A switches it Off (saved in GBAWIKI.SYS)', sysf is not None and sysf[:-1].endswith(b'\0\0\1') and sysf[-1:] == b'\0', repr(sysf))   # (2.5: then night mode, 0)
    d = c.run('+90:', img=img)
    check('Off: the start opens the search', d['screen'] == SCR['SEARCH'] and d['resumed'] == 0, f"screen {d['screen']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:UP', '+10:UP', '+10:A', '+30:'), img=img)
    d = c.run('+90:', img=img)
    check('On again: the start opens the article again', d['resumed'] == 1 and d['article'] == c.aid(other), f"resumed {d['resumed']}")
    gone = b'GWR1\0\0\0\0' + b'No such article here'
    img2 = common.make_card(c.work / 'card-resume2.img', c.work, editions=[(c.edition, c.name)], resume=True,
                            extra={f'/gbawiki/{c.name}.res': gone + bytes(512 - len(gone))})
    d = c.run('+90:', img=img2)
    check('an article that is not in the fact file: the search', d['screen'] == SCR['SEARCH'] and d['resumed'] == 0, f"screen {d['screen']}")
    img3 = common.make_card(c.work / 'card-resume3.img', c.work, editions=[(c.edition, c.name)], resume=True,
                            extra={f'/gbawiki/{c.name}.res': b'GWR1\x07\0'})
    d = c.run('+90:', img=img3)
    check('a cut (damaged) place file: the search', d['screen'] == SCR['SEARCH'] and d['resumed'] == 0, f"screen {d['screen']}")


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
    d = c.run(keys('+90:START+B', f'w{SETTINGS}:', '+20:DOWN', '+8:DOWN', '+8:DOWN', '+8:DOWN', '+8:DOWN', '+10:A', f'w{SCR["EDITION"]}:', '+20:' + ('DOWN' if other > pick else 'UP'), '+10:A',
                   f'w{SCR["SEARCH"]}:', '+30:'), img=img)
    check('Settings > Fact file switches to the other one', d['articles'] == c.wiki.articles and d['editions_switched'] == 1,
          f"articles {d['articles']} switched {d['editions_switched']}")
    d = c.run('+90:', img=img)
    check('and it is kept for the next start', d['articles'] == c.wiki.articles, f"articles {d['articles']}")


ROWS = 9                                     # READ_ROWS: lines on a reader screen
TOGGLE = ['+10:SELECT', f'w{SETTINGS}:', '+20:DOWN', '+8:DOWN', '+8:DOWN', '+10:A', '+20:B', f'w{SCR["READER"]}:', '+20:']


def t_pages(c):
    """Settings > Reading: Pages (Left / Right turn READ_ROWS lines, Up / Down nothing, B the sections),
    switched while reading in both directions, kept on the card (GBAWIKI.SYS)."""
    img = c.work / 'card-pages.img'
    common.make_card(img, c.work, editions=[(c.edition, c.name)], fs='exfat')
    t, links, secs = c.wiki.record(c.aid('ABBA'))
    big = max(range(len(secs)), key=lambda i: secs[i][4])
    sec = keys('+60:', open_article('abba'), *downs(secs, big), '+10:A', f'w{SCR["READER"]}:', '+20:')
    d = c.run(keys(sec, *(['+10:DOWN'] * 5), '+20:'), img=img)
    lines = d['lines']
    check(f'default: scrolling (Down x5: line 5 of {lines})', d['page_mode'] == 0 and d['line_top'] == 5 and lines > 3 * ROWS,
          f"mode {d['page_mode']} top {d['line_top']} lines {lines}")
    # scrolling -> pages while reading: the same place, then pages from there
    d = c.run(keys(sec, *(['+10:DOWN'] * 5), *TOGGLE), img=img)
    check('scrolling at line 5, SELECT > Reading: Pages, B: the page that holds line 5 (lines 0-8)',
          d['screen'] == SCR['READER'] and d['page_mode'] == 1 and d['line_top'] == 0 and d['mode_switches'] == 1,
          f"screen {d['screen']} mode {d['page_mode']} top {d['line_top']} switches {d['mode_switches']}")
    sys = common.card_read(img, '/gbawiki/GBAWIKI.SYS', c.work)
    check('the mode is saved in GBAWIKI.SYS (name, 0, 1, then Resume last article: 1 Off on the test cards)',
          sys == c.name.encode() + b'\0\1\1\0', repr(sys))   # (2.5: then night mode, 0)
    # (the card now starts in page mode)
    d = c.run(keys(sec, *TOGGLE, *(['+10:DOWN'] * 12), *TOGGLE, '+20:'), img=img)
    d2 = c.run(keys(sec, *TOGGLE, *(['+10:DOWN'] * 12), *TOGGLE, '+10:LEFT', '+20:'), img=img)
    d3 = c.run(keys(sec, *TOGGLE, *(['+10:DOWN'] * 12), *TOGGLE, '+10:RIGHT', '+20:'), img=img)
    check('scrolling at line 12 -> Pages: page 9-17; Left: 0-8, Right: 18-26 (no line twice)',
          d['line_top'] == ROWS and d2['line_top'] == 0 and d3['line_top'] == 2 * ROWS and d3['page_mode'] == 1,
          f"switch {d['line_top']} left {d2['line_top']} right {d3['line_top']}")
    d = c.run(keys(sec, '+10:RIGHT', '+10:RIGHT', '+10:LEFT', '+20:'), img=img)
    check('next start: page mode kept; Right, Right, Left: page 2 (line 9)',
          d['page_mode'] == 1 and d['line_top'] == ROWS and d['page_turns'] == 3, f"mode {d['page_mode']} top {d['line_top']} turns {d['page_turns']}")
    d = c.run(keys(sec, '+10:RIGHT:90', '+20:'), img=img)
    check('pages: Right held 1.5 s turns one page (no repeat, as gbareader)', d['line_top'] == ROWS and d['page_turns'] == 1,
          f"top {d['line_top']} turns {d['page_turns']}")
    d = c.run(keys(sec, '+10:RIGHT', '+10:RIGHT', '+10:LEFT:90', '+20:'), img=img)
    check('pages: Left held turns one page back', d['line_top'] == ROWS and d['page_turns'] == 3, f"top {d['line_top']} turns {d['page_turns']}")
    d = c.run(keys(sec, '+10:RIGHT', '+10:UP', '+10:DOWN', '+10:DOWN', '+20:'), img=img)
    check('pages: Up / Down do nothing', d['line_top'] == ROWS and d['page_turns'] == 1, f"top {d['line_top']} turns {d['page_turns']}")
    d = c.run(keys(sec, '+10:LEFT', '+10:LEFT', '+20:'), img=img)
    check('pages: Left on the first page stays there', d['line_top'] == 0 and d['page_turns'] == 0 and d['screen'] == SCR['READER'],
          f"top {d['line_top']} screen {d['screen']}")
    n = (lines + ROWS - 1) // ROWS
    last = (n - 1) * ROWS
    d = c.run(keys(sec, *(['+8:RIGHT'] * (n + 3)), '+20:'), img=img)
    check(f'pages: Right to the end stops on the last page (line {last} of {lines}), no empty page',
          d['line_top'] == last and d['page_turns'] == n - 1, f"top {d['line_top']} turns {d['page_turns']}")
    d = c.run(keys(sec, '+10:RIGHT', '+10:B', f'w{SCR["ARTICLE"]}:', '+20:L', f'w{SCR["READER"]}:', '+20:'), img=img)
    check('pages: B goes to the sections; L there opens the same page again', d['screen'] == SCR['READER'] and d['line_top'] == ROWS,
          f"screen {d['screen']} top {d['line_top']}")
    d = c.run(keys(sec, '+10:RIGHT', '+10:SELECT', f'w{SETTINGS}:', '+20:B', f'w{SCR["READER"]}:', '+20:'), img=img)
    check('pages: SELECT opens Settings, B comes back to the same page', d['screen'] == SCR['READER'] and d['line_top'] == ROWS and d['page_mode'] == 1,
          f"screen {d['screen']} top {d['line_top']}")
    # pages -> scrolling while reading: from a middle page, and from a last page that is not full
    d = c.run(keys(sec, '+10:RIGHT', *TOGGLE, '+10:DOWN', '+20:'), img=img)
    check('pages at line 9, SELECT > Reading: Scrolling, B, Down: line 10',
          d['page_mode'] == 0 and d['line_top'] == ROWS + 1 and d['screen'] == SCR['READER'], f"mode {d['page_mode']} top {d['line_top']}")
    d = c.run(keys(sec, *TOGGLE, *(['+8:RIGHT'] * (n + 3)), *TOGGLE, '+20:'), img=img)
    maxtop = lines - ROWS
    check('scrolling -> pages -> to the last page -> scrolling: still on that page (nothing jumps)',
          d['page_mode'] == 0 and d['line_top'] == last, f"mode {d['page_mode']} top {d['line_top']} last {last}")
    d2 = c.run(keys(sec, *TOGGLE, *(['+8:RIGHT'] * (n + 3)), *TOGGLE, '+10:DOWN', '+20:'), img=img)
    d3 = c.run(keys(sec, *TOGGLE, *(['+8:RIGHT'] * (n + 3)), *TOGGLE, '+10:UP', '+20:'), img=img)
    check(f'... then Down stays at the end (line {maxtop}), Up scrolls back from there',
          d2['line_top'] == maxtop and d3['line_top'] == maxtop - 1, f"down {d2['line_top']} up {d3['line_top']} (end {maxtop})")
    d = c.run(keys(sec, *TOGGLE, *(['+8:RIGHT'] * (n + 3)), *TOGGLE, '+10:LEFT', '+20:'), img=img)
    check('... and Left scrolls back a screen from the end', d['line_top'] == maxtop - (ROWS - 1), f"top {d['line_top']}")
    # links in page mode
    p = pick_article(c)
    if p:
        title, aid, _ = p
        d = c.run(keys('+60:', *TOGGLE[:0], open_article(title), '+10:A', f'w{SCR["READER"]}:', *TOGGLE, '+20:R', '+20:A', '+60:'), img=img)
        check(f'pages: R picks a link ({title}), A follows it', d['page_mode'] == 1 and d['links_followed'] == 1 and d['article'] != aid,
              f"mode {d['page_mode']} followed {d['links_followed']} article {d['article']}")


def t_sleep(c):
    img = c.card()
    t, links, secs = c.wiki.record(c.aid('ABBA'))
    big = max(range(len(secs)), key=lambda i: secs[i][4])
    sec = keys('+60:', open_article('abba'), *downs(secs, big), '+10:A', f'w{SCR["READER"]}:', *(['+10:DOWN'] * 3), '+20:')
    shots = c.work / 'shots-sleep'
    d = c.run(keys(sec, '+1:SHOT:1', '+10:L+R:4', '+40:SHOT:1', '+20:START:30', '+40:SHOT:1', '+40:START:70', '+0:START:4', '+40:SHOT:1', '+20:'),
              img=img, shots=shots)
    sh = sorted(shots.glob('*.ppm'))
    from PIL import Image
    pics = [Image.open(f).convert('RGB') for f in sh]
    blank = [len(set(p.getdata())) == 1 for p in pics[1:3]]
    same = len(pics) == 4 and list(pics[0].getdata()) == list(pics[3].getdata())
    check('reading: L+R sleeps (screen off, Stop); START 0.5 s sleeps on; START 1 s wakes on the same screen',
          d['stop_calls'] == 2 and d['wakes'] == 1 and d['stopped_frames'] >= 60 and all(blank) and same and d['screen'] == SCR['READER'] and d['line_top'] == 3,
          f"Stop {d['stop_calls']} wakes {d['wakes']} stopped {d['stopped_frames']} blank {blank} same {same} screen {d['screen']} top {d['line_top']}")
    check('the START that wakes (and a START right after) does not bookmark', d['bookmarked'] == 0, f"bookmarked {d['bookmarked']}")
    d = c.run(keys(sec, '+10:L+R:4', '+40:START:70', '+130:START', '+30:'), img=img)
    check('after the wake, START works again (bookmark)', d['bookmarked'] == 1 and d['wakes'] == 1, f"bookmarked {d['bookmarked']}")
    d = c.run(keys(sec, '+10:L:3', '+0:L+R:4', '+40:START:70', '+40:'), img=img)
    check('L first, then R with it: sleep, and no link stays picked by that L', d['stop_calls'] == 1 and d['link_sel'] == 0xFFFF,
          f"Stop {d['stop_calls']} link {d['link_sel']}")
    d = c.run(keys('+60:', open_article('abba'), '+20:L+R:4', '+40:START:70', '+0:START:4', '+40:'), img=img)
    check('sections: L+R sleeps, START 1 s wakes on the sections (no bookmark)',
          d['stop_calls'] == 1 and d['wakes'] == 1 and d['screen'] == SCR['ARTICLE'] and d['bookmarked'] == 0,
          f"Stop {d['stop_calls']} screen {d['screen']} bookmarked {d['bookmarked']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:L+R:4', '+40:START:70', '+40:'), img=img)
    check('Settings: L+R sleeps and wakes there', d['stop_calls'] == 1 and d['screen'] == SETTINGS, f"Stop {d['stop_calls']} screen {d['screen']}")
    # 2.5: SELECT held 1 s wakes into night mode (dark page, saved); a restart keeps it; START wakes into day mode
    shots = c.work / 'shots-night'
    for f in shots.glob('*.ppm') if shots.exists() else []:
        f.unlink()
    d = c.run(keys(sec, '+1:SHOT:1', '+10:L+R:4', '+40:SELECT:70', '+40:SHOT:1', '+20:'), img=img, shots=shots)
    lum = [sum(Image.open(f).convert('L').getdata()) / 38400 for f in sorted(shots.glob('*.ppm'))]
    check('night: SELECT 1 s wakes into night mode, the page dark (text light)', d['night'] == 1 and d['wakes'] == 1 and len(lum) == 2
          and lum[0] > 180 and lum[1] < 70 and d['screen'] == SCR['READER'], f"night {d['night']} lum {lum}")
    d0 = c.run(keys('+60:'), img=img)
    d = c.run(keys(sec, '+10:L+R:4', '+40:START:70', '+40:'), img=img)
    d2 = c.run(keys('+60:'), img=img)
    check('night: kept after a restart; START 1 s wakes into day mode (saved)', d0['night'] == 1 and d['night'] == 0 and d2['night'] == 0,
          f"{d0['night']} {d['night']} {d2['night']}")
    d = c.run(keys('+60:', type_keys('ab'), '+20:L+R:4', '+60:'), img=img)
    check('search: L+R does not sleep (L and R type there)', d['stop_calls'] == 0 and d['screen'] == SCR['SEARCH'],
          f"Stop {d['stop_calls']} screen {d['screen']}")
    pages = c.work / 'card-pages.img'
    if pages.exists():
        d = c.run(keys(sec.replace(';'.join(['+10:DOWN'] * 3), '+10:RIGHT'), '+10:L+R:4', '+40:START:70', '+0:RIGHT:4', '+40:'), img=pages)
        check('page mode: sleep and wake on the same page; Right right after the wake is ignored',
              d['stop_calls'] == 1 and d['line_top'] == ROWS and d['page_mode'] == 1, f"Stop {d['stop_calls']} top {d['line_top']} mode {d['page_mode']}")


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
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:A', f'w{SCR["BOOKMARKS"]}:', '+30:'), img=img)
    check('Settings > Bookmarks lists them (2)', d['screen'] == SCR['BOOKMARKS'] and d['count'] == 2 and d['bookmarks'] == 2,
          f"screen {d['screen']} count {d['count']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:A', f'w{SCR["BOOKMARKS"]}:', '+20:A', '+60:'), img=img)
    check('A on a bookmark opens the article', d['screen'] == SCR['ARTICLE'] and d['article'] == ab, f"screen {d['screen']} article {d['article']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:A', f'w{SCR["BOOKMARKS"]}:', '+20:A:10', '+0:A+DOWN:4', '+0:A:10', '+40:'), img=img)
    bm = common.card_read(img, f'/gbawiki/{c.name}.bmk', c.work)
    check('A held + Down moves the bookmark down (saved), the list stays open', d['screen'] == SCR['BOOKMARKS'] and d['sel'] == 1
          and d['bookmarks_moved'] == 1 and bm == f'{t}\nABBA\n'.encode(), f"screen {d['screen']} sel {d['sel']} file {bm!r}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:A', f'w{SCR["BOOKMARKS"]}:', '+20:DOWN', '+10:A:10', '+0:A+UP:4', '+0:A:10', '+40:'), img=img)
    bm = common.card_read(img, f'/gbawiki/{c.name}.bmk', c.work)
    check('A held + Up moves it back up', d['sel'] == 0 and bm == b'ABBA\n' + (t + '\n').encode(), f"sel {d['sel']} file {bm!r}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:A', f'w{SCR["BOOKMARKS"]}:', '+20:START', f'w{SCR["CONFIRM"]}:',
                   '+20:A', f'w{SCR["BOOKMARKS"]}:', '+30:'), img=img)
    check('START on a bookmark asks; No keeps it', d['count'] == 2 and d['bookmarks_deleted'] == 0, f"count {d['count']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:A', f'w{SCR["BOOKMARKS"]}:', '+20:START', f'w{SCR["CONFIRM"]}:',
                   '+20:DOWN', '+10:A', f'w{SCR["BOOKMARKS"]}:', '+30:'), img=img)
    bm = common.card_read(img, f'/gbawiki/{c.name}.bmk', c.work)
    check('Yes deletes it (saved on the card)', d['count'] == 1 and bm == (t + '\n').encode(), f"count {d['count']} file {bm!r}")
    common.make_card(img, c.work, editions=[(c.edition, c.name)])      # (a clean card for the other tests)


def t_bm_limits(c):
    """2.7: 100 bookmarks; a file with more lines (edited on a PC) keeps them when bookmarks change."""
    lines = [f'Title {i:03d}' for i in range(103)]
    img = common.make_card(c.work / 'card-bm.img', c.work, editions=[(c.edition, c.name)],
                           extra={f'/gbawiki/{c.name}.bmk': ''.join(t + '\n' for t in lines).encode()})
    open_bm = keys('+60:START+B', f'w{SETTINGS}:', '+20:A', f'w{SCR["BOOKMARKS"]}:')
    d = c.run(keys(open_bm, '+30:'), img=img)
    check('a file of 103 lines: 100 bookmarks listed', d['count'] == 100 and d['bookmarks'] == 100, f"count {d['count']}")
    d = c.run(keys(open_bm, '+20:START', f'w{SCR["CONFIRM"]}:', '+20:DOWN', '+10:A', f'w{SCR["BOOKMARKS"]}:', '+30:'), img=img)
    bm = common.card_read(img, f'/gbawiki/{c.name}.bmk', c.work)
    want = ''.join(t + '\n' for t in lines[1:]).encode()
    check('deleting one keeps the lines not listed; the next one moves into the list (100 again)',
          bm == want and d['count'] == 100 and d['bookmarks_deleted'] == 1, f"count {d['count']} file {len(bm or b'')}/{len(want)} bytes")
    d = c.run(keys(open_bm, '+20:A:10', '+0:A+DOWN:4', '+0:A:10', '+40:'), img=img)
    bm = common.card_read(img, f'/gbawiki/{c.name}.bmk', c.work)
    want = ''.join(t + '\n' for t in [lines[2], lines[1]] + lines[3:]).encode()
    check('moving one keeps them too', bm == want and d['bookmarks_moved'] == 1, f"file {len(bm or b'')}/{len(want)} bytes")
    d = c.run(keys('+60:', open_article('abba'), '+20:START', f'w{SCR["MESSAGE"]}:', '+30:'), img=img)
    bm2 = common.card_read(img, f'/gbawiki/{c.name}.bmk', c.work)
    check('START with 100 bookmarks: a message, nothing added', d['screen'] == SCR['MESSAGE'] and d['bookmarked'] == 0 and bm2 == bm,
          f"screen {d['screen']} bookmarked {d['bookmarked']}")
    # long titles fill the 8 KB of titles before 100: the rest stays in the file the same way
    long_ = [f'Long {i:03d} ' + 'x' * 110 for i in range(80)]          # (119 bytes + the line end)
    img = common.make_card(c.work / 'card-bm.img', c.work, editions=[(c.edition, c.name)],
                           extra={f'/gbawiki/{c.name}.bmk': ''.join(t + '\n' for t in long_).encode()})
    fit = 8192 // 120
    d = c.run(keys(open_bm, '+30:'), img=img)
    check(f'80 very long titles: the {fit} that fit in 8 KB are listed', d['count'] == fit, f"count {d['count']}")
    d = c.run(keys(open_bm, '+20:START', f'w{SCR["CONFIRM"]}:', '+20:DOWN', '+10:A', f'w{SCR["BOOKMARKS"]}:', '+30:'), img=img)
    bm = common.card_read(img, f'/gbawiki/{c.name}.bmk', c.work)
    check('... deleting one keeps the other 79 in the file', bm == ''.join(t + '\n' for t in long_[1:]).encode() and d['count'] == fit,
          f"count {d['count']} file {len(bm or b'')} bytes")
    common.make_card(img, c.work, editions=[(c.edition, c.name)])


def hist_ids(h):
    """The article numbers in a history file (newest first), or None."""
    if not h or len(h) < 512 or h[:4] != b'GWH2':
        return None
    n, = struct.unpack_from('<I', h, 8)
    return list(struct.unpack_from(f'<{n}I', h, 112))


def hist_titles(h):
    n, = struct.unpack_from('<I', h, 8)
    return [h[512 + 128 * s:512 + 128 * s + 128].split(b'\0')[0].decode() for s in h[12:12 + n]]


def t_history(c):
    img = common.make_card(c.work / 'card-hist0.img', c.work, editions=[(c.edition, c.name)])   # (its own card: an empty history)
    t = pick_article(c)[0]
    ab = c.aid('ABBA')
    c.run(keys('+60:', open_article(t), '+30:'), img=img)
    d = c.run(keys('+60:', open_article('abba'), '+30:'), img=img)
    h = common.card_read(img, f'/gbawiki/{c.name}.hst', c.work)
    ids = hist_ids(h)
    check('opened articles are saved in the history, newest first', ids == [ab, c.aid(t)] and d['history_count'] == 2
          and hist_titles(h) == ['ABBA', c.wiki.record(c.aid(t))[0]], repr(ids))
    sv = d['hist_save_cycles']
    check(f'saving the history takes {sv / 16.78e3:.1f} ms (opening the article: {d["open_cycles_max"] / 16.78e3:.1f} ms)',
          sv < 16.78e6 * 0.05, f'{sv} cycles')
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+10:A', f'w{SCR["HISTORY"]}:', '+30:'), img=img)
    check('Settings > History lists them (2), newest on top', d['screen'] == SCR['HISTORY'] and d['count'] == 2 and d['sel'] == 0,
          f"screen {d['screen']} count {d['count']}")
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+10:A', f'w{SCR["HISTORY"]}:', '+20:DOWN', '+10:A', '+60:'), img=img)
    check('A opens an article from the history', d['history_opened'] == 1 and d['article'] == c.aid(t)
          and d['screen'] in (SCR['ARTICLE'], SCR['READER']), f"opened {d['history_opened']} article {d['article']}")
    h = common.card_read(img, f'/gbawiki/{c.name}.hst', c.work)
    check('... and it moves to the top', hist_ids(h) == [c.aid(t), ab], repr(hist_ids(h)))
    open_h = keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+10:A', f'w{SCR["HISTORY"]}:')
    d = c.run(keys(open_h, '+20:START', f'w{SCR["CONFIRM"]}:', '+20:A', f'w{SCR["HISTORY"]}:', '+30:'), img=img)
    check('START in the history: a choice; Cancel keeps everything', d['count'] == 2 and d['history_count'] == 2, f"count {d['count']}")
    d = c.run(keys(open_h, '+20:START', f'w{SCR["CONFIRM"]}:', '+20:DOWN', '+10:A', f'w{SCR["HISTORY"]}:', '+30:'), img=img)
    h = common.card_read(img, f'/gbawiki/{c.name}.hst', c.work)
    check('Delete this one: the entry leaves the list (saved), the list stays open', d['screen'] == SCR['HISTORY'] and d['count'] == 1
          and hist_ids(h) == [ab] and hist_titles(h) == ['ABBA'], f"screen {d['screen']} count {d['count']} {hist_ids(h)}")
    c.run(keys('+60:', open_article(t), '+30:'), img=img)
    h = common.card_read(img, f'/gbawiki/{c.name}.hst', c.work)
    check('... a new article then takes a free title slot', hist_ids(h) == [c.aid(t), ab]
          and hist_titles(h) == [c.wiki.record(c.aid(t))[0], 'ABBA'], f"{hist_ids(h)} {hist_titles(h) if h else None}")
    clear = keys(open_h, '+20:START', f'w{SCR["CONFIRM"]}:', '+20:DOWN', '+10:DOWN', '+10:A', f'w{SCR["CONFIRM"]}:')
    d = c.run(keys(clear, '+20:A', f'w{SCR["HISTORY"]}:', '+30:'), img=img)
    check('Clear history asks again; No keeps it', d['count'] == 2 and d['history_count'] == 2
          and common.card_read(img, f'/gbawiki/{c.name}.hst', c.work) is not None, f"count {d['count']}")
    d = c.run(keys(clear, '+20:DOWN', '+10:A', f'w{SCR["HISTORY"]}:', '+30:'), img=img)
    check('Yes clears it (the file is deleted), the list stays open, empty', d['screen'] == SCR['HISTORY'] and d['count'] == 0
          and d['history_count'] == 0 and common.card_read(img, f'/gbawiki/{c.name}.hst', c.work) is None,
          f"screen {d['screen']} count {d['count']}")
    c.run(keys('+60:', open_article('abba'), '+30:'), img=img)
    h = common.card_read(img, f'/gbawiki/{c.name}.hst', c.work)
    check('... and starts again with the next article', hist_ids(h) == [ab], repr(hist_ids(h)))
    # a full history (100): the oldest goes; paging through the full list stays quick
    full = [i for i in range(1, c.wiki.articles, max(1, c.wiki.articles // 120)) if i != ab][:100]
    img2 = c.work / 'card-hist.img'
    slots = list(range(99, -1, -1))   # (slots in another order than the list)
    hf = bytearray(512 + 128 * 100)
    hf[:12] = b'GWH2' + struct.pack('<II', c.wiki.articles, 100)
    hf[12:112] = bytes(slots)
    hf[112:512] = struct.pack('<100I', *full)
    for i, a in enumerate(full):
        tt = c.wiki.record(a)[0].encode()[:127]
        hf[512 + 128 * slots[i]:512 + 128 * slots[i] + len(tt)] = tt
    common.make_card(img2, c.work, editions=[(c.edition, c.name)], extra={f'/gbawiki/{c.name}.hst': bytes(hf)})
    d = c.run(keys('+60:', open_article('abba'), '+30:'), img=img2)
    h = common.card_read(img2, f'/gbawiki/{c.name}.hst', c.work)
    ids = hist_ids(h)
    tl = hist_titles(h)
    check('a full history keeps 100: the new one on top, the oldest gone (its slot reused)', len(ids) == 100 and ids[0] == ab
          and ids[1:] == full[:99] and tl[0] == 'ABBA' and tl[1] == c.wiki.record(full[0])[0], f'{len(ids)} {ids[:2]} {tl[:2]}')
    d = c.run(keys('+60:START+B', f'w{SETTINGS}:', '+20:DOWN', '+10:A', f'w{SCR["HISTORY"]}:', *(['+12:RIGHT'] * 12), '+30:'), img=img2)
    rc = d['hist_row_cycles']
    check(f'100 entries: the list pages to the end; a row takes {rc / 16.78e3:.1f} ms at most', d['count'] == 100 and d['sel'] >= 90
          and rc < 16.78e6 * 0.02, f"count {d['count']} sel {d['sel']} {rc} cycles")


def t_fold(c):
    for typed, want in (('afc wimbledon', 'A.F.C. Wimbledon'), ('afcwimbledon', 'A.F.C. Wimbledon'), ('zurich', 'Zürich'),
                        ('abba', 'ABBA')):
        if c.aid(want) is None:
            continue
        d = c.run(keys('+60:', open_article(typed), '+20:'))
        check(f'typing "{typed}" finds {want} (accents, spaces, dots do not matter)', d['article'] == c.aid(want),
              f"article {d['article']} want {c.aid(want)}")


TORN = ('Torn - ' + 'a power cut left this name half written, ' * 6)[:251] + '.txt'   # 255 characters: 19 entries, more than a sector


def t_torn(c):
    """exFAT: a power cut while a name is written leaves half an entry set in /gbawiki, and FatFs then
    fails every lookup that reaches it (no new file, so nothing is saved). The app repairs its folder at the start (exfat_repair) and reads and saves as before."""
    sys.path.insert(0, str(common.R / 'gbasd' / 'tests' / 'exfat_kit'))
    from exfat_read import Volume
    img = c.work / 'card-torn.img'
    common.make_card(img, c.work, editions=[(c.edition, c.name)], fs='exfat')
    env = dict(os.environ, LARGE_CARDS_BUILD=str(c.work / 'card-build'))

    def tool(*a):
        return subprocess.run([sys.executable, str(common.CARD_PY), 'tool', str(img), *map(str, a)], capture_output=True, text=True, env=env)
    src = c.work / 'torn.txt'
    src.write_bytes(b'x')
    r = tool('put', src, '/gbawiki/' + TORN)
    v = Volume(str(img))
    _, _, size, first, contiguous = v.find('/gbawiki')
    clusters = v.chain(first, size, contiguous)
    raw = v.data(first, size, contiguous)
    at = 0
    while raw[at] and not (raw[at] == 0x85 and raw[at + 1] == 18):   # the only one that long
        at += 32
    end, cut = at + 32 * 19, (at // 512 + 1) * 512
    ready = raw[at] == 0x85 and cut < end
    if ready:
        with open(img, 'r+b') as f:                  # the entries past the first sector were never written
            for off in range(cut, end, 32):
                k, inside = divmod(off, v.cluster)
                f.seek(v.base + v.heap + (clusters[k] - 2) * v.cluster + inside)
                f.write(bytes(32))
    broken = tool('put', src, '/gbawiki/new.txt').returncode != 0
    check('torn entry set in /gbawiki: FatFs alone cannot make a file there', ready and broken, f'{r.stderr[-200:]} ready {ready} broken {broken}')
    d = c.run(keys('+60:', open_article('abba'), '+20:'), img=img)
    check('the app repairs it at the start: the fact file opens, an article is read',
          d['wiki_ok'] == 1 and d['articles'] == c.wiki.articles and d['article'] == c.aid('ABBA'),
          f"ok {d['wiki_ok']} articles {d['articles']} error {d['error']}")
    h = common.card_read(img, f'/gbawiki/{c.name}.hst', c.work)
    check('and saves again (the history file)', bool(h) and h[:4] == b'GWH2', repr(h and h[:8]))


TESTS = dict(boot=lambda c: boot(c), pages=t_pages, sleep=t_sleep, search=t_search, cursor=t_results_cursor, fold=t_fold, reader=t_reader, glyphs=t_glyphs, arabic=t_arabic, links=t_links, backlink=t_backlink, bm_limits=t_bm_limits, display=t_display,
             settings=t_settings, resume=t_resume, listnav=t_listnav, bookmarks=t_bookmarks, history=t_history, torn=t_torn, models=t_models)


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
