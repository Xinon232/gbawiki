#!/bin/sh
# usage: build.sh CARD_DIR NAME [blocks]   (run from tests/bench)
set -e
export PATH=/opt/devkitpro/devkitARM/bin:$PATH
python3 make_blob.py "$1" "$2" "${3:-24}"
SRC=../../src
arm-none-eabi-gcc -mcpu=arm7tdmi -mthumb -O2 -I$SRC -c bench_gba.c -o bench_gba.o
arm-none-eabi-gcc -mcpu=arm7tdmi -marm -O2 -I$SRC -DIWRAM_TINFL -c $SRC/miniz_tinfl.c -o tinfl_arm.o
arm-none-eabi-objcopy --rename-section .text=.iwram tinfl_arm.o
arm-none-eabi-gcc -mcpu=arm7tdmi -mthumb -O2 -I$SRC -c $SRC/miniz_tinfl.c -o tinfl_thumb.o
arm-none-eabi-as blob.s -o blob.o
arm-none-eabi-gcc -specs=gba.specs -mthumb bench_gba.o tinfl_arm.o blob.o -o bench_iwram.elf
arm-none-eabi-gcc -specs=gba.specs -mthumb bench_gba.o tinfl_thumb.o blob.o -o bench_rom.elf
for v in iwram rom; do arm-none-eabi-objcopy -O binary bench_$v.elf bench_$v.gba; gbafix bench_$v.gba >/dev/null 2>&1 || /opt/devkitpro/tools/bin/gbafix bench_$v.gba >/dev/null; done
cc -O2 runner.c -lmgba -o runner
echo "ARM in IWRAM:"; ./runner bench_iwram.gba
echo "Thumb in ROM:"; ./runner bench_rom.gba
