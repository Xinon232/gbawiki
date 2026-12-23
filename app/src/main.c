/* halimj, 2026. GPL-3.0-or-later.
 * gbawiki: Wikipedia from the SD card. The search (typed only with
 * gbawriter's typing system), an article's sections, the reader (L closes it
 * and opens it again at the same place), links (R chooses one on the
 * screen, A follows it, B goes back). Mode 4 with two pages (screen.h). */
#include <string.h>
#include "ff.h"
#include "alloc_hint.h"
#include "exfat_repair.h"
#ifdef GBW_PORT
#include "port.h"
#else
#include "cart_io.h"
#include "ezfo_driver.h"
#define PORT_SD_LINE "#SD card: gbaSD and FatFs"
#endif
#include "font.h"
#include "clean.h"
#include "hw.h"
#include "input.h"
#include "irq.h"
#include "screen.h"
#include "stats.h"
#include "text.h"
#include "ui.h"
#include "wiki.h"
#include "writer_glue.h"

#define VERSION "40.0"
#define C_LINK RGB15(0, 6, 20)        /* link text */
#define C_ULINE RGB15(16, 22, 31)     /* its underline */
#define C_LABEL RGB15(12, 12, 12)     /* Facts labels */
#define C_RULE RGB15(26, 26, 26)      /* Facts row lines */

static FATFS fs;

/* ================= the article ================= */
enum { K_SUMMARY, K_FACTS, K_SECTION };
#define MAX_SECS 255
#define SEC_NAME 64
struct secinfo { uint8_t kind, level; char name[SEC_NAME]; uint32_t start, len; };
static struct secinfo secs[MAX_SECS];
static unsigned nsecs;
static uint16_t sec_top[MAX_SECS];       /* where each section was left (its first line on the screen) */
static uint32_t cur_art = 0xFFFFFFFFu;
static uint64_t rec_pos, links_pos;
static unsigned nlinks;
static char art_title[256];
static int last_sec = -1;                /* the section L opens again */
static int page_mode;                     /* Settings, Reading: 1 pages (Left / Right), 0 scrolling */
static int resume_on = 1;                 /* Settings, Resume last article: start in the article left off */

static int rd(uint64_t *p, void *d, uint32_t n) {
  if (wiki_read(*p, d, n) != WE_OK) return 0;
  *p += n;
  return 1;
}

static int open_article(uint32_t a) {
  uint32_t t0 = cycles();
  uint64_t p;
  uint8_t b[4];
  if (!wiki_article_pos(a, &p)) return 0;
  rec_pos = p;
  if (!rd(&p, b, 1) || !rd(&p, art_title, b[0])) return 0;
  art_title[b[0]] = 0;
  if (!rd(&p, b, 2)) return 0;
  nlinks = b[0] | b[1] << 8;
  links_pos = p;
  for (unsigned i = 0; i < nlinks; i++) {
    if (!rd(&p, b, 1)) return 0;
    p += b[0];
  }
  if (!rd(&p, b, 1)) return 0;
  nsecs = b[0];
  for (unsigned i = 0; i < nsecs; i++) {
    uint8_t h[3], name[256], se[8];
    if (!rd(&p, h, 3) || !rd(&p, name, h[2]) || !rd(&p, se, 8)) return 0;
    struct secinfo *s = &secs[i];
    s->kind = h[0];
    s->level = h[1];
    unsigned n = h[2] < SEC_NAME - 1 ? h[2] : SEC_NAME - 1;
    while (n && n < h[2] && (name[n] & 0xC0) == 0x80) n--;
    memcpy(s->name, name, n);
    s->name[n] = 0;
    s->start = se[0] | se[1] << 8 | se[2] << 16 | (uint32_t)se[3] << 24;
    s->len = se[4] | se[5] << 8 | se[6] << 16 | (uint32_t)se[7] << 24;
  }
  cur_art = a;
  last_sec = -1;
  memset(sec_top, 0, sizeof sec_top);
  STATS->article = a;
  STATS->sections = nsecs;
  STATS->opens++;
  uint32_t t = cycles() - t0;
  if (t > STATS->open_cycles_max) STATS->open_cycles_max = t;
  return 1;
}

/* the title of link i of the open article */
static int link_title(unsigned i, char *out) {
  if (i >= nlinks) return 0;
  uint64_t p = links_pos;          /* (just past the count) */
  uint8_t b;
  for (unsigned k = 0; k < i; k++) {
    if (!rd(&p, &b, 1)) return 0;
    p += b;
  }
  if (!rd(&p, &b, 1) || !rd(&p, out, b)) return 0;
  out[b] = 0;
  return 1;
}

/* ================= a section's text and its lines ================= */
#define TEXT_MAX 49152u
static uint8_t text[TEXT_MAX + 1];
static uint32_t text_len;
static int text_cut;

struct piece { uint16_t off; uint8_t len, in; uint16_t link; };
struct vline { struct piece a, b; uint8_t flags, ax; uint8_t bx, pad; };
enum { VL_SEP = 1, VL_BULLET = 2, VL_GAP = 4, VL_LABEL = 8, VL_NOTE = 16, VL_RTL = 32 };
#define MAX_LINES 2048u
static struct vline lines[MAX_LINES];
static unsigned nlines;
static int cur_sec = -1;

#define TEXT_X 4
#define TEXT_X1 (SCR_W - 4)
#define LABEL_W 88
#define VALUE_X 98

static uint32_t cp_at(uint32_t *i) {          /* the code point at text[*i] */
  const char *s = (const char *)text + *i;
  const char *q = s;
  uint32_t c = utf8_next(&q);
  *i += (uint32_t)(q - s);
  return c;
}

/* Wraps text[start, end) into pieces of at most `width` px. Link state goes
 * in and out through *in / *link. Returns the pieces made. */
static uint8_t ascii_adv[128];              /* txt_advance of plain letters (0: not asked yet) */
IWRAM_CODE static unsigned wrap(uint32_t start, uint32_t end, unsigned width, int *in, unsigned *link, struct piece *out, unsigned max) {
  unsigned n = 0;
  uint32_t pos = start;
  while (pos < end && n < max) {
    while (pos < end && text[pos] == ' ') pos++;
    if (pos >= end) break;
    uint32_t ls = pos, i = pos, brk = 0;
    int lin = *in, bin = 0;
    unsigned llink = *link, blink = 0, w = 0;
    uint32_t stop = end;
    while (i < end) {
      uint8_t c = text[i];
      if (c == 1) { if (i + 3 > end) { i = end; break; } *in = 1; *link = text[i + 1] | text[i + 2] << 8; i += 3; continue; }
      if (c == 2) { *in = 0; i++; continue; }
      if (c < 0x20) { i++; continue; }
      uint32_t j = i, cp;
      unsigned adv;
      if (c < 0x80) {                         /* (plain letters: from the table, in fast RAM) */
        cp = c; j = i + 1;
        adv = ascii_adv[c];
        if (!adv) adv = ascii_adv[c] = (uint8_t)txt_advance(c);
      } else {
        cp = cp_at(&j);
        adv = txt_advance(cp);
      }
      if ((w + adv > width && i > ls) || j - ls > 250) {
        if (brk > ls) { stop = brk; *in = bin; *link = blink; }
        else stop = i;
        break;
      }
      w += adv;
      i = j;
      if (cp == ' ') { brk = i; bin = *in; blink = *link; }
    }
    if (i >= end) stop = end;
    out[n].off = (uint16_t)ls;
    uint32_t l = stop - ls;
    while (l && text[ls + l - 1] == ' ') l--;
    out[n].len = (uint8_t)l;
    out[n].in = (uint8_t)lin;
    out[n].link = (uint16_t)llink;
    n++;
    pos = stop;
  }
  return n;
}

static struct vline *new_line(void) {
  if (nlines >= MAX_LINES) return 0;
  struct vline *v = &lines[nlines++];
  memset(v, 0, sizeof *v);
  return v;
}

static void layout_text(void) {
  int in = 0;
  unsigned link = 0;
  static struct piece pc[256];
  int prev_item = 0, first = 1;
  for (uint32_t ps = 0; ps < text_len; ) {
    uint32_t pe = ps;
    while (pe < text_len && text[pe] != '\n') pe++;
    uint32_t s = ps;
    while (s < pe && text[s] == ' ') s++;
    int item = s < pe && text[s] == 3;
    if (item) s++;
    if (s < pe) {
      if (!first && !(item && prev_item)) { struct vline *g = new_line(); if (g) g->flags = VL_GAP; }
      unsigned x = item ? TEXT_X + 12 : TEXT_X;
      int rtl = txt_rtl(text + s, pe - s);        /* an Arabic paragraph: right-aligned */
      unsigned n = wrap(s, pe, TEXT_X1 - x, &in, &link, pc, 256);
      for (unsigned k = 0; k < n; k++) {
        struct vline *v = new_line();
        if (!v) return;
        v->a = pc[k];
        v->ax = (uint8_t)x;
        if (item && !k) v->flags |= VL_BULLET;
        if (rtl) v->flags |= VL_RTL;
      }
      first = 0;
      prev_item = item;
    }
    ps = pe + 1;
  }
}

