"""gbawiki builder: a Wikipedia dump -> the card files in /gbawiki.

    python3 tools/build_wiki.py DUMP.xml.bz2 OUTDIR [--name enwiki] [--intro] [--limit N] [--jobs N]

DUMP is an official `*-pages-articles-multistream.xml.bz2` (or the plain
pages-articles one) from dumps.wikimedia.org. --intro keeps only each
article's Summary and Facts (the small Intro edition). Text: Wikipedia,
CC BY-SA 4.0. GPL-3.0-or-later.

Card files (little-endian), described in docs/FORMAT.md:
  NAME.inf       header: magic, counts, block size, parts, dictionary
  NAME.idx       titles and redirects sorted by folded key, 512-byte sectors
  NAME.art       per article: u64 offset of its record in the text stream
  NAME.blk       per compressed block: u16 part, u16 compressed size, u32 offset
  NAME-NNN.dat   compressed blocks (raw deflate, 32 KiB each, shared dictionary)
"""
import argparse, bz2, collections, html, multiprocessing as mp, os, re, struct, sys, time, unicodedata, zlib
import xml.etree.ElementTree as ET
from pathlib import Path

if sys.stderr is None:      # (a windowed app has none: the builder app)
    sys.stderr = open(os.devnull, "w")
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")

import mwparserfromhell as mw

BLOCK = 32768                     # uncompressed bytes per block
PART_MAX = 1000 * 1000 * 1000     # bytes per .dat part (FAT32 safe)
SECTOR = 512
MAGIC = b'GBAWIKI1'

# Control bytes inside section text (UTF-8 otherwise; never in normal text)
LINK_ON, LINK_OFF = 0x01, 0x02    # \x01 u16-link-index display-text \x02
ITEM = 0x03                       # a list item line starts with it
FACT_SEP, FACT_NEXT = 0x1F, 0x1E  # Facts row: label \x1F value [\x1E value ...]

# Section kinds in the article directory
K_SUMMARY, K_FACTS, K_SECTION = 0, 1, 2

DROP_SECTIONS = re.compile(r'^(references|notes|footnotes|sources|citations|bibliography|further reading|'
                           r'external links|other websites|gallery|works cited|notes and references|'
                           r'references and notes|related pages)$', re.I)
DROP_TAGS = {'ref', 'table', 'gallery', 'math', 'references', 'syntaxhighlight', 'source', 'timeline', 'score',
             'chem', 'ce', 'imagemap', 'mapframe', 'graph', 'templatestyles', 'hiero', 'inputbox', 'poem'}
FACT_BOX = re.compile(r'^(infobox|taxobox|speciesbox|automatic taxobox|subspeciesbox|chembox|drugbox|'
                      r'geobox)\b', re.I)
FACT_SKIP = re.compile(r'(^|_| )(image|img|caption|logo|alt|map|signature|footnote|footnotes|module|embed|'
                       r'coordinates|coords|pushpin|width|size|upright|bodystyle|style|class|color|colour|'
                       r'image_size|imagesize|mapsize|map_size|seal|flag|blank|child|onlysourced|nocat|'
                       r'background|bgcolou?r|qid|fetchwikidata|suppressfields|label_size|abovestyle|headerstyle|labelstyle|'
                       r'datastyle|belowstyle|titlestyle|subheaderstyle|image\d*|caption\d*)\d*$', re.I)
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
          'November', 'December']
LIST_TEMPLATES = {'plainlist', 'plain list', 'flatlist', 'flat list', 'ubl', 'unbulleted list', 'hlist',
                  'bulleted list', 'bull list', 'ublist', 'collapsible list', 'unordered list', 'ordered list',
                  'enum'}
WRAP_TEMPLATES = {'nowrap', 'nobr', 'small', 'smaller', 'big', 'larger', 'nobold', 'noitalic', 'nobreak',
                  'transl', 'transliteration', 'abbr', 'abbrlink', 'lang-x', 'keypress', 'not a typo',
                  'sic', 'linktext', 'em', 'strong', 'serif', 'sans-serif', 'mono', 'resize', 'center'}
DATE_TEMPLATES = {'birth date', 'birth date and age', 'death date', 'death date and age', 'start date',
                  'end date', 'start date and age', 'end date and age', 'dob', 'bda', 'dda', 'birth-date',
                  'film date', 'release date', 'date', 'dts', 'launch date', 'start and end dates',
                  'birth year and age', 'death year and age', 'b-da', 'd-da', 'dob and age'}


FOLD = 2      # search keys: 2 = letters and digits only (spaces and punctuation left out); 1 = 1.0's


