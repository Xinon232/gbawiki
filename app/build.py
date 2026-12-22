#!/usr/bin/env python3
# halimj, 2026. GPL-3.0-or-later.
"""Builds gbawiki, app/build/gbawiki.gba (--release: also roms/gbawiki.gba
and roms/SHA256SUMS). After gbatime's build.py.

Plain devkitARM (gcc, ld, objcopy, gbafix), no libgba, no newlib: own
start-up (src/start.S), linker script (gbatime.ld) and C runtime
(src/runtime.c); libgcc only for 64-bit and division helpers, as gbamp3's
build. Afterwards it checks the memory layout (IWRAM, EWRAM) and,
with gbaSD's tests/check_ram_code.py, that the code which can run while the
EZ-Flash Omega maps its kernel over the ROM (the interrupt handler, the Omega
driver) never reaches the ROM. Writes build/layout.json.

  python3 app/build.py [--define NAME=VALUE ...] [--out NAME] [--release]
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

D = Path(__file__).resolve().parent
R = D.parent
G = R / 'gbasd'
DKA = Path(os.environ.get('DEVKITARM', '/opt/devkitpro/devkitARM'))
P = str(DKA / 'bin' / 'arm-none-eabi-')
GBAFIX = Path(os.environ.get('DEVKITPRO', '/opt/devkitpro')) / 'tools' / 'bin' / 'gbafix'

COMMON = ['-DGBASD_EVERDRIVE_PRO=1', '-mcpu=arm7tdmi', '-mthumb-interwork', '-mlong-calls', '-O2', '-g', '-std=gnu11', '-ffreestanding',
          '-ffunction-sections', '-fdata-sections', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
          '-fno-strict-aliasing', '-Wall', '-Wextra', '-Wno-unused-parameter',
          f'-I{D / "src"}', f'-I{R / "src"}', f'-I{D / "vendor" / "gbawriter"}', f'-I{D / "vendor" / "superfw_font"}', f'-Wa,-I{D / "vendor" / "superfw_font"}',
          f'-I{G / "include"}', f'-I{G / "fatfs"}', f'-Wa,-I{D / "data"}']
# gbaSD placement (gbaSD's gbasd_config.h): the SuperCard command and read
# code in IWRAM (fast), its sector writer and CRC16 in EWRAM (only the results
# file is written); the Omega driver at its default (all ARM in IWRAM).
GBASD = ['-DGBASD_SC_FAST_FN=__attribute__((section(".iwram.sc"),noinline,noclone))',
         '-DGBASD_SC_CRC7_FN=__attribute__((section(".iwram.sc"),noinline,noclone))',
         '-DGBASD_SC_CRC16_FN=__attribute__((section(".ewram.sc"),target("arm"),noinline))',
         '-DGBASD_SC_CMD_IN_IWRAM', '-DGBASD_SC_WRITE_IN_EWRAM']
ARM = {'irq', 'start', 'miniz_tinfl'}   # whole file as ARM code
IWRAM_WHOLE = {'miniz_tinfl'}   # all its code in IWRAM (inflating: 91 ms a block instead of 165 from ROM)
CXX = ['-std=gnu++17', '-fno-exceptions', '-fno-rtti', '-fno-threadsafe-statics', '-fno-use-cxa-atexit']

def sections(o):
    out = run([P + 'objdump', '-h', o])
    return [x[1] for x in (l.split() for l in out.splitlines()) if len(x) > 1 and x[0].isdigit()]


def run(cmd, **kw):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if r.returncode:
        sys.exit(f'FAILED: {" ".join(map(str, cmd))}\n{r.stdout}{r.stderr}')
    if r.stderr.strip():
        print(r.stderr.strip())
    return r.stdout


def build(defines=(), out='gbawiki', quiet=False):
    B = D / 'build'
    B.mkdir(exist_ok=True)
    srcs = sorted((D / 'src').glob('*.c')) + sorted((D / 'src').glob('*.S')) + sorted((D / 'src').glob('*.cpp'))
    srcs += [R / 'src' / 'miniz_tinfl.c', D / 'vendor' / 'gbawriter' / 'writer_core.cpp']
    srcs += [G / 'fatfs' / 'ff.c', G / 'fatfs' / 'ffunicode.c', G / 'fatfs' / 'alloc_hint.c', G / 'fatfs' / 'exfat_repair.c']
    srcs += [G / 'src' / n for n in ('cart_io.c', 'crc.c', 'supercard_driver.c', 'supercard_env.c',
                                     'supercard_io.s', 'supercard_write.s', 'ezfo_driver.c', 'edgba_driver.c', 'edgba_pro.c')]
    objs = []
    for s in srcs:
        o = B / (('gbasd-' if G in s.parents else '') + s.stem + '.o')
        f = COMMON + [f'-D{d}' for d in defines]
        isa = '-marm' if (s.stem in ARM or s.stem in ('crc', 'supercard_driver', 'supercard_env', 'ezfo_driver')
                          or s.suffix in ('.s', '.S')) else '-mthumb'
        f.append(isa)
        if G / 'src' in s.parents:
            f += GBASD
        if G / 'fatfs' in s.parents:
            f += ['-Wno-sign-compare', '-Wno-implicit-fallthrough']
        if s.suffix in ('.s', '.S'):
            f += ['-x', 'assembler-with-cpp']
        if s.suffix == '.cpp':
            f = [x for x in f if x != '-std=gnu11'] + CXX
        if s.stem == 'miniz_tinfl':
            f += ['-Wno-sign-compare', '-Wno-implicit-fallthrough', '-DNDEBUG']
        if s.stem == 'writer_glue':
            f += ['-Wno-misleading-indentation']
        run([P + ('g++' if s.suffix == '.cpp' else 'gcc'), *f, '-c', s, '-o', o])
        objs.append(o)
        if s.stem in IWRAM_WHOLE:
            args = []
            for sec in sections(o):
                if sec == '.text' or sec.startswith('.text.'):
                    args += ['--rename-section', f'{sec}=.iwram{sec[5:]}']
            if args:
                run([P + 'objcopy', *args, o])
    elf = B / f'{out}.elf'
    rom = B / f'{out}.gba'
    run([P + 'gcc', '-nostdlib', '-mcpu=arm7tdmi', '-mthumb-interwork', '-Wl,--gc-sections', '-Wl,--no-warn-rwx-segments', '-Wl,--no-warn-execstack',
         f'-Wl,-Map,{B / (out + ".map")}', '-T', D / 'gbawiki.ld', *objs, '-lgcc', '-o', elf])
    run([P + 'objcopy', '-O', 'binary', elf, rom])
    run([GBAFIX, rom, '-tGBAWIKI', '-cGBWA', '-mHJ', '-r0'])
    if rom.read_bytes()[3] != 0xEA:      # (a C function named "start" would be put first by -ffunction-sections)
        sys.exit(f'{rom}: the ROM does not begin with the branch to _start (.text.start)')
    layout = check(elf)
    layout['rom_bytes'] = rom.stat().st_size
    (B / f'{out}.layout.json').write_text(json.dumps(layout, indent=1))
    if not quiet:
        print(f'{rom}: {layout["rom_bytes"]} bytes; IWRAM {layout["iwram_used"]} of 32768 '
              f'(code+data {layout["iwram_image"]}, bss {layout["iwram_bss"]}, stack reserve {layout["stack_reserve"]}); '
              f'EWRAM {layout["ewram_used"]} of 258048')
        for k, v in layout['iwram_parts'].items():
            print(f'  IWRAM {k:28s} {v:6d}')
    return rom, layout


def check(elf):
    syms = {}
    for line in run([P + 'nm', '-S', '-n', elf]).splitlines():
        p = line.split()
        if len(p) >= 3:
            syms[p[-1]] = (int(p[0], 16), int(p[1], 16) if len(p) == 4 else 0, p[-2])
    a = lambda n: syms[n][0]
    iw_image = a('__iwram_end') - a('__iwram_start')
    iw_bss = a('__iwram_bss_end') - a('__iwram_bss_start')
    iw_used = a('__iwram_bss_end') - 0x03000000
    ew_used = a('__bss_end') - 0x02000000
    parts = {}
    secs = run([P + 'objdump', '-h', elf])
    for m in re.finditer(r'^\s*\d+\s+(\S+)\s+([0-9a-f]+)\s+([0-9a-f]+)', secs, re.M):
        name, size, vma = m.group(1), int(m.group(2), 16), int(m.group(3), 16)
        if 0x03000000 <= vma < 0x03008000 and size:
            parts[name] = size
    # by input section (from the map file): decoder, gbaSD, audio...
    mp = elf.with_suffix('.map').read_text()
    groups = {}
    for m in re.finditer(r'^ (\.iwram[^\s]*)\s*\n?\s+0x(0300[0-9a-f]+)\s+0x([0-9a-f]+)\s+(\S+)', mp, re.M):
        sec, size, obj = m.group(1), int(m.group(3), 16), Path(m.group(4)).stem
        key = obj.replace('gbasd-', 'gbaSD ')
        groups[key] = groups.get(key, 0) + size
    if iw_used > 0x7000:
        sys.exit(f'IWRAM use {iw_used} leaves less than 3.5 KiB for the stacks')
    # code that runs while the Omega kernel is mapped must stay in RAM
    chk = G / 'tests' / 'check_ram_code.py'
    roots = ['irq_handler', 'ezfo_read', 'ezfo_write']
    r = subprocess.run([sys.executable, str(chk), str(elf), *roots], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f'check_ram_code failed:\n{r.stdout}{r.stderr}')
    return dict(iwram_used=iw_used, iwram_image=iw_image, iwram_bss=iw_bss, stack_reserve=0x8000 - iw_used,
                ewram_used=ew_used, iwram_parts=dict(sorted(groups.items(), key=lambda x: -x[1])),
                sections=parts, ram_code_check=r.stdout.strip().splitlines()[-1:] if r.stdout.strip() else [])


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--define', action='append', default=[])
    ap.add_argument('--out', default='gbawiki')
    ap.add_argument('--release', action='store_true', help='copy the ROM to roms/ and update roms/SHA256SUMS')
    a = ap.parse_args()
    rom, _ = build(a.define, a.out)
    if a.release:
        import hashlib
        import shutil
        dst = R / 'roms' / 'gbawiki.gba'
        dst.parent.mkdir(exist_ok=True)
        shutil.copy(rom, dst)
        sums = ''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n'
                       for p in sorted((R / 'roms').glob('*.gba')))
        (R / 'roms' / 'SHA256SUMS').write_text(sums)
        print(f'{dst}: {hashlib.sha256(dst.read_bytes()).hexdigest()}')