static void layout_facts(void) {
  static struct piece lab[16], val[64];
  int first = 1;
  for (uint32_t ps = 0; ps < text_len; ) {
    uint32_t pe = ps;
    while (pe < text_len && text[pe] != '\n') pe++;
    uint32_t sep = ps;
    while (sep < pe && text[sep] != 0x1F) sep++;
    int in = 0;
    unsigned link = 0, nl = 0, nv = 0;
    if (sep < pe) {
      nl = wrap(ps, sep, LABEL_W, &in, &link, lab, 16);
      for (uint32_t vs = sep + 1; vs <= pe && nv < 64; ) {
        uint32_t ve = vs;
        while (ve < pe && text[ve] != 0x1E) ve++;
        in = 0;
        nv += wrap(vs, ve, TEXT_X1 - VALUE_X, &in, &link, val + nv, 64 - nv);
        vs = ve + 1;
      }
    } else {
      nv = wrap(ps, pe, TEXT_X1 - TEXT_X, &in, &link, val, 64);
    }
    unsigned n = nl > nv ? nl : nv;
    for (unsigned k = 0; k < n; k++) {
      struct vline *v = new_line();
      if (!v) return;
      if (k < nl) { v->a = lab[k]; v->ax = TEXT_X; v->flags |= VL_LABEL; }
      if (k < nv) { v->b = val[k]; v->bx = sep < pe ? VALUE_X : TEXT_X; }
      if (!k && !first) v->flags |= VL_SEP;
    }
    if (n) first = 0;
    ps = pe + 1;
  }
}

static int open_section(int i) {
  uint32_t t0 = cycles();
  struct secinfo *s = &secs[i];
  text_len = s->len;
  text_cut = 0;
  if (text_len > TEXT_MAX) {                  /* cut at the last line end that fits */
    text_len = TEXT_MAX;
    text_cut = 1;
    STATS->truncated++;
  }
  if (wiki_read(rec_pos + s->start, text, text_len) != WE_OK) return 0;
  if (text_cut) {
    uint32_t e = text_len;
    while (e > 0 && text[e - 1] != '\n') e--;
    if (e > TEXT_MAX / 2) text_len = e;
  }
  if (clean_section(text, &text_len, TEXT_MAX)) text_cut = 1;
  text[text_len] = 0;
  nlines = 0;
  if (s->kind == K_FACTS) layout_facts(); else layout_text();
  if (text_cut || nlines >= MAX_LINES) {
    struct vline *v = new_line();
    if (!v && nlines) v = &lines[nlines - 1];
    if (v) { memset(v, 0, sizeof *v); v->flags = VL_NOTE; }
  }
  cur_sec = i;
  STATS->section = (uint32_t)i;
  STATS->lines = nlines;
  STATS->text_len = text_len;
  uint32_t t = cycles() - t0;
  if (t > STATS->layout_cycles_max) STATS->layout_cycles_max = t;
  return 1;
}

/* ================= drawing the reader ================= */
#define READ_ROWS ((unsigned)(SCR_H - ROW_Y) / 16u)   /* the GBA 9, the DS 11, the 3DS 14 */
static unsigned top;
static int link_sel = -1;                 /* the selected link's number in the article, -1 none */
static uint16_t shown_links[64];
static unsigned nshown;

static void note_link(unsigned l) {
  for (unsigned i = 0; i < nshown; i++) if (shown_links[i] == l) return;
  if (nshown < 64) shown_links[nshown++] = (uint16_t)l;
}

/* A piece at x, y: plain text in fg, links in the link colour, underlined;
 * the selected link on the selection colour. */
static char run[260];                       /* one stretch of a piece, drawn */
static void draw_run(int x, int y, const char *run, unsigned w, int in, unsigned link, uint16_t fg) {
  if (in) {
    if ((int)link == link_sel) ui_fill(x - 1, y, (int)w + 2, 16, C_BLUE);
    txt_draw(x, y, 0, SCR_W, run, 0, C_LINK);
    ui_fill(x, y + 14, (int)w, 1, C_ULINE);
  } else {
    txt_draw(x, y, 0, SCR_W, run, 0, fg);
  }
}
/* With Arabic in it, the whole piece is put in screen order first (links
 * stay where they belong in the sentence), then drawn stretch by stretch;
 * right_x >= 0: right-aligned there (an Arabic paragraph). */
static int piece_bidi(int x, int right_x, int y, const struct piece *p, uint16_t fg) {
  const uint8_t *t = text + p->off;
  unsigned n = p->len, ar = 0;
  for (unsigned i = 0; i < n; i++) if ((t[i] >= 0xd8 && t[i] <= 0xdb) || (t[i] == 0xee && i + 1 < n && (t[i + 1] == 0xa0 || t[i + 1] == 0xa1))) { ar = 1; break; }
  if (!ar && right_x < 0) return 0;
  static uint8_t seg_in[64];
  static uint16_t seg_link[64];
  unsigned ns = 0;
  int in = p->in;
  unsigned link = p->link;
  seg_in[0] = (uint8_t)in; seg_link[0] = (uint16_t)link;
  if (in) note_link(link);
  for (unsigned i = 0; i < n; ) {               /* each stretch's link (in reading order: the link list) */
    if (t[i] == 1 && i + 3 <= n) { in = 1; link = t[i + 1] | t[i + 2] << 8; i += 3; note_link(link); }
    else if (t[i] == 2) { in = 0; i++; }
    else { i++; continue; }
    if (ns < 63) { ns++; seg_in[ns] = (uint8_t)in; seg_link[ns] = (uint16_t)link; }
  }
  const uint16_t *cp;
  const uint8_t *tag;
  unsigned k = txt_order(t, n, right_x >= 0 ? 1 : -1, &cp, &tag);
  if (right_x >= 0) {
    unsigned w = 0;
    for (unsigned i = 0; i < k; i++) w += txt_advance(cp[i]);
    x = right_x - (int)w;
  }
  txt_raw(1);
  for (unsigned i = 0; i < k; ) {
    unsigned j = i;
    while (j < k && tag[j] == tag[i]) j++;
    unsigned sg = tag[i] < 64 ? tag[i] : 63;
    txt_utf8(run, sizeof run, cp + i, j - i);
    unsigned w = txt_width(run);
    draw_run(x, y, run, w, seg_in[sg], seg_link[sg], fg);
    x += (int)w;
    i = j;
  }
  txt_raw(0);
  return 1;
}
static void draw_piece(int x, int y, const struct piece *p, uint16_t fg, int right_x) {
  if (piece_bidi(x, right_x, y, p, fg)) return;
  int in = p->in;
  unsigned link = p->link;
  uint32_t i = p->off, end = p->off + p->len;
  while (i < end) {
    unsigned n = 0;
    while (i < end && n < sizeof run - 4) {
      uint8_t c = text[i];
      if (c == 1 || c == 2) break;
      if (c < 0x20) { i++; continue; }
      run[n++] = (char)c;
      i++;
    }
    run[n] = 0;
    if (n) {
      unsigned w = txt_width(run);
      if (in) note_link(link);
      draw_run(x, y, run, w, in, link, fg);
      x += (int)w;
    }
    if (i < end && text[i] == 1) {
      if (i + 3 > end) break;
      in = 1;
      link = text[i + 1] | text[i + 2] << 8;
      i += 3;
    } else if (i < end && text[i] == 2) {
      in = 0;
      i++;
    }
  }
}

static void draw_reader(void) {
  static char title[160];
  char *o = fmt_s(title, art_title);
  if (cur_sec >= 0 && secs[cur_sec].kind != K_SUMMARY) { o = fmt_s(o, ": "); fmt_s(o, secs[cur_sec].name); }
  char right[16];
  unsigned pct = nlines > READ_ROWS ? (top * 100u + (nlines - READ_ROWS) / 2) / (nlines - READ_ROWS) : 100;
  if (pct > 100) pct = 100;
  o = fmt_u(right, pct);
  fmt_s(o, "%");
  ui_header(title, right);
  ui_fill(0, ROW_Y, SCR_W, SCR_H - ROW_Y, C_WHITE);
  nshown = 0;
  for (unsigned r = 0; r < READ_ROWS; r++) {
    unsigned li = top + r;
    if (li >= nlines) break;
    struct vline *v = &lines[li];
    int y = ROW_Y + (int)r * 16;
    if (v->flags & VL_SEP) ui_fill(TEXT_X, y, TEXT_X1 - TEXT_X, 1, C_RULE);
    if (v->flags & VL_NOTE) {
      txt_draw(TEXT_X, y, 0, SCR_W, "(the rest is too long)", 0, C_GREY);
      continue;
    }
    int rtl = (v->flags & VL_RTL) != 0;            /* right-aligned, the bullet on the right */
    if (v->flags & VL_BULLET) ui_fill(rtl ? TEXT_X1 - 7 : TEXT_X + 3, y + 7, 4, 4, C_BLACK);
    if (v->a.len) draw_piece(v->ax, y, &v->a, (v->flags & VL_LABEL) ? C_LABEL : C_BLACK, rtl ? TEXT_X1 - (v->ax - TEXT_X) : -1);
    if (v->b.len) draw_piece(v->bx, y, &v->b, C_BLACK, -1);
  }
  if (link_sel >= 0) {                     /* (the selected link scrolled away: none) */
    int seen = 0;
    for (unsigned i = 0; i < nshown; i++) if (shown_links[i] == link_sel) seen = 1;
    if (!seen) { link_sel = -1; }
  }
  STATS->screen = SCR_READER;
  STATS->line_top = top;
  STATS->link_sel = link_sel < 0 ? 0xFFFFu : (uint32_t)link_sel;
  STATS->links_shown = nshown;
}

