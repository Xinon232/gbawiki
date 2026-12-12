"""Reads gbawiki card files back the way the GBA will: title search in the
sector index, the article's record from its blocks, one section.

    python3 tools/read_wiki.py OUTDIR "Spirit (rover)" [section number] [--name enwiki]
    python3 tools/read_wiki.py OUTDIR --prefix "spi"
    python3 tools/read_wiki.py OUTDIR --check         (every article decodes)
"""
import argparse, struct, sys, unicodedata, zlib
from pathlib import Path

SECTOR = 512


sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_wiki import fold, fold1, implicit_key   # noqa: E402


class Wiki:
    def __init__(self, d, name):
        self.d, self.name = Path(d), name
        inf = (self.d / f'{name}.inf').read_bytes()
        assert inf[:8] == b'GBAWIKI1'
        (self.articles, self.entries, self.sectors, self.nblocks, self.parts, self.block, dlen,
         self.intro) = struct.unpack_from('<8I', inf, 8)
        self.zdict = inf[SECTOR:SECTOR + dlen]
        self.fold, = struct.unpack_from('<I', inf, 60)
        self.label = inf[65:65 + inf[64]].decode() if self.fold >= 2 else name
        self.idx = open(self.d / f'{name}.idx', 'rb')
        self.art = open(self.d / f'{name}.art', 'rb')
        self.blk = (self.d / f'{name}.blk').read_bytes()
        self.dat = {}
        self.reads = 0
        self.cache = {}

    def sector(self, n):
        self.reads += 1
        self.idx.seek(n * SECTOR)
        b = self.idx.read(SECTOR)
        out, i = [], 0
        while i + 4 <= SECTOR:
            v, = struct.unpack_from('<I', b, i)
            if v == 0xFFFFFFFF:
                break
            tl = b[i + 4]
            title = b[i + 5:i + 5 + tl].decode('utf-8')
            i += 5 + tl
            if v & (1 << 30):
                kl = b[i]
                key = b[i + 1:i + 1 + kl].decode('utf-8')
                i += 1 + kl
            else:
                key = (implicit_key(title.encode()).decode() if self.fold >= 2 else title.lower())
            out.append((key, title, v & 0x3FFFFFFF, bool(v >> 31)))
        return out

    def find(self, query, n=8):
        """The first sector whose first key is >= query, one back; then the entries from query on."""
        q = fold(query).encode()
        lo, hi = 0, self.sectors - 1
        while lo < hi:                                    # last sector whose first key <= q
            mid = (lo + hi + 1) // 2
            if self.sector(mid)[0][0].encode() <= q:
                lo = mid
            else:
                hi = mid - 1
        res, s = [], lo
        while len(res) < n and s < self.sectors:
            for e in self.sector(s):
                if e[0].encode() >= q:
                    res.append(e)
            s += 1
        return res[:n]

    def block_data(self, b):
        if b in self.cache:
            return self.cache[b]
        part, size, off = struct.unpack_from('<HHI', self.blk, b * 8)
        if part not in self.dat:
            self.dat[part] = open(self.d / f'{self.name}-{part:03d}.dat', 'rb')
        f = self.dat[part]
        f.seek(off)
        z = f.read(size if size else 65536)
        d = zlib.decompressobj(-15, zdict=self.zdict) if self.zdict else zlib.decompressobj(-15)
        data = d.decompress(z)
        self.cache = {b: data}
        return data

    def stream(self, pos, n):
        out = bytearray()
        while len(out) < n:
            b, o = divmod(pos + len(out), self.block)
            data = self.block_data(b)
            if o >= len(data):
                break                                 # (the end of the stream)
            out += data[o:o + n - len(out)]
        return bytes(out)

    def record(self, aid):
        self.art.seek(aid * 8)
        pos, = struct.unpack('<Q', self.art.read(8))
        head = self.stream(pos, 4096)
        tl = head[0]
        title = head[1:1 + tl].decode()
        i = 1 + tl
        nl, = struct.unpack_from('<H', head, i)
        i += 2
        links = []
        for _ in range(nl):
            if i + 256 > len(head):
                head = self.stream(pos, len(head) * 2)
            ll = head[i]
            links.append(head[i + 1:i + 1 + ll].decode())
            i += 1 + ll
        if i + 300 * 64 > len(head):
            head = self.stream(pos, i + 300 * 64)
        ns = head[i]
        i += 1
        secs = []
        for _ in range(ns):
            kind, level, nl2 = head[i:i + 3]
            name = head[i + 3:i + 3 + nl2].decode()
            at, ln = struct.unpack_from('<II', head, i + 3 + nl2)
            i += 3 + nl2 + 8
            secs.append((kind, level, name, pos + at, ln))
        return title, links, secs

    def text(self, sec):
        return self.stream(sec[3], sec[4])


def show(text, links):
    out, i = [], 0
    while i < len(text):
        c = text[i]
        if c == 1:
            k, = struct.unpack_from('<H', text, i + 1)
            j = text.index(2, i + 3)
            out.append('[' + text[i + 3:j].decode() + ('' if links[k] == text[i + 3:j].decode() else ' -> ' + links[k]) + ']')
            i = j + 1
            continue
        if c == 3:
            out.append('  • ')
        elif c == 0x1F:
            out.append(' | ')
        elif c == 0x1E:
            out.append(' ; ')
        else:
            j = i
            while j < len(text) and text[j] not in (1, 3, 0x1E, 0x1F):
                j += 1
            out.append(text[i:j].decode('utf-8', 'replace'))
            i = j
            continue
        i += 1
    return ''.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dir')
    ap.add_argument('title', nargs='?')
    ap.add_argument('section', nargs='?', type=int)
    ap.add_argument('--name', default='enwiki')
    ap.add_argument('--prefix')
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    w = Wiki(a.dir, a.name)
    if a.check:
        bad = 0
        for aid in range(w.articles):
            try:
                t, links, secs = w.record(aid)
                for s in secs:
                    w.text(s).decode('utf-8', 'strict') if False else w.text(s)
            except Exception as ex:
                bad += 1
                print(aid, ex)
        print(f'{w.articles} articles read, {bad} bad')
        return
    if a.prefix:
        for e in w.find(a.prefix, 12):
            print(('  -> ' if e[3] else '     ') + e[1], e[2])
        print(f'({w.reads} sector reads)')
        return
    hits = w.find(a.title, 1)
    if not hits or hits[0][0] != fold(a.title):
        sys.exit('not found')
    title, links, secs = w.record(hits[0][2])
    print(f'== {title} ({w.reads} index sector reads, {len(links)} links)')
    if a.section is None:
        for n, s in enumerate(secs):
            print(f'{n:3} {"  " * s[1]}{s[2]}  ({s[4]} bytes)')
        return
    print(show(w.text(secs[a.section]), links))


if __name__ == '__main__':
    main()