def fold1(s):
    """1.0's search key: no accents, lower case, single spaces."""
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = s.casefold().replace('_', ' ')
    return ' '.join(s.split())


def keep(c):
    """A letter or digit for the search key (the GBA's wiki_fold() keeps the same)."""
    o = ord(c)
    if o < 0x80:
        return c.isalnum()
    return not (o <= 0xBF or o in (0xD7, 0xF7) or 0x2000 <= o <= 0x2BFF or 0x2E00 <= o <= 0x2E7F
                or 0x3000 <= o <= 0x303F or 0xFE30 <= o <= 0xFE4F or 0xFF00 <= o <= 0xFF0F
                or 0xFF1A <= o <= 0xFF20 or 0xFF3B <= o <= 0xFF40 or 0xFF5B <= o <= 0xFF65)


def fold(s):
    """Search key: no accents, lower case, only letters and digits ("A.F.C. Wimbledon" -> afcwimbledon,
    "Coca-Cola" -> cocacola); a title of symbols only keeps fold1()'s."""
    f = fold1(s)
    k = ''.join(c for c in f if keep(c))
    return k or f


def implicit_key(tb):
    """The key the GBA makes of an ASCII title when none is stored."""
    k = bytes(c for c in tb.lower() if chr(c).isalnum())
    return k or b' '.join(tb.lower().split())


# ---------------------------------------------------------------- wikitext -> text with marks

class Out:
    """Collects one section's text: words, links (to the article's link table), list items, newlines."""

    def __init__(self, links):
        self.parts, self.links, self.trail = [], links, False

    def text(self, s):
        if not s:
            return
        if self.trail:                       # "[[plant]]s": the letters after a link belong to it
            m = re.match(r'[a-z]+', s)
            if m:
                self.parts[-1] = self.parts[-1][:-1] + m.group(0) + chr(LINK_OFF)
                s = s[m.end():]
            self.trail = False
            if not s:
                return
        self.parts.append(s)

    def link(self, target, shown):
        self.trail = False
        shown = ' '.join(shown.replace('\u200b', '').replace('\u200e', '').replace('\ufeff', '').split())
        target = target.split('#')[0].strip().replace('_', ' ')
        if not shown:
            return
        if not target:                       # a link inside the page: just text
            self.parts.append(shown)
            return
        target = target[0].upper() + target[1:]
        i = self.links.setdefault(target, len(self.links))
        if i > 0xFFFF:
            self.parts.append(shown)
            return
        self.parts.append(chr(LINK_ON) + chr(0xE000 + i) + shown + chr(LINK_OFF))   # (index: a private char, packed later)
        self.trail = True

    def value(self):
        return ''.join(self.parts)


def tpl_name(t):
    return ' '.join(str(t.name).replace('_', ' ').split()).lower().strip()


def arg(t, k, default=''):
    k = str(k)
    return str(t.get(k).value).strip() if t.has(k) else default


def plain_value(code):
    """A small piece of wikicode as plain text (no marks)."""
    o = Out({})
    render(mw.parse(code) if isinstance(code, str) else code, o, plain=True)
    return clean_line(strip_marks(o.value()))


def strip_marks(s):
    return re.sub('\x01.', '', s).replace('\x02', '')


def fmt_date(y, m='', d=''):
    try:
        y = int(y)
    except ValueError:
        return ''
    try:
        m = int(m)
        if not 1 <= m <= 12:
            return str(y)
    except ValueError:
        return str(y)
    try:
        d = int(d)
        return f'{MONTHS[m - 1]} {d}, {y}'
    except ValueError:
        return f'{MONTHS[m - 1]} {y}'


def unit(u):
    """km2 -> km², m/s2 -> m/s², [[Kelvin|K]] -> K."""
    u = plain_value(u)
    return re.sub(r'(?<=[A-Za-z])([23])\b', lambda m: '²' if m.group(1) == '2' else '³', u)


