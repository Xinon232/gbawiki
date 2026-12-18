# gbawiki

Wikipedia on the Game Boy Advance, read from the SD card: search by typing
with GBAWriter's keys, pick a section of an article (Summary and Facts come
first), read it, follow links. Runs on SuperCard SD, EZ-Flash Omega and
EverDrive GBA (gbaSD).

- The app (gbawiki.gba): download it from halimj.itch.io, or build it with `python3 app/build.py`; `roms/SHA256SUMS` has its checksum
- `tools/builder_app.py`: the builder program (Windows, Mac, Linux): tick the Wikipedias you want, it downloads
  and builds their fact files (`tools/package_builder.py` packages it)
- `tools/build_wiki.py`: a Wikipedia dump (`*-pages-articles.xml.bz2`) ->
  an edition (the card files)
- `tools/read_wiki.py`: reads an edition back the way the GBA does
- `tests/test_app.py`: the emulator tests (mGBA, all three cart models)
- [docs/FORMAT.md](docs/FORMAT.md): the card format; [PLAN.md](PLAN.md): the plan

## On the SD card

Copy an edition's files (`NAME.inf`, `NAME.idx`, `NAME.art`, `NAME.blk`,
`NAME-000.dat` ...) into a folder `/gbawiki`. With several editions there,
gbawiki asks which one to open at the first start; Settings > Fact file
changes it later.

## Keys

- **Search**: hold a D-pad direction (with L: the second set) and tap B / A
  / R for its letters; A alone: space, B alone: delete. START+Up / Down
  choose a result, START+L / R move a page, START+A (or START alone) opens
  it. Accents, spaces and punctuation do not matter. START+B: Settings (also
  SELECT in an article).
- **An article**: A opens a section, L opens the one you read last, B goes
  back (to the previous article after a link, else to the search). START
  bookmarks it.
- **Settings**: Bookmarks (A opens one, A held + Up / Down moves it, START
  deletes it after asking), History (the last 100 articles you opened,
  newest on top; A opens one), Random article, Reading (Scrolling or
  Pages), Controls (every key, the
  search results first, then gbawriter's typing), Fact file (choose another
  one, for example another language's Wikipedia), Resume last article
  (On at first: the next start opens the article read last, its sections
  with the cursor on the section opened last), Credits.
- **Saved on the card** (in `/gbawiki`): `GBAWIKI.SYS` (the fact file you
  chose, the reading mode and Resume last article), and per fact file `NAME.bmk` (bookmarks, plain text),
  `NAME.hst` (history) and `NAME.res` (the article and section read last).
- **Reading**: Up / Down scroll, Left / Right a screen. With *Settings >
  Reading: Pages* only Left / Right turn the pages, one per press (Up /
  Down do nothing); pages never overlap.
  In both modes R picks the first
  link on the screen, then the next; L the last, then the one before; A
  follows it. B closes the reader; L on the sections opens it again at
  the same place.
- **SELECT** in an article (sections or reading) opens Settings; B there
  comes back to the same place.
- **Sleep**: L+R together turns the screen off and stops the GBA (almost
  no power) everywhere but on the search (L and R type there). Hold START
  for 1 second to wake up; the START that wakes does nothing else.

## Nintendo DS (preview)

`nds/` builds **gbawiki.nds** with BlocksDS (`make -C nds`, or the
`skylyrac/blocksds` docker image). The same app, keys, menus, limits and
`/gbawiki` folder as on the GBA (the same edition files, bookmarks and
history), read from the DS flashcart's own microSD (its DLDI driver, patched
in by the flashcart menu; FatFs from gbaSD).

- 256 x 192: 11 lines a page in the reader.
- It starts on the **bottom screen**; **hold X for 1 s** for the top screen
  (kept in `/gbawiki/SCREEN.NDS`). No touch controls.
- Closing the lid turns the screens off and locks the keys until it opens.
  L+R sleeps as on the GBA (START held 1 s wakes it).
- Tested in melonDS (`tests/nds/test_nds.py`), not on real hardware yet.

## Nintendo 3DS (preview)

`3ds/` builds **gbawiki.3dsx** with devkitPro (devkitARM + libctru;
`make -C 3ds`, or the `devkitpro/devkitarm` docker image), the files on the
3DS's own SD card (`sdmc:/gbawiki/`, the same files as on the GBA).

- Copy `gbawiki.3dsx` to `/3ds/` and start it from the Homebrew Launcher, or
  install `gbawiki.cia` (for example with FBI) for a HOME Menu icon
  (`make -C 3ds cia`: needs bannertool and makerom).
- It starts on the **bottom screen** (320 x 240); **hold X for 1 s** for the
  **top screen** (400 x 240): the page is laid out again for the wider
  screen, the same text at the top. Kept in `/gbawiki/SCREEN.3DS`.
- **Large** at first: the GBA's layout drawn 1.5 times bigger on the top
  screen (1.33 on the bottom one), over the whole screen; **hold Y for 1 s**
  for **Normal** (smaller, more text on the screen) and back. Kept in
  `SCREEN.3DS` too.
- The D-pad or the Circle Pad; no touch controls.
- Closing the lid turns the screens off and locks the keys until it opens.
- Tested in Azahar (`tests/3ds/test_3ds.py`), not on real hardware yet.

## Making an edition

    python3 tools/build_wiki.py simplewiki-latest-pages-articles-multistream.xml.bz2 OUT --name simplewiki \
        --index simplewiki-latest-pages-articles-multistream-index.txt.bz2

With the multistream dump's index the workers unpack the dump in parallel
(without it, one process unpacks it). The builder program (1.1) downloads
over two connections and builds while it downloads.

Credits and licences: [NOTICES.md](NOTICES.md). Wikipedia text: CC BY-SA 4.0.
