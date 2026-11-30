#!/usr/bin/env python3
"""The game's own text font (FONT/KPRFONT.RB on the disc) for amiga/pngame and the movie subtitles.

  kprfont.py text   KPRFONT.RB TEXTFONT.bin    the story text's font
  kprfont.py bubble KPRFONT.RB BUBFONT.bin     the pop-up bubbles' font
  kprfont.py json   KPRFONT.RB OUT.json        the same font for tools/movsub.py (subtitles)

The file (DISPLAY 0x06036DF4 loads it; index 0 = KPRFONT.MDB, a serif face, 1 = KPRFONT.RB, the
one the English patch shows), big endian:
  +0 u32 A, +4 u32 B, +8 one entry per character from 0x20: u8 width, u24 offset.
  A glyph is at A + offset (from the file start): 12 rows of `width` pixels, 2 bits a pixel,
  row after row as one bit stream (3 * width bytes). Levels 1..3 = grey 64, 128, 200.
  From B on: the 12x12 glyphs of the two-byte codes (not used here).
The story text and the subtitles draw all three levels. The bubbles draw level 3 as the ink and
level 2 as its shade, and leave level 1 out. Checked against captures from the emulator: 89 of 94
glyphs of the text and 92 of 92 of the bubbles are the same pixel for pixel, every advance too;
the rest are '#', '$', '|', '}' (the scripts' glossary marks: the text window draws nothing for
them) and '_', which did not capture.

Output 'PNF1' (big endian), what pngame reads:
  'PNF1' u8 first char (0x20), u8 count, u8 rows (12), u8 space advance
  count x 6 bytes: s8 x offset of the ink, u8 advance, u8 ink width, u8 0, u16 data offset
  data: per glyph rows x width bytes, one level a pixel.
"""
import json
import struct
import sys

FIRST, LAST, ROWS = 0x20, 0x7E, 12
MARKS = '#$|}'                                   # glossary marks: nothing is drawn in the text window


def glyphs(path):
    """{char: (width, rows of levels 0..3)}"""
    d = open(path, 'rb').read()
    a = struct.unpack('>I', d[:4])[0]
    out = {}
    for c in range(FIRST, LAST + 1):
        e = 8 + 4 * (c - FIRST)
        w, off = d[e], int.from_bytes(d[e + 1:e + 4], 'big')
        bits = int.from_bytes(d[a + off:a + off + 3 * w], 'big')
        n = 24 * w
        out[chr(c)] = (w, [[bits >> (n - 2 - (y * w + x) * 2) & 3 for x in range(w)] for y in range(ROWS)])
    return out


def trimmed(px, keep):
    """(x of the first inked column, rows cut to the inked columns) of the pixels `keep` maps to non-zero"""
    px = [[keep[v] for v in r] for r in px]
    cols = [x for x in range(len(px[0])) if any(r[x] for r in px)] if px and px[0] else []
    if not cols:
        return 0, []
    return cols[0], [r[cols[0]:cols[-1] + 1] for r in px]


def font(path, keep, empty=''):
    """{'adv', 'off', 'bits', 'space'} -- the layout tools/movsub.py and the PNF1 writer take"""
    f = {'adv': {}, 'off': {}, 'bits': {}, 'space': 4, 'lb': 0, 'cx': 1}
    for c, (w, px) in glyphs(path).items():
        if c == ' ':
            f['space'] = w
            continue
        left, rows = trimmed(px, keep) if c not in empty else (0, [])
        f['adv'][c] = w
        f['off'][c] = left - 1 if rows else 0     # the game starts a glyph one pixel left of its cell
        f['bits'][c] = rows or [[] for _ in range(ROWS)]
    return f


def pnf(f, out):
    count = LAST + 1 - FIRST
    head, data = bytearray(), bytearray()
    for i in range(count):
        c = chr(FIRST + i)
        bits = f['bits'].get(c) or []
        w = len(bits[0]) if bits and bits[0] else 0
        head += struct.pack('>bBBBH', f['off'].get(c, 0) if w else 0, f['space'] if c == ' ' else f['adv'][c], w, 0, len(data))
        for y in range(ROWS if w else 0):
            data += bytes(bits[y])
    open(out, 'wb').write(b'PNF1' + bytes([FIRST, count, ROWS, f['space']]) + head + data)
    print('%s: %d glyphs, %d bytes' % (out, count, 8 + len(head) + len(data)))


if __name__ == '__main__':
    a = sys.argv
    if len(a) == 4 and a[1] == 'text':
        pnf(font(a[2], (0, 1, 2, 3), MARKS), a[3])
    elif len(a) == 4 and a[1] == 'bubble':
        pnf(font(a[2], (0, 0, 1, 2)), a[3])
    elif len(a) == 4 and a[1] == 'json':
        json.dump(font(a[2], (0, 1, 2, 3), MARKS), open(a[3], 'w'))
    else:
        raise SystemExit(__doc__)