def render_template(t, o, plain=False):
    """The common inline templates as text; everything else (navigation, citations, boxes) is left out."""
    n = tpl_name(t)
    pos = [str(p.value).strip() for p in t.params if not p.showkey]
    if n in ('convert', 'cvt'):
        if len(pos) >= 2:
            if len(pos) >= 4 and pos[1] in ('-', 'to', 'and', '–', 'and(-)', 'or', 'by', 'x', '×', '+/-', '±'):
                sep = {'-': '–', 'and(-)': 'and', 'x': '×'}.get(pos[1], pos[1])
                o.text(f'{pos[0]}{sep}{pos[2]} {pos[3]}' if sep in ('–', '×') else f'{pos[0]} {sep} {pos[2]} {pos[3]}')
            else:
                o.text(f'{pos[0]} {unit(pos[1])}')
        return
    if n in DATE_TEMPLATES:
        nums = [p for p in pos if re.fullmatch(r'-?\d{1,4}', p)]
        if n in ('death date and age', 'dda', 'd-da'):
            nums = nums[:3]
        if nums:
            o.text(fmt_date(*nums[:3]))
        elif pos:
            o.text(plain_value(pos[0]))
        return
    if n in LIST_TEMPLATES:
        items = []
        for p in t.params:
            if p.showkey:
                continue
            v = str(p.value)
            lines = [l for l in v.split('\n') if l.strip()]
            if any(l.lstrip().startswith(('*', '#')) for l in lines):
                items += [l.lstrip().lstrip('*#').strip() for l in lines if l.lstrip().startswith(('*', '#'))]
            elif v.strip():
                items.append(v.strip())
        for it in items:
            o.text('\n' + chr(ITEM))
            render(mw.parse(it), o, plain)
        o.text('\n')
        return
    if n in WRAP_TEMPLATES:
        if pos:
            render(mw.parse(pos[-1] if n in ('abbr',) and len(pos) > 1 else pos[0]) if n != 'abbr' else mw.parse(pos[0]), o, plain)
        return
    if n in ('lang', 'langx', 'lang-x') or n.startswith('lang-') or n.startswith('langx'):
        if n in ('lang', 'langx') and len(pos) >= 2:
            render(mw.parse(pos[1]), o, plain)
        elif pos:
            render(mw.parse(pos[0]), o, plain)
        return
    if n in ('ill', 'interlanguage link', 'interlanguage link multi'):
        if pos:
            o.link(pos[0], plain_value(arg(t, 'lt') or pos[0]))
        return
    if n in ('main', 'see also', 'further', 'details', 'about', 'for', 'redirect', 'distinguish', 'other uses',
             'hatnote'):
        return
    if n in ('ndash', '–'):
        o.text('–')
    elif n in ('mdash', '—'):
        o.text('—')
    elif n in ('nbsp', 'spaces'):
        o.text(' ')
    elif n in ('sfrac', 'frac', 'fraction'):
        o.text('/'.join(pos[-2:]) if len(pos) >= 2 else ''.join(pos))
    elif n in ('circa', 'c.'):
        o.text('c. ' + (pos[0] if pos else ''))
    elif n in ('val',):
        if pos:
            v = pos[0] + (' ± ' + pos[1] if len(pos) > 1 else '')
            if t.has('e'):
                v += '×10^' + arg(t, 'e').replace('−', '-')
            u = arg(t, 'u') or arg(t, 'ul')
            o.text(v + (' ' + unit(u) if u else ''))
    elif n in ('coord',):
        return
    elif n in ('as of',):
        if pos:
            o.text('As of ' + fmt_date(*pos[:3]))
    elif n in ('lit', 'literally'):
        if pos:
            o.text('lit. "' + plain_value(pos[0]) + '"')
    elif n in ('snd', 'spaced ndash', 'spaced en dash'):
        o.text(' – ')
    elif n in ('sup', 'sub'):
        if pos:
            o.text(pos[0])
    elif n in ('flagicon', 'flag icon', 'flagdeco'):
        return
    elif n in ('flag', 'flagcountry', 'flagu', 'country'):
        if pos:
            o.link(pos[0], pos[0])
    elif n in ('gbp', '£'):
        o.text('£' + (pos[0] if pos else ''))
    elif n in ('us$', 'usd'):
        o.text('US$' + (pos[0] if pos else ''))
    elif n in ('€', 'euro'):
        o.text('€' + (pos[0] if pos else ''))


