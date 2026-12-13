/* halimj, 2026. GPL-3.0-or-later.
 * gbawiki's card files (docs/FORMAT.md): an edition in /gbawiki (NAME.inf,
 * .idx, .art, .blk, NAME-NNN.dat), the title search in the sector index,
 * and the text stream read through its compressed 32 KiB blocks (raw
 * deflate with the shared dictionary; miniz's tinfl in IWRAM). The same
 * steps as tools/read_wiki.py. */
#ifndef GBW_WIKI_H
#define GBW_WIKI_H
#include <stdint.h>

enum { WE_OK = 1, WE_NO_FOLDER, WE_NO_EDITION, WE_BAD_INF, WE_OPEN, WE_READ, WE_INFLATE };

struct wiki_info {
  uint32_t articles, entries, sectors, blocks, parts, block_size, dict_len, intro;
  uint32_t fold;                 /* search keys: 2 letters and digits only, 0/1 1.0's (spaces kept) */
  char name[20];                 /* the edition's name (simplewiki) */
  char label[48];                /* what it is called (Simple English Wikipedia); the name if none */
};
extern struct wiki_info wiki;

#define WIKI_MAX_EDITIONS 8
/* The editions in /gbawiki (file names NAME.inf); returns their number, or -WE_*. */
int wiki_editions(char names[][20], unsigned max);
/* Opens one: WE_OK or the error. */
int wiki_open(const char *name);
/* The label of an edition without opening it (the name if it has none); 1 read. */
void wiki_label(const char *name, char *out, unsigned max);

/* ---- titles (NAME.idx) ---- */
#define HIT_TITLE 96
struct wiki_hit {
  uint32_t article;              /* the article (a redirect's target) */
  uint8_t redirect;
  char title[HIT_TITLE];         /* (cut at a letter when longer) */
};
/* A place in the index: sector << 16 | entry number in it (64-bit: English has over 65536 sectors). */
typedef uint64_t wiki_pos;
/* The folded search key of s, as the builder's fold(): no accents, lower case, letters and
 * digits only (fold 2; s of symbols only and fold 1: single spaces kept). */
void wiki_fold(const char *s, char *out, unsigned max);
/* The first entry whose key is at or after `folded`. */
int wiki_seek(const char *folded, wiki_pos *pos);
/* Up to max entries from pos on; *next: the place after the last. Returns how many (0 at the end). */
unsigned wiki_list(wiki_pos pos, struct wiki_hit *out, unsigned max, wiki_pos *next);
/* The article of a title (a link's target; redirects followed): 1 found, 0 not. */
int wiki_find(const char *title, uint32_t *article);

/* ---- the text stream ---- */
/* The stream position of an article's record. */
int wiki_article_pos(uint32_t article, uint64_t *pos);
/* n bytes of the stream from pos into dst (across blocks): WE_OK or the error. */
int wiki_read(uint64_t pos, void *dst, uint32_t n);
#endif
