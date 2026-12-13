/* halimj, 2026. GPL-3.0-or-later.
 * Section text is cleaned once after reading (clean_section): symbols the
 * font lacks become ASCII (minus, arrows, euro...), invisible marks are
 * dropped, Arabic letters are shaped (their joined forms and lam-alef, as
 * Ghoulam glyphs at AR_PUA + glyph), and each run of letters from scripts the
 * font can't draw (Hindi, Hebrew...) becomes one "..." in place of a row of
 * missing-letter boxes. Also built on the PC by tests/test_clean.py. */
#include <stdint.h>
#include <string.h>
#include "clean.h"
#include "arabic_data.h"

uint32_t utf8_next(const char **s);
int txt_has(uint32_t c);

int ar_joins(uint32_t c) {
  return c >= AR_FIRST && c <= AR_LAST && ar_form[c - AR_FIRST][0] ? ar_join[c - AR_FIRST] : -1;
}
int ar_shape_form(uint32_t c, int before, int after) {
  if (ar_joins(c) < 0) return -1;
  return ar_form[c - AR_FIRST][(before ? 1 : 0) | (after ? 2 : 0)];
}
int ar_lam_alef(uint32_t alef, int before) {
  for (unsigned i = 0; i < 4; i++)
    if (ar_lig[i][0] == alef) return ar_lig[i][before ? 2 : 1];
  return -1;
}

/* ---- the cleaning ----
 * Section text is cleaned once after reading: symbols become ASCII
 * (minus, arrows, euro...), invisible marks are dropped, and each run of
 * letters from scripts the font can't draw (Chinese, Arabic, Hindi...)
 * becomes one "..." in place of a row of missing-letter boxes. */
static int is_dropped(uint32_t c) {
  return (c >= 0x0300 && c <= 0x036f) || (c >= 0x0483 && c <= 0x0489) ||
         (c >= 0x1ab0 && c <= 0x1aff) || (c >= 0x1dc0 && c <= 0x1dff) ||
         (c >= 0x20d0 && c <= 0x20ff) || (c >= 0xfe20 && c <= 0xfe2f) ||
         c == 0x00ad || (c >= 0x200b && c <= 0x200f) || (c >= 0x202a && c <= 0x202e) ||
         (c >= 0x2060 && c <= 0x2069) || (c >= 0xfe00 && c <= 0xfe0f) || c == 0xfeff ||
         (c >= 0x0610 && c <= 0x061a) || (c >= 0x064b && c <= 0x065f) || c == 0x0670 ||   /* Arabic vowel marks */
         (c >= 0x06d6 && c <= 0x06ed) || (c >= 0x08ca && c <= 0x08ff) ||
         (c >= 0xe0000 && c <= 0xe01ef);
}

static const char *ascii_for(uint32_t c) {
  switch (c) {
  case 0x2192: return "->";   case 0x2190: return "<-";  case 0x2194: return "<->";
  case 0x21d2: return "=>";   case 0x21d4: return "<=>"; case 0x20ac: return "EUR";
  case 0x2264: return "<=";   case 0x2265: return ">=";  case 0x2260: return "!=";
  case 0x2122: return "TM";   case 0x2116: return "No."; case 0x221e: return "inf";
  case 0x2153: return "1/3";  case 0x2154: return "2/3"; case 0x215b: return "1/8";
  case 0x20b9: return "Rs";   case 0x2030: return "0/00"; case 0x221a: return "sqrt";
  case 0x2261: return "===";
  case 0x060c: return ",";    case 0x061b: return ";";   case 0x061f: return "?";
  case 0x066a: return "%";    case 0x066b: return ".";   case 0x066c: return ",";  case 0x06d4: return ".";
  }
  return 0;
}

enum { CH_KEEP, CH_DROP, CH_MAP, CH_NONE, CH_ARABIC };
static int classify(uint32_t c, const char **map) {
  static const char digits[] = "0\0001\0002\0003\0004\0005\0006\0007\0008\0009";
  if (c < 0x80) return CH_KEEP;
  if (ar_joins(c) >= 0) return CH_ARABIC;
  if (c >= 0x660 && c <= 0x669) { *map = digits + 2 * (c - 0x660); return CH_MAP; }   /* Arabic-Indic digits */
  if (c >= 0x6f0 && c <= 0x6f9) { *map = digits + 2 * (c - 0x6f0); return CH_MAP; }
  if (is_dropped(c)) return CH_DROP;
  if (txt_has(c)) return CH_KEEP;
  if (c >= 0x02b0 && c <= 0x02ff) return CH_DROP;   /* other modifier letters (superscript h...) */
  if ((*map = ascii_for(c)) != 0) return CH_MAP;
  return CH_NONE;
}

/* Whether the letter after src[i] joins back: skips vowel marks and link
 * bytes; ZWJ joins, ZWNJ and anything else doesn't. */