def render(code, o, plain=False):
    for node in code.nodes:
        if isinstance(node, mw.nodes.Text):
            o.text(node.value)
        elif isinstance(node, mw.nodes.Wikilink):
            title = str(node.title).strip()
            low = title.lower().lstrip(':')
            if re.match(r'(file|image|category|media|wp|wikipedia|template|help|portal|draft|s|wikt|wiktionary|'
                        r'commons|q|n|b|v|voy|species|d|m|meta|mw|special|user|talk|[a-z]{2,3}(-[a-z]+)?)\s*:', low):
                if re.match(r'(wikt|wiktionary|[a-z]{2,3})\s*:', low) and node.text is not None:
                    o.text(plain_value(node.text))
                continue
            shown = plain_value(node.text) if node.text is not None else title.split('#')[0] if '#' not in title[:1] else title[1:]
            if plain:
                o.text(shown)
            else:
                o.link(title, shown)
        elif isinstance(node, mw.nodes.ExternalLink):
            if node.title is not None:
                o.text(plain_value(node.title))
        elif isinstance(node, mw.nodes.Template):
            render_template(node, o, plain)
        elif isinstance(node, mw.nodes.Tag):
            tag = str(node.tag).lower()
            if tag in DROP_TAGS:
                continue
            if tag == 'br':
                o.text('\n')
            elif tag == 'li':
                o.text('\n' + chr(ITEM))
            elif tag in ('dt', 'dd'):
                o.text('\n')
            elif node.contents is not None:
                if tag in ('p', 'div', 'blockquote'):
                    o.text('\n')
                render(node.contents, o, plain)
                if tag in ('p', 'div', 'blockquote'):
                    o.text('\n')
        elif isinstance(node, mw.nodes.HTMLEntity):
            o.text(node.normalize())
        elif isinstance(node, mw.nodes.Heading):
            o.text('\n' + plain_value(node.title) + '\n')
        # comments, arguments: nothing


def clean_line(s):
    s = s.replace(' ', ' ').replace('​', '').replace('\t', ' ')
    s = re.sub(r'[ ]{2,}', ' ', s)
    s = re.sub(r'\(\s*[,;]?\s*\)', '', s)              # "( )" left by removed templates
    s = re.sub(r'\(\s*[,;]\s*', '(', s)
    s = re.sub(r'\s+([,.;:!?)])', r'\1', s)
    s = re.sub(r'([(])\s+', r'\1', s)
    return s.strip()


def clean_text(s):
    """Paragraphs: one per line, list items keep their mark, no empty lines."""
    s = s.replace('\r', '')
    s = re.sub(r"'{2,}", '', s)                         # bold/italic quotes left in text
    out = []
    for line in s.split('\n'):
        item = line.lstrip().startswith(chr(ITEM))
        raw = line.lstrip()
        if not item and raw[:1] in ('*', '#'):           # wikitext list
            item, raw = True, raw.lstrip('*#:; ')
        elif not item and raw[:1] in (':', ';'):         # indent / definition
            raw = raw.lstrip(':; ')
        line = clean_line(raw.lstrip(chr(ITEM)))
        if re.fullmatch(r'[\W_]*', strip_marks(line)):
            continue
        out.append((chr(ITEM) if item else '') + line)
    return '\n'.join(out)


# ---------------------------------------------------------------- Facts (infobox)

def facts(box):
    rows = []
    labels = {}
    for p in box.params:
        k = str(p.name).strip()
        m = re.fullmatch(r'label(\d+)', k)
        if m:
            labels[m.group(1)] = plain_value(p.value)
    for p in box.params:
        if not p.showkey:
            continue
        k = str(p.name).strip()
        if FACT_SKIP.search(k) or re.fullmatch(r'(label|header|above|below|subheader|title|name)\d*', k):
            continue
        m = re.fullmatch(r'data(\d+)', k)
        label = labels.get(m.group(1), '') if m else k.replace('_', ' ').strip()
        if not label:
            continue
        label = label[0].upper() + label[1:]
        o = Out({})
        render(p.value, o, plain=True)
        v = o.value().replace('\r', '')
        vals = []
        for line in v.split('\n'):
            line = clean_line(strip_marks(line).lstrip(chr(ITEM)).lstrip('*#:; '))
            line = re.sub(r"'{2,}", '', line)
            if line and not re.fullmatch(r'[\W_]*', line):
                vals.append(line)
        if len(vals) == 1 and vals[0].lower() in ('yes', 'no', 'y', 'n', 'true', 'false', 'none', 'off', 'on'):
            continue                                  # layout switches, not facts
        if vals and len(label) <= 40:
            rows.append((label, vals))
    return rows


def box_name(box):
    n = str(box.name).strip()
    m = re.match(r'(?i)infobox\s*(.*)', n)
    return (m.group(1) if m else n).strip()


# ---------------------------------------------------------------- one article

