/* halimj, 2026. GPL-3.0-or-later.
 * gbawiki for the Nintendo DS (DS, DS Lite, DSi; 3DS in DS mode) on
 * BlocksDS (libnds); after gbavideo's port_nds.c.
 * - Picture: the main 2D engine's BG2 as a 256 x 192 8-bit bitmap with two
 *   pages (VRAM 0 and 64 KiB), switched at the VBlank, as the GBA's mode 4.
 * - Screen: the bottom one at first; hold X 1 s: the top one (again: back);
 *   remembered in /gbawiki/SCREEN.NDS. The other screen's light is off.
 * - Lid closed: the screens off and the keys ignored until it opens.
 * - SD card: the flashcart's DLDI driver or the DSi SD slot, under the GBA
 *   build's FatFs (gbaSD). */
#include <nds.h>
#include <nds/disc_io.h>
#include <nds/arm9/dldi.h>
#include <string.h>
#include "port.h"
#include "ff.h"
#include "diskio.h"
extern int scr_w, scr_h;

/* ---- time: timers 2 + 3 at 33.5 MHz / 64, times 32 = 16.76 MHz ---- */
unsigned port_ticks(void) {
  unsigned h, l, h2;
  do { h = TIMER3_DATA; l = TIMER2_DATA; h2 = TIMER3_DATA; } while (h != h2);
  return ((h << 16) | l) << 5;
}
unsigned port_irq_off(void) { unsigned v = REG_IME; REG_IME = 0; return v; }
void port_irq_restore(unsigned v) { REG_IME = (uint16_t)v; }
static void service(void);
void port_halt(void) { swiWaitForVBlank(); service(); }

/* ---- the pages ---- */
#define PAGE(h) ((uint16_t *)(0x06000000u + (h) * 0x10000u))
static volatile unsigned shown;
void port_copy(unsigned h, unsigned y0, unsigned y1, const uint8_t *src) {
  const uint8_t *s = src + y0 * 256u;
  unsigned n = (y1 - y0) * 256u;
  DC_FlushRange(s, n);
  dmaCopyWords(3, s, (uint8_t *)PAGE(h) + y0 * 256u, n);
}
unsigned port_page_shown(void) { return shown; }
void port_flip(void) { shown ^= 1; REG_BG2CNT = (uint16_t)(BG_BMP8_256x256 | BG_BMP_BASE(shown ? 4 : 0)); }
void port_palette(const uint16_t *pal) { for (unsigned i = 0; i < 256; i++) BG_PALETTE[i] = pal[i]; }

/* ---- screens ---- */
static volatile unsigned screen_on = 1, lid, top, lit = 1, save_screen, ready;
static void lights(unsigned on) {
  if (on == lit) return;
  lit = on;
  setBrightness(1, on ? 0 : -16);
  unsigned used = top ? PM_BACKLIGHT_TOP : PM_BACKLIGHT_BOTTOM;
  if (on) { powerOn(used); powerOff((PM_BACKLIGHT_TOP | PM_BACKLIGHT_BOTTOM) & ~used); }
  else powerOff(PM_BACKLIGHT_TOP | PM_BACKLIGHT_BOTTOM);
}
static void show_screen(void) {
  if (top) lcdMainOnTop(); else lcdMainOnBottom();
  lit = 2;
  lights(screen_on && !lid);
}

/* ---- keys, the lid, the screen switch (the VBlank) ---- */
static volatile unsigned x_frames, x_up;
unsigned port_keys(void) { return lid ? 0 : (~REG_KEYINPUT) & 0x3ffu; }
static void vblank(void) {
  scanKeys();
  unsigned k = keysHeld();
  unsigned closed = (k & KEY_LID) != 0;
  if (closed != lid) { lid = closed; lights(screen_on && !lid); }
  if (!lid) {
    if (k & KEY_X) { x_up = 0; if (x_frames < 60 && ++x_frames == 60 && ready) { top = !top; show_screen(); save_screen = 1; } }
    else if (++x_up >= 6) x_frames = 0;   /* X up for a moment (a worn contact that flickers is not: it would switch back) */
  }
  port_refresh();
}

/* ---- the screen chosen before: /gbawiki/SCREEN.NDS ---- */
#define SCREEN_FILE "/gbawiki/SCREEN.NDS"
void port_ready(void) {
  FIL f; UINT n = 0; char c = 0;
  if (f_open(&f, SCREEN_FILE, FA_READ) == FR_OK) { if (f_read(&f, &c, 1, &n) == FR_OK && n == 1 && c == 't') top = 1; f_close(&f); }
  ready = 1;
  show_screen();
}
static void service(void) {
  if (!save_screen || !ready) return;
  save_screen = 0;
  FIL f; UINT n;
  if (f_open(&f, SCREEN_FILE, FA_WRITE | FA_CREATE_ALWAYS) == FR_OK) { f_write(&f, top ? "top\n" : "bottom\n", top ? 4 : 7, &n); f_close(&f); }
}
int port_width_changed(void) { return 0; }   /* (both DS screens are 256 x 192) */

