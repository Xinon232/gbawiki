/* Runs the benchmark ROM in mGBA until the result appears; prints it. */
#include <stdio.h>
#include <mgba/core/core.h>
#include <mgba/core/config.h>
#include <mgba-util/vfs.h>
int main(int argc, char **argv)
{
    struct mCore *core = mCoreFind(argv[1]);
    core->init(core);
    mCoreInitConfig(core, NULL);
    mCoreLoadFile(core, argv[1]);
    core->reset(core);
    for(int f = 0; f < 60 * 120; f++) {
        core->runFrame(core);
        if(core->busRead32(core, 0x0203F000) == 0x57494B49) {
            unsigned n = core->busRead32(core, 0x0203F004), ok = core->busRead32(core, 0x0203F008);
            unsigned cyc = core->busRead32(core, 0x0203F00C), bytes = core->busRead32(core, 0x0203F010);
            unsigned worst = core->busRead32(core, 0x0203F014);
            printf("blocks %u ok %u bytes %u cycles %u -> %.0f KB/s, %.1f ms per block, worst %.1f ms\n", n, ok, bytes,
                   cyc, bytes / (cyc / 16777216.0) / 1024, cyc / 16777.216 / n, worst / 16777.216);
            return ok == n ? 0 : 1;
        }
    }
    printf("no result\n");
    return 2;
}
