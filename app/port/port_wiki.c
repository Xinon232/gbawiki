/* halimj, 2026. GPL-3.0-or-later.
 * gbawiki on the DS and 3DS: the GBA's VBlank interrupt (irq.c) as the
 * port's refresh: the page switch, the refresh count, the keys. */
#include "port.h"
#include "hw.h"
#include "input.h"
#include "irq.h"
#include "screen.h"
#include "stats.h"

struct gbv_stats port_stats;
volatile uint32_t vblank_count, keys_now, keys_seen;

void port_refresh(void) {
  scr_vblank();
  STATS->vbl_now = ++vblank_count;
  uint32_t k = port_keys();
  if (k != keys_db_state || k != keys_db_raw) k = keys_debounce(k);
  keys_seen |= k;
  keys_now = k;
}
