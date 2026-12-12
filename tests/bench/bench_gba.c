/* gbawiki step 1: inflate speed on the GBA. The blob (made by make_blob.py)
 * holds the shared dictionary and some compressed 32 KiB blocks; each block is
 * inflated after the dictionary into an EWRAM buffer, timed with cascaded
 * timers 2+3 (CPU cycles). Results at 0x0203F000 for the host runner. */
#include <stdint.h>
#include <string.h>
#include "miniz.h"

extern const uint8_t blob[];
static uint8_t buf[65536] __attribute__((section(".sbss"), aligned(4)));   /* EWRAM */
static tinfl_decompressor dec;

#define REG(a) (*(volatile uint16_t *)(a))
#define RES ((volatile uint32_t *)0x0203F000)

static uint32_t now(void) { return REG(0x04000108) | (uint32_t)REG(0x0400010C) << 16; }

int main(void)
{
    REG(0x04000204) = 0x4317;                       /* WAITCNT: ROM 3/1, prefetch (as our apps) */
    REG(0x0400010A) = 0; REG(0x0400010E) = 0;
    REG(0x04000108) = 0; REG(0x0400010C) = 0;
    REG(0x0400010E) = 0x0084;                       /* timer 3: cascade, on */
    REG(0x0400010A) = 0x0080;                       /* timer 2: 1 cycle, on */
    const uint8_t *p = blob;
    uint32_t n = ((const uint32_t *)p)[0], dlen = ((const uint32_t *)p)[1];
    const uint8_t *dict = p + 8;
    p += 8 + ((dlen + 3) & ~3u);
    uint32_t cycles = 0, bytes = 0, ok = 0, worst = 0;
    for(uint32_t i = 0; i < n; i++) {
        uint32_t clen = ((const uint32_t *)p)[0], rlen = ((const uint32_t *)p)[1], sum = ((const uint32_t *)p)[2];
        const uint8_t *z = p + 12;
        uint32_t t0 = now();
        memcpy(buf + 32768 - dlen, dict, dlen);
        tinfl_init(&dec);
        size_t in = clen, out = rlen;
        tinfl_status st = tinfl_decompress(&dec, z, &in, buf + 32768 - dlen, buf + 32768, &out,
                                           TINFL_FLAG_USING_NON_WRAPPING_OUTPUT_BUF);
        uint32_t t = now() - t0;
        cycles += t; bytes += out;
        if(t > worst) worst = t;
        uint32_t s = 0;
        for(uint32_t k = 0; k < out; k++) s = s * 31 + buf[32768 + k];
        if(st == TINFL_STATUS_DONE && out == rlen && s == sum) ok++;
        p += 12 + ((clen + 3) & ~3u);
    }
    RES[1] = n; RES[2] = ok; RES[3] = cycles; RES[4] = bytes; RES[5] = worst;
    RES[0] = 0x57494B49;                            /* "WIKI" */
    for(;;) {}
}
