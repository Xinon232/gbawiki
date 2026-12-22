# Credits and licences

gbawiki is by **halimj** (halimj.itch.io),
**GPL-3.0-or-later** (see `LICENSE`). Files written for this project start
with "halimj, 2026. GPL-3.0-or-later."

## Code from other projects

- **gbatime** (halimj, GPL-3.0-or-later): start-up, runtime, linker
  script and build, the Mode 4 screen with two pages (`screen.c`), keys,
  fonts and text, the list widget and screens (`ui.c`), the card glue
  (`diskio.c`) and the emulator test runner.
- **gbamp3** (halimj, GPL-3.0-or-later): the glue to GBAWriter's
  typing (`writer_glue.cpp`).
- **GBAWriter** typing (`app/vendor/gbawriter`, GPL-3.0-or-later, see its
  `NOTICE.txt`).
- **gbaSD** (`gbasd/`, git submodule, https://github.com/Xinon232/gbaSD,
  pinned to 3ee9d37) by halimj, **GPL-3.0-or-later**: cart detection,
  the EZ-Flash Omega and EverDrive GBA drivers, the emulator cart models and
  the large-card kit used by the tests. It contains the **SuperFW**
  SuperCard SD driver by David Guillen Fandos (GPL-3.0-or-later), krikzz's
  EverDrive GBA SD code (edio-gba, **MIT**) and **FatFs R0.15** by ChaN
  (permissive licence in each file).
- **miniz** inflater (`src/miniz_*`) by Rich Geldreich and contributors,
  **MIT** (see the file headers).
- **SuperFW font renderer, UTF-8 helpers and font data** by David Guillen
  Fandos, **GPL-3.0-or-later** (`app/vendor/superfw_font`, see its
  `NOTICE.txt`).
- **Ghoulam** Arabic pixel font by Imad AlFil (mloukhiyye), **CC BY 4.0**
  (`app/vendor/ghoulam`, see its `NOTICE.txt`), converted to the GBA's
  glyph columns by `tools/make_arabic.py` (as in gbareader).

## Nintendo DS and 3DS builds

- **Nintendo DS** (`nds/`): BlocksDS libnds and its ARM7 core (Antonio Nino
  Diaz and others, zlib license, https://github.com/blocksds/sdk). The file
  system is gbaSD's FatFs, as on the GBA.
- **Nintendo 3DS** (`3ds/`): libctru (smea, fincs, WinterMute and others,
  zlib license, https://github.com/devkitPro/libctru), built with devkitPro /
  devkitARM. `app/port/ff_3ds.c` (halimj, from gbamp3 / gbavideo) replaces
  FatFs there.
- `app/port/` (halimj, GPL-3.0-or-later): the screens, keys and lid, from
  the gbavideo and gbamp3 ports.
- The icons (`nds/icon.bmp`, `3ds/icon.png`, `3ds/banner.png`) are made by
  `tools/make_icons.py` (halimj).

## The text

The editions made by `tools/build_wiki.py` contain text from **Wikipedia**
(https://www.wikipedia.org), by its contributors, under the **Creative
Commons Attribution-ShareAlike 4.0** licence
(https://creativecommons.org/licenses/by-sa/4.0/). The builder changes it:
tables, references, images and most templates are left out, and the text is
split into sections. Each article's full history and authors are on
Wikipedia under the same title. Editions you make and share fall under the
same licence.

**Devanagari** (Hindi, Marathi; `deva_shape.h`, `font_deva.h`): letters drawn in the
SuperFW style and shaping by halimj, GPL-3.0-or-later.
