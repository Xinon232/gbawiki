/* halimj, 2026. GPL-3.0-or-later. See wiki.h. */
#include "wiki.h"
#include <string.h>
#include "ff.h"
#include "hw.h"
#include "fold_table.h"
#include "font.h"
#include "stats.h"
#include "miniz_tinfl.h"

#define DIR_NAME "/gbawiki"
#define SECTOR 512u
#define BLOCK 32768u
#define CLMT 128u                  /* cluster link map entries per file (fast seek; a contiguous file needs 4) */

struct wiki_info wiki;

struct sfile { FIL f; DWORD clmt[CLMT]; int open; };
static struct sfile f_idx, f_art, f_blk, f_dat;
static unsigned dat_part = 0xFFFFu;

/* inflating: the dictionary right before the output (one block) */
static uint8_t ibuf[BLOCK + BLOCK] __attribute__((aligned(4)));
#define OUT (ibuf + BLOCK)
static uint32_t out_block = 0xFFFFFFFFu, out_len;
static tinfl_decompressor dec;
static uint8_t zin[4096] __attribute__((aligned(4)));

static int sopen(struct sfile *s, const char *path) {
  if (s->open) { f_close(&s->f); s->open = 0; }
  if (f_open(&s->f, path, FA_READ) != FR_OK) return 0;
  s->open = 1;
  s->clmt[0] = CLMT;
  s->f.cltbl = s->clmt;
  if (f_lseek(&s->f, CREATE_LINKMAP) != FR_OK) s->f.cltbl = 0;   /* (too fragmented: plain seeks) */
  return 1;
}

static int sread(struct sfile *s, FSIZE_t at, void *dst, UINT n) {
  UINT got;
  if (f_lseek(&s->f, at) != FR_OK || f_read(&s->f, dst, n, &got) != FR_OK || got != n) return 0;
  return 1;
}

static char *path_of(char *o, const char *ext) {
  char *p = o;
  const char *d = DIR_NAME "/";
  while (*d) *p++ = *d++;
  for (const char *n = wiki.name; *n; ) *p++ = *n++;
  while ((*p++ = *ext++)) {}
  return o;
}

int wiki_editions(char names[][20], unsigned max) {
  DIR dir;
  FILINFO fi;
  if (f_opendir(&dir, DIR_NAME) != FR_OK) return -WE_NO_FOLDER;
  unsigned n = 0;
  while (n < max && f_readdir(&dir, &fi) == FR_OK && fi.fname[0]) {
    if ((fi.fattrib & AM_DIR) || fi.fname[0] == '.') continue;   /* (a Mac leaves "._NAME.inf" beside NAME.inf) */
    size_t l = strlen(fi.fname);
    if (l < 5 || l > 23) continue;
    const char *e = fi.fname + l - 4;
    if (!(e[0] == '.' && (e[1] | 32) == 'i' && (e[2] | 32) == 'n' && (e[3] | 32) == 'f')) continue;
    memcpy(names[n], fi.fname, l - 4);
    names[n][l - 4] = 0;
    n++;
  }
  f_closedir(&dir);
  /* sorted by name */
  for (unsigned i = 1; i < n; i++)
    for (unsigned j = i; j && strcmp(names[j - 1], names[j]) > 0; j--) {
      char t[20];
      memcpy(t, names[j], 20); memcpy(names[j], names[j - 1], 20); memcpy(names[j - 1], t, 20);
    }
  return n ? (int)n : -WE_NO_EDITION;
}

static uint32_t u32(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }

static void label_of(const uint8_t *h, char *out, unsigned max) {
  unsigned n = u32(h + 60) >= 2 ? h[64] : 0;
  if (n > 47) n = 47;
  if (n >= max) n = max - 1;
  if (n) { memcpy(out, h + 65, n); out[n] = 0; }
  else { strncpy(out, wiki.name, max - 1); out[max - 1] = 0; }
}

