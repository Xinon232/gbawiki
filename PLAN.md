# gbawiki: plan

The full English Wikipedia on the Game Boy Advance, read from the SD card.
By Halim Jarrar, in the style of our other GBA apps (gbareader, gbawriter,
gbavocab, gbamp3, kokoSD), reusing their code where it fits.

Status: step 1 done (format, builder, reader check, GBA decode speed).

## Step 1 results (Simple English Wikipedia, December 2026 dump)

| | |
|---|---|
| Articles | 285,998, plus 115,145 redirects |
| Plain text with sections, Facts and links | 453.8 MB |
| Compressed (raw deflate, 32 KiB blocks, shared dictionary) | 171.4 MB (38 %) |
| All card files | 183.4 MB |
| Build time | 5 minutes on 3 CPU cores |
| Title search | 15 sector reads (512 bytes each) at most |
| GBA: inflating one 32 KiB block | about 90 ms (ARM code in IWRAM); 165 ms as Thumb from ROM |

Other block sizes and LZMA were compared on the same text: 64 KiB blocks
save about 1 % more, LZMA about 2 %, so deflate in 32 KiB blocks stays
(the decoder is already in gbareader and fast on the GBA).

**Full English estimate from these numbers:** about 24 GB of plain text,
**about 9 GB of card files** (32 GB card recommended, a 16 GB card fits),
title index about 430 MB, a build of about 2 hours on 8 cores.

## Decisions

| Question | Decision |
|---|---|
| Distribution | A PC builder tool (Windows, Mac, Linux) that turns an official Wikipedia dump into the card files, **and** prebuilt card files to download, so nobody has to run the builder |
| Editions | **Full** (every article, all text) and a small **Intro** edition (only each article's introduction, about 0.7 GB, for 2 GB cards) |
| Links | In v1: links inside the text can be followed (A on a link) |
| Infoboxes | In v1: the box at the top of an article (dates, sizes, numbers) as its own section, kept as label / value rows so the data stays readable |
| Images, tables, references | Not in v1. Reference marks like [12] are removed |

## Size (estimate, to be measured with the builder)

| Part | Raw | On the card |
|---|---|---|
| Article text (about 7 million articles, without tables, references and markup) | 20-25 GB | 7-8 GB (compressed in blocks of about 32 KB) |
| Title index (about 7 million titles + 11 million redirects) | | 200-300 MB |
| Section index (each article's sections and where they start) | | about 150-250 MB |
| Links | | +10-15 % of the text |
| **Full edition** | | **about 8-10 GB**: fits a 16 GB card, a 32 GB card is comfortable |
| **Intro edition** | | **about 0.7-1 GB** |

The files are split into parts of 1 GB or less, so FAT32 cards work too
(exFAT also works). kokoSD's fact file (264,618 Simple English articles in
323 MB) is the starting point for the format and the text cleanup.

## Reading an article (the most important part)

On a GBA screen, the fastest way to the information you want is through an
article's **sections**, like the collapsed sections of Wikipedia's mobile
site (for example *Spirit (rover)*: Objectives, Mission timeline, Design
and construction, Discoveries, ...).

1. **Opening an article shows its sections first**, as a list:
   - **Summary**: the introduction, always the first row, its own section.
   - **Facts**: the infobox, when the article has one (see below).
   - Then the article's sections in order (Objectives, Mission timeline,
     ...). Subsections are indented under their section and can be opened
     on their own.
   - Each row shows how long the section is (for example "2 pages"), so
     empty or tiny sections are easy to skip.
   - Sections with nothing left after cleanup (Gallery, References,
     External links, Notes) are not listed. *See also* is kept: it is a
     list of links.
2. **A on a section** opens it in the reader.
3. **In the reader, L closes it**: back to the section list, with that
   section still selected. **L again reopens it at exactly the place where
   you were reading.** Every section remembers its place while the article
   is open, so you can jump between Summary and Discoveries without losing
   either spot.
