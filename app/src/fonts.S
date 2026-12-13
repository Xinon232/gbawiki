/* halimj, 2026. GPL-3.0-or-later.
 * SuperFW font glyphs (GPL-3.0-or-later; UNSCII / GNU Unifont sources): the
 * full pack gbavocab and gbawriter use (Latin, Greek, Cyrillic, Japanese
 * kana, Chinese, Korean) and the symbol pack (punctuation, currency,
 * letterlike symbols). See app/vendor/superfw_font/NOTICE.txt. */
    .section .rodata.font_pack,"a"
    .align 2
    .global font_pack_main
font_pack_main:
    .incbin "fonts.pack"
    .align 2
    .global font_pack_symbols
font_pack_symbols:
    .incbin "reader-symbols.pack"
    .section .note.GNU-stack,"",%progbits