void wiki_label(const char *name, char *out, unsigned max) {
  char path[64];
  static uint8_t h[128] __attribute__((aligned(4)));
  struct wiki_info keep = wiki;
  strncpy(wiki.name, name, sizeof wiki.name - 1);
  wiki.name[sizeof wiki.name - 1] = 0;
  FIL f;
  UINT got = 0;
  int ok = f_open(&f, path_of(path, ".inf"), FA_READ) == FR_OK;
  if (ok) { ok = f_read(&f, h, sizeof h, &got) == FR_OK && got == sizeof h && !memcmp(h, "GBAWIKI1", 8); f_close(&f); }
  if (ok) label_of(h, out, max);
  else { strncpy(out, name, max - 1); out[max - 1] = 0; }
  wiki = keep;
}

int wiki_open(const char *name) {
  char path[64];
  uint8_t h[SECTOR] __attribute__((aligned(4)));
  memset(&wiki, 0, sizeof wiki);
  strncpy(wiki.name, name, sizeof wiki.name - 1);
  struct sfile *inf = &f_dat;                /* (borrowed for the header) */
  if (!sopen(inf, path_of(path, ".inf"))) return WE_OPEN;
  if (!sread(inf, 0, h, SECTOR) || memcmp(h, "GBAWIKI1", 8)) return WE_BAD_INF;
  wiki.articles = u32(h + 8); wiki.entries = u32(h + 12); wiki.sectors = u32(h + 16);
  wiki.blocks = u32(h + 20); wiki.parts = u32(h + 24); wiki.block_size = u32(h + 28);
  wiki.dict_len = u32(h + 32); wiki.intro = u32(h + 36);
  wiki.fold = u32(h + 60);
  label_of(h, wiki.label, sizeof wiki.label);
  if (wiki.block_size != BLOCK || wiki.dict_len > BLOCK || !wiki.sectors || !wiki.blocks) return WE_BAD_INF;
  if (wiki.dict_len && !sread(inf, SECTOR, ibuf + BLOCK - wiki.dict_len, wiki.dict_len)) return WE_READ;
  f_close(&inf->f);
  inf->open = 0;
  dat_part = 0xFFFFu;
  out_block = 0xFFFFFFFFu;
  if (!sopen(&f_idx, path_of(path, ".idx")) || !sopen(&f_art, path_of(path, ".art")) || !sopen(&f_blk, path_of(path, ".blk")))
    return WE_OPEN;
  STATS->articles = wiki.articles;
  STATS->index_entries = wiki.entries;
  return WE_OK;
}

/* ---- folding (tools/build_wiki.py fold(): NFKD, no marks, casefold, single spaces) ---- */
static uint32_t fold_cp(uint32_t c) {
  if (c >= 'A' && c <= 'Z') return c + 32;
  if (c < 0x80) return c == '_' ? ' ' : c;
  if (c == 0xDF) return 0x7373;                              /* ß -> "ss" (two letters, below) */
  if (c >= 0x391 && c <= 0x3A9 && c != 0x3A2) return c + 32;  /* Greek capitals */
  if (c >= 0x410 && c <= 0x42F) return c + 32;               /* Cyrillic capitals */
  if (c >= 0x400 && c <= 0x40F) return c + 80;
  unsigned lo = 0, hi = FOLD_MAPPINGS;
  while (lo < hi) {
    unsigned m = (lo + hi) / 2;
    if (fold_mappings[m].from < c) lo = m + 1; else hi = m;
  }
  if (lo < FOLD_MAPPINGS && fold_mappings[lo].from == c) return fold_mappings[lo].to;
  if (c >= 0x300 && c <= 0x36F) return 0;                    /* combining marks */
  return c;
}

static char *put_utf8(char *o, char *end, uint32_t c) {
  if (c < 0x80) { if (o < end) *o++ = (char)c; }
  else if (c < 0x800) { if (o + 1 < end) { *o++ = (char)(0xC0 | c >> 6); *o++ = (char)(0x80 | (c & 63)); } }
  else if (c < 0x10000) { if (o + 2 < end) { *o++ = (char)(0xE0 | c >> 12); *o++ = (char)(0x80 | (c >> 6 & 63)); *o++ = (char)(0x80 | (c & 63)); } }
  else if (o + 3 < end) { *o++ = (char)(0xF0 | c >> 18); *o++ = (char)(0x80 | (c >> 12 & 63)); *o++ = (char)(0x80 | (c >> 6 & 63)); *o++ = (char)(0x80 | (c & 63)); }
  return o;
}