/* ================= the back history ================= */
struct place { uint32_t art; int16_t sec; uint16_t top; };
#define HISTORY 24
static struct place hist[HISTORY];
static unsigned nhist;

static void push_place(void) {
  if (cur_art == 0xFFFFFFFFu) return;
  if (nhist == HISTORY) { memmove(hist, hist + 1, sizeof hist[0] * (HISTORY - 1)); nhist--; }
  hist[nhist].art = cur_art;
  hist[nhist].sec = (int16_t)cur_sec;
  hist[nhist].top = (uint16_t)top;
  nhist++;
  STATS->history = nhist;
}

/* ================= screens ================= */
static void message(const char *title, const char *lines_) {
  ui_message(title, lines_);
  input_reset();
  for (;;) {
    ui_wait_frame();
#ifdef GBW_PORT
    if (ui_resized) { ui_resized = 0; ui_message(title, lines_); }   /* (the 3DS top / bottom screen) */
#endif
    if (input_frame() & (KEY_A | KEY_B)) return;
  }
}

static void busy(const char *what) {
  ui_fill(0, SCR_H - 16, SCR_W, 16, C_WHITE);
  small_draw((SCR_W - (int)small_width(what)) / 2, SCR_H - 12, what, C_GREY);
  scr_present();
}

/* ---- bookmarks: /gbawiki/NAME.bmk, one title a line ---- */
#define BM_MAX 100   /* (2.7: was 64) */
#define BM_LEN 128     /* (a title of 128 bytes or more is not bookmarked) */
/* 2.7: the titles one after another in a pool (as much RAM as the 64 fixed slots of 128 bytes
   before); bm_off[] gives their order, so moving a bookmark only swaps two offsets. */
#define BM_POOL 8192
static char bm_pool[BM_POOL];
static uint16_t bm_off[BM_MAX];
static unsigned nbms, bm_used;
#define BM(i) (bm_pool + bm_off[i])

static int bm_add(const char *t, unsigned n) {   /* 0: no room */
  if (nbms >= BM_MAX || bm_used + n + 1 > BM_POOL) return 0;
  memcpy(bm_pool + bm_used, t, n);
  bm_pool[bm_used + n] = 0;
  bm_off[nbms++] = (uint16_t)bm_used;
  bm_used += n + 1;
  return 1;
}

static void bm_del(unsigned i) {
  unsigned o = bm_off[i], n = (unsigned)strlen(bm_pool + o) + 1;
  memmove(bm_pool + o, bm_pool + o + n, bm_used - o - n);
  bm_used -= n;
  memmove(bm_off + i, bm_off + i + 1, (nbms - i - 1) * sizeof bm_off[0]);
  nbms--;
  for (unsigned k = 0; k < nbms; k++)
    if (bm_off[k] > o) bm_off[k] = (uint16_t)(bm_off[k] - n);
}
/* 2.7: a file with more than BM_MAX lines (edited on a PC): where the lines not loaded begin.
   They are kept when the bookmarks are saved, and move up as bookmarks are deleted. */
static uint32_t bm_tail;

static char *bm_path(char *o) {
  o = fmt_s(o, "/gbawiki/");
  o = fmt_s(o, wiki.name);
  fmt_s(o, ".bmk");
  return o;
}

static char *bm_tmp_path(char *o) {
  return fmt_s(bm_path(o), ".tmp");
}

static void bm_load(void) {
  char path[48];
  bm_path(path);
  nbms = bm_used = 0;
  bm_tail = 0;
  FIL f;
  if (f_open(&f, path, FA_READ) != FR_OK) {
    char tmp[52];                                  /* (power lost between delete and rename: the new file) */
    if (f_rename(bm_tmp_path(tmp), path) != FR_OK || f_open(&f, path, FA_READ) != FR_OK) return;
  }
  static char buf[512];
  unsigned len = 0;
  uint32_t base = 0;                               /* the file offset of buf[0] */
  UINT got;
  for (;;) {
    if (f_read(&f, buf + len, sizeof buf - len, &got) != FR_OK) break;
    len += got;
    unsigned s = 0;
    for (unsigned i = 0; i < len && !bm_tail; i++)
      if (buf[i] == '\n') {
        unsigned n = i - s;
        if (n && buf[i - 1] == '\r') n--;
        if (n && n < BM_LEN) {
          if (!bm_add(buf + s, n)) { bm_tail = base + s; break; }   /* (full: the rest stays in the file) */
        }
        s = i + 1;
      }
    if (bm_tail) break;
    memmove(buf, buf + s, len - s);
    len -= s;
    base += s;
    if (!got || len == sizeof buf) break;
  }
  f_close(&f);
  STATS->bookmarks = nbms;
}

static int bm_save(void) {
  char path[48];
  bm_path(path);
  FIL f;
  UINT w;
  char tmp[52];
  bm_tmp_path(tmp);
  /* with lines not loaded: a new file (ours, then the old file's rest), then it replaces the old one */
  if (f_open(&f, bm_tail ? tmp : path, FA_WRITE | FA_CREATE_ALWAYS) != FR_OK) return 0;
  int ok = 1;
  for (unsigned i = 0; i < nbms && ok; i++)
    ok = f_write(&f, BM(i), (UINT)strlen(BM(i)), &w) == FR_OK && f_write(&f, "\n", 1, &w) == FR_OK;
  if (bm_tail && ok) {
    FIL old;
    ok = f_open(&old, path, FA_READ) == FR_OK;
    if (ok) {
      static char buf[512];
      UINT got;
      ok = f_lseek(&old, bm_tail) == FR_OK;
      while (ok && f_read(&old, buf, sizeof buf, &got) == FR_OK && got)
        ok = f_write(&f, buf, got, &w) == FR_OK && w == got;
      f_close(&old);
    }
  }
  ok = f_close(&f) == FR_OK && ok;
  if (bm_tail) {
    if (ok) ok = f_unlink(path) == FR_OK && f_rename(tmp, path) == FR_OK;
    else f_unlink(tmp);
    if (ok) bm_load();                             /* (a deleted bookmark: the next line not loaded comes in) */
  }
  STATS->bookmarks = nbms;
  return ok;
}

/* ---- history: the last HIST_MAX articles opened, newest first: /gbawiki/NAME.hst
 * ("GWH1", the fact file's article count, then one u32 article number each;
 * a file from another build of the fact file is ignored) ---- */
#define HIST_MAX 100
#define HIST_TITLE 128     /* (a title slot in the file; longer titles are cut) */
#define HIST_HDR 512       /* "GWH2", articles, n, slot[100], id[100] */
/* The history file NAME.hst: a 512-byte header (the order, newest first: each one's article and its title
   slot), then 100 title slots of 128 bytes. Adding an article writes the header and at most one slot;
   the list reads only the titles on screen, straight from their slots (no article lookups). */
static uint32_t hist_ids[HIST_MAX];
static uint8_t hist_slot[HIST_MAX];
static unsigned nhist_ids;

static char *hist_path(char *o) {
  char *e = fmt_s(o, "/gbawiki/");
  e = fmt_s(e, wiki.name);
  return fmt_s(e, ".hst");
}

static void hist_load(void) {
  char path[48];
  hist_path(path);
  nhist_ids = 0;
  FIL f;
  UINT got = 0;
  static uint32_t buf[HIST_HDR / 4];
  uint8_t used[HIST_MAX] = {0};
  if (f_open(&f, path, FA_READ) != FR_OK) return;
  if (f_read(&f, buf, HIST_HDR, &got) != FR_OK) got = 0;
  f_close(&f);
  if (got < HIST_HDR || memcmp(buf, "GWH2", 4) || buf[1] != wiki.articles || buf[2] > HIST_MAX) return;
  const uint8_t *slot = (const uint8_t *)(buf + 3);
  const uint32_t *id = buf + 3 + HIST_MAX / 4;
  for (unsigned i = 0; i < buf[2]; i++) {
    if (slot[i] >= HIST_MAX || used[slot[i]] || id[i] >= wiki.articles) break;   /* (damaged: keep what came before) */
    used[slot[i]] = 1;
    hist_slot[nhist_ids] = slot[i];
    hist_ids[nhist_ids++] = id[i];
  }
  STATS->history_count = nhist_ids;
}

/* ---- where the reader left off: /gbawiki/NAME.res, one 512-byte block ("GWR1", the section opened
 * last as a u16 (0xFFFF: none yet), its title from byte 8). Written when an article or a section is
 * opened (only when it changed); the start opens that article's section list on that section.
 * The title (not the article number) finds it again in a newer build of the fact file. ---- */
#define RES_LEN 512
static char res_title[256];
static int res_sec = -2;                      /* (what the file holds; -2 unknown) */

