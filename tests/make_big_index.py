#!/usr/bin/env python3
"""Pads a fact file's search index with filler entries (keys "aaa...") so it has
more than 65536 sectors, like the English Wikipedia: tests/test_app.py --only search
on the result checks searching past sector 65535 (gbawiki 1.7 and older failed).

  python3 tests/make_big_index.py DIR NAME 1500000
"""
import struct, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import build_wiki as B
d, name, nfill = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
idx = (d / f'{name}.idx').read_bytes()
ents = []
for s in range(0, len(idx), 512):
    sec = idx[s:s + 512]; i = 0
    while i + 5 <= 512:
        v = struct.unpack_from('<I', sec, i)[0]
        if v == 0xFFFFFFFF: break
        tl = sec[i + 4]; tb = sec[i + 5:i + 5 + tl]; i += 5 + tl
        if v & 0x40000000: kl = sec[i]; kb = sec[i + 1:i + 1 + kl]; i += 1 + kl
        else: kb = B.implicit_key(tb)
        ents.append((kb.decode(), tb.decode(), v & 0x3FFFFFFF, bool(v >> 31)))
n0 = len(ents)
ents += [(f'aaa{n:09d}filler', f'Aaa{n:09d} filler', 0, True) for n in range(nfill)]
secs = B.write_index(d, name, ents)
inf = bytearray((d / f'{name}.inf').read_bytes())
struct.pack_into('<II', inf, 12, len(ents), secs)
(d / f'{name}.inf').write_bytes(inf)
print('entries', n0, '->', len(ents), 'sectors', secs)
