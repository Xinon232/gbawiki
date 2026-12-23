/* halimj, 2026. GPL-3.0-or-later.
 * Screens, lists and sleep (ui.h); the look and the sleep are gbamp3's. */
#include "ui.h"
#include <string.h>
#include "irq.h"
#include "font.h"
#include "hw.h"
#include "input.h"
#include "screen.h"
#include "stats.h"

#define LIST_DELAY 24u     /* Up / Down held: repeats after 0.4 s, */
#define LIST_REPEAT 8u     /* then every 8 frames (as gbavocab); a fresh press past either end wraps, holding stops there */

int (*ui_idle)(void);
void ui_wait_frame(void) {
  scr_present();
  uint32_t v = vblank_count;
  while (vblank_count == v)
    if (!(ui_idle && ui_idle())) halt();
#ifdef GBW_PORT
  if (port_width_changed()) { memset(scr, scr_color(C_WHITE), sizeof scr); scr_dirty(0, SCR_H); ui_resized = 1; }
#endif
}

void ui_begin(void) {
  static int done;
  scr_mode();                                     /* mode 4, two pages (screen.h) */
  if (done) return;
  /* BG2 unscaled, unturned: only once (nothing else changes it). 6.0: a write
   * of the reference point while the screen is drawn restarts the picture
   * from its top row at that line: every new screen showed its title near
   * the bottom for one refresh (the "flash" when a list opened). */
  done = 1;
#ifndef GBW_PORT
  R16(0x04000020) = 0x100;
  R16(0x04000022) = 0;
  R16(0x04000024) = 0;
  R16(0x04000026) = 0x100;
  R32(0x04000028) = 0;
  R32(0x0400002C) = 0;
#endif
}

void ui_fill(int x, int y, int w, int h, uint16_t c) {
  if (x < 0) { w += x; x = 0; }
  if (x + w > SCR_W) w = SCR_W - x;
  unsigned idx = scr_color(c);
  for (int j = y; j < y + h && j < SCR_H; j++) {
    if (j < 0 || w <= 0) continue;
    memset(scr + j * SCR_W + x, (int)idx, (size_t)w);
  }
  scr_dirty(y, y + h);
}

/* Latin text in the 5x7 font; anything else in the 16 px font (Greek, Cyrillic names). */
static int latin(const char *s) {
  while (*s) {
    uint32_t c = utf8_next(&s);
    if (c > 0x24f) return 0;
  }
  return 1;
}

int (*ui_tick)(void);
const char *(*ui_clock)(void);
static char hdr_right[24];

void ui_header(const char *title, const char *right) {
  if (!right && ui_clock) right = ui_clock();
  hdr_right[0] = 0;
  if (right) { strncpy(hdr_right, right, sizeof hdr_right - 1); hdr_right[sizeof hdr_right - 1] = 0; }
  ui_fill(0, 0, SCR_W, ROW_Y, C_WHITE);
  unsigned rw = right ? small_width(right) : 0;
  int avail = SCR_W - 12 - 2 * (int)rw - (rw ? 8 : 0);
  if (latin(title)) {
    static char t[64];
    unsigned n = 0, chars = 0, fits = small_width(title) <= (unsigned)avail;
    const char *p = title;
    while (*p && n < sizeof t - 8) {              /* cut with "..." to fit */
      if (!fits && (chars + 4) * 6 - 1 > (unsigned)avail) { t[n++] = '.'; t[n++] = '.'; t[n++] = '.'; break; }
      const char *q = p;
      utf8_next(&q);
      while (p < q) t[n++] = *p++;
      chars++;
    }
    t[n] = 0;
    small_draw((SCR_W - (int)small_width(t)) / 2, 4, t, C_BLACK);
  } else {
    unsigned w = txt_width(title);
    int x = w < (unsigned)avail ? (SCR_W - (int)w) / 2 : (SCR_W - avail) / 2;
    txt_draw(x, -0, x, x + avail, title, 0, C_BLACK);
  }
  if (right) small_draw(SCR_W - 6 - (int)rw, 4, right, C_GREY);
  ui_fill(0, ROW_Y - 1, SCR_W, 1, C_GREY);
}