def article(title, wikitext, intro=False):
    """-> (sections, links): sections are (kind, level, name, text); links the target titles in order."""
    code = mw.parse(wikitext)
    links = {}
    box = None
    for t in code.filter_templates(recursive=False):
        if FACT_BOX.match(tpl_name(t)):
            box = t
            break
    secs = []
    if box is not None:
        rows = facts(box)
        if rows:
            secs.append((K_FACTS, 0, 'Facts', '\n'.join(l + chr(FACT_SEP) + chr(FACT_NEXT).join(v) for l, v in rows)))
    # split at headings (level 2 = section, 3.. = subsection)
    cur_name, cur_level, cur_nodes = 'Summary', 0, []
    chunks = []
    for node in code.nodes:
        if isinstance(node, mw.nodes.Heading):
            chunks.append((cur_level, cur_name, cur_nodes))
            cur_name, cur_level, cur_nodes = plain_value(node.title), min(node.level - 1, 3), []
            if intro:
                break
        else:
            cur_nodes.append(node)
    else:
        chunks.append((cur_level, cur_name, cur_nodes))
    if intro and not chunks:
        chunks.append((0, 'Summary', cur_nodes))
    body = []
    for level, name, nodes in chunks:
        if level and DROP_SECTIONS.match(name.strip()):
            body.append(None)
            continue
        o = Out(links)
        render(mw.wikicode.Wikicode(nodes), o)
        text = clean_text(o.value())
        body.append((K_SUMMARY if level == 0 else K_SECTION, max(level - 1, 0) if level else 0, name, text))
    # a dropped section takes its subsections with it; empty sections stay only when a kept subsection follows
    kept, drop_level = [], None
    for s in body:
        if s is None:
            drop_level = 0
            continue
        if drop_level is not None and s[1] > drop_level:
            continue
        drop_level = None
        kept.append(s)
    out = []
    for i, s in enumerate(kept):
        if s[3] or s[0] == K_SUMMARY or (i + 1 < len(kept) and kept[i + 1][1] > s[1] and kept[i + 1][0] == K_SECTION):
            out.append(s)
    if box is not None and secs:
        out = out[:1] + secs + out[1:]
    if out and out[0][0] == K_SUMMARY and not out[0][3] and len(out) > 1:
        out = out[1:]                                  # no introduction: start at Facts or the first section
    used = {}
    for s in out:
        for m in re.finditer('\x01(.)', s[3]):
            used[ord(m.group(1)) - 0xE000] = True
    order = sorted(used)
    remap = {old: new for new, old in enumerate(order)}
    names = {i: t for t, i in links.items()}
    fixed = [(k, lv, nm, re.sub('\x01(.)', lambda m: '\x01' + chr(0xE000 + remap[ord(m.group(1)) - 0xE000]), tx))
             for k, lv, nm, tx in out]
    return fixed, [names[i] for i in order]


def pack_text(s):
    """Section text -> bytes: UTF-8 with the link index as 2 bytes after \x01."""
    out = bytearray()
    i = 0
    for m in re.finditer('\x01(.)', s):
        out += s[i:m.start()].encode('utf-8')
        out += bytes([LINK_ON]) + struct.pack('<H', ord(m.group(1)) - 0xE000)
        i = m.end()
    out += s[i:].encode('utf-8')
    return bytes(out)


def record(title, secs, links):
    """The article's record in the text stream: title, links, directory, then the section texts."""
    tb = title.encode('utf-8')[:255]
    head = bytearray([len(tb)]) + tb
    head += struct.pack('<H', len(links))
    for l in links:
        b = l.encode('utf-8')[:255]
        head += bytes([len(b)]) + b
    texts = [pack_text(s[3]) for s in secs]
    head += bytes([len(secs)])
    dir_size = sum(1 + 1 + 1 + len(s[2].encode('utf-8')[:255]) + 4 + 4 for s in secs)
    at = len(head) + dir_size
    for s, t in zip(secs, texts):
        nb = s[2].encode('utf-8')[:255]
        head += bytes([s[0], s[1], len(nb)]) + nb + struct.pack('<II', at, len(t))
        at += len(t)
    return bytes(head) + b''.join(texts)


def work(item):
    title, wikitext, intro = item
    try:
        secs, links = article(title, wikitext, intro)
    except Exception as ex:                            # a page the parser can't handle: kept as a stub
        print(f'  ! {title}: {ex}', file=sys.stderr)
        return title, None
    if not secs or not any(s[3] for s in secs):
        return title, None
    return title, record(title, secs[:255], links)


def task(t):
    """A worker's share: ('pages', [(title, redirect target, wikitext)]) or ('streams', bz2 bytes of whole
    multistream streams, intro). -> [(title, redirect target or None, record or None)] in dump order."""
    if t[0] == 'pages':
        items, intro = t[1], t[2]
    else:
        items, intro = list(stream_pages(t[1])), t[2]
    out = []
    for title, target, text in items:
        if target is not None:
            out.append((title, target, None))
        else:
            out.append((title, None, work((title, text, intro))[1]))
    return out


