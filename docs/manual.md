# gbawiki 40.0

## Instruction manual

gbawiki puts Wikipedia on the Game Boy Advance. It reads a *fact file*, a
whole Wikipedia made for the GBA, from the SD card of a SuperCard SD,
EZ-Flash Omega or EverDrive GBA. You search with gbawriter's typing, open
an article on its list of sections (a short Summary, the Facts, then every
chapter), follow links from article to article, and keep bookmarks and a
history. Nothing needs the internet once the fact file is on the card.

## Quickstart

1. **Make a fact file** with the *gbawiki builder* on your computer
   (Windows, Mac or Linux): tick a Wikipedia, choose a folder and press
   *Build*. Simple English is a good first choice: quick to build and
   about 200 MB.
2. **Copy** the files it makes (`NAME.inf`, `.idx`, `.art`, `.blk` and
   `NAME-000.dat` ...) into a folder `gbawiki` at the top of the SD card.
3. **Copy** `gbawiki.gba` to the card and **start** it.
4. **Type** a word: hold a direction of the D-pad, then press B, A or R
   for its first, second or third letter (Up + B is *a*). The results
   follow as you type.
5. **Open** an article: hold START and press Up / Down to choose a result,
   then press A (or START alone for the one selected).
6. **Read**: A opens a section; Up / Down scroll, R picks a link, A
   follows it, B goes back.
7. **Settings**: START+B on the search, or SELECT in an article (B comes
   back to where you were). *Controls* there lists every key.
8. **Next start**: gbawiki opens the article you read last, on its
   sections with the cursor on the section you opened last (*Settings >
   Resume last article*; switch it Off to start on the search).

```screens
01-start The search at the start
02-search "saturn" typed
03-sections Saturn's sections
```

## Fact files

gbawiki does not come with Wikipedia: you make it yourself with the
*gbawiki builder*, which downloads a Wikipedia from dumps.wikimedia.org and
turns it into a fact file. It offers 27 languages in the Latin, Greek,
Cyrillic and Devanagari scripts, from the compact Simple English to the full English
Wikipedia, each with its download size and roughly how much space it takes
on the SD card. *Full articles* keeps every section; *Summary and Facts
only* keeps just the start of each article and needs much less space.

Articles show Latin, Greek and Cyrillic letters as well as Chinese,
Japanese and Korean, in the same font as gbavocab. Arabic is shown joined
and from right to left (Ghoulam font): an Arabic paragraph is right-aligned
(a list's bullet on the right), Latin words and numbers inside it read left
to right, and links stay where they belong in the sentence. Vietnamese letters with two accents
keep one of them (ễ as ê). Words in scripts the font doesn't have (such as
Hebrew or Hindi) appear as "…", and a few symbols in plain form (a minus
sign as -, an arrow as ->).

The builder downloads over two connections and builds while it downloads.
Simple English takes a few minutes; the big Wikipedias take hours and need
free space on the computer for the download and the files. A stopped
download goes on where it stopped when you press *Build* again.

A fact file is a set of files with the same name: `NAME.inf` (what it is),
`NAME.idx` (the titles, for the search), `NAME.art` and `NAME.blk` (where
each article is) and `NAME-000.dat`, `NAME-001.dat` ... (the text,
compressed, at most 1 GB each so that FAT32 cards take them). All of them
go into `/gbawiki` on the SD card. Big fact files need a big card;
exFAT cards work too.

### Several fact files

Copy more than one fact file into `/gbawiki` (for example Simple English
and German) and gbawiki asks which one to open at the first start. It
remembers the choice; *Settings > Fact file* switches to another one. Each
fact file has its own bookmarks and history.

```screens
14-fact-file Choosing a fact file
07-settings Settings shows the fact file
```

## Searching

The search line is at the top, the results below it. Type with
gbawriter's keys (see *Typing*); the list follows every letter. Capitals,
accents, spaces and punctuation do not matter: "zurich" finds Zürich,
"afcwimbledon" finds A.F.C. Wimbledon. A result with an arrow on the right
is another name for an article (a redirect): it opens that article.

| Keys | |
|---|---|
| START + Up / Down | choose a result |
| START + L / R | a page of results up / down |
| A (holding START), or START alone | open the result |
| START + B | Settings |

The small grey line at the bottom repeats the two most important keys.

## Typing

gbawiki types like gbawriter: a letter is a direction of the D-pad held
while you tap B, A or R. *Settings > Controls* shows all of it on the GBA.

| Hold | B / A / R type |
|---|---|
| Up | a / b / c |
| Right | h / i / j |
| Down | n / o / p |
| Left | t / u / w |
| L + Up | d / e / f |
| L + Right | k / l / m |
| L + Down | q / r / s |
| L + Left | x / y / z |

- **g** and **v**: hold Right (or Left) and press R twice.
- **Space**: A alone. **Delete**: B alone. Hold A or B alone to repeat.
- **Capitals**: a short R alone is Shift, holding R alone 0.8 s is Caps
  Lock (the search ignores case anyway).
- **Digits and punctuation**: hold SELECT; Up / Down type the digits,
  R and Right the punctuation. SELECT alone types a period.
- **Accents**: hold SELECT and type a letter, or keep a letter's keys held
  and press SELECT (the search ignores accents anyway).

```screens
11-controls Settings > Controls, the first page
12-controls-letters The letters
```

## An article

An article opens on its list of sections: **Summary** (the start of the
article), **Facts** (its information box, as rows) when it has one, then
every chapter, with subsections indented. Sections like References and
External links are left out.

| Keys | |
|---|---|
| Up / Down | choose a section (past the last, back to the first) |
| A | open it |
| L | open the section you read last, at the same place |
| START | bookmark the article |
| SELECT | Settings (B there comes back to this list) |
| B | back: to the article before a link, or to the search |