static int next_joins(const uint8_t *src, uint32_t i, uint32_t len) {
  while (i < len) {
    if (src[i] == 1) { i += 3; continue; }
    if (src[i] == 2) { i++; continue; }
    if (src[i] < 0x80) return 0;
    const char *q = (const char *)src + i;
    uint32_t c = utf8_next(&q);
    i = (uint32_t)(q - (const char *)src);
    if (c == 0x200d) return 1;
    int j = ar_joins(c);
    if (j >= 0) return j & 1;
    if (c == 0x200c || !is_dropped(c)) return 0;
  }
  return 0;
}

/* Cleans src[0, len) into dst (0: only counts). Returns the output length.
 * A link's 2 index bytes after 0x01 pass through untouched. Counting also
 * sets clean_lead: how far the output ever runs ahead of the input read so
 * far (shaped Arabic letters grow from 2 to 3 bytes), so open_section can
 * clean in place with the input moved up by that much. */
static uint32_t clean_lead;
static uint32_t clean_text(const uint8_t *src, uint32_t len, uint8_t *dst) {
  uint32_t i = 0, o = 0;
  int joined = 0;                             /* the letter before joins this one */
  if (!dst) clean_lead = 0;
#define PUT(x) do { uint8_t v_ = (uint8_t)(x); if (dst) dst[o] = v_; o++; if (!dst && o > i && o - i > clean_lead) clean_lead = o - i; } while (0)
  while (i < len) {
    uint8_t b = src[i];
    if (b == 1) {
      uint32_t e = i + 3 > len ? len : i + 3;
      while (i < e) { PUT(src[i]); i++; }
      continue;
    }
    if (b == 2) { PUT(b); i++; continue; }
    if (b < 0x80) { PUT(b); i++; joined = 0; continue; }
    const char *q = (const char *)src + i, *map = 0;
    uint32_t c = utf8_next(&q), n = (uint32_t)(q - (const char *)src) - i;
    if (i + n > len) n = len - i;
    int k = classify(c, &map);
    if (k == CH_ARABIC) {                     /* contextual form, lam-alef */
      int j = ar_joins(c), g = -1;
      i += n;
      if (c == 0x644) {
        uint32_t p = i;
        for (;;) {                            /* the next letter, past vowel marks */
          if (p >= len || src[p] < 0x80) break;
          const char *r = (const char *)src + p;
          uint32_t c2 = utf8_next(&r);
          if (ar_joins(c2) >= 0) { g = ar_lam_alef(c2, joined); if (g >= 0) i = (uint32_t)(r - (const char *)src); break; }
          if (!is_dropped(c2) || c2 == 0x200c || c2 == 0x200d) break;
          p = (uint32_t)(r - (const char *)src);
        }
      }
      if (g >= 0) joined = 0;                 /* (lam-alef ends with an alef) */
      else {
        int after = (j & 2) && next_joins(src, i, len);
        g = ar_shape_form(c, joined && (j & 1), after);
        joined = (j & 2) != 0;
      }
      uint32_t cp = AR_PUA + (uint32_t)g;
      PUT(0xe0 | cp >> 12); PUT(0x80 | (cp >> 6 & 63)); PUT(0x80 | (cp & 63));
      continue;
    }
    if (c == 0x200d) { joined = 1; i += n; continue; }
    if (k == CH_DROP) { if (c == 0x200c) joined = 0; i += n; continue; }
    joined = 0;
    if (k == CH_KEEP) { while (n--) PUT(src[i++]); continue; }
    if (k == CH_MAP) { i += n; while (*map) PUT(*map++); continue; }
    /* a run of letters the font lacks, also across spaces and marks */
    i += n;
    for (;;) {
      uint32_t j = i;
      while (j < len && src[j] == ' ') j++;
      if (j >= len || src[j] < 0x80) break;
      const char *r = (const char *)src + j, *m2 = 0;
      uint32_t c2 = utf8_next(&r), n2 = (uint32_t)(r - (const char *)src) - j;
      int k2 = classify(c2, &m2);
      if (k2 != CH_NONE && k2 != CH_DROP) break;
      if (k2 == CH_DROP && j > i) break;        /* a mark after a space ends it */
      i = j + n2 > len ? len : j + n2;
    }
    PUT(0xe2); PUT(0x80); PUT(0xa6);           /* U+2026, drawn as "..." */
  }
#undef PUT
  return o;
}


int clean_section(uint8_t *text, uint32_t *len, uint32_t cap) {
  int cut = 0;
  uint32_t n = *len;
  clean_text(text, n, 0);
  uint32_t g = clean_lead;                    /* the output never passes the input */
  if (n + g > cap) {
    uint32_t e = cap > g ? cap - g : 0;
    while (e > 0 && text[e - 1] != '\n') e--;
    n = e; cut = 1;
    clean_text(text, n, 0);
    g = clean_lead;
  }
  if (g) memmove(text + g, text, n);
  *len = clean_text(text + g, n, text);
  return cut;
}

#ifdef CLEAN_TEST
uint32_t clean_copy(const uint8_t *src, uint32_t len, uint8_t *dst) { return clean_text(src, len, dst); }
#endif
