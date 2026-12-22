/* halimj, 2026. GPL-3.0-or-later. */
#ifndef CLEAN_H
#define CLEAN_H
#include <stdint.h>
unsigned dv_utf8(const char *p, const char *e, char *t, const char **q);   /* a Devanagari syllable's glyph codes (t: 42 bytes) */
#define AR_PUA 0xe800u   /* shaped Arabic: U+E800 + Ghoulam glyph number */
int ar_shape_form(uint32_t c, int before, int after);   /* glyph of letter c, or -1 */
int ar_joins(uint32_t c);                               /* bit 0 before, bit 1 after; -1: not a letter */
int ar_lam_alef(uint32_t alef, int before);             /* glyph, or -1 */
/* Cleans text[0, *len) in place (see clean.c); text has room for cap bytes.
 * Returns 1 when the end had to be cut to make room. */
int clean_section(uint8_t *text, uint32_t *len, uint32_t cap);
#endif