def stream_pages(data):
    """The articles (namespace 0) in bz2 bytes holding one or more whole multistream streams."""
    xml = []
    while data:
        d = bz2.BZ2Decompressor()
        xml.append(d.decompress(data))
        data = d.unused_data
    x = b''.join(xml).replace(b'</mediawiki>', b'')
    root = ET.fromstring(b'<r>' + x + b'</r>')
    for el in root.iter('page'):
        if el.findtext('ns') == '0':
            red = el.find('redirect')
            yield (el.findtext('title') or '', red.get('title') if red is not None else None,
                   el.findtext('revision/text') or '')


def deflate_block(chunk, zdict):
    c = zlib.compressobj(9, zlib.DEFLATED, -15, 9, zlib.Z_DEFAULT_STRATEGY, zdict=zdict) if zdict \
        else zlib.compressobj(9, zlib.DEFLATED, -15, 9)
    return c.compress(chunk) + c.flush()


def stream_offsets(index):
    """The start of every stream in a multistream dump, from its index (...-multistream-index.txt.bz2)."""
    offs = set()
    with (bz2.open(index, 'rt', encoding='utf-8') if str(index).endswith('.bz2') else open(index, encoding='utf-8')) as f:
        for line in f:
            k = line.find(':')
            if k > 0:
                offs.add(int(line[:k]))
    return sorted(offs)


def make_multistream(src, dst, index, per=100):
    """A multistream copy of a plain dump (tests): header stream, streams of PER pages, footer; and its index."""
    x = bz2.open(src).read() if str(src).endswith('.bz2') else open(src, 'rb').read()
    first = x.index(b'<page>')
    end = x.rindex(b'</page>') + len(b'</page>')
    head, tail = x[:first], x[end:]
    pages = re.findall(rb'<page>.*?</page>', x[first:end], re.S)
    lines = []
    with open(dst, 'wb') as f:
        f.write(bz2.compress(head))
        for i in range(0, len(pages), per):
            at = f.tell()
            for pg in pages[i:i + per]:
                m = re.search(rb'<title>(.*?)</title>', pg, re.S)
                lines.append(f'{at}:{i}:{html.unescape(m.group(1).decode())}\n')
            f.write(bz2.compress(b'\n'.join(pages[i:i + per]) + b'\n'))
        f.write(bz2.compress(tail))
    with bz2.open(index, 'wt', encoding='utf-8') as f:
        f.writelines(lines)


# ---------------------------------------------------------------- dump reading

_RAW = None    # the dump file being read (read_fraction())
_POOL = None   # the worker processes of the build running (the builder app stops them on Cancel)


_MS = None    # [bytes done, bytes in all] of a multistream build
FINISHING = False   # True while the search index is made (after every article is read)


def read_fraction():
    """How much of the dump the running build has read (0..1)."""
    if FINISHING:
        return 1.0
    if _MS:
        return _MS[0] / max(1, _MS[1])
    try:
        return _RAW.tell() / max(1, os.fstat(_RAW.fileno()).st_size)
    except Exception:
        return 0.0


def pages(path):
    global _RAW
    ns = None
    raw = _RAW = open(path, 'rb')
    f = bz2.open(raw) if str(path).endswith('.bz2') else raw
    try:
        for ev, el in ET.iterparse(f, events=('end',)):
            if ns is None:
                ns = el.tag[:el.tag.index('}') + 1] if el.tag.startswith('{') else ''
            if el.tag == ns + 'page':
                if el.findtext(ns + 'ns') == '0':
                    red = el.find(ns + 'redirect')
                    yield (el.findtext(ns + 'title') or '', red.get('title') if red is not None else None,
                           el.findtext(f'{ns}revision/{ns}text') or '')
                el.clear()
    finally:
        # Close the dump as soon as reading ends (also on a stop or --limit): on Windows an open
        # file can't be deleted, and the builder app deletes the download when done.
        if f is not raw:
            f.close()
        raw.close()
        if _RAW is raw:
            _RAW = None


# ---------------------------------------------------------------- writing

