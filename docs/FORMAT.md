# gbawiki card files (format 1)

Made by `tools/build_wiki.py`, read back by `tools/read_wiki.py` (the same
steps the GBA takes). All numbers are little-endian. `NAME` is the edition's
name, for example `enwiki` or `simplewiki`.

```
/gbawiki/
  NAME.inf        header + shared dictionary
  NAME.idx        titles and redirects, sorted, 512-byte sectors
  NAME.art        article table
  NAME.blk        block table
  NAME-000.dat    compressed blocks, parts of at most 1 GB
  NAME-001.dat    ...
```

## NAME.inf

| Offset | Size | |
|---|---|---|
| 0 | 8 | `GBAWIKI1` |
| 8 | 4 | articles |
| 12 | 4 | index entries (articles + redirects) |
| 16 | 4 | index sectors |
| 20 | 4 | blocks |
| 24 | 4 | .dat parts |
| 28 | 4 | block size (32768) |
| 32 | 4 | dictionary length (0 = none) |
| 36 | 4 | 1 = Intro edition (Summary and Facts only) |
| 40 | 1+16 | edition name |
| 60 | 4 | search keys: 2 = letters and digits only (`build_wiki.py fold()`), 0 = 1.0's (spaces kept) |
| 64 | 1+47 | label gbawiki shows ("Simple English Wikipedia"); fold 2 only |
| 512 | dictionary length | the shared deflate dictionary |

## The text stream and its blocks

All article records are written one after another into one long stream. The
stream is cut into blocks of exactly 32768 bytes (the last one shorter). Each
block is compressed on its own as **raw deflate** with the shared dictionary
as preset dictionary (zlib `zdict`), so any block can be read alone: the GBA
copies the dictionary in front of its output buffer and inflates after it.

A position in the stream is a 64-bit number: block = position / 32768,
offset inside the block = position % 32768. Records and sections may cross
block borders.

**NAME.blk**: 8 bytes per block: u16 part, u16 compressed size, u32 offset
in that part's `.dat` file.

**NAME.art**: 8 bytes per article: u64 stream position of its record.
Article numbers count from 0 in this order.

## Article record

```
u8   title length, title (UTF-8)
u16  link count; per link: u8 length, target title (UTF-8)
u8   section count; per section:
       u8 kind (0 Summary, 1 Facts, 2 section)
       u8 level (0 = section, 1 = subsection, 2 = sub-subsection)
       u8 name length, name (UTF-8)
       u32 text start, relative to the record's start
       u32 text length in bytes
section texts
```

The list of sections is what the GBA shows first when an article is opened.
Sections whose text length is 0 are headings with subsections only.
Sections without content (References, External links, Gallery, Notes, ...)
are left out by the builder.

## Section text

UTF-8, one paragraph per line (`\n`). Some bytes below 0x20 are marks:

| Bytes | Meaning |
|---|---|
| `01 lo hi` text `02` | a link: the text is shown, the u16 is its index in the record's link list. **The two index bytes can have any value**, so text is read forwards only. |
| `03` at a line start | a list item |
| Facts: label `1F` value [`1E` value ...] | one Facts row per line; several values (a list) are separated by `1E`, each shown on its own line under the label |

A link's target is a title; the GBA finds it with the title search below,
so redirects work.

## NAME.idx

Every article title and every redirect, sorted by the **folded key**
(accents removed, lower case, single spaces; Python: NFKD, drop combining
marks, `casefold`), compared as UTF-8 bytes. Packed into 512-byte sectors;
an entry never crosses a sector border; after the last entry of a sector
comes `FF FF FF FF` (or the sector ends).

```
u32  article number | 0x80000000 if a redirect | 0x40000000 if a key follows
u8   title length, title (UTF-8)
[u8  key length, key]   only when the key is not the title in lower case
```

Search: binary search over the sectors by each sector's first key (about
log2(sectors) reads of 512 bytes), then read on from the first entry whose
key is at least the typed text. The typed text is folded the same way.

## Search keys (fold 2)

A title's key: Unicode NFKD, combining marks dropped, case-folded, then only
letters and digits kept ("A.F.C. Wimbledon" -> `afcwimbledon`, "Zürich" ->
`zurich`); a title of symbols only keeps the 1.0 key (lower case, single
spaces). An ASCII title stores no key when its key is its letters and digits
in lower case. The GBA folds what is typed the same way, so accents, spaces
and punctuation do not matter when searching.

## Files gbawiki writes

- `/gbawiki/GBAWIKI.SYS`: the name of the fact file chosen last, a 0 byte, then the reading mode (1 = Pages; missing or 0 = Scrolling).
- `/gbawiki/NAME.bmk`: the bookmarks of fact file NAME, one title a line (UTF-8).