static void resume_save(int sec) {
  if (sec < 0) sec = -1;
  if (sec == res_sec && !strcmp(res_title, art_title)) return;
  static uint8_t b[RES_LEN];
  memset(b, 0, sizeof b);
  memcpy(b, "GWR1", 4);
  uint16_t s = sec < 0 ? 0xFFFF : (uint16_t)sec;
  b[4] = (uint8_t)s; b[5] = (uint8_t)(s >> 8);
  unsigned n = 0;
  while (art_title[n] && n < 255) n++;
  memcpy(b + 8, art_title, n);
  char path[48];
  fmt_s(fmt_s(fmt_s(path, "/gbawiki/"), wiki.name), ".res");
  FIL f;
  UINT w = 0;
  if (f_open(&f, path, FA_READ | FA_WRITE | FA_OPEN_ALWAYS) != FR_OK) return;
  int ok = f_write(&f, b, RES_LEN, &w) == FR_OK && w == RES_LEN;
  ok = f_close(&f) == FR_OK && ok;
  if (!ok) { res_sec = -2; return; }
  res_sec = sec;
  memcpy(res_title, art_title, n);
  res_title[n] = 0;
  STATS->resume_saves++;
  STATS->resume_sec = s;
}

/* at the start: the article and section saved last (0 when there is none or it is gone) */
static int resume_load(uint32_t *a, int *sec) {
  char path[48];
  fmt_s(fmt_s(fmt_s(path, "/gbawiki/"), wiki.name), ".res");
  static uint8_t b[RES_LEN];
  FIL f;
  UINT got = 0;
  if (f_open(&f, path, FA_READ) != FR_OK) return 0;
  if (f_read(&f, b, RES_LEN, &got) != FR_OK) got = 0;
  f_close(&f);
  if (got < RES_LEN || memcmp(b, "GWR1", 4) || !b[8] || b[8 + 255]) return 0;
  unsigned s = b[4] | b[5] << 8;
  *sec = s == 0xFFFF ? -1 : (int)s;
  return wiki_find((const char *)b + 8, a);
}

/* the list's header (articles, slots) written at the start of the open history file */
static void hist_write_hdr(FIL *f) {
  static uint32_t hdr[HIST_HDR / 4];
  UINT w;
  memset(hdr, 0, sizeof hdr);
  memcpy(hdr, "GWH2", 4);
  hdr[1] = wiki.articles;
  hdr[2] = nhist_ids;
  memcpy(hdr + 3, hist_slot, nhist_ids);
  memcpy(hdr + 3 + HIST_MAX / 4, hist_ids, nhist_ids * sizeof hist_ids[0]);
  if (f_lseek(f, 0) == FR_OK) f_write(f, hdr, HIST_HDR, &w);
}

/* 2.7: one entry out of the history (its title slot is free again); 0 when the card failed */
static int hist_remove(unsigned k) {
  if (k >= nhist_ids) return 1;
  memmove(hist_ids + k, hist_ids + k + 1, (nhist_ids - k - 1) * sizeof hist_ids[0]);
  memmove(hist_slot + k, hist_slot + k + 1, nhist_ids - k - 1);
  nhist_ids--;
  STATS->history_count = nhist_ids;
  char path[48];
  hist_path(path);
  if (!nhist_ids) { FRESULT r = f_unlink(path); return r == FR_OK || r == FR_NO_FILE; }
  FIL f;
  if (f_open(&f, path, FA_READ | FA_WRITE | FA_OPEN_ALWAYS) != FR_OK) return 0;
  hist_write_hdr(&f);
  return f_close(&f) == FR_OK;
}

/* the article just opened (art_title is its title) goes on top */
static void hist_add(uint32_t a) {
  resume_save(-1);
  if (nhist_ids && hist_ids[0] == a) return;     /* (already the newest: nothing to write) */
  uint32_t t0 = cycles();
  unsigned k = 0;
  while (k < nhist_ids && hist_ids[k] != a) k++;
  int fresh = k == nhist_ids;
  uint8_t s;
  if (!fresh) s = hist_slot[k];
  else if (nhist_ids < HIST_MAX) {                /* a free slot (2.7: entries can be removed, so not always the next) */
    uint8_t used[HIST_MAX] = {0};
    for (unsigned i = 0; i < nhist_ids; i++) used[hist_slot[i]] = 1;
    s = 0;
    while (used[s]) s++;
    k = nhist_ids++;
  }
  else k = HIST_MAX - 1, s = hist_slot[k];        /* (full: the oldest goes, its slot is reused) */
  memmove(hist_ids + 1, hist_ids, k * sizeof hist_ids[0]);
  memmove(hist_slot + 1, hist_slot, k);
  hist_ids[0] = a;
  hist_slot[0] = s;
  char path[48];
  hist_path(path);
  FIL f;
  UINT w;
  if (f_open(&f, path, FA_READ | FA_WRITE | FA_OPEN_ALWAYS) == FR_OK) {
    if (fresh) {
      static char t[HIST_TITLE];
      memset(t, 0, sizeof t);
      unsigned n = 0;
      while (art_title[n] && n < HIST_TITLE - 1) n++;
      while (n && art_title[n] && (art_title[n] & 0xC0) == 0x80) n--;   /* (cut on a whole character) */
      memcpy(t, art_title, n);
      if (f_lseek(&f, HIST_HDR + (FSIZE_t)s * HIST_TITLE) == FR_OK) f_write(&f, t, HIST_TITLE, &w);
    }
    hist_write_hdr(&f);
    f_close(&f);
  }
  uint32_t t = cycles() - t0;
  if (t > STATS->hist_save_cycles) STATS->hist_save_cycles = t;
  STATS->history_count = nhist_ids;
}

/* the History list keeps the file open and reads each row's title from its slot */
static FIL hist_f;
static int hist_open;
static void hist_title(unsigned i, char *out) {
  UINT got = 0;
  out[0] = 0;
  if (hist_open && f_lseek(&hist_f, HIST_HDR + (FSIZE_t)hist_slot[i] * HIST_TITLE) == FR_OK)
    f_read(&hist_f, out, HIST_TITLE, &got);
  out[got == HIST_TITLE ? HIST_TITLE - 1 : 0] = 0;
  if (!out[0]) fmt_s(out, "?");
}

static void bookmark_current(void) {
  static char m[400];
  for (unsigned i = 0; i < nbms; i++)
    if (!strcmp(BM(i), art_title)) {
      char *o = fmt_s(m, "Already bookmarked:\n");
      o = fmt_s(o, art_title);
      fmt_s(o, "\n\nA: OK");
      message("Bookmarks", m);
      return;
    }
  if (nbms >= BM_MAX) { message("Bookmarks", "100 bookmarks are the most.\nDelete one first (Settings >\nBookmarks, START on it).\n\nA: OK"); return; }
  if (strlen(art_title) >= BM_LEN) { message("Bookmarks", "This title is too long\nto bookmark.\n\nA: OK"); return; }
  if (!bm_add(art_title, (unsigned)strlen(art_title))) { message("Bookmarks", "There is no room for more\nbookmarks. Delete one first\n(Settings > Bookmarks,\nSTART on it).\n\nA: OK"); return; }
  if (!bm_save()) { bm_del(nbms - 1); message("Bookmarks", "The bookmark could not be\nsaved on the SD card.\n\nA: OK"); return; }
  STATS->bookmarked++;
  char *o = fmt_s(m, "Bookmarked:\n");
  o = fmt_s(o, art_title);
  fmt_s(o, "\n\nSettings > Bookmarks lists\nthem.\n\nA: OK");
  message("Bookmarks", m);
}

enum { GO_SEARCH, GO_ARTICLE, GO_READER, GO_NEWART, GO_NEWED };
static int settings(void);
enum { SET_NONE, SET_ARTICLE, SET_EDITION };
static int reader(void);

static void sec_row(const struct list *l, unsigned i, struct row *o) {
  (void)l;
  struct secinfo *s = &secs[i];
  char *p = o->text;
  for (unsigned k = 0; k < s->level; k++) p = fmt_s(p, "   ");
  fmt_s(p, s->name);
  if (!s->len) o->flags |= RF_GREY;
  if ((int)i == last_sec) fmt_s(o->right, "L");
}

/* Settings from an article (SELECT): GO_NEWART (Settings opened another article), GO_NEWED (another
   fact file), or -1: B, back where SELECT was pressed. */
static int settings_from_article(void) {
  STATS->settings_from_article++;
  int r = settings();
  input_reset();
  return r == SET_ARTICLE ? GO_NEWART : r == SET_EDITION ? GO_NEWED : -1;
}

/* The article's sections; returns GO_SEARCH or GO_READER (a section open). */
static int article(int sel) {
  struct list l = {.title = art_title, .count = nsecs, .sel = sel < 0 ? 0 : (unsigned)sel,
                   .exits = KEY_A | KEY_B | KEY_L | KEY_START | KEY_SELECT, .lock = 1, .screen = SCR_ARTICLE, .row = sec_row,
                   .empty = "This article has no text."};
  STATS->article = cur_art;
  unsigned k;
  for (;;) {                                       /* SELECT: Settings; B there comes back to this list */
    k = list_run(&l);
    if (k == LIST_LOCK) { ui_sleep(); continue; }
    if (k != KEY_SELECT) break;
    int g = settings_from_article();
    if (g >= 0) return g;
  }
  if (k == KEY_START) { bookmark_current(); return GO_ARTICLE; }
  if (k == KEY_L) {
    if (last_sec < 0) return GO_ARTICLE;
    STATS->reopened++;
    l.sel = (unsigned)last_sec;
  } else if (k != KEY_A) return GO_SEARCH;
  if (!nsecs || !secs[l.sel].len) return GO_ARTICLE;
  busy("Opening...");
  if (!open_section((int)l.sel)) { message("gbawiki", "The section could not be read.\n\nA: OK"); return GO_ARTICLE; }
  resume_save((int)l.sel);
  top = sec_top[l.sel];
  if (top >= nlines) top = 0;
  link_sel = -1;
  return GO_READER;
}

