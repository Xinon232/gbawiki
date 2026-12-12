# gbawiki

The full English Wikipedia on the Game Boy Advance, read from the SD card.
Work in progress: see [PLAN.md](PLAN.md). The card format is in
[docs/FORMAT.md](docs/FORMAT.md).

- `tools/build_wiki.py`: a Wikipedia dump -> the card files
- `tools/read_wiki.py`: reads them back the way the GBA will
- `tests/bench/`: inflate speed on the GBA (mGBA)

`src/miniz_*`: miniz's inflater (MIT license, see the file headers).
Wikipedia text: CC BY-SA 4.0.
