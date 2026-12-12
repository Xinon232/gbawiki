# gbawiki

Wikipedia on the Game Boy Advance, read from the SD card: search by typing
with GBAWriter's keys, pick a section of an article (Summary and Facts come
first), read it, follow links. Runs on SuperCard SD, EZ-Flash Omega and
EverDrive GBA (gbaSD).

- `roms/gbawiki.gba`: the app (1.0)
- `tools/build_wiki.py`: a Wikipedia dump (`*-pages-articles.xml.bz2`) ->
  an edition (the card files)
- `tools/read_wiki.py`: reads an edition back the way the GBA does
- `tests/test_app.py`: the emulator tests (mGBA, all three cart models)
- [docs/FORMAT.md](docs/FORMAT.md): the card format; [PLAN.md](PLAN.md): the plan

## On the SD card

Copy an edition's files (`NAME.inf`, `NAME.idx`, `NAME.art`, `NAME.blk`,
`NAME-000.dat` ...) into a folder `/gbawiki`. With several editions there,
gbawiki asks which one to open.

## Keys

- **Search**: hold a D-pad direction (with L: the second set) and tap B / A
  / R for its letters; A alone: space, B alone: delete. START+Up / Down
  choose a result, START+L / R move a page, START opens it. START+SELECT:
  the menu (Random article, About).
- **An article**: A opens a section, L opens the one you read last, B goes
  back (to the previous article after a link, else to the search).
- **Reading**: Up / Down scroll, Left / Right a page. R picks the next link
  on the screen, A follows it. L or B close the reader; L on the sections
  opens it again at the same place.

## Making an edition

    python3 tools/build_wiki.py simplewiki-latest-pages-articles.xml.bz2 OUT --name simplewiki --jobs 4

Credits and licences: [NOTICES.md](NOTICES.md). Wikipedia text: CC BY-SA 4.0.