static int follow_link(void) {
  static char t[256];
  uint32_t a;
  if (link_sel < 0 || !link_title((unsigned)link_sel, t)) return 0;
  busy("Opening...");
  if (!wiki_find(t, &a)) {
    STATS->link_misses++;
    static char m[320];
    char *o = fmt_s(m, "\"");
    o = fmt_s(o, t);
    fmt_s(o, "\"\nis not in this edition.\n\nA: OK");
    message("gbawiki", m);
    return 0;
  }
  sec_top[cur_sec] = (uint16_t)top;
  /* No article twice in the back history: a link to one already in it (A > B > A) goes back to it,
     the steps after it are dropped, so B still leads straight back. */
  unsigned k = 0;
  while (k < nhist && hist[k].art != a) k++;
  if (k < nhist) { nhist = k; STATS->history = nhist; }
  else if (a != cur_art) push_place();
  if (!open_article(a)) { message("gbawiki", "The article could not be read.\n\nA: OK"); return 0; }
  hist_add(a);
  STATS->links_followed++;
  return 1;
}

/* The reader; returns GO_ARTICLE (its sections) or after a link GO_ARTICLE of the new article. */
/* Page mode: the page (lines 0-8, 9-17, ...) that holds the line at the top, so pages never overlap. */
static void snap_page(void) {
  if (page_mode) top -= top % READ_ROWS;
}

#ifdef GBW_PORT
/* The 3DS's other screen is wider: the section is laid out again, the same text kept at the top. */
static void reflow(void) {
  uint32_t off = 0;
  for (unsigned k = top + 1; k-- > 0;) if (k < nlines && lines[k].a.len) { off = lines[k].a.off; break; }
  if (cur_sec < 0 || !open_section(cur_sec)) return;
  top = 0;
  for (unsigned k = 0; k < nlines; k++) if (lines[k].a.len && lines[k].a.off <= off) top = k;
  unsigned maxtop = nlines > READ_ROWS ? nlines - READ_ROWS : 0;
  if (top > maxtop && !page_mode) top = maxtop;
  snap_page();
}
#endif

static int reader(void) {
  input_reset();
  STATS->page_mode = (uint32_t)page_mode;
  snap_page();
  int lr_sel = link_sel;
  draw_reader();
  uint32_t rep[4] = {0};
  unsigned armed = 0;                        /* keys whose press counted: only they repeat when held */
  for (;;) {
    ui_wait_frame();
#ifdef GBW_PORT
    if (ui_resized) { ui_resized = 0; reflow(); draw_reader(); }
#endif
    unsigned p = input_frame(), h = input_held;
    int moved = 0;
    if ((h & (KEY_L | KEY_R)) == (KEY_L | KEY_R) && (p & (KEY_L | KEY_R))) {   /* L+R: sleep */
      link_sel = lr_sel;                     /* (the L or R pressed first picked no link) */
      ui_sleep();
      armed = 0;
      draw_reader();
      continue;
    }
    if (!(h & (KEY_L | KEY_R))) lr_sel = link_sel;
    static const unsigned keys[4] = {KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT};
    armed &= h;
    for (unsigned j = page_mode ? 2 : 0; j < 4; j++) {   /* pages: Left / Right only */
      int step = 0;
      if (p & keys[j]) { step = 1; rep[j] = vblank_count + 20; armed |= keys[j]; }
      else if (!page_mode && (armed & keys[j]) && (int32_t)(vblank_count - rep[j]) >= 0) {   /* (pages: one per press, as gbareader) */ step = 1; rep[j] = vblank_count + (j < 2 ? 4 : 10); }
      if (!step) continue;
      unsigned maxtop = nlines > READ_ROWS ? nlines - READ_ROWS : 0;
      unsigned old = top;
      if (page_mode) {                       /* a page: READ_ROWS lines (top is a multiple of READ_ROWS) */
        if (j == 2) top = top >= READ_ROWS ? top - READ_ROWS : 0;
        if (j == 3 && top + READ_ROWS < nlines) top += READ_ROWS;
        if (top != old) { moved = 1; STATS->page_turns++; }
        continue;
      }
      if (top > maxtop) top = maxtop;        /* (a last page from page mode) */
      if (j == 0 && top) top--;
      if (j == 1 && top < maxtop) top++;
      if (j == 2) top = top > READ_ROWS - 1 ? top - (READ_ROWS - 1) : 0;
      if (j == 3) top = top + READ_ROWS - 1 < maxtop ? top + READ_ROWS - 1 : maxtop;
      if (top != old) moved = 1;
    }
    if (moved) draw_reader();
    if ((p & KEY_R) && nshown) {             /* R: the first link on the screen, then the next */
      unsigned k = 0;
      if (link_sel >= 0)
        for (unsigned i = 0; i < nshown; i++) if (shown_links[i] == link_sel) { k = i + 1; break; }
      link_sel = k < nshown ? shown_links[k] : -1;
      draw_reader();
    }
    if ((p & KEY_L) && nshown) {             /* L: the last link on the screen, then the one before */
      int k = (int)nshown - 1;
      if (link_sel >= 0)
        for (unsigned i = 0; i < nshown; i++) if (shown_links[i] == link_sel) { k = (int)i - 1; break; }
      link_sel = k >= 0 ? shown_links[k] : -1;
      draw_reader();
    }
    if ((p & KEY_A) && link_sel >= 0) {
      if (follow_link()) return GO_ARTICLE;
      draw_reader();
    }
    if (p & KEY_B) {
      sec_top[cur_sec] = (uint16_t)top;
      last_sec = cur_sec;
      return GO_ARTICLE;
    }
    if (p & KEY_START) { bookmark_current(); draw_reader(); }   /* (a key pressed meanwhile and still down counts) */
    if (p & KEY_SELECT) {                    /* SELECT: Settings; B there comes back to this place */
      sec_top[cur_sec] = (uint16_t)top;
      int g = settings_from_article();
      if (g >= 0) return g;
      STATS->page_mode = (uint32_t)page_mode;
      snap_page();
      lr_sel = link_sel;
      draw_reader();
    }
  }
}

/* ---- search ---- */
#define RESULTS 64
#define SEARCH_HINT "START+B: Settings   START+A: Open"
#define RES_ROWS ((unsigned)(SCR_H - 48) / 16u)   /* (rows that fit under the typed line: 34 + 7 * 16 = 146 on the GBA) */
static struct wiki_hit res[RESULTS];
static unsigned nres, res_sel, res_top;
static wiki_pos res_next;
static char typed_shown[80];
static int searched;

static void do_search(const char *typed) {
  static char q[192];
  uint32_t t0 = cycles();
  wiki_fold(typed, q, sizeof q);
  if (!q[0] && wiki.fold >= 2) strcpy(q, "0");   /* (nothing typed: from the first digit on, not the symbols) */
  wiki_pos p;
  nres = 0;
  res_sel = res_top = 0;
  if (wiki_seek(q, &p)) nres = wiki_list(p, res, RESULTS, &res_next);
  uint32_t t = cycles() - t0;
  if (t > STATS->search_cycles_max) STATS->search_cycles_max = t;
  STATS->results = nres;
}

static void more_results(void) {               /* the list goes on past its end */
  if (nres < RESULTS) return;
  unsigned keep = RES_ROWS;
  memmove(res, res + nres - keep, sizeof res[0] * keep);
  res_sel -= nres - keep;
  res_top = res_top >= nres - keep ? res_top - (nres - keep) : 0;
  wiki_pos nx;
  unsigned n = wiki_list(res_next, res + keep, RESULTS - keep, &nx);
  res_next = nx;
  nres = keep + n;
}

static char status_shown[24];
static void draw_status(void) {
  const char *g = writer_group();
  const char *m = writer_caps() ? "Caps" : writer_shift() ? "Shift" : "";
  char now[24];
  char *o = fmt_s(now, g ? g : "");
  o = fmt_s(o, "|");
  fmt_s(o, m);
  if (!strcmp(now, status_shown)) return;
  strcpy(status_shown, now);
  ui_fill(SCR_W - 90, 0, 90, ROW_Y - 1, C_WHITE);
  if (g && g[0]) small_draw(SCR_W - 6 - (int)small_width(g), 4, g, C_GREY);
  if (m[0]) small_draw(SCR_W - 6 - (int)small_width("abc") - 6 - (int)small_width(m), 4, m, C_GREY);
}

