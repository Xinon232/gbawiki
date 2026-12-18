/* halimj, 2026. GPL-3.0-or-later.
 * gbawiki on the Nintendo DS and 3DS: what the app (built with GBW_PORT)
 * needs from the console (port_nds.c, port_3ds.c). The app draws into its
 * 8-bit picture (screen.h) as on the GBA; here its two pages and palette
 * are the console's, shown from the next refresh. */
#pragma once
#include <stdint.h>
void port_init(void);              /* screens, keys, the refresh (calls port_refresh about 60 times a second) */
void port_ready(void);             /* the card is mounted: the screen chosen before */
void port_refresh(void);           /* port_wiki.c: one refresh (vblank_count, keys, the page switch) */
unsigned port_ticks(void);         /* 16.76 MHz, as the GBA's 16.78 */
unsigned port_keys(void);          /* GBA key bits, pressed = 1 (none while the lid is closed) */
void port_halt(void);              /* until the next refresh */
unsigned port_irq_off(void);
void port_irq_restore(unsigned state);
unsigned port_sleep(void);         /* dark until START (8) or SELECT (4) is held 1 s; which one */
int port_width_changed(void);      /* once after X switched to a screen of another width (the 3DS) */
/* The pages: rows y0..y1 of the picture (scr_w wide) into page h; the page
 * shown; the switch (at the refresh); the palette (256 BGR555 colours). */
void port_copy(unsigned h, unsigned y0, unsigned y1, const uint8_t *src);
unsigned port_page_shown(void);
void port_flip(void);
void port_palette(const uint16_t *pal);
#ifdef __3DS__
#define PORT_SD_LINE "#SD card: the 3DS's (libctru)"
#else
#define PORT_SD_LINE "#SD card: FatFs, DLDI (libnds)"
#endif