/* a letter or digit (tools/build_wiki.py keep()) */
static int keep(uint32_t c) {
  if (c < 0x80) return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
  return !(c <= 0xBF || c == 0xD7 || c == 0xF7 || (c >= 0x2000 && c <= 0x2BFF) || (c >= 0x2E00 && c <= 0x2E7F) ||
           (c >= 0x3000 && c <= 0x303F) || (c >= 0xFE30 && c <= 0xFE4F) || (c >= 0xFF00 && c <= 0xFF0F) ||
           (c >= 0xFF1A && c <= 0xFF20) || (c >= 0xFF3B && c <= 0xFF40) || (c >= 0xFF5B && c <= 0xFF65));
}

void wiki_fold(const char *s, char *out, unsigned max) {
  char *o = out, *end = out + max - 1;
  if (wiki.fold >= 2) {                      /* letters and digits only */
    const char *t = s;
    while (*t) {
      uint32_t c = fold_cp(utf8_next(&t));
      if (c == 0x7373) { o = put_utf8(o, end, 's'); o = put_utf8(o, end, 's'); }
      else if (c && keep(c)) o = put_utf8(o, end, c);
    }
    *o = 0;
    if (o != out) return;                    /* (symbols only: as fold 1) */
  }
  int space = 0;
  while (*s) {
    uint32_t c = fold_cp(utf8_next(&s));
    if (!c) continue;
    if (c == ' ' || c == '\t' || c == '\n') { space = o != out; continue; }
    if (space) { o = put_utf8(o, end, ' '); space = 0; }
    if (c == 0x7373) { o = put_utf8(o, end, 's'); o = put_utf8(o, end, 's'); }
    else o = put_utf8(o, end, c);
  }
  *o = 0;
}

/* ---- the index ---- */
static uint8_t sec[SECTOR] __attribute__((aligned(4)));
static uint32_t sec_n = 0xFFFFFFFFu;

static int load_sector(uint32_t n) {
  if (n == sec_n) return 1;
  if (!sread(&f_idx, (FSIZE_t)n * SECTOR, sec, SECTOR)) { sec_n = 0xFFFFFFFFu; return 0; }
  sec_n = n;
  STATS->idx_reads++;
  return 1;
}

struct entry { uint32_t v; const uint8_t *title; unsigned tlen; const uint8_t *key; unsigned klen; };

/* The entry at byte i of the loaded sector (0: none); *next: the next entry's byte. */
static int parse(unsigned i, struct entry *e, unsigned *next) {
  if (i + 5 > SECTOR) return 0;
  e->v = u32(sec + i);
  if (e->v == 0xFFFFFFFFu) return 0;
  e->tlen = sec[i + 4];
  e->title = sec + i + 5;
  i += 5 + e->tlen;
  if (e->v & 0x40000000u) { e->klen = sec[i]; e->key = sec + i + 1; i += 1 + e->klen; }
  else { e->key = 0; e->klen = e->tlen; }
  if (i > SECTOR) return 0;
  *next = i;
  return 1;
}