static void draw_search(void) {
  ui_header("gbawiki", 0);
  status_shown[0] = 1;
  status_shown[1] = 0;
  draw_status();
  /* the typed line */
  const char *t = writer_text();
  unsigned caret = writer_caret();
  ui_fill(0, ROW_Y, SCR_W, 18, C_WHITE);
  ui_fill(2, ROW_Y + 1, SCR_W - 4, 16, RGB15(29, 29, 29));
  static char before[80];
  unsigned n = caret < sizeof before - 1 ? caret : sizeof before - 1;
  memcpy(before, t, n);
  before[n] = 0;
  int w = (int)txt_width(before), x = 6;
  if (x + w > SCR_W - 14) x = SCR_W - 14 - w;               /* the caret stays in view */
  if (!t[0]) txt_draw(6, ROW_Y + 1, 0, SCR_W, "Search", 0, C_LIGHT);
  else txt_draw(x, ROW_Y + 1, 4, SCR_W - 4, t, 0, C_BLACK);
  ui_fill(x + w, ROW_Y + 2, 1, 14, C_BLACK);
  ui_fill(0, ROW_Y + 17, SCR_W, 1, C_GREY);
  /* the results */
  if (res_sel < res_top) res_top = res_sel;
  if (res_sel >= res_top + RES_ROWS) res_top = res_sel - RES_ROWS + 1;
  for (unsigned r = 0; r < RES_ROWS; r++) {
    int y = ROW_Y + 18 + (int)r * 16;
    if (y + 16 > SCR_H) break;
    unsigned i = res_top + r;
    uint16_t bg = i == res_sel && i < nres ? C_BLUE : C_WHITE;
    ui_fill(0, y, SCR_W, 16, bg);
    if (i >= nres) continue;
    struct wiki_hit *h = &res[i];
    unsigned whole;
    unsigned x1 = h->redirect ? SCR_W - 30 : SCR_W - 6;
    size_t k = txt_fit(h->title, x1 - 6, &whole);
    static char cut[HIT_TITLE + 4];
    memcpy(cut, h->title, k);
    cut[k] = 0;
    if (!whole) strcat(cut, "...");
    txt_draw(6, y, 0, x1, cut, 0, C_BLACK);
    if (h->redirect) small_draw(SCR_W - 6 - (int)small_width("->"), y + 5, "->", C_GREY);
  }
#ifdef GBW_PORT
  { int end = ROW_Y + 18 + (int)RES_ROWS * 16; if (end < SCR_H - 14) ui_fill(0, end, SCR_W, SCR_H - 14 - end, C_WHITE); }
#endif
  ui_fill(0, SCR_H - 14, SCR_W, 14, C_WHITE);   /* the keys, small and light grey */
  small_draw((SCR_W - (int)small_width(SEARCH_HINT)) / 2, SCR_H - 10, SEARCH_HINT, C_LIGHT);
  STATS->screen = SCR_SEARCH;
  STATS->sel = res_sel;
  STATS->top = res_top;
  STATS->count = nres;
  STATS->typed_len = (uint32_t)strlen(t);
}

static void new_edition(void);

/* Returns GO_ARTICLE when an article was opened. */
static int search(void) {
  input_reset();
  if (!searched || strcmp(typed_shown, writer_text())) { strcpy(typed_shown, writer_text()); do_search(typed_shown); searched = 1; }
  draw_search();
  unsigned stale = input_held;               /* keys still down from the last screen (B that closed an article) */
  for (;;) {
    ui_wait_frame();
#ifdef GBW_PORT
    if (ui_resized) { ui_resized = 0; draw_search(); }
#endif
    unsigned pr = input_frame();             /* (a tap the busy screen missed still counts: input_frame saw it) */
    stale &= input_held;                     /* until released, they do not type (B would delete a letter) */
    unsigned f = writer_frame((uint16_t)((input_held | pr) & ~stale));
    int redraw = 0;
    if (f & WRITER_TEXT) {
      if (strcmp(typed_shown, writer_text())) { strcpy(typed_shown, writer_text()); do_search(typed_shown); }
      redraw = 1;
    }
    if ((f & WRITER_UP) && res_sel) { res_sel--; redraw = 1; }
    if ((f & WRITER_DOWN) && nres) {
      if (res_sel + 1 >= nres) more_results();
      if (res_sel + 1 < nres) { res_sel++; redraw = 1; }
    }
    if (f & WRITER_PAGE_NEXT) {
      for (unsigned k = 0; k < RES_ROWS; k++) { if (res_sel + 1 >= nres) more_results(); if (res_sel + 1 < nres) res_sel++; }
      redraw = 1;
    }
    if (f & WRITER_PAGE_PREV) { res_sel = res_sel > RES_ROWS ? res_sel - RES_ROWS : 0; redraw = 1; }
    if ((f & (WRITER_START_A | WRITER_START_ALONE)) && nres) {
      busy("Opening...");
      push_place();
      nhist = 0;                               /* (a new search starts a new history) */
      if (open_article(res[res_sel].article)) { hist_add(res[res_sel].article); return GO_ARTICLE; }
      message("gbawiki", "The article could not be read.\n\nA: OK");
      redraw = 1;
    }
    if (f & WRITER_START_B) {
      int r = settings();
      if (r == SET_ARTICLE) return GO_ARTICLE;
      if (r == SET_EDITION) new_edition();
      input_reset();
      redraw = 1;
    }
    if (redraw) draw_search();
    else draw_status();
  }
}

/* ---- settings (START+B on the search, SELECT in an article) ---- */
static const char *const about_titles[] = {"Credits", "Parts made by others"};
static const char *const about_lines[][9] = {
  {"gbawiki " VERSION, "(c) 2026 halimj", "GPL-3.0-or-later", "No warranty.", "#Source:", "github.com/Xinon232/gbawiki",
   "#More apps:", "halimj.itch.io", "Keys: Settings > Controls"},
  {"#Text: Wikipedia, CC BY-SA 4.0", "Fact files fall under it too.", "#Typing: gbawriter (GPL-3.0)", PORT_SD_LINE,
   "#Inflate: miniz (MIT)", "#Fonts: SuperFW (GPL)", "#Arabic: Ghoulam by Imad AlFil,", "CC BY 4.0", "More in NOTICES.md"},
};

/* Controls: the search's keys first, then gbawriter's typing (its own help, gbawriter's writer_help.cpp), then reading. */
static const char *const ctl_titles[] = {"Search results", "Letters", "L layer", "Spaces and case", "Symbols", "Accents",
                                         "An article", "Resume", "Reading", "Bookmarks", "Sleep"};
static const char *const ctl_lines[][9] = {
  {"#Hold START and press", "Up/Down: choose a result.", "L/R: a page of results.", "A: open it (or START alone).",
   "B: Settings.", "#Typing", "With gbawriter's keys (next", "pages). Accents, spaces and", "punctuation don't matter."},
  {"Hold a direction, then", "B / A / R: letter 1 / 2 / 3.", "#Letters", "Up: abc    Right: hij", "Down: nop  Left: tuw",
   "#Two more", "Hold Right, press R twice: g.", "Hold Left, press R twice: v.", ""},
  {"Hold L and a direction,", "then B / A / R:", "#Letters", "Up: def    Right: klm", "Down: qrs  Left: xyz", "",
   "L is held, it is never", "switched on and off.", ""},
  {"#Spaces", "A alone: space.  B: delete.", "Hold A or B alone: repeat.", "#Case", "Short R alone: Shift.",
   "Hold R alone (0.8 s): Caps.", "R alone again: back to normal.", "(The search ignores case.)", ""},
  {"Select alone: types a period.", "Keep Select held to change it.", "#While Select is held", "Up/Down: 1 2 3 4 5 6 7 8 9 0",
   "R: . , ' \" : ! ?   L: back", "Right: ( ) / ; @ # % & _ + = -", "Left: the same, backwards.", "Release Select: keep it.", ""},
  {"#Two ways", "Hold Select, then type a letter:", "it gets its first accent.", "Or type a letter, keep its keys",
   "held and press Select.", "#More accents", "Keep Select held and press", "B / A / R again.", "(The search ignores accents.)"},
  {"#The sections", "A: open a section.", "L: the section read last,", "at the same place.", "B: back (to the article",
   "before a link, or the search).", "START: bookmark the article.", "SELECT: Settings (B there:", "back here)."},
  {"#Resume last article", "(Settings, On at first)", "The next start opens the", "article read last, its", "sections with the cursor on",
   "the one opened last.", "Off: the start opens the", "search.", ""},
  {"#Scrolling", "Up/Down: scroll.", "Left/Right: a screen.", "#Pages (Settings > Reading)", "Left/Right: page before / next.",
   "Up/Down: nothing.", "#Both", "R/L: pick a link. A: follow it.", "B: sections. SELECT: Settings."},
  {"#Settings > Bookmarks", "A: open the article.", "Hold A + Up/Down: move it.", "START: delete it (asks first).",
   "B: back.", "#Settings > History", "The last 100 articles,", "newest on top. A: open one.",
   "START: delete one or clear all."},
#ifdef GBW_PORT
  {"L+R: sleep (not on the search).", "#Wake up", "Hold START for 1 second.", "SELECT instead: night mode", "(dark, saved; START: day).",
   "#Screens", "Hold X 1 s: the other screen.", "Lid closed: the screen off,", "keys locked until it opens."},
#else
  {"L+R together: sleep. The", "screen goes off and the GBA", "uses almost no power.", "#Wake up", "Hold START for 1 second.",
   "SELECT instead: night mode", "(dark, saved; START: day).", "#Where", "Everywhere but the search."},
#endif
};

static char ed_names[WIKI_MAX_EDITIONS][20];
static char ed_labels[WIKI_MAX_EDITIONS][48];
static int n_eds;

/* GBAWIKI.SYS: the edition's name, a 0 byte, the reading mode (1: pages; missing: scrolling), then
   Resume last article (1: off; missing: on), then night mode (2.5: 1 on; missing: off) */
