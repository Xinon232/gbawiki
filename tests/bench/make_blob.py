"""Takes N blocks from a built card directory into blob.bin for the GBA benchmark."""
import struct, sys, zlib
from pathlib import Path
d, name, n = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
inf = (d / f'{name}.inf').read_bytes()
dlen = struct.unpack_from('<I', inf, 8 + 24)[0]
zd = inf[512:512 + dlen]
blk = (d / f'{name}.blk').read_bytes()
dat = (d / f'{name}-000.dat').read_bytes()
total = len(blk) // 8
pick = [i * (total - 1) // max(n - 1, 1) for i in range(n)]
out = bytearray(struct.pack('<II', n, dlen)) + zd + b'\0' * (-dlen % 4)
for b in pick:
    part, size, off = struct.unpack_from('<HHI', blk, b * 8)
    z = dat[off:off + size]
    raw = zlib.decompressobj(-15, zdict=zd).decompress(z)
    s = 0
    for c in raw:
        s = (s * 31 + c) & 0xFFFFFFFF
    out += struct.pack('<III', len(z), len(raw), s) + z + b'\0' * (-len(z) % 4)
Path('blob.bin').write_bytes(out)
print(n, 'blocks,', len(out), 'bytes')