class Blocks:
    """The text stream cut into 32 KiB blocks, each raw-deflated with the shared dictionary, into 1 GB parts."""

    def __init__(self, out, name, zdict, pool=None, ahead=8):
        self.out, self.name, self.zdict = out, name, zdict
        self.pool, self.ahead, self.pending = pool, ahead, collections.deque()   # (blocks compressed by the workers, in order)
        self.buf = bytearray()
        self.pos = 0                                   # bytes of the stream so far
        self.table = []
        self.part, self.part_size, self.f = -1, PART_MAX, None
        self.raw = self.packed = 0

    def write(self, b):
        at = self.pos
        self.buf += b
        self.pos += len(b)
        while len(self.buf) >= BLOCK:
            self.flush(bytes(self.buf[:BLOCK]))
            del self.buf[:BLOCK]
        return at

    def flush(self, chunk):
        if self.pool is None:
            return self.put(len(chunk), deflate_block(chunk, self.zdict))
        self.pending.append((len(chunk), self.pool.apply_async(deflate_block, (chunk, self.zdict))))
        self.drain(self.ahead)

    def drain(self, keep=0):
        while self.pending and (len(self.pending) > keep or self.pending[0][1].ready()):
            n, r = self.pending.popleft()
            self.put(n, r.get())

    def put(self, n, z):
        if self.part_size + len(z) > PART_MAX:
            if self.f:
                self.f.close()
            self.part += 1
            self.f = open(self.out / f'{self.name}-{self.part:03d}.dat', 'wb')
            self.part_size = 0
        self.table.append(struct.pack('<HHI', self.part, len(z) & 0xFFFF, self.part_size))
        assert len(z) < 65536
        self.f.write(z)
        self.part_size += len(z)
        self.raw += n
        self.packed += len(z)

    def close(self):
        if self.buf:
            self.flush(bytes(self.buf))
            self.buf.clear()
        self.drain()
        if self.f:
            self.f.close()


def make_dict(samples, size=BLOCK):
    """A preset dictionary from common substrings of sample records (most frequent first, at the end)."""
    from collections import Counter
    cnt = Counter()
    for s in samples:
        for i in range(0, len(s) - 16, 7):
            cnt[s[i:i + 16]] += 1
    out = bytearray()
    seen = set()
    for chunk, n in cnt.most_common():
        if n < 3 or len(out) >= size:
            break
        if chunk in seen:
            continue
        seen.add(chunk)
        out += chunk
    return bytes(out[:size])[::-1][::-1]


def write_index(out, name, entries):
    """entries: (key, title, article id, redirect). Sorted by key; packed into 512-byte sectors."""
    entries.sort(key=lambda e: (e[0].encode('utf-8'), e[3], e[1]))
    sectors = bytearray()
    cur = bytearray()
    for key, title, aid, red in entries:
        tb = title.encode('utf-8')[:255]
        kb = key.encode('utf-8')[:255]
        own = kb != implicit_key(tb) if all(c < 128 for c in tb) else True
        flags = (1 << 31 if red else 0) | (1 << 30 if own else 0)
        e = struct.pack('<I', aid | flags) + bytes([len(tb)]) + tb + ((bytes([len(kb)]) + kb) if own else b'')
        if len(cur) + len(e) + 4 > SECTOR:              # 4: the 0xFFFFFFFF end mark
            sectors += cur + b'\xff' * (SECTOR - len(cur))
            cur = bytearray()
        cur += e
    if cur:
        sectors += cur + b'\xff' * (SECTOR - len(cur))
    (out / f'{name}.idx').write_bytes(sectors)
    return len(sectors) // SECTOR


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('dump')
    ap.add_argument('out')
    ap.add_argument('--name', default='enwiki')
    ap.add_argument('--intro', action='store_true')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--jobs', type=int, default=mp.cpu_count())
    ap.add_argument('--no-dict', action='store_true')
    ap.add_argument('--label', default='', help='the name gbawiki shows, e.g. "Simple English Wikipedia"')
    ap.add_argument('--index', default='', help='a multistream dump\'s index (...-multistream-index.txt.bz2): '
                    'the workers then unpack the dump in parallel')
    build(ap.parse_args(argv))