4. The last place in each recently opened article is remembered on the
   card (History), so an article opened again continues where you stopped.

### Facts (infoboxes)

Infobox data is stored as rows of a label and a value, not as running text,
so numbers do not run together:

```
Mission type      Mars rover
Operator          NASA
Launch date       June 10, 2003
Landing site      Gusev crater
Distance driven   7.73 km
```

- Labels are in grey in a fixed left column; values wrap inside the right
  column when they are long, so a row never mixes with the next.
- Lists inside a value (several operators, several dates) become one line
  each under the same label.
- Units and numbers are kept as written (`7.73 km (4.80 mi)`); when a value
  is too long for the column, it wraps at a space, never inside a number.
- If a box has nothing readable left after cleanup, no Facts row is shown.

## The rest of the app (v1)

- **Search**: typed **only** with gbawriter's typing system (the D-pad plus
  B / A / R, L for more letters); there is no on-screen keyboard or other
  input method. Titles that start with what you typed are listed as
  you type; redirects lead to their article ("USA" -> "United States").
- **Links**: links in the text are underlined; Up / Down in the reader scroll,
  R moves to the next link on the screen, A follows it, B goes back to where
  you were (a back history of the last articles).
- **Random article**, **History** (recently read, with the place), **Bookmarks**
  (an article and a section, START+A in the reader).
- **Reader**: the SuperFW 16 px font (Latin, Greek, Cyrillic: gbareader's
  font code), or the small 5x7 font for more text on the screen; held
  sideways or upside down like gbareader.
- **Settings** (SELECT): font, angle, edition in use, about.
- **Display**: Mode 4 (256 colours) with two pages, as gbamp3, gbavideo and
  gbatime: every screen is drawn on the hidden page and the pages swap in
  VBlank, so a half-drawn screen is never shown. Never Mode 3 (one page,
  drawn while shown: it flickers). The screen stays blanked until the
  first finished page, so there is no black flash at start. A test checks
  every refresh for half-drawn pictures and dark frames at start.
- **SD cards**: SuperCard SD, EZ-Flash Omega, EverDrive GBA through gbaSD,
  FAT32 and exFAT. Read only: gbawiki writes nothing but its own small
  settings / history file.

## Card files

```
/gbawiki/
  enwiki.idx        titles and redirects, sorted (binary search from the card)
  enwiki.sec        per article: its sections, Facts rows, offsets
  enwiki-000.dat    article text, compressed blocks (1 GB parts)
  enwiki-001.dat
  ...
  GBAWIKI.SYS/      settings, history, bookmarks
```

- Text is stored per section, so opening one section reads only its blocks.
- Compression: blocks of about 32 KB, a decoder small and fast enough for
  the GBA (to be chosen by measuring on the emulator: deflate-like or a
  simpler LZ with a shared dictionary).
- Titles are searched case- and accent-insensitive (folded keys, as in
  kokoSD).

## The builder (PC)

- Input: the official `enwiki-YYYYMMDD-pages-articles-multistream.xml.bz2`
  from dumps.wikimedia.org (about 25 GB download).
- Cleanup: wikitext to plain text (kokoSD's `facts_sd.py` approach with
  mwparserfromhell), sections from headings, infobox templates to label /
  value rows, links kept as link marks, references, tables, images,
  navigation boxes and categories removed.
- Output: the card files above, checked by reading them back.
- Runs in parallel on all CPU cores; a full build is expected to take hours,
  so prebuilt files are offered too.

## Steps

1. **Format and builder prototype** on a small dump (Simple English or a
   slice of English): sections, Facts rows, links, compression; measure
   size and decode speed in the emulator.
2. **GBA app skeleton**: gbaSD, card files, title search, section list,
   reader with L close / reopen at the same place.
3. **Facts layout**, links and back history.
4. **History, bookmarks, random, settings**, angles, fonts.
5. **Full English build**, sizes measured, split into parts; Intro edition.
6. Emulator tests (search, sections, L, links, Facts layout, all three card
   models), manual with a quickstart, release.
