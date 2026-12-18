#---------------------------------------------------------------------------------
# gbawiki for the Nintendo DS (.nds: DS, DS Lite, DSi, 3DS in DS mode).
# Copyright (c) 2026 halimj. GPL-3.0-or-later.
#
# The app is the GBA one (../app/src, with GBW_PORT); the DS layer is
# ../app/port (port_wiki.c: the refresh; port_nds.c: screen, keys, lid, SD
# card). Stack: BlocksDS (libnds). FatFs is the GBA build's (gbaSD), on the
# flashcart's DLDI driver or the DSi SD slot.
# Build from this folder:  make   (output: gbawiki.nds; never committed)
# With Docker:  docker run --rm -v "$PWD/..":/src -w /src/nds skylyrac/blocksds:slim-latest make
#---------------------------------------------------------------------------------
BLOCKSDS            ?= /opt/blocksds/core
WONDERFUL_TOOLCHAIN ?= /opt/wonderful
PREFIX   := $(WONDERFUL_TOOLCHAIN)/toolchain/gcc-arm-none-eabi/bin/arm-none-eabi-
CC       := $(PREFIX)gcc
CXX      := $(PREFIX)g++
OBJCOPY  := $(PREFIX)objcopy
OBJDUMP  := $(PREFIX)objdump

NAME     := gbawiki
VERSION  := 40.0
BUILD    := build
R        := ..
A        := $(R)/app

ARCH     := -marm -mcpu=arm946e-s+nofp
SPECS    := $(BLOCKSDS)/sys/crts/ds_arm9.specs
DEFS     := -D__NDS__ -D__BLOCKSDS__ -DARM9 -DGBW_PORT -DNDEBUG $(EXTRA_DEFS)
INCLUDE  := -I$(A)/port -I$(A)/src -I$(R)/src -I$(A)/vendor/gbawriter -I$(A)/vendor/superfw_font \
            -I$(R)/gbasd/fatfs -I$(R)/gbasd/include -I$(BLOCKSDS)/libs/libnds/include
FLAGS    := -O2 -g0 -ffunction-sections -fdata-sections -fwrapv -fno-strict-aliasing -w $(ARCH) $(DEFS) $(INCLUDE) -specs=$(SPECS)
CFLAGS   := -std=gnu11 $(FLAGS)
CXXFLAGS := -std=gnu++17 -fno-exceptions -fno-rtti -fno-threadsafe-statics -fno-use-cxa-atexit $(FLAGS)
ASFLAGS  := $(ARCH) $(DEFS) $(INCLUDE) -Wa,-I$(A)/vendor/superfw_font
LDFLAGS  := $(ARCH) -L$(BLOCKSDS)/libs/libnds/lib -Wl,-Map,$(BUILD)/$(NAME).map -Wl,--gc-sections \
            -Wl,--start-group -lnds9 -lc -Wl,--end-group -specs=$(SPECS)
ARM7ELF  := $(BLOCKSDS)/sys/arm7/main_core/arm7_minimal.elf

# The GBA build's sources, less its card drivers, interrupt, start code and
# C library (app/port stands in).
NOT      := diskio runtime irq
SRC_C    := $(filter-out $(addprefix $(A)/src/,$(addsuffix .c,$(NOT))),$(wildcard $(A)/src/*.c)) $(R)/src/miniz_tinfl.c \
            $(R)/gbasd/fatfs/ff.c $(R)/gbasd/fatfs/ffunicode.c $(R)/gbasd/fatfs/alloc_hint.c $(R)/gbasd/fatfs/exfat_repair.c \
            $(A)/port/port_wiki.c $(A)/port/port_nds.c
SRC_CXX  := $(wildcard $(A)/src/*.cpp) $(A)/vendor/gbawriter/writer_core.cpp
SRC_S    := $(A)/src/fonts.S

obj = $(BUILD)/$(subst /,_,$(subst ../,,$(basename $(1)))).o
OFILES   := $(foreach f,$(SRC_C) $(SRC_CXX) $(SRC_S),$(call obj,$(f)))

.PHONY: all clean
all: $(NAME).nds

$(BUILD):
	@mkdir -p $@

define c_rule
$(call obj,$(1)): $(1) | $(BUILD)
	$(CC) $(CFLAGS) -c $(1) -o $$@ && sh sections.sh $(OBJCOPY) $(OBJDUMP) $$@
endef
define cxx_rule
$(call obj,$(1)): $(1) | $(BUILD)
	$(CXX) $(CXXFLAGS) -c $(1) -o $$@ && sh sections.sh $(OBJCOPY) $(OBJDUMP) $$@
endef
define s_rule
$(call obj,$(1)): $(1) | $(BUILD)
	$(CC) $(ASFLAGS) -x assembler-with-cpp -c $(1) -o $$@ && sh sections.sh $(OBJCOPY) $(OBJDUMP) $$@
endef
$(foreach f,$(SRC_C),$(eval $(call c_rule,$(f))))
$(foreach f,$(SRC_CXX),$(eval $(call cxx_rule,$(f))))
$(foreach f,$(SRC_S),$(eval $(call s_rule,$(f))))

$(BUILD)/$(NAME).elf: $(OFILES)
	$(CC) -o $@ $(OFILES) $(LDFLAGS)

$(NAME).nds: $(BUILD)/$(NAME).elf icon.bmp
	$(BLOCKSDS)/tools/ndstool/ndstool -c $@ -7 $(ARM7ELF) -9 $< -b icon.bmp "gbawiki $(VERSION);A Wikipedia reader;halimj.itch.io"

clean:
	rm -rf $(BUILD) $(NAME).nds
