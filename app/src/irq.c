/* Halim Jarrar, 2026. GPL-3.0-or-later. See irq.h. */
#include "irq.h"
#include "hw.h"
#include "input.h"
#include "screen.h"
#include "stats.h"

volatile uint32_t vblank_count, keys_now, keys_seen;

IWRAM_CODE void irq_handler(void) {
  unsigned f = R16(REG_IF) & R16(REG_IE);
  if (f & IRQ_VBLANK) {
    scr_vblank();
    STATS->vbl_now = ++vblank_count;
    uint32_t k = ~R16(REG_KEYINPUT) & 0x3FFu;
    if (k != keys_db_state || k != keys_db_raw) k = keys_debounce(k);
    keys_seen |= k;
    keys_now = k;
  }
  R16(REG_IF) = (uint16_t)f;
  R16(BIOS_IF) |= (uint16_t)f;
  STATS->irq_count++;
}