## Reading

| Keys | |
|---|---|
| Up / Down | scroll (Pages: nothing) |
| Left / Right | a screen (Pages: the page before / the next page) |
| R | the first link on the screen, then the next |
| L | the last link on the screen, then the one before |
| A | follow the highlighted link |
| START | bookmark the article |
| SELECT | Settings (B there comes back to the same place) |
| B | back to the sections |

**Scrolling or pages.** *Settings > Reading* switches between Scrolling (the
default) and Pages. With Pages, only Left and Right move: one full page
back or on per press; holding the key does not turn more pages. A section's
pages are always the same (lines 1-9, 10-18, ...), so no line shows on two
pages. You can switch in the middle of a section: Settings opens with
SELECT, and B brings you back in the new mode; switching to Pages opens
the page that holds the line you were at. The choice is kept on the card.

```screens
15-reading Settings > Reading: A switches to Pages
```

Links are blue and underlined. R and L only pick links that are on the
screen. Following a link opens that article; B on its sections comes back
to the article you came from, at the place you left. A link back to an
article you came from goes back to it, so B never has to pass the same
article twice. A link to an article
that is not in the fact file says so. The percentage at the top right
shows how far into the section you are.

The **Facts** section shows each row with its label on the left and its
value on the right, so numbers and dates stay readable; a long value
continues on the next line.

```screens
04-reader Reading the Summary
05-link A link picked with R
06-facts Facts as rows
```

## Bookmarks and History

**START** in an article (on its sections or while reading) bookmarks it; a
second START says it is already there. Up to 100 bookmarks per fact file;
at 100 a message asks to delete one first.

*Settings > Bookmarks* lists them. A opens one. Hold A and press Up / Down
to move it (let go of A without moving to open it instead). START on one
asks *Delete bookmark?*: Yes deletes it, No keeps it.

*Settings > History* lists the last 100 articles you opened, the newest on
top. A opens one (it moves to the top). An article opened again moves to
the top instead of being listed twice; with 100, the oldest goes. START on
one offers *Delete this one* (it leaves the list) and *Clear history*, which
asks again: Yes empties the history (its file is deleted), No keeps it.

```screens
08-bookmarks Settings > Bookmarks
09-delete Deleting a bookmark
10-history Settings > History
```

## Settings

START+B on the search opens Settings, and so does SELECT in an article
(on its sections or while reading):

| Row | |
|---|---|
| Bookmarks | your bookmarks (their number on the right) |
| History | the last 100 articles (their number on the right) |
| Random article | opens any article |
| Reading | Scrolling or Pages; A switches |
| Controls | every key, on eleven pages (Left / Right turn them) |
| Fact file | the one open; A chooses another one |
| Resume last article | On (at first) or Off; A switches |
| Credits | version, license and source, the parts made by others |

## Resume last article

With *Resume last article* On (the setting at first), gbawiki remembers
the article you read last and the section you opened last. It saves them
by itself whenever you open an article or a section; no key is needed,
and sleep (L+R) saves nothing. The next start opens that article on its
sections, with the cursor on that section (L opens it). B goes to the
search as usual.

If that article is not in the fact file any more (for example a newer
Wikipedia renamed it without a redirect), the start opens the search.
Switched Off, every start opens the search.

B in Settings goes back to where you were: the search, or the article at the same
section and line. Random article, a bookmark or the history open that
article instead; choosing another fact file goes to the search.

## What gbawiki saves

gbawiki only writes into `/gbawiki` and never changes a fact file:

- `GBAWIKI.SYS`: the fact file you chose last, the reading mode and
  Resume last article (On or Off).
- `NAME.bmk`: the bookmarks of fact file NAME, one title per line (plain
  text, you can edit it on a computer). A file with more than 100 lines
  shows the first 100; the others are kept and move up as you delete some.
- `NAME.hst`: the history of fact file NAME.
- `NAME.res`: the article and section read last in fact file NAME (by
  title, so it is found again in a newer build).

A fact file built again (a newer Wikipedia) keeps its bookmarks, because
they are stored by title; its history starts empty.

## Sleep

Press **L+R** together to sleep: the screen goes off and the GBA uses almost
no power. Hold **START for 1 second** to wake up, back where you were; a
shorter press lets it sleep on. The START that wakes it does nothing else,
and all keys are ignored until you have let go of them. Sleep works
everywhere except on the search screen, where L and R type.

**Night mode:** wake it with **SELECT held for 1 second** instead and the
pages turn dark (light text on black, links light blue). It is saved and
stays after a restart; waking with START turns it off.

## Messages

| Message | |
|---|---|
| No SD card found | the card was not found: turn the GBA off, check the card, start again |
| No folder gbawiki on the SD card | make the folder `/gbawiki` and copy a fact file into it |
| No fact file in /gbawiki | the folder has no `NAME.inf` and its files |
| The fact file ... could not be opened | one of its files is missing or from another build: copy all of them again |
| ... is not in this edition | the link leads to an article this fact file does not have |

## Flashcarts

gbawiki runs on the SuperCard SD, the EZ-Flash Omega / Omega DE (start it
from the SD card) and the EverDrive GBA (tested in an emulator so far). The
screen uses two pages, so it does not flicker while scrolling or typing.

## Credits / licence

gbawiki 40.0 by halimj (more apps: halimj.itch.io). Source code:
github.com/Xinon232/gbawiki. No warranty. Article text: Wikipedia,
CC BY-SA 4.0; fact files you share fall under it too. Typing: gbawriter
(GPL-3.0). SD card: gbaSD. Decompression: miniz (MIT). Font: SuperFW;
Arabic: Ghoulam by Imad AlFil (CC BY 4.0).
gbawiki is free software under the GPL-3.0-or-later.