#define SYS_PATH "/gbawiki/GBAWIKI.SYS"
static void save_edition(const char *name) {
  FIL f;
  UINT w;
  if (f_open(&f, SYS_PATH, FA_WRITE | FA_CREATE_ALWAYS) != FR_OK) return;
  f_write(&f, name, (UINT)strlen(name) + 1, &w);
  uint8_t pm = (uint8_t)page_mode;
  f_write(&f, &pm, 1, &w);
  uint8_t ro = (uint8_t)!resume_on;
  f_write(&f, &ro, 1, &w);
  uint8_t nm = (uint8_t)scr_night_on();
  f_write(&f, &nm, 1, &w);
  f_close(&f);
}

static int saved_edition(char *out) {     /* the edition chosen last (GBAWIKI.SYS), 1 when there is one */
  FIL f;
  UINT got = 0;
  static char b[24];
  if (f_open(&f, SYS_PATH, FA_READ) != FR_OK) return 0;
  int ok = f_read(&f, b, sizeof b - 1, &got) == FR_OK && got > 0;
  f_close(&f);
  b[ok ? got : 0] = 0;
  unsigned n = 0;
  while (n < got && n < 19 && b[n]) n++;
  memcpy(out, b, n);
  out[n] = 0;
  page_mode = n + 1 < got && b[n + 1] == 1;
  resume_on = !(n + 2 < got && b[n + 2] == 1);
  scr_set_night(n + 3 < got && b[n + 3] == 1);   /* 2.5: night mode comes back */
  STATS->night = scr_night_on();
  return ok && out[0];
}

/* 2.5: night mode switched at a wake-up (ui_sleep): saved with the edition */
void ui_night_changed(unsigned on) {
  (void)on;
  if (wiki.name[0]) save_edition(wiki.name);
}

static void fatal(const char *t);

/* opens edition i, 1 when it worked; 0 after a message when it cannot be read but there are others to
   choose (the only one: the message stays) */
static int open_edition(int i) {
  ui_message("gbawiki", "Opening the fact file...");
  int r = wiki_open(ed_names[i]);
  STATS->wiki_ok = (uint32_t)r;
  if (r == WE_OK) { bm_load(); hist_load(); }
  if (r != WE_OK) {
    static char m[200];
    char *o = fmt_s(m, "The fact file ");
    o = fmt_s(o, ed_names[i]);
    o = fmt_s(o, "\ncould not be opened (");
    o = fmt_u(o, (uint32_t)r);
    fmt_s(o, n_eds > 1 ? ").\n\nAre all its files there?\n\nA: choose another one" : ").\n\nAre all its files there?");
    do message("gbawiki", m); while (n_eds < 2);
    return 0;
  }
  return 1;
}

static int cur_edition(void) {
  for (int i = 0; i < n_eds; i++) if (!strcmp(ed_names[i], wiki.name)) return i;
  return 0;
}

/* Choose a fact file; returns 1 when another one was opened. */
static int choose_fact_file(void) {
  static const char *opts[WIKI_MAX_EDITIONS];
  for (int i = 0; i < n_eds; i++) opts[i] = ed_labels[i];
  int now = cur_edition();
  int pick = ui_choose("Fact file", opts, (unsigned)n_eds, (unsigned)now, SCR_EDITION);
  if (pick < 0 || pick == now) return 0;
  if (!open_edition(pick)) {                        /* back to the one before */
    if (!open_edition(now)) fatal("No fact file could be opened.\n\nTurn the console off and\ncopy the files again.");
    return 1;
  }
  save_edition(ed_names[pick]);
  STATS->editions_switched++;
  return 1;
}

/* Settings rows, top to bottom */
enum { ROW_BOOKMARKS, ROW_HISTORY, ROW_RANDOM, ROW_READING, ROW_CONTROLS, ROW_FACT_FILE, ROW_RESUME, ROW_ABOUT, N_ROWS };

static void settings_row(const struct list *l, unsigned i, struct row *o) {
  (void)l;
  if (i == ROW_FACT_FILE) {
    fmt_s(o->text, "Fact file");
    unsigned n = 0;
    const char *t = wiki.label;
    while (t[n] && n < 24) n++;
    while (n && (t[n] & 0xC0) == 0x80) n--;
    memcpy(o->right, t, n);
    o->right[n] = 0;
    if (t[n]) fmt_s(o->right + n, "...");
  } else if (i == ROW_BOOKMARKS) {
    fmt_s(o->text, "Bookmarks");
    fmt_u(o->right, nbms);
  } else if (i == ROW_HISTORY) {
    fmt_s(o->text, "History");
    fmt_u(o->right, nhist_ids);
  } else if (i == ROW_READING) {
    fmt_s(o->text, "Reading");
    fmt_s(o->right, page_mode ? "Pages" : "Scrolling");
  } else if (i == ROW_RESUME) {
    fmt_s(o->text, "Resume last article");
    fmt_s(o->right, resume_on ? "On" : "Off");
  } else fmt_s(o->text, i == ROW_RANDOM ? "Random article" : i == ROW_CONTROLS ? "Controls" : "Credits");
}

static void hist_row(const struct list *l, unsigned i, struct row *o) {
  (void)l;
  uint32_t t0 = cycles();
  hist_title(i, o->text);
  uint32_t t = cycles() - t0;
  if (t > STATS->hist_row_cycles) STATS->hist_row_cycles = t;
}

/* the history: the last 100 opened articles, newest on top; A opens one (1), B back (0) */
static int history(void) {
  struct list l = {.title = "History", .count = nhist_ids, .exits = KEY_A | KEY_B | KEY_START, .lock = 1, .screen = SCR_HISTORY,
                   .row = hist_row, .empty = "No articles opened yet.\n\nThe last 100 articles\nyou open are listed here."};
  for (;;) {
    l.count = nhist_ids;
    char path[48];
    hist_path(path);
    hist_open = f_open(&hist_f, path, FA_READ) == FR_OK;
    unsigned k = list_run(&l);
    if (hist_open) f_close(&hist_f);
    hist_open = 0;
    if (k == LIST_LOCK) { ui_sleep(); continue; }
    if (k == KEY_START && nhist_ids) {               /* 2.7: delete this entry, or clear the history (asks first) */
      static const char *const what[] = {"Cancel", "Delete this one", "Clear history"};
      static const char *const yn[] = {"No", "Yes"};
      int c = ui_choose("History", what, 3, 0, SCR_CONFIRM);
      if (c == 1) {
        if (!hist_remove(l.sel)) message("History", "The history could not be\nsaved on the SD card.\n\nA: OK");
        if (l.sel >= nhist_ids && nhist_ids) l.sel = nhist_ids - 1;
        if (l.top > l.sel) l.top = l.sel;
        continue;
      }
      if (c == 2 && ui_choose("Clear history?", yn, 2, 0, SCR_CONFIRM) == 1) {
        char path[48];
        hist_path(path);
        FRESULT r = f_unlink(path);
        if (r == FR_OK || r == FR_NO_FILE) {
          nhist_ids = 0;
          STATS->history_count = 0;
          l.sel = l.top = 0;
        } else message("History", "The history could not be\ncleared on the SD card.\n\nA: OK");
      }
      continue;
    }
    if (k != KEY_A || !nhist_ids) return 0;
    uint32_t a = hist_ids[l.sel];
    busy("Opening...");
    if (!open_article(a)) { message("History", "The article could not be read.\n\nA: OK"); continue; }
    hist_add(a);
    STATS->history_opened++;
    nhist = 0;
    return 1;
  }
}

static void bm_row(const struct list *l, unsigned i, struct row *o) {
  (void)l;
  fmt_s(o->text, BM(i));
}

/* the bookmarks: A opens one (1); A held + Up / Down moves it; START deletes one (asks first), B back (0) */
static int bookmarks(void) {
  struct list l = {.title = "Bookmarks", .count = nbms, .exits = KEY_A | KEY_B | KEY_START, .lock = 1, .screen = SCR_BOOKMARKS,
                   .row = bm_row, .empty = "No bookmarks yet.\n\nSTART in an article\nbookmarks it.\n\nHold A + Up / Down: move one.\nSTART: delete one."};
  for (;;) {
    l.count = nbms;
    if (l.sel >= nbms && nbms) l.sel = nbms - 1;
    unsigned k = list_run(&l);
    if (k == LIST_LOCK) { ui_sleep(); continue; }
    if (k == KEY_B || !nbms) return 0;
    if (k == KEY_START) {
      static const char *const yn[] = {"No", "Yes"};
      static char t[40];
      fmt_s(t, "Delete bookmark?");
      if (ui_choose(t, yn, 2, 0, SCR_CONFIRM) == 1) {
        bm_del(l.sel);
        if (!bm_save()) message("Bookmarks", "The bookmarks could not be\nsaved on the SD card.\n\nA: OK");
        STATS->bookmarks_deleted++;
      }
      continue;
    }
    /* A: held with Up / Down it moves the bookmark (as gbamp3's queue); let go unmoved, it opens */
    int moved = 0;
    for (;;) {
      ui_wait_frame();
      unsigned p = input_frame();
      if (!(input_held & KEY_A)) break;
      int d = (p & KEY_UP) ? -1 : (p & KEY_DOWN) ? 1 : 0;
      if (!d || (d < 0 && !l.sel) || (d > 0 && l.sel + 1 >= nbms)) continue;
      unsigned o = l.sel + (unsigned)d;
      uint16_t t = bm_off[l.sel];
      bm_off[l.sel] = bm_off[o];
      bm_off[o] = t;
      l.sel = o;
      moved = 1;
      STATS->bookmarks_moved++;
      list_draw(&l);
    }
    if (moved) {
      if (!bm_save()) message("Bookmarks", "The bookmarks could not be\nsaved on the SD card.\n\nA: OK");
      continue;
    }
    uint32_t a;
    busy("Opening...");
    if (!wiki_find(BM(l.sel), &a) || !open_article(a)) {
      message("Bookmarks", "This article is not in\nthis fact file any more.\n\nA: OK");
      continue;
    }
    hist_add(a);
    nhist = 0;
    return 1;
  }
}

