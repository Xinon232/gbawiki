#!/usr/bin/env python3
"""halimj, 2026. GPL-3.0-or-later.
The section cleaning (app/src/clean.c) built on the PC and run over the
sections of a fact file that hold letters outside Latin/Greek/Cyrillic:
cleaning in place (as the GBA does) gives exactly the same text as cleaning
into a separate buffer, link bytes survive, no Arabic letter is left unshaped,
and the lam-alef ligature is used.

  python3 tests/test_clean.py EDITION_DIR NAME [--every N]"""
import argparse, struct, subprocess, sys, tempfile
from pathlib import Path

R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R / 'tools'))
import read_wiki

HARNESS = r'''
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "clean.h"
uint32_t clean_copy(const uint8_t *src, uint32_t len, uint8_t *dst);
uint32_t utf8_next(const char **s) {
  const unsigned char *p = (const unsigned char *)*s; unsigned a = p[0];
  if (a < 0x80) { *s += a ? 1 : 0; return a; }
  unsigned n = a >= 0xc2 && a <= 0xdf ? 1 : a >= 0xe0 && a <= 0xef ? 2 : a >= 0xf0 && a <= 0xf4 ? 3 : 0;
  if (!n) { *s += 1; return 0xfffd; }
  uint32_t cp = a & ((1u << (6 - n)) - 1);
  for (unsigned i = 1; i <= n; i++) { unsigned b = p[i]; if (b < 0x80 || b > 0xbf) { *s += 1; return 0xfffd; } cp = cp << 6 | (b & 63); }
  *s += n + 1; return cp;
}
/* (the GBA font: Latin, Greek, Cyrillic, CJK, kana, Hangul, the symbol pack) */
int txt_has(uint32_t c) {
  return c < 0x250 || (c >= 0x370 && c <= 0x4ff) || (c >= 0x2000 && c <= 0x206f) ||
         (c >= 0x20a0 && c <= 0x20cf) || (c >= 0x2100 && c <= 0x214f) || (c >= 0x3000 && c <= 0x30ff) ||
         (c >= 0x4e00 && c <= 0x9fef) || (c >= 0xac00 && c <= 0xd7a3);
}
static uint8_t a[70000], b[70000], c[70000];
int main(void) {
  uint32_t n, bad = 0, count = 0;
  while (fread(&n, 4, 1, stdin) == 1) {
    if (n > 49152 || fread(a, 1, n, stdin) != n) return 2;
    memcpy(b, a, n);
    uint32_t m = clean_copy(a, n, c), k = n;
    int cut = clean_section(b, &k, 49152);
    if (cut || k != m || memcmp(b, c, m)) { bad++; fprintf(stderr, "section %u: in place %u, copy %u, cut %d\n", count, k, m, cut); }
    fwrite(&m, 4, 1, stdout); fwrite(c, 1, m, stdout);
    count++;
  }
  fprintf(stderr, "%u sections, %u differ\n", count, bad);
  return bad != 0;
}
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('edition'); ap.add_argument('name')
    ap.add_argument('--every', type=int, default=1, help='every Nth article only')
    ap.add_argument('--all', action='store_true', help='every section, not only those with other scripts')
    ap.add_argument('--clean-c', default=str(R / 'app' / 'src' / 'clean.c'), help='the clean.c to build')
    ap.add_argument('--dump', help='write the cleaned sections to this file (to compare builds)')
    a = ap.parse_args()
    w = read_wiki.Wiki(a.edition, a.name)
    secs = []
    for aid in range(0, w.articles, a.every):
        try:
            t, links, ss = w.record(aid)
        except Exception:
            continue
        for s in ss:
            if not s[4]:
                continue
            raw = w.text(s)
            if (a.all or any(x >= 0xd8 for x in raw if x >= 0xc0)) and len(raw) <= 49152:
                secs.append(raw)
    print(f'{len(secs)} sections' + ('' if a.all else ' with letters beyond Latin/Greek/Cyrillic'))
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / 'h.c').write_text(HARNESS)
        exe = d / 'h'
        subprocess.run(['cc', '-O2', '-Wall', '-DCLEAN_TEST', f'-I{R / "app" / "src"}', f'-I{R / "app" / "vendor" / "superfw_font"}', d / 'h.c', a.clean_c,
                        '-o', exe], check=True)
        inp = b''.join(struct.pack('<I', len(s)) + s for s in secs)
        r = subprocess.run([exe], input=inp, capture_output=True)
        sys.stderr.write(r.stderr.decode()[-2000:])
        ok = r.returncode == 0
        out, p, left, ligs, shaped = r.stdout, 0, 0, 0, 0
        if a.dump:
            Path(a.dump).write_bytes(out)
        for raw in secs:
            m, = struct.unpack_from('<I', out, p); t = out[p + 4:p + 4 + m]; p += 4 + m
            assert raw.count(b'\x01') == t.count(b'\x01'), 'link bytes'
            s = t.decode('utf-8', 'replace')
            left += sum(1 for ch in s if 0x621 <= ord(ch) <= 0x64a)
            shaped += sum(1 for ch in s if 0xe800 <= ord(ch) < 0xe880)
            ligs += sum(1 for ch in s if 0xe800 + 119 <= ord(ch) <= 0xe800 + 126)
        print(f'shaped Arabic letters {shaped}, lam-alef {ligs}, Arabic letters left unshaped {left}')
        ok = ok and left == 0 and (a.all or (shaped > 0 and ligs > 0))
    print('PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
