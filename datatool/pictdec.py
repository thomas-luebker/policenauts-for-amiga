#!/usr/bin/env python3
"""Our decoder for the "PICT" pictures in Policenauts (Saturn) scene files -- written from the
game's routine in low work RAM (0x002A74E0, bit reader 0x002A7604); docs/FINDINGS.md.

  pictdec.py FILE OFFSET OUT.png        decode one picture
  pictdec.py check DATADIR              compare with the original on every PICT in the scene
                                        files (needs tools/pict.py's save state)

decode(data, at) -> (width, height, pixels): 16-bit pixels in Saturn order (bit 15 set, blue
10-14, green 5-9, red 0-4; 0 = transparent), or None.

Format (bits are read most significant first):
  "PICT", then 10 bits height - 1, 12 bits width - 1, 4 bits index bits - 1, 6 bits unused,
  16 bits colours - 1; the palette (16-bit words, used as they are; entry 0 is 0); then the
  rows. A row: one byte L -- the next row starts 3 * (L + 1) bytes after this byte -- and
  operations of 2 bits until the row is full:
    0  a colour index: that colour to the end of the row
    1  6 bits n - 1, then n colour indices: n pixels
    2  6 bits n - 1: n transparent pixels
    3  6 bits n - 1, a colour index: n pixels of that colour
"""
import struct
import sys


def decode(data, at=0):
    if data[at:at + 4] != b'PICT':
        return None
    pos = [(at + 4) * 8]                       # bit position

    def bits(n):
        p = pos[0]
        pos[0] = p + n
        b = p >> 3
        v = int.from_bytes(data[b:b + 4], 'big') if b + 4 <= len(data) else \
            int.from_bytes(data[b:b + 4].ljust(4, b'\0'), 'big')
        return v >> (32 - (p & 7) - n) & ((1 << n) - 1)

    h = bits(10) + 1
    w = bits(12) + 1
    ib = bits(4) + 1
    bits(6)
    ncol = bits(16) + 1
    palo = pos[0] >> 3
    if palo + 2 * ncol > len(data):
        return None
    pal = struct.unpack('>%dH' % ncol, data[palo:palo + 2 * ncol])
    row = palo + 2 * ncol
    out = []
    for _ in range(h):
        if row >= len(data):
            return None
        nxt = row + 3 * (data[row] + 1)
        pos[0] = (row + 1) * 8
        left = w
        while left > 0:
            op = bits(2)
            if op == 0:
                i = bits(ib)
                out += [pal[i] if i < ncol else 0] * left
                break
            n = bits(6) + 1
            if op == 1:
                for _ in range(n):
                    i = bits(ib)
                    out.append(pal[i] if i < ncol else 0)
            elif op == 2:
                out += [0] * n
            else:
                i = bits(ib)
                out += [pal[i] if i < ncol else 0] * n
            left -= n
        if left < 0:                           # the original runs on into the next row
            return None
        row = nxt
    return w, h, out[:w * h]


def _all_pict(b):
    i = b.find(b'PICT')
    while i >= 0:
        yield i
        i = b.find(b'PICT', i + 1)


if __name__ == '__main__':
    import glob
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if len(sys.argv) == 3 and sys.argv[1] == 'check':
        import pict
        n = same = bad = none = 0
        for f in sorted(glob.glob(os.path.join(sys.argv[2], 'S*.XDT'))):
            b = open(f, 'rb').read()
            for at in _all_pict(b):
                r = decode(b, at)
                if not r:
                    none += 1
                    continue
                w, h, px = r
                ref = pict.decode(b, at, w, h)
                n += 1
                if ref == px:
                    same += 1
                else:
                    bad += 1
                    print(os.path.basename(f), hex(at), w, h, 'differs' if ref else 'original gave nothing')
        print(f'{n} pictures compared with the original: {same} identical, {bad} not; {none} not decoded by us')
    elif len(sys.argv) == 4:
        from PIL import Image
        w, h, px = decode(open(sys.argv[1], 'rb').read(), int(sys.argv[2], 0))
        im = Image.new('RGB', (w, h))
        im.putdata([((v & 31) << 3, (v >> 5 & 31) << 3, (v >> 10 & 31) << 3) for v in px])
        im.save(sys.argv[3])
    else:
        raise SystemExit(__doc__)