/* Settings: SET_ARTICLE (a random article is open), SET_EDITION (another fact file), SET_NONE. */
static int settings(void) {
  struct list l = {.title = "Settings", .count = N_ROWS, .exits = KEY_A | KEY_B, .lock = 1, .screen = SCR_GW_MENU, .row = settings_row};
  for (;;) {
    unsigned k = list_run(&l);
    if (k == LIST_LOCK) { ui_sleep(); continue; }
    if (k != KEY_A) return SET_NONE;
    if (l.sel == ROW_FACT_FILE) {
      if (n_eds < 2) message("Fact file", "Only one fact file is in\n/gbawiki. Copy another one\n(for example another\nlanguage's Wikipedia) there\nto choose it here.\n\nA: OK");
      else if (choose_fact_file()) return SET_EDITION;
    } else if (l.sel == ROW_BOOKMARKS) {
      if (bookmarks()) return SET_ARTICLE;
    } else if (l.sel == ROW_HISTORY) {
      if (history()) return SET_ARTICLE;
    } else if (l.sel == ROW_RANDOM) {
      static uint32_t seed = 0x9E3779B9u;
      seed ^= vblank_count * 2654435761u ^ cycles();
      seed = seed * 1664525u + 1013904223u;
      if (!wiki.articles) continue;
      uint32_t a = (uint32_t)(((uint64_t)seed * wiki.articles) >> 32);
      busy("Opening...");
      nhist = 0;
      STATS->randoms++;
      if (open_article(a)) { hist_add(a); return SET_ARTICLE; }
      message("gbawiki", "The article could not be read.\n\nA: OK");
    } else if (l.sel == ROW_READING) {     /* A: Scrolling <-> Pages, saved at once */
      page_mode = !page_mode;
      STATS->page_mode = (uint32_t)page_mode;
      STATS->mode_switches++;
      save_edition(wiki.name);
    } else if (l.sel == ROW_RESUME) {      /* A: On <-> Off, saved at once */
      resume_on = !resume_on;
      save_edition(wiki.name);
    } else if (l.sel == ROW_CONTROLS) {
      ui_pages(ctl_titles, ctl_lines, sizeof ctl_titles / sizeof ctl_titles[0], SCR_GW_CONTROLS);
    } else {
      ui_pages(about_titles, about_lines, 2, SCR_GW_ABOUT);
    }
  }
}

/* ================= start ================= */
#ifndef GBW_PORT
static const char *cart_name(unsigned k) {
  return k == CART_SUPERCARD ? "SuperCard" : k == CART_EZFO ? "EZ-Flash Omega" : k == CART_EDGBA ? "EverDrive" : k == CART_EDPRO ? "EverDrive Pro" : "no card";
}
#endif

static void fatal(const char *t) {
  for (;;) { message("gbawiki", t); }
}

static void choose_edition(void) {
  n_eds = wiki_editions(ed_names, WIKI_MAX_EDITIONS);
  if (n_eds < 0)
    fatal(n_eds == -WE_NO_FOLDER ? "No folder gbawiki on the\nSD card.\n\nCopy a fact file (the files\nNAME.inf, .idx, .art, .blk\nand NAME-000.dat) into\n/gbawiki." :
                                   "No fact file in /gbawiki\n(a NAME.inf file and the\nfiles that go with it).");
  for (int i = 0; i < n_eds; i++) wiki_label(ed_names[i], ed_labels[i], sizeof ed_labels[i]);
  int pick = -1;
  static char last[20];
  if (saved_edition(last))
    for (int i = 0; i < n_eds; i++) if (!strcmp(ed_names[i], last)) pick = i;
  if (pick < 0 && n_eds == 1) pick = 0;
  if (pick >= 0 && open_edition(pick)) return;
  for (;;) {                                       /* saved once it has opened: a broken one is not taken again at every start */
    static const char *opts[WIKI_MAX_EDITIONS];
    for (int i = 0; i < n_eds; i++) opts[i] = ed_labels[i];
    do pick = ui_choose("Choose a fact file", opts, (unsigned)n_eds, 0, SCR_EDITION); while (pick < 0);
    if (open_edition(pick)) { save_edition(ed_names[pick]); return; }
  }
}

/* after another fact file was opened: nothing of the old one is kept */
static void new_edition(void) {
  nhist = 0;
  cur_art = 0xFFFFFFFFu;
  last_sec = -1;
  searched = 0;
  writer_begin("");
  typed_shown[0] = 0;
  do_search("");
  searched = 1;
}

int main(void) {
  volatile struct gbv_stats *s = STATS;
#ifdef GBW_PORT
  port_init();                                     /* screens, keys, the refresh (app/port) */
  s->magic = GBV_STATS_MAGIC;
  s->state = ST_BOOT;
  s->article = 0xFFFFFFFFu;
  ui_begin();
  ui_message("gbawiki", "Reading the SD card...");
  FRESULT r = f_mount(&fs, "", 1);
  if (r != FR_OK) {
    static char t[160];
    char *o = fmt_s(t, "No SD card found (");
    o = fmt_u(o, r);
    fmt_s(o, ").\n\nTurn the console off, check\nthe card and start again.");
    fatal(t);
  }
  port_ready();                                    /* the screen chosen before (SCREEN.NDS / .3DS) */
#else
  for (unsigned i = 0; i < 0x1000 / 4; i++) ((volatile uint32_t *)GBV_STATS_ADDR)[i] = 0;
  s->magic = GBV_STATS_MAGIC;
  s->state = ST_BOOT;
  s->article = 0xFFFFFFFFu;
  ui_begin();
  R32(IRQ_VECTOR) = (uint32_t)irq_handler;
  R16(REG_DISPSTAT) = 1 << 3;                      /* VBlank IRQ */
  R16(REG_IE) = IRQ_VBLANK;
  R16(REG_TM2CNT) = 0; R16(REG_TM3CNT) = 0;        /* the cycle counter (hw.h cycles()) */
  R16(REG_TM3CNT + 2) = 0x0084;
  R16(REG_TM2CNT + 2) = 0x0080;
  R16(REG_IME) = 1;
  ui_message("gbawiki", "Reading the SD card...");
  ezfo_irq_live = 1;
  FRESULT r = f_mount(&fs, "", 1);
  s->cart = cart_kind;
  R16(REG_WAITCNT) |= 0x4000;                      /* ROM prefetch (as gbatime) */
  if (r != FR_OK) {
    static char t[160];
    char *o = fmt_s(t, "No SD card found (");
    o = fmt_u(o, r);
    o = fmt_s(o, ", ");
    o = fmt_s(o, cart_name(cart_kind));
    fmt_s(o, ").\n\nTurn the GBA off, check the\ncard and start again.");
    fatal(t);
  }
#endif
  exfat_repair_dir(&fs, "/gbawiki", 1);            /* a name a power cut left half written (exFAT) */
  gbasd_alloc_hint(&fs, "/gbawiki");               /* the first save looks for free space near our files */
  choose_edition();
  writer_begin("");
  s->state = ST_PICKER;
  int go = GO_SEARCH, sel = 0;
  {                                                /* back where the reader left off: that article's sections */
    uint32_t a;
    int sec;
    if (resume_on && resume_load(&a, &sec)) {
      busy("Opening...");
      if (open_article(a)) {
        go = GO_ARTICLE;
        if (sec >= (int)nsecs) sec = -1;
        sel = sec < 0 ? 0 : sec;
        last_sec = sec;
        res_sec = sec;
        strcpy(res_title, art_title);
        s->resumed = 1;
      }
    }
  }
  for (;;) {
    if (go == GO_NEWART) { go = GO_ARTICLE; sel = 0; continue; }
    if (go == GO_NEWED) { new_edition(); go = GO_SEARCH; continue; }
    if (go == GO_SEARCH) {
      go = search();
      sel = 0;
    } else if (go == GO_ARTICLE) {
      int g = article(sel);
      if (g == GO_SEARCH) {                    /* B: back to the article before, or to the search */
        if (nhist) {
          struct place pl = hist[--nhist];
          STATS->history = nhist;
          busy("Opening...");
          if (open_article(pl.art) && pl.sec >= 0 && pl.sec < (int)nsecs && open_section(pl.sec)) {
            resume_save(pl.sec);
            top = pl.top < nlines ? pl.top : 0;
            last_sec = pl.sec;
            link_sel = -1;
            go = GO_READER;
            continue;
          }
          if (cur_art == pl.art) resume_save(-1);
          go = GO_ARTICLE;
          sel = 0;
          continue;
        }
        go = GO_SEARCH;
      } else {
        go = g;
      }
    } else {
      sel = cur_sec;
      go = reader();
      if (cur_sec >= 0 && go == GO_ARTICLE && last_sec != cur_sec) sel = 0;   /* (a link: a new article) */
    }
  }
}