static void icon_folder(int x, int y, uint16_t c, uint16_t bg) {
  ui_fill(x, y, 5, 2, c);
  ui_fill(x, y + 2, 11, 8, c);
  ui_fill(x + 1, y + 3, 9, 6, bg);
}

static void icon_check(int x, int y, uint16_t c) {
  static const uint8_t pts[][2] = {{0, 5}, {1, 6}, {2, 7}, {3, 6}, {4, 5}, {5, 4}, {6, 3}, {7, 2}, {8, 1}};
  for (unsigned i = 0; i < sizeof pts / sizeof pts[0]; i++) {
    ui_fill(x + pts[i][0], y + pts[i][1], 1, 2, c);
  }
}

/* ---- the list widget ---- */
static struct row rowbuf;
static int mq_off, mq_wait, mq_hold;     /* marquee of the selected row */

static int row_x(const struct row *r) { return (r->flags & RF_FOLDER) ? 21 : 6; }
static int row_x1(const struct row *r) {
  return r->right[0] ? SCR_W - 6 - (int)small_width(r->right) - 6 : SCR_W - 6;
}

static void draw_row(struct list *l, unsigned i, unsigned skip) {
  unsigned r = i - l->top;
  int y = ROW_Y + (int)r * ROW_H;
#ifdef GBW_PORT
  if (r == ROWS - 1 && y + ROW_H < SCR_H) ui_fill(0, y + ROW_H, SCR_W, SCR_H - y - ROW_H, C_WHITE);   /* (below the last row) */
#endif
  if (i >= l->count) { ui_fill(0, y, SCR_W, ROW_H, C_WHITE); return; }
  struct row *w = &rowbuf;
  w->text[0] = w->right[0] = 0;
  w->flags = 0;
  l->row(l, i, w);
  int sel = i == l->sel && !(w->flags & (RF_GREY | RF_SUB));
  uint16_t bg = sel ? C_BLUE : C_WHITE, fg = (w->flags & RF_GREY) ? C_LIGHT : C_BLACK;
  if (w->flags & RF_SUB) {
    ui_fill(0, y, SCR_W, ROW_H, C_WHITE);
    small_draw(6, y + 5, w->text, C_GREY);
  } else {
    int x = row_x(w), x1 = row_x1(w);
    ui_fill(0, y, x, ROW_H, bg);
    ui_fill(x1, y, SCR_W - x1, ROW_H, bg);
    if (w->flags & RF_FOLDER) icon_folder(6, y + 4, fg, bg);
    unsigned whole;
    size_t n = txt_fit(w->text, (unsigned)(x1 - x), &whole);
    if (!whole && !skip) {                        /* "..." until it scrolls */
      static char cut[260];
      memcpy(cut, w->text, n);
      memcpy(cut + n, "...", 4);
      txt_draw_bg(x, y, x, x1, cut, 0, fg, bg);
    } else {
      txt_draw_bg(x, y, x, x1, w->text, skip, fg, bg);
    }
    if (w->flags & RF_CHECK) {
      unsigned tw = txt_width(w->text);
      if (x + (int)tw + 14 < x1) icon_check(x + (int)tw + 5, y + 4, fg);
    }
    if (w->right[0]) small_draw(SCR_W - 6 - (int)small_width(w->right), y + 5, w->right, C_GREY);
  }
  if (w->flags & RF_SEP) ui_fill(0, y, SCR_W, 1, C_GREY);
}

static int selectable(struct list *l, unsigned i) {
  struct row *w = &rowbuf;
  w->text[0] = w->right[0] = 0;
  w->flags = 0;
  l->row(l, i, w);
  return !(w->flags & (RF_GREY | RF_SUB));
}

static void stats_list(struct list *l) {
  STATS->screen = l->screen;
  STATS->sel = l->sel;
  STATS->top = l->top;
  STATS->count = l->count;
}