def build(a, log=print, stop=lambda: False):
    """a: dump, out, name, intro, limit, jobs, no_dict, label (main()'s arguments). log(text): progress lines;
    stop(): True cancels (between articles). Returns the files made."""
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    global FINISHING
    FINISHING = False

    jobs = max(1, a.jobs)
    index = getattr(a, 'index', None)
    ready = getattr(a, 'ready', None)       # ready(a, b, stop): waits until bytes a..b of the dump are there (a download)

    def tasks():
        """The workers' shares in dump order."""
        if index:                              # multistream: the workers unpack whole streams themselves
            offs = stream_offsets(index)
            size = getattr(a, 'size', 0) or os.path.getsize(a.dump)
            global _MS
            _MS = [0, size]
            ends = offs[1:] + [size]
            with open(a.dump, 'rb') as f:
                i = 0
                while i < len(offs):
                    j = i + 1
                    while j < len(offs) and ends[j - 1] - offs[i] < (1 << 20) and j - i < 16:
                        j += 1
                    lo, hi = offs[i], ends[j - 1]
                    if ready:
                        ready(lo, hi, stop)
                    f.seek(lo)
                    yield ('streams', f.read(hi - lo), a.intro), hi
                    i = j
            return
        ps = pages(a.dump)
        try:
            batch = []
            for page in ps:
                batch.append(page)
                if len(batch) >= 64:
                    yield ('pages', batch, a.intro), 0
                    batch = []
            if batch:
                yield ('pages', batch, a.intro), 0
        finally:
            ps.close()      # closes the dump file (see pages())

    redirects, titles, offsets = [], [], []
    global _POOL, _MS
    pool = _POOL = mp.get_context('spawn').Pool(jobs)   # (spawn: safe beside the threads of a window)
    first = []
    blocks = None
    count = n = 0
    inflight = collections.deque()
    src = tasks()
    done = False
    try:
        while not done:
            while len(inflight) < jobs * 3:
                if stop():
                    raise KeyboardInterrupt('cancelled')
                t = next(src, None)
                if t is None:
                    break
                inflight.append((pool.apply_async(task, (t[0],)), t[1]))
            if not inflight:
                break
            r, upto = inflight.popleft()
            for title, target, rec in r.get():
                if target is not None:
                    redirects.append((title, target))
                    continue
                n += 1
                if a.limit and n > a.limit:
                    done = True
                    break
                if rec is None:
                    continue
                if blocks is None:                               # the first 2000 records make the dictionary
                    first.append((title, rec))
                    if len(first) < 2000:
                        continue
                    blocks = Blocks(out, a.name, None if a.no_dict else make_dict([r for _, r in first]), pool, jobs * 2)
                    for t, r_ in first:
                        titles.append(t)
                        offsets.append(blocks.write(r_))
                    first = None
                    continue
                titles.append(title)
                offsets.append(blocks.write(rec))
                count += 1
                if count % 20000 == 0:
                    log(f'  {len(titles)} articles, {blocks.packed / 1e6:.0f} MB, {time.time() - t0:.0f} s')
            if _MS and upto:
                _MS[0] = upto
        if blocks is None:
            blocks = Blocks(out, a.name, None if a.no_dict else make_dict([r for _, r in first]), pool, jobs * 2)
            for t, r_ in first:
                titles.append(t)
                offsets.append(blocks.write(r_))
        blocks.close()
    finally:
        src.close()
        pool.terminate() if done or stop() else pool.close()
        _MS = None
    zdict = blocks.zdict or b''

    FINISHING = True
    log(f'  every article read: {len(titles)} articles. Making the search index of {len(titles)} titles and '
        f'{len(redirects)} redirects (no progress shown; English takes about 15 minutes, more with little memory)...')
    ids = {t: i for i, t in enumerate(titles)}
    entries = [(fold(t), t, i, False) for i, t in enumerate(titles)]
    nred = 0
    for t, target in redirects:
        target = target.split('#')[0].strip()
        if target in ids and t not in ids:
            entries.append((fold(t), t, ids[target], True))
            nred += 1
    sectors = write_index(out, a.name, entries)
    (out / f'{a.name}.art').write_bytes(b''.join(struct.pack('<Q', o) for o in offsets))
    (out / f'{a.name}.blk').write_bytes(b''.join(blocks.table))
    inf = MAGIC + struct.pack('<IIIIIIII', len(titles), len(entries), sectors, len(blocks.table), blocks.part + 1,
                              BLOCK, len(zdict), 1 if a.intro else 0)
    name = a.name.encode()[:16]
    inf += bytes([len(name)]) + name.ljust(16, b'\0')
    label = (a.label or a.name).encode()[:47]
    inf = inf.ljust(60, b'\0') + struct.pack('<I', FOLD) + bytes([len(label)]) + label
    inf = inf.ljust(SECTOR, b'\0') + zdict
    (out / f'{a.name}.inf').write_bytes(inf)
    FINISHING = False
    # only the fact file's own files (not a download in the same folder: enwiki-latest-pages-...)
    files = sorted(f for f in out.iterdir() if f.name in {f'{a.name}{e}' for e in ('.inf', '.idx', '.art', '.blk')}
                   or re.fullmatch(re.escape(a.name) + r'-\d{3}\.dat', f.name))
    total = sum(f.stat().st_size for f in files)
    log(f'{len(titles)} articles, {nred} redirects, {len(blocks.table)} blocks: text {blocks.raw / 1e6:.1f} MB -> '
          f'{blocks.packed / 1e6:.1f} MB ({blocks.packed / max(blocks.raw, 1) * 100:.0f} %), all files '
          f'{total / 1e6:.1f} MB, {time.time() - t0:.0f} s')
    for f in files:
        log(f'  {f.name:18} {f.stat().st_size / 1e6:9.1f} MB')
    return files


if __name__ == '__main__':
    main()
