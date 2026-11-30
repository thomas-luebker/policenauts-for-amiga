#!/usr/bin/env python3
"""Data of the car chase (SUBS1.BIN, docs/SUBS1-carchase.md) for the Amiga player (amiga/pngame/carchase.c).

  carchase.py DISCDIR OUT.bin       e.g. carchase.py work/d1 work/packs/CARCHASE.bin

DISCDIR holds PROG/SUBS1.BIN and SHOTPAC/{C_CON.DOC,KANJIFNT.MDB}. Output "PCC1", u16 sections, u16 0,
then per section u32 offset, u32 size; sections:
  0..3  the cut-scene scripts A, B, C, D (big-endian words, from the start to the END op)
  4..6  image-id tables of CARANIM1..3 (u32 id per pack char: char i is registered as id T[i])
  7..9  the same for CARCHAR1..3
  10,11 roadside post paths (64 records s32 x, y, size)
  12    exhaust offsets (25 pairs s16 x, s16 0 .. as in the program: 50 s16)
  13    C_CON.DOC rendered: u16 strings; per string u16 w, u16 h, u8 tag ('E', 'J' or 0), u8 0, u16 0,
        u32 offset; pixels one byte each, 0..3 (the font's 2-bit levels)
The English patch writes the car chase's lines as glyph codes 0x889F.. of its own SHOTPAC/KANJIFNT.MDB
(12x12, 2 bits a pixel, after a proportional ASCII part); 0x8162 is a line break.
"""
import struct
import sys

BASE = 0x06034540
ARGS = {1: 2, 10: 2, 2: 7, 3: 3, 7: 6}
for o in (4, 5, 6, 8, 9, 0x15, 0x16, 0x17, 0x18, 0x1a, 0x1b, 0x1c):
    ARGS[o] = 1
for o in list(range(0xb, 0x15)) + [0x19, 0x1d]:
    ARGS[o] = 0


def script(d, a):
    s = a
    while True:
        op = struct.unpack('>i', d[a - BASE:a - BASE + 4])[0]
        if op not in ARGS:
            raise SystemExit('unknown op %d at %08x' % (op, a))
        a += 4 + 4 * ARGS[op]
        if op == 0x1d:
            return d[s - BASE:a - BASE]


def subtitles(doc, font):
    a, b = struct.unpack('>II', font[:8])
    base = 8 + a + b
    strings = bytes(c if c >= 0x20 else 0 for c in doc).split(b'\0')
    out, body = [], bytearray()
    for s in strings:
        tag = 0
        if s[:1] in (b'E', b'J'):
            tag, s = s[0], s[1:]
        lines, i = [[]], 0
        while i < len(s):
            c = s[i]
            if c >= 0x80 and i + 1 < len(s):
                code = c << 8 | s[i + 1]
                i += 2
                if code == 0x8162:
                    lines.append([])
                    continue
                lead, t = code >> 8, code & 0xff
                lines[-1].append(445 + (lead - 0x88) * 188 + (t - 0x40 - (t >= 0x80)) - 94)
            else:
                i += 1                     # (only spaces outside the tags)
        w = 12 * max(len(x) for x in lines) if s else 0
        h = 13 * len(lines) - 1 if w else 0
        px = bytearray(w * h)
        for r, ln in enumerate(lines):
            for j, g in enumerate(ln):
                if g < 0:
                    continue
                v = int.from_bytes(font[base + 36 * g:base + 36 * g + 36], 'big')
                for y in range(12):
                    for x in range(12):
                        px[(r * 13 + y) * w + j * 12 + x] = (v >> (286 - 2 * (y * 12 + x))) & 3
        out.append((w, h, tag, len(body)))
        body += px
    head = 2 + 12 * len(out)
    t = struct.pack('>H', len(out)) + b''.join(struct.pack('>HHBBxxI', w, h, tag, 0, head + o) for w, h, tag, o in out)
    return t + bytes(body)


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    disc = sys.argv[1]
    d = open(disc + '/PROG/SUBS1.BIN', 'rb').read()
    sec = [script(d, a) for a in (0x06061440, 0x06061D5C, 0x0605FD4C, 0x06060A50)]
    for a, n in ((0x0605EE1C, 16), (0x0605EE5C, 39), (0x0605EEF8, 28), (0x0605E998, 90), (0x0605EB18, 90), (0x0605EC98, 91)):
        sec.append(d[a - BASE:a - BASE + 4 * n])
    sec.append(d[0x0605F160 - BASE:0x0605F160 - BASE + 768])
    sec.append(d[0x0605F700 - BASE:0x0605F700 - BASE + 768])
    sec.append(d[0x0605FC4C - BASE:0x0605FC4C - BASE + 100])
    sec.append(subtitles(open(disc + '/SHOTPAC/C_CON.DOC', 'rb').read(), open(disc + '/SHOTPAC/KANJIFNT.MDB', 'rb').read()))
    head = 8 + 8 * len(sec)
    tab, body = b'', b''
    for s in sec:
        tab += struct.pack('>II', head + len(body), len(s))
        body += s + b'\0' * (-len(s) & 3)
    open(sys.argv[2], 'wb').write(b'PCC1' + struct.pack('>HH', len(sec), 0) + tab + body)
    print('%d sections, %d bytes' % (len(sec), head + len(body)))


if __name__ == '__main__':
    main()