void list_draw(struct list *l) {
  ui_header(l->title, 0);
  if (l->sel >= l->count) l->sel = l->count ? l->count - 1 : 0;
  if (l->count && !selectable(l, l->sel)) {
    for (unsigned i = 0; i < l->count; i++)
      if (selectable(l, i)) { l->sel = i; break; }
  }
  if (l->sel < l->top) l->top = l->sel;
  if (l->sel >= l->top + ROWS) l->top = l->sel - ROWS + 1;
  if (l->top + ROWS > l->count) l->top = l->count > ROWS ? l->count - ROWS : 0;
  for (unsigned r = 0; r < ROWS; r++) draw_row(l, l->top + r, 0);
  if (!l->count && l->empty) {
    const char *s = l->empty;
    for (unsigned r = 1; *s && r < ROWS; r++) {
      static char line[64];
      unsigned n = 0;
      while (*s && *s != '\n' && n < sizeof line - 1) line[n++] = *s++;
      line[n] = 0;
      if (*s) s++;
      txt_draw((SCR_W - (int)txt_width(line)) / 2, ROW_Y + (int)r * ROW_H, 0, SCR_W, line, 0, C_GREY);
    }
  }
  mq_off = 0;
  mq_wait = 60;
  mq_hold = 0;
  stats_list(l);
  if (l->screen == SCR_LIST) STATS->state = ST_PICKER;   /* (the tests' "file list shown") */
}

/* Moves the selection by d rows (skipping rows that cannot be selected). */
static void go(struct list *l, unsigned i);
static int move(struct list *l, int d) {
  int i = (int)l->sel, last = -1;                 /* (a page stops at the first / last row) */
  for (;;) {
    i += d > 0 ? 1 : -1;
    if (i < 0 || i >= (int)l->count) break;
    if (selectable(l, (unsigned)i)) {
      last = i;
      if (d > 1) { d--; continue; }
      if (d < -1) { d++; continue; }
      break;
    }
  }
  if (last < 0) return 0;
  go(l, (unsigned)last);
  return 1;
}

/* Up on the first row / Down on the last (a fresh press): the last / first selectable row */
static void wrap(struct list *l, int d) {
  for (unsigned k = 0; k < l->count; k++) {
    unsigned i = d > 0 ? k : l->count - 1 - k;
    if (selectable(l, i)) { if (i != l->sel) go(l, i); return; }
  }
}

static void go(struct list *l, unsigned i) {
  unsigned old = l->sel, otop = l->top;
  l->sel = (unsigned)i;
  if (l->sel < l->top) l->top = l->sel;
  if (l->sel >= l->top + ROWS) l->top = l->sel - ROWS + 1;
  if (l->top != otop) {
    for (unsigned r = 0; r < ROWS; r++) draw_row(l, l->top + r, 0);
  } else {
    draw_row(l, old, 0);
    draw_row(l, l->sel, 0);
  }
  mq_off = 0;
  mq_wait = 60;
  mq_hold = 0;
  stats_list(l);
}

static void marquee(struct list *l) {
  if (!l->count) return;
  struct row *w = &rowbuf;
  w->text[0] = w->right[0] = 0;
  w->flags = 0;
  l->row(l, l->sel, w);
  int avail = row_x1(w) - row_x(w);
  int width = (int)txt_width(w->text);
  if (width <= avail) return;
  if (mq_wait) { mq_wait--; return; }
  if (mq_off >= width - avail) {
    if (++mq_hold < 60) return;
    mq_hold = 0;
    mq_off = 0;
    mq_wait = 60;
    draw_row(l, l->sel, 0);
    return;
  }
  if (vblank_count & 1) return;
  mq_off++;
  draw_row(l, l->sel, (unsigned)mq_off);
}