/* key of e compared with the folded text q (bytes; ASCII lower case of the title when no key is stored) */
static int key_cmp(const struct entry *e, const char *q) {
  const uint8_t *k = e->key ? e->key : e->title;
  unsigned kl = e->klen;
  static uint8_t imp[256];
  if (!e->key && wiki.fold >= 2) {           /* (build_wiki.py implicit_key(): letters and digits of the title) */
    unsigned n = 0;
    for (unsigned i = 0; i < e->tlen; i++) {
      unsigned c = e->title[i];
      if (c >= 'A' && c <= 'Z') c += 32;
      if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) imp[n++] = (uint8_t)c;
    }
    if (!n) {                                /* symbols only: lower case, single spaces */
      int sp = 0;
      for (unsigned i = 0; i < e->tlen; i++) {
        unsigned c = e->title[i];
        if (c == ' ' || (c >= 9 && c <= 13)) { sp = n != 0; continue; }
        if (sp) { imp[n++] = ' '; sp = 0; }
        imp[n++] = (uint8_t)(c >= 'A' && c <= 'Z' ? c + 32 : c);
      }
    }
    k = imp; kl = n;
  }
  for (unsigned i = 0;; i++) {
    unsigned a = i < kl ? k[i] : 0x100u, b = (uint8_t)q[i];
    if (a != 0x100u && !e->key && wiki.fold < 2 && a >= 'A' && a <= 'Z') a += 32;
    if (a == 0x100u) return b ? -1 : 0;
    if (!b) return 1;
    if (a != b) return (int)a - (int)b;
  }
}

int wiki_seek(const char *q, wiki_pos *pos) {
  uint32_t lo = 0, hi = wiki.sectors - 1;
  struct entry e;
  unsigned nx;
  while (lo < hi) {                           /* the last sector whose first key <= q */
    uint32_t m = (lo + hi + 1) / 2;
    if (!load_sector(m) || !parse(0, &e, &nx)) return 0;
    if (key_cmp(&e, q) <= 0) lo = m; else hi = m - 1;
  }
  uint32_t s = lo;
  for (;;) {
    if (!load_sector(s)) return 0;
    unsigned i = 0, k = 0;
    while (parse(i, &e, &nx)) {
      if (key_cmp(&e, q) >= 0) { *pos = (wiki_pos)s << 16 | k; return 1; }
      i = nx; k++;
    }
    if (++s >= wiki.sectors) { *pos = (wiki_pos)s << 16; return 1; }   /* (past the end) */
  }
}

static void hit_of(const struct entry *e, struct wiki_hit *h) {
  h->article = e->v & 0x3FFFFFFFu;
  h->redirect = (uint8_t)(e->v >> 31);
  unsigned n = e->tlen;
  if (n > HIT_TITLE - 1) {                    /* cut before a continuation byte */
    n = HIT_TITLE - 1;
    while (n && (e->title[n] & 0xC0) == 0x80) n--;
  }
  memcpy(h->title, e->title, n);
  h->title[n] = 0;
}

unsigned wiki_list(wiki_pos pos, struct wiki_hit *out, unsigned max, wiki_pos *next) {
  uint32_t s = (uint32_t)(pos >> 16), k = (uint32_t)(pos & 0xFFFFu);
  unsigned n = 0;
  struct entry e;
  while (n < max && s < wiki.sectors) {
    if (!load_sector(s)) break;
    unsigned i = 0, j = 0, nx;
    int any = 0;
    while (parse(i, &e, &nx)) {
      if (j >= k) {
        if (n >= max) { *next = (wiki_pos)s << 16 | j; return n; }
        hit_of(&e, &out[n++]);
      }
      any = 1;
      i = nx; j++;
    }
    (void)any;
    s++; k = 0;
  }
  *next = (wiki_pos)s << 16 | k;
  return n;
}

int wiki_find(const char *title, uint32_t *article) {
  static char q[256];
  wiki_fold(title, q, sizeof q);
  wiki_pos p;
  if (!wiki_seek(q, &p)) return 0;
  /* the first entry with exactly this key; among several (same key), the one titled exactly so */
  uint32_t s = (uint32_t)(p >> 16), k = (uint32_t)(p & 0xFFFFu);
  int found = 0;
  for (unsigned tries = 0; tries < 8 && s < wiki.sectors; ) {
    if (!load_sector(s)) return found;
    struct entry e;
    unsigned i = 0, j = 0, nb;
    while (parse(i, &e, &nb)) {
      if (j >= k) {
        if (key_cmp(&e, q)) return found;
        if (!found) { *article = e.v & 0x3FFFFFFFu; found = 1; }
        size_t tl = strlen(title);
        if (tl == e.tlen && !memcmp(title, e.title, tl)) { *article = e.v & 0x3FFFFFFFu; return 1; }
        tries++;
      }
      i = nb; j++;
    }
    s++; k = 0;
  }
  return found;
}

