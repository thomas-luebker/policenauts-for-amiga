#!/usr/bin/env python3
"""Our decoder for Policenauts (Saturn) scene pictures in the 15-bit "chain" format -- the
non-PICT sources of DISPLAY's expand routine (0x06049F44 and friends, docs/FINDINGS.md).

  bgdec.py FILE.XDT CHUNK SUB WIDTH HEIGHT OUT.png     decode one entry

decode(data, width, height) -> list of width*height 16-bit pixels, Saturn order (bit 15 set,
blue in bits 10-14, green 5-9, red 0-4; 0 = nothing/transparent).

Format, as the original reads it:
  count()   1 byte b; b < 0x80: b.  10xxxxxx: 14 bits with the next byte.  11xxxxxx: 22 bits with
            the next two bytes.
  colour()  byte b. Top bit clear: a new colour, 16 bits big-endian RGB555 (red on top); it is
            turned into BGR, written (bit 10 cleared) into the cache slot after the ring's head,
            which becomes the head, and returned WITH bit 10 (the original's lowest blue bit) as
            a control bit. Top bit set: cache SLOT (b & 0x7F) >> 1 (by number), moved behind the
            head and made the head; b & 1 sets the control bit.
  picture   skip = count(); then until width*height pixels are accounted for:
              c = colour(); pixel value = 0 if (c & 0x7BFF) == 0 else (c & 0x7BFF) | 0x8000
              control bit set:   n = count(); n pixels of the value; then count() more are skipped
              control bit clear: a shape chain (below)
            and the position advances by what the step accounted for on its first row.
  chain     head byte h. h & 0x40: a single run, n = h & 0x1F (13 bits with the next byte if
            h & 0x80), and unless h & 0x20 a count() to skip follows.
            Otherwise: first run n = h & 0x3F (14 bits if h & 0x80), then steps, each going one
            row down with the start shifted and the length changed, until an end code:
              00xx....  0000nnnn end, skip n | 0001.... end, skip 12 or 19 bits |
                        0010/0011: start +2 / -2, delta = low 2 bits (10 bits with next byte if
                        bit 3), negative if bit 2
              01......  start +0, delta = low 4 bits (12 bits if bit 5), negative if bit 4
              10kkkkkk  repeat the previous step k + 1 more times
              11......  start +1 (or -1 if bit 5), delta = low 3 bits (11 bits if bit 4),
                        negative if bit 3
"""
import struct
import sys


class Stream:
    def __init__(self, data):
        self.d = data
        self.p = 0

    def u8(self):
        v = self.d[self.p]
        self.p += 1
        return v


def new_cache():
    """A fresh colour cache: [slots, next, prev, [head]] (mutable, shared by decode_ex calls)."""
    return [[0] * 64, [(i + 1) % 64 for i in range(64)], [(i - 1) % 64 for i in range(64)], [0]]


def decode(data, width, height):
    return decode_ex(data, width, height)[0]


def decode_ex(data, width, height, base=None, cache=None):
    """(pixels, bytes consumed, clean) -- clean: every run stayed inside the picture and the
    accounting ended exactly on the last pixel (what a real picture of this size does).
    base: the picture to draw over (skipped pixels keep it; default all 0). cache: a colour
    cache from new_cache() that is used and left in its final state (default a fresh one) --
    the frames of an animated cell go on from the previous frame's picture AND cache."""
    s = Stream(data)
    clean = [True]
    total = width * height
    out = (list(base[:total]) if base is not None else [0] * total) + [0] * 4096
    # The colour cache (0x06049A50 init, 0x06049A84 enter, 0x06049AA0 fetch): 64 slots addressed
    # by their NUMBER, plus a ring (nxt/prv) that only decides which slot a new colour overwrites.
    slot, nxt, prv, head = cache if cache is not None else new_cache()

    def count():
        b = s.u8()
        if b & 0x80:
            if b & 0x40:
                hi = s.u8()
                return (b & 0x3F) << 16 | hi << 8 | s.u8()
            return (b & 0x3F) << 8 | s.u8()
        return b

    def colour():
        b = s.u8()
        if b & 0x80:
            i = (b & 0x7F) >> 1
            h = head[0]
            if i != h:                       # unlink slot i, put it right behind the head, make it the head
                prv[nxt[i]] = prv[i]
                nxt[prv[i]] = nxt[i]
                prv[nxt[h]] = i
                nxt[i] = nxt[h]
                nxt[h] = i
                prv[i] = h
                head[0] = i
            v = slot[i]
            return v | 0x0400 if b & 1 else v
        v = b << 8 | s.u8()
        c = (v & 0x03E0) | (v & 0x1F) << 10 | (v >> 10) & 0x1F
        head[0] = nxt[head[0]]               # a new colour overwrites the slot after the head
        slot[head[0]] = c & 0x7BFF
        return c

    def fill(pos, value, n):
        if n < 0 or pos < 0 or pos + n > total:
            clean[0] = False
            return
        if n > 0:
            out[pos:pos + n] = [value] * n

    def chain(pos, value):
        h = s.u8()
        if h & 0x40:
            n = h & 0x1F
            if h & 0x80:
                n = n << 8 | s.u8()
            fill(pos, value, n)
            if not h & 0x20:
                n += count()
            return n
        n = h & 0x3F
        if h & 0x80:
            n = n << 8 | s.u8()
        fill(pos, value, n)
        first = n
        stride = width
        delta = 0
        while True:
            c = s.u8()
            k = c >> 6
            if k == 0:
                t = c >> 4
                if t == 0:
                    return first + (c & 0x0F)
                if t == 1:
                    if c & 8:
                        hi = s.u8()
                        return first + ((c & 7) << 16 | hi << 8 | s.u8())
                    return first + ((c & 0x0F) << 8 | s.u8())
                stride = width + 2 if t == 2 else width - 2
                delta = c & 3
                if c & 8:
                    delta = delta << 8 | s.u8()
                if c & 4:
                    delta = -delta
            elif k == 1:
                stride = width
                delta = c & 0x0F
                if c & 0x20:
                    delta = delta << 8 | s.u8()
                if c & 0x10:
                    delta = -delta
            elif k == 2:
                for _ in range((c & 0x3F) + 1):
                    n += delta
                    pos += stride
                    fill(pos, value, n)
                continue
            else:
                stride = width - 1 if c & 0x20 else width + 1
                delta = c & 7
                if c & 0x10:
                    delta = delta << 8 | s.u8()
                if c & 8:
                    delta = -delta
            n += delta
            pos += stride
            fill(pos, value, n)

    pos = count()
    left = total - pos
    while left > 0:
        c = colour()
        value = (c & 0x7BFF) | 0x8000 if c & 0x7BFF else 0
        if c & 0x0400:
            n = count()
            fill(pos, value, n)
            n += count()
        else:
            n = chain(pos, value)
        left -= n
        pos += n
        if n <= 0 and not clean[0]:
            break
    return out[:total], s.p, clean[0] and left == 0


if __name__ == '__main__':
    if len(sys.argv) < 7:
        raise SystemExit(__doc__)
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import xdt
    from PIL import Image
    b = open(sys.argv[1], 'rb').read()
    a, size = xdt.chunks(b)[int(sys.argv[2])]
    off = xdt.subentries(b[a:a + size])[int(sys.argv[3])][2]
    w, h = int(sys.argv[4]), int(sys.argv[5])
    px = decode(b[a + off:a + size] + bytes(64), w, h)
    im = Image.new('RGB', (w, h))
    im.putdata([((v & 31) << 3, (v >> 5 & 31) << 3, (v >> 10 & 31) << 3) for v in px])
    im.save(sys.argv[6])