unsigned list_run(struct list *l) {
  input_reset();                                  /* keys held from before are not presses; those during the drawing are */
  list_draw(l);
  uint32_t rep[2] = {0, 0};
  unsigned armed = 0;                             /* keys pressed here: only they repeat when held (not one still down from the screen before) */
  for (;;) {
    ui_wait_frame();
    if (ui_tick && ui_tick()) { input_reset(); list_draw(l); continue; }
#ifdef GBW_PORT
    if (ui_resized) { ui_resized = 0; list_draw(l); }
#endif
    if (ui_clock && strcmp(ui_clock(), hdr_right)) ui_header(l->title, 0);
    unsigned p = input_frame(), h = input_held;
    if (l->lock && (h & (KEY_L | KEY_R)) == (KEY_L | KEY_R) && (p & (KEY_L | KEY_R))) return LIST_LOCK;
    unsigned k = p & l->exits;
    if (k & KEY_A) return KEY_A;
    if (k) return k & -k;
    armed = (armed & h) | (p & (KEY_UP | KEY_DOWN));
    for (unsigned j = 0; j < 2; j++) {           /* Up / Down: press, then repeat */
      unsigned key = j ? KEY_DOWN : KEY_UP;
      int step = 0;
      if (p & key) { step = 1; rep[j] = vblank_count + LIST_DELAY; }
      else if ((armed & h & key) && (int32_t)(vblank_count - rep[j]) >= 0) { step = 1; rep[j] = vblank_count + LIST_REPEAT; }
      if (step && !move(l, j ? 1 : -1) && (p & key)) wrap(l, j ? 1 : -1);
    }
    if (p & KEY_RIGHT) move(l, ROWS);
    if (p & KEY_LEFT) move(l, -(int)ROWS);
    marquee(l);
  }
}

/* ---- choices, messages, pages ---- */
static const char *const *ch_opts;
static unsigned ch_cur;
static void choice_row(const struct list *l, unsigned i, struct row *o) {
  (void)l;
  strcpy(o->text, ch_opts[i]);
  if (i == ch_cur) o->flags |= RF_CHECK;
}

int ui_choose(const char *title, const char *const *opts, unsigned n, unsigned cur, unsigned screen) {
  ch_opts = opts;
  ch_cur = cur;
  struct list l = {.title = title, .count = n, .sel = cur, .exits = KEY_A | KEY_B, .screen = screen, .row = choice_row};
  unsigned k = list_run(&l);
  return k == KEY_A ? (int)l.sel : -1;
}

void ui_message(const char *title, const char *lines) {
  ui_begin();
  ui_header(title, 0);
  ui_fill(0, ROW_Y, SCR_W, SCR_H - ROW_Y, C_WHITE);
  for (unsigned r = 0; *lines && r < ROWS; r++) {
    static char line[96];
    unsigned n = 0;
    while (*lines && *lines != '\n' && n < sizeof line - 1) line[n++] = *lines++;
    line[n] = 0;
    if (*lines) lines++;
    txt_draw(6, ROW_Y + 1 + (int)r * ROW_H, 6, SCR_W - 6, line, 0, C_BLACK);
  }
  STATS->screen = SCR_MESSAGE;
}

int ui_pages(const char *const *titles, const char *const (*lines)[9], unsigned pages, unsigned screen) {
  unsigned pg = 0;
  input_reset();
  for (;;) {
    char num[16];
    fmt_u(fmt_s(fmt_u(num, pg + 1), "/"), pages);
    ui_header(titles[pg], num);
    ui_fill(0, ROW_Y, SCR_W, SCR_H - ROW_Y, C_WHITE);
    for (unsigned i = 0; i < 9; i++) {
      const char *t = lines[pg][i];
      if (!t || !t[0]) continue;
      int y = ROW_Y + (int)i * ROW_H;
      if (t[0] == '#') small_draw(6, y + 5, t + 1, C_GREY);
      else txt_draw(6, y, 6, SCR_W - 6, t, 0, C_BLACK);
    }
    STATS->screen = screen;
    STATS->sel = pg;
    for (;;) {
      ui_wait_frame();
      if (ui_tick && ui_tick()) { input_reset(); break; }
#ifdef GBW_PORT
      if (ui_resized) { ui_resized = 0; break; }
#endif
      unsigned p = input_frame();
      if (p & KEY_B) return 0;
      if ((p & KEY_A) && pg + 1 == pages) return 1;   /* (5.1: the last About page opens Secret Settings) */
      if ((p & KEY_RIGHT) && pg + 1 < pages) { pg++; break; }
      if ((p & KEY_LEFT) && pg > 0) { pg--; break; }
    }
  }
}

