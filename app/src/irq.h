/* Halim Jarrar, 2026. GPL-3.0-or-later.
 * gbawiki's interrupt: VBlank only (the page switch of screen.h, the key
 * sampling of input.h). After gbatime's audio.c, without the sound. */
#ifndef GBW_IRQ_H
#define GBW_IRQ_H
#include <stdint.h>
extern volatile uint32_t vblank_count;
extern volatile uint32_t keys_now, keys_seen;   /* sampled by the interrupt (input.c reads them) */
void irq_handler(void);
#endif