/* ---- sleep: dark until START / SELECT is held 1 s ---- */
unsigned port_sleep(void) {
  screen_on = 0; lights(0);
  unsigned wake = 0;
  while (port_keys() & 12) swiWaitForVBlank();
  for (;;) {
    swiWaitForVBlank();
    unsigned k = port_keys();
    if (!(k & 12)) continue;
    wake = k & 8 ? 8u : 4u;
    unsigned frames = 0;
    while ((port_keys() & wake) && frames < 60) { swiWaitForVBlank(); frames++; }
    if (frames >= 60) break;
  }
  screen_on = 1; lights(!lid);
  return wake;
}

/* ---- diskio (FatFs): the DLDI driver or the DSi SD slot (gbavideo's) ---- */
static const DISC_INTERFACE *io;
static uint8_t bounce[512 * 16] __attribute__((aligned(32)));
DSTATUS disk_status(BYTE d) { return d || !io ? STA_NOINIT : 0; }
DSTATUS disk_initialize(BYTE d) {
  if (d) return STA_NOINIT;
  if (io) return 0;
  const DISC_INTERFACE *c = isDSiMode() ? get_io_dsisd() : 0;
  if (c && c->startup() && c->isInserted()) { io = c; return 0; }
#ifdef CARD_ON_ARM7   /* tests: the card read by the ARM7, as with most flashcarts' drivers */
  dldiSetMode(DLDI_MODE_ARM7);
#endif
  c = dldiGetInternal();
  if (c && c->startup() && c->isInserted()) { io = c; return 0; }
  return STA_NOINIT;
}
/* Straight into the caller's buffer only in main RAM and on whole cache lines. The stack is in the
 * ARM9's DTCM (__dtcm_start, 0x02ff4000), which looks like main RAM by its address, but the ARM7 cannot
 * write there, and it is the ARM7 that reads the card with most flashcarts' drivers and in the DSi SD
 * slot: such a buffer kept its old bytes. All others go through bounce. */
extern char __dtcm_start[];
static int direct(const BYTE *b, unsigned n) {
  uintptr_t a = (uintptr_t)b;
  return (a & 31) == 0 && a >= 0x02000000u && a + n * 512u <= (uintptr_t)__dtcm_start;
}
DRESULT disk_read(BYTE d, BYTE *buf, LBA_t sector, UINT count) {
  if (d || !io) return RES_NOTRDY;
  while (count) {
    unsigned n = count > 16 ? 16 : count;
    if (direct(buf, n)) {
      DC_FlushRange(buf, n * 512u);
      if (!io->readSectors((sec_t)sector, n, buf)) return RES_ERROR;
    } else { if (!io->readSectors((sec_t)sector, n, bounce)) return RES_ERROR; memcpy(buf, bounce, n * 512u); }
    buf += n * 512u; sector += n; count -= n;
  }
  return RES_OK;
}
DRESULT disk_write(BYTE d, const BYTE *buf, LBA_t sector, UINT count) {
  if (d || !io) return RES_NOTRDY;
  while (count) {
    unsigned n = count > 16 ? 16 : count;
    memcpy(bounce, buf, n * 512u);
    if (!io->writeSectors((sec_t)sector, n, bounce)) return RES_ERROR;
    buf += n * 512u; sector += n; count -= n;
  }
  return RES_OK;
}
DRESULT disk_ioctl(BYTE d, BYTE cmd, void *buf) {
  if (d || !io) return RES_NOTRDY;
  if (cmd == CTRL_SYNC) return RES_OK;
  if (cmd == GET_SECTOR_SIZE) { *(WORD *)buf = 512; return RES_OK; }
  if (cmd == GET_BLOCK_SIZE) { *(DWORD *)buf = 1; return RES_OK; }
  return RES_PARERR;
}

/* ---- start ---- */
void port_init(void) {
  defaultExceptionHandler();
  disableSleep();
  scr_w = 256; scr_h = 192;
  videoSetMode(MODE_5_2D | DISPLAY_BG2_ACTIVE);
  videoSetModeSub(MODE_0_2D);
  vramSetBankA(VRAM_A_MAIN_BG_0x06000000);
  vramSetBankB(VRAM_B_MAIN_BG_0x06020000);
  BG_PALETTE_SUB[0] = 0;
  REG_BG2CNT = (uint16_t)(BG_BMP8_256x256 | BG_BMP_BASE(0));
  REG_BG2PA = 256; REG_BG2PB = 0; REG_BG2PC = 0; REG_BG2PD = 256; REG_BG2X = 0; REG_BG2Y = 0;
  memset((void *)0x06000000, 0, 0x20000);
  lcdMainOnBottom();
  setBrightness(1, 0); powerOff(PM_BACKLIGHT_TOP); powerOn(PM_BACKLIGHT_BOTTOM);
  TIMER2_CR = 0; TIMER3_CR = 0; TIMER2_DATA = 0; TIMER3_DATA = 0;
  TIMER3_CR = TIMER_ENABLE | TIMER_CASCADE; TIMER2_CR = TIMER_ENABLE | TIMER_DIV_64;
  irqSet(IRQ_VBLANK, vblank); irqEnable(IRQ_VBLANK);
}