char *fmt_ms_time(char *o, uint32_t ms) { return fmt_time(o, ms / 1000u); }


/* ---- sleep (gbamp3's player_sleep) ---- */
#ifdef GBW_PORT
__attribute__((weak)) void ui_night_changed(unsigned on) { (void)on; }
void ui_sleep(void) {               /* the DS and 3DS: the screen dark until START / SELECT is held 1 s */
  volatile struct gbv_stats *s = STATS;
  unsigned scr = s->screen;
  s->screen = SCR_SLEEP;
  s->sleeps++;
  unsigned wake = port_sleep() == KEY_SELECT ? KEY_SELECT : KEY_START;
  s->wakes++;
  s->screen = scr;
  unsigned night = wake == KEY_SELECT;
  if (night != scr_night_on()) { scr_set_night(night); ui_night_changed(night); }
  s->night = night;
  input_reset();
  input_guard();
}
#else
IWRAM_CODE static void key_irq(void) {
  R16(REG_IF) = 0x1000;
  R16(BIOS_IF) |= 0x1000;
}

/* 2.5: woken with SELECT held: night mode; with START: day mode (main.c saves it) */
__attribute__((weak)) void ui_night_changed(unsigned on) { (void)on; }
void ui_sleep(void) {
  unsigned wake = KEY_START;
  volatile struct gbv_stats *s = STATS;
  unsigned scr = s->screen;
  s->screen = SCR_SLEEP;
  R16(REG_IME) = 0;
  unsigned ie = R16(REG_IE), disp = R16(REG_DISPCNT), snd = R16(REG_SOUNDCNT_X);
  uint32_t handler = R32(IRQ_VECTOR);
  R16(REG_DISPCNT) = (uint16_t)(disp | 0x80);      /* display blank, sound circuit off */
  R16(REG_SOUNDCNT_X) = 0;
  R32(IRQ_VECTOR) = (uint32_t)key_irq;
  R16(REG_KEYCNT) = 0x400C;                       /* keypad interrupt: START or SELECT */
  R16(REG_IF) = 0xFFFF;
  R16(REG_IE) = 0x1000;
  for (;;) {
    s->sleeps++;
    R16(REG_IME) = 1;
    /* Stop ends on the START or SELECT interrupt; anything else stops again. */
    do {
      __asm__ volatile("swi 0x03" ::: "r0", "r1", "r2", "r3", "memory");
    } while ((R16(REG_KEYINPUT) & (KEY_START | KEY_SELECT)) == (KEY_START | KEY_SELECT));
    R16(REG_IME) = 0;                              /* the key must stay down 1 s (the screen still off) */
    wake = (R16(REG_KEYINPUT) & KEY_START) ? KEY_SELECT : KEY_START;
    uint32_t t = cycles();
    while (!(R16(REG_KEYINPUT) & wake) && cycles() - t < 60u * CYCLES_PER_REFRESH) {}
    if (!(R16(REG_KEYINPUT) & wake)) break;
    R16(REG_IF) = 0x1000;
  }
  R16(REG_KEYCNT) = 0;
  R16(REG_IF) = 0xFFFF;
  R32(IRQ_VECTOR) = handler;
  R16(REG_IE) = (uint16_t)ie;
  R16(REG_SOUNDCNT_X) = (uint16_t)snd;
  R16(REG_DISPCNT) = (uint16_t)disp;
  R16(REG_IME) = 1;
  s->wakes++;
  s->screen = scr;
  unsigned night = wake == KEY_SELECT;
  if (night != scr_night_on()) { scr_set_night(night); ui_night_changed(night); }
  s->night = night;
  input_reset();
  input_guard();
}
#endif