/* ---- the stream ---- */
int wiki_article_pos(uint32_t a, uint64_t *pos) {
  uint8_t b[8];
  if (a >= wiki.articles || !sread(&f_art, (FSIZE_t)a * 8, b, 8)) return 0;
  *pos = u32(b) | (uint64_t)u32(b + 4) << 32;
  return 1;
}

static int inflate_block(uint32_t n) {
  if (n == out_block) return WE_OK;
  uint8_t b[8];
  if (n >= wiki.blocks || !sread(&f_blk, (FSIZE_t)n * 8, b, 8)) return WE_READ;
  unsigned part = b[0] | b[1] << 8, clen = b[2] | b[3] << 8;
  uint32_t off = u32(b + 4);
  if (part != dat_part) {
    char path[64], ext[12] = "-000.dat";
    ext[1] = (char)('0' + part / 100 % 10); ext[2] = (char)('0' + part / 10 % 10); ext[3] = (char)('0' + part % 10);
    if (!sopen(&f_dat, path_of(path, ext))) { dat_part = 0xFFFFu; return WE_OPEN; }
    dat_part = part;
  }
  if (f_lseek(&f_dat.f, off) != FR_OK) return WE_READ;
  out_block = 0xFFFFFFFFu;
  uint32_t t0 = cycles();
  tinfl_init(&dec);
  uint8_t *start = ibuf + BLOCK - wiki.dict_len, *o = OUT;
  unsigned left = clen;
  size_t done = 0;
  tinfl_status st = TINFL_STATUS_NEEDS_MORE_INPUT;
  while (st == TINFL_STATUS_NEEDS_MORE_INPUT || st == TINFL_STATUS_HAS_MORE_OUTPUT) {
    unsigned k = left < sizeof zin ? left : sizeof zin;
    UINT got = 0;
    if (k && (f_read(&f_dat.f, zin, k, &got) != FR_OK || got != k)) return WE_READ;
    left -= k;
    const uint8_t *in = zin;
    size_t avail = k;
    do {
      size_t inn = avail, outn = (size_t)(OUT + BLOCK - o);
      st = tinfl_decompress(&dec, in, &inn, start, o, &outn,
                            TINFL_FLAG_USING_NON_WRAPPING_OUTPUT_BUF | (left ? TINFL_FLAG_HAS_MORE_INPUT : 0));
      in += inn; avail -= inn; o += outn; done += outn;
      if (st == TINFL_STATUS_HAS_MORE_OUTPUT && o >= OUT + BLOCK) { st = TINFL_STATUS_FAILED; break; }
    } while (avail && st == TINFL_STATUS_NEEDS_MORE_INPUT);
    if (!k && st == TINFL_STATUS_NEEDS_MORE_INPUT) { st = TINFL_STATUS_FAILED; break; }
  }
  if (st != TINFL_STATUS_DONE) { STATS->inflate_errors++; return WE_INFLATE; }
  uint32_t t = cycles() - t0;
  if (t > STATS->inflate_cycles_max) STATS->inflate_cycles_max = t;
  STATS->blk_inflates++;
  out_block = n;
  out_len = (uint32_t)done;
  return WE_OK;
}

int wiki_read(uint64_t pos, void *dst, uint32_t n) {
  uint8_t *d = dst;
  while (n) {
    uint32_t b = (uint32_t)(pos / BLOCK), off = (uint32_t)(pos % BLOCK);
    int r = inflate_block(b);
    if (r != WE_OK) return r;
    if (off >= out_len) return WE_READ;
    uint32_t k = out_len - off < n ? out_len - off : n;
    memcpy(d, OUT + off, k);
    d += k; pos += k; n -= k;
  }
  return WE_OK;
}
