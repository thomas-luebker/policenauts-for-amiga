#!/usr/bin/env python3
"""The story text's font and the speakers' name tags, for amiga/pngame.

  textfont.py font work/subs/subfont.json work/packs/TEXTFONT.bin
  textfont.py tags work/d1/GAME1/NAMEID1.DAT work/packs/NAMETAGS.bin
  textfont.py show TEXTFONT.bin NAMETAGS.bin OUT.png      a sheet of both, to look at

Font: the game's text window draws with the same renderer and font as the movie subtitles
(DISPLAY 0x06037CEC); tools/movsub_harvest.py + `movsub.py font` took it from the emulator:
12 rows, levels 0..3 = black, grey 64, 128, 200. TEXTFONT.bin (big endian):
  'PNF1' u8 first char (0x20), u8 count, u8 rows (12), u8 space advance
  count x 6 bytes: s8 x offset of the ink, u8 advance, u8 ink width, u8 0, u16 data offset
  data: per glyph rows x width bytes, one level 0..3 a pixel.
('#', '$', '|', '}' draw nothing in the game; '_' did not harvest cleanly and is left empty.)

Name tags: GAMEn/NAMEIDn.DAT (the same on all three discs) is the tag picture of each speaker of
001(speaker, text): 16 BGR555 colours (greys), then 32 tags of 40x15 pixels, 4 bits a pixel
(high nibble first); tag k belongs to speaker k + 1. NAMETAGS.bin:
  'PNT1' u16 count, u8 width, u8 height, then count x width x height grey bytes (0..255).
"""
import json
import struct
import sys


def font(src, out):
    f = json.load(open(src))
    first, count, rows = 0x20, 0x7F - 0x20, 12
    head, data = bytearray(), bytearray()
    for i in range(count):
        c = chr(first + i)
        bits = f['bits'].get(c) or []
        w = len(bits[0]) if bits and bits[0] else 0
        adv = f['space'] if c == ' ' else f['adv'].get(c, f['space'])
        if c == '_' or w > 16:
            w = 0
        off = f['off'].get(c, 0) if w else 0
        head += struct.pack('>bBBBH', off, adv, w, 0, len(data))
        for y in range(rows):
            data += bytes(bits[y][:w]) if w else b''
    open(out, 'wb').write(b'PNF1' + bytes([first, count, rows, f['space']]) + head + data)
    print('%s: %d glyphs, %d bytes' % (out, count, 8 + len(head) + len(data)))


def tags(src, out):
    d = open(src, 'rb').read()
    pal = struct.unpack('>16H', d[:32])
    grey = [(v & 31) << 3 | (v & 31) >> 2 for v in pal]
    n, w, h = (len(d) - 32) // 300, 40, 15
    o = bytearray(b'PNT1' + struct.pack('>HBB', n, w, h))
    for k in range(n):
        t = d[32 + 300 * k:32 + 300 * (k + 1)]
        for y in range(h):
            for x in range(w):
                o.append(grey[(t[y * 20 + x // 2] >> (0 if x & 1 else 4)) & 15])
    open(out, 'wb').write(o)
    print('%s: %d tags %dx%d' % (out, n, w, h))


def show(fnt, tg, out):
    from PIL import Image
    F = open(fnt, 'rb').read()
    first, count, rows = F[4], F[5], F[6]
    base = 8 + 6 * count
    im = Image.new('L', (16 * 14, 6 * 16 + 8 * 17 + 4))
    for i in range(count):
        off, adv, w, _, do = struct.unpack('>bBBBH', F[8 + 6 * i:14 + 6 * i])
        for y in range(rows):
            for x in range(w):
                v = F[base + do + y * w + x]
                if v:
                    im.putpixel(((i % 16) * 14 + 2 + off + x, (i // 16) * 16 + y), (0, 64, 128, 200)[v])
    T = open(tg, 'rb').read()
    n, w, h = struct.unpack('>HBB', T[4:8])
    for k in range(n):
        for y in range(h):
            for x in range(w):
                im.putpixel(((k % 4) * 44 + x, 6 * 16 + 4 + (k // 4) * 17 + y), T[8 + k * w * h + y * w + x])
    im.resize((im.width * 3, im.height * 3), Image.NEAREST).save(out)


if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == 'font':
        font(a[1], a[2])
    elif len(a) == 3 and a[0] == 'tags':
        tags(a[1], a[2])
    elif len(a) == 4 and a[0] == 'show':
        show(a[1], a[2], a[3])
    else:
        raise SystemExit(__doc__)
