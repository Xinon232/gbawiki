#---------------------------------------------------------------------------------
# gbawiki for the Nintendo 3DS (.3dsx for the Homebrew Launcher; .cia for the
# HOME Menu). Copyright (c) 2026 halimj. GPL-3.0-or-later.
#
# The app is the GBA one (../app/src, with GBW_PORT); the 3DS layer is
# ../app/port (port_wiki.c: the refresh; port_3ds.c: screen, keys, lid;
# ff_3ds.c: the SD card through the system). devkitARM + libctru.
# Build from this folder:  make   (output: gbawiki.3dsx; never committed)
# The .cia:  make cia   needs bannertool and makerom: BANNERTOOL=... MAKEROM=...
# With Docker:  docker run --rm -v "$PWD/..":/src -w /src/3ds devkitpro/devkitarm make
#---------------------------------------------------------------------------------
DEVKITPRO ?= /opt/devkitpro
DEVKITARM ?= $(DEVKITPRO)/devkitARM
PREFIX    := $(DEVKITARM)/bin/arm-none-eabi-
CC        := $(PREFIX)gcc
CXX       := $(PREFIX)g++
OBJCOPY   := $(PREFIX)objcopy
OBJDUMP   := $(PREFIX)objdump
TOOLS     := $(DEVKITPRO)/tools/bin
CTRU      := $(DEVKITPRO)/libctru

NAME      := gbawiki
VERSION   := 40.0
BUILD     := build
R         := ..
A         := $(R)/app

ARCH      := -march=armv6k -mtune=mpcore -mfloat-abi=hard -mtp=soft -marm
DEFS      := -D__3DS__ -DGBW_PORT -DNDEBUG $(EXTRA_DEFS)
INCLUDE   := -I$(A)/port -I$(A)/src -I$(R)/src -I$(A)/vendor/gbawriter -I$(A)/vendor/superfw_font \
             -I$(R)/gbasd/fatfs -I$(R)/gbasd/include -I$(CTRU)/include
FLAGS     := -O2 -mword-relocations -ffunction-sections -fdata-sections -fwrapv -fno-strict-aliasing -w $(ARCH) $(DEFS) $(INCLUDE)
CFLAGS    := -std=gnu11 $(FLAGS)
CXXFLAGS  := -std=gnu++17 -fno-exceptions -fno-rtti -fno-threadsafe-statics -fno-use-cxa-atexit $(FLAGS)
ASFLAGS   := $(ARCH) $(DEFS) $(INCLUDE) -Wa,-I$(A)/vendor/superfw_font
LDFLAGS   := -specs=3dsx.specs $(ARCH) -Wl,-Map,$(BUILD)/$(NAME).map -Wl,--gc-sections -L$(CTRU)/lib
LIBS      := -lctru -lm

# The GBA build's sources, less its card drivers, interrupt, start code and
# C library; FatFs itself is replaced by ff_3ds.c.
NOT       := diskio runtime irq
SRC_C     := $(filter-out $(addprefix $(A)/src/,$(addsuffix .c,$(NOT))),$(wildcard $(A)/src/*.c)) $(R)/src/miniz_tinfl.c \
             $(R)/gbasd/fatfs/ffunicode.c $(A)/port/port_wiki.c $(A)/port/port_3ds.c $(A)/port/ff_3ds.c
SRC_CXX   := $(wildcard $(A)/src/*.cpp) $(A)/vendor/gbawriter/writer_core.cpp
SRC_S     := $(A)/src/fonts.S

obj = $(BUILD)/$(subst /,_,$(subst ../,,$(basename $(1)))).o
OFILES    := $(foreach f,$(SRC_C) $(SRC_CXX) $(SRC_S),$(call obj,$(f)))
SECTIONS  := sh ../nds/sections.sh $(OBJCOPY) $(OBJDUMP)

.PHONY: all clean cia
all: $(NAME).3dsx
BANNERTOOL ?= bannertool
MAKEROM    ?= makerom

$(BUILD):
	@mkdir -p $@

define c_rule
$(call obj,$(1)): $(1) | $(BUILD)
	$(CC) $(CFLAGS) -c $(1) -o $$@ && $(SECTIONS) $$@
endef
define cxx_rule
$(call obj,$(1)): $(1) | $(BUILD)
	$(CXX) $(CXXFLAGS) -c $(1) -o $$@ && $(SECTIONS) $$@
endef
define s_rule
$(call obj,$(1)): $(1) | $(BUILD)
	$(CC) $(ASFLAGS) -x assembler-with-cpp -c $(1) -o $$@ && $(SECTIONS) $$@
endef
$(foreach f,$(SRC_C),$(eval $(call c_rule,$(f))))
$(foreach f,$(SRC_CXX),$(eval $(call cxx_rule,$(f))))
$(foreach f,$(SRC_S),$(eval $(call s_rule,$(f))))

$(BUILD)/$(NAME).elf: $(OFILES)
	$(CC) $(LDFLAGS) $(OFILES) -Wl,--start-group $(LIBS) -Wl,--end-group -o $@

$(BUILD)/$(NAME).smdh: icon.png | $(BUILD)
	$(TOOLS)/smdhtool --create "gbawiki" "A Wikipedia reader ($(VERSION))" "halimj" icon.png $@

$(NAME).3dsx: $(BUILD)/$(NAME).elf $(BUILD)/$(NAME).smdh
	$(TOOLS)/3dsxtool $< $@ --smdh=$(BUILD)/$(NAME).smdh

# .cia: the same program; banner.png + a short silence for the HOME Menu banner
cia: $(NAME).cia
$(BUILD)/silence.wav: | $(BUILD)
	python3 -c "import wave;w=wave.open('$@','wb');w.setnchannels(2);w.setsampwidth(2);w.setframerate(32728);w.writeframes(bytes(12000));w.close()"
$(BUILD)/banner.bnr: banner.png $(BUILD)/silence.wav
	$(BANNERTOOL) makebanner -i banner.png -a $(BUILD)/silence.wav -o $@
$(BUILD)/cia.smdh: icon.png | $(BUILD)
	$(BANNERTOOL) makesmdh -s "gbawiki" -l "gbawiki $(VERSION) - a Wikipedia reader" -p "halimj" -i icon.png -o $@
$(NAME).cia: $(BUILD)/$(NAME).elf $(BUILD)/banner.bnr $(BUILD)/cia.smdh $(NAME).rsf
	$(MAKEROM) -f cia -o $@ -elf $< -rsf $(NAME).rsf -icon $(BUILD)/cia.smdh -banner $(BUILD)/banner.bnr -exefslogo -target t

clean:
	rm -rf $(BUILD) $(NAME).3dsx $(NAME).cia
