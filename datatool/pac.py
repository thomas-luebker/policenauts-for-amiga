#!/usr/bin/env python3
"""Character packs of the action programs (SHOTPAC/*.PAC): PlayStation-style, little endian.
docs/FINDINGS.md. Read from the floor-20 program's parser (SUBS4 0x0606A178, "psx_pac4").

  pac.py ls FILE.PAC            the tables
  pac.py sheet FILE.PAC OUT.png every image on one sheet
  pac.py export FILE.PAC OUT.pnc for the Amiga player

Header: u16 rects, u16 chars, u16 bins, u16 ?. Then the rect table (20 bytes each: bytes x?,
y?, w, h, page, then zeros -- for 8-bit images w counts 16-bit units, i.e. half the pixels),
the char table (16 bytes: u32 offset of the pixels, u32 offset of the palette, u16 0, u16
flags, u16 rect, u16 palette rect) and the bin table (8 bytes). Flags: bits 0-1 = 2: 16 bits a
pixel (big-endian words), else indexed with a palette (bit 3) of 16 colours (4 bits a pixel)
or 256; bit 4: compressed -- u32 size, u32
packed length, then runs: a signed count c, c < 0: the next unit 1 - c times, else c + 1
units as they are (units are bytes, or 16-bit pixels with a 16-bit count: SUBS4 0x06068F38 /
0x0606903C). Colours are PlayStation's: red in the low 5 bits; 0 = transparent.
"""
import struct
import sys


def unrle8(d, o):
    size, ln = struct.unpack('<II', d[o:o + 8])
    p, end, out = o + 8, o + ln, bytearray()
    while p < end and len(out) < size:
        c = struct.unpack('b', d[p:p + 1])[0]; p += 1
        if c < 0:
            out += bytes([d[p]]) * (1 - c); p += 1
        else:
            out += d[p:p + c + 1]; p += c + 1
    return bytes(out[:size])


def unrle16(d, o, limit=0):
    size, ln = struct.unpack('<II', d[o:o + 8])
    size = limit or size
    p, end, out = o + 8, o + ln, bytearray()
    while p < end and len(out) < size:
        c = struct.unpack('<h', d[p:p + 2])[0]; p += 2
        if c < 0:
            out += d[p:p + 2] * (1 - c); p += 2
        else:
            out += d[p:p + 2 * (c + 1)]; p += 2 * (c + 1)
    return bytes(out[:size])


def tables(d):
    nr, nc, nb, x = struct.unpack('<4H', d[:8])
    rects = [d[8 + i * 20:28 + i * 20] for i in range(nr)]
    co = 8 + nr * 20
    chars = [struct.unpack('<IIHHHH', d[co + i * 16:co + i * 16 + 16]) for i in range(nc)]
    bo = co + nc * 16
    bins = [struct.unpack('<II', d[bo + i * 8:bo + i * 8 + 8]) for i in range(nb)]
    global ENDS                                   # where each piece of data ends: the next one's start
    ENDS = sorted({c[0] for c in chars} | {c[1] for c in chars} | {b[0] for b in bins} | {len(d)})
    return rects, chars, bins


ENDS = []


def _room(p0):
    """Bytes from p0 to the next piece of data in the file."""
    import bisect
    i = bisect.bisect_right(ENDS, p0)
    return ENDS[i] - p0 if i < len(ENDS) else 0


def image(d, rects, ch, raw_px=False):
    """(w, h, [(r, g, b, a)]) or None. raw_px: the 16-bit pixels as they are instead."""
    p0, p1, t, fl, r, pr = ch
    if r >= len(rects) or p0 >= len(d):
        return None
    h = rects[r][3]
    if h == 0:
        return None
    try:
        if fl & 3 == 2:
            # raw: the rect's w is pixels, but a byte -- 288 is stored as 32 (LBYCHAR's backdrop):
            # take what is there up to the next piece of data when that is whole rows
            n = rects[r][2] * h * 2
            room = _room(p0)
            if room > n and room % (2 * h) == 0 and (room // (2 * h)) % 256 == rects[r][2]:
                n = room
            raw = d[p0:p0 + n]
            if fl & 0x10:
                # two packers: runs of 16-bit pixels (TOKUCHAR) or runs of bytes (SHOTCH1,
                # HISCORE ...); the loader's flags do not tell them apart -- take the one
                # that gives the declared size
                size = struct.unpack('<I', d[p0:p0 + 4])[0]
                raw = unrle16(d, p0)
                if len(raw) != size:
                    b8 = unrle8(d, p0)
                    if len(b8) == size:
                        raw = b8
                    elif size // 2 <= len(unrle16(d, p0, size * 2)) <= size // 2 + 4:
                        raw = unrle16(d, p0, size * 2)[:size // 2]   # third kind: the size counts double
                    else:
                        return None
            if not raw:
                return None
            # the rect's h is not always the picture's (LBYCHAR's group: w 88, h 44, 88 x 48
            # pixels): if the rect's w, or w + 256, divides the pixels, it is the width
            n = len(raw) // 2
            rw = rects[r][2]
            cand = [x for x in (rw, rw + 256) if x and n % x == 0]
            if cand and not (len(raw) % (2 * h) == 0 and len(raw) // (2 * h) in cand):
                h = n // cand[0]
            if len(raw) % (2 * h):
                return None
            w = len(raw) // (2 * h)
            px = struct.unpack('>%dH' % (w * h), raw)          # big-endian: already the Saturn's
        else:
            raw = unrle8(d, p0) if fl & 0x10 else d[p0:p0 + rects[r][2] * 2 * h]
            if len(raw) % h or not fl & 8 or p1 + 8 > len(d):
                return None
            # the palette is packed like the pixels; a raw one of 32 bytes right before raw
            # pixels is 16 colours
            pr_ = unrle8(d, p1) if fl & 0x10 else d[p1:p1 + (32 if p0 - p1 == 32 else 512)]
            if len(pr_) <= 32:                       # 16 colours: 4 bits a pixel, high nibble first
                pal = struct.unpack('<16H', pr_[:32].ljust(32, b'\0'))    # palettes stayed little-endian
                w = len(raw) * 2 // h
                px = [pal[n] for x in raw for n in (x >> 4, x & 15)]
            else:
                pal = struct.unpack('<256H', pr_[:512].ljust(512, b'\0'))
                w = len(raw) // h
                px = [pal[i] for i in raw]
    except (struct.error, IndexError):
        return None
    if not 0 < w <= 1024:
        return None
    if raw_px:
        return w, h, list(px)
    return w, h, [((v & 31) << 3, (v >> 5 & 31) << 3, (v >> 10 & 31) << 3, 255 if v else 0) for v in px]


if __name__ == '__main__':
    a = sys.argv
    if len(a) == 3 and a[1] == 'ls':
        d = open(a[2], 'rb').read()
        rects, chars, bins = tables(d)
        print('%d rects, %d chars, %d bins' % (len(rects), len(chars), len(bins)))
        for i, c in enumerate(chars):
            im = image(d, rects, c)
            print('char %3d flags %02x rect %3d %s' % (i, c[3], c[4], '%dx%d' % im[:2] if im else '-'))
        for i, b in enumerate(bins):
            print('bin %3d offset %x size? %d' % (i, b[0], b[1]))
    elif len(a) == 4 and a[1] == 'sheet':
        from PIL import Image
        d = open(a[2], 'rb').read()
        rects, chars, bins = tables(d)
        ims = [(i, image(d, rects, c)) for i, c in enumerate(chars)]
        ims = [(i, x) for i, x in ims if x]
        W, x, y, rowh, pos = 1400, 0, 0, 0, []
        for i, (w, h, px) in ims:
            if x + w > W:
                x, y, rowh = 0, y + rowh + 2, 0
            pos.append((x, y)); x += w + 2; rowh = max(rowh, h)
        sheet = Image.new('RGBA', (W, y + rowh + 2), (40, 40, 60, 255))
        for (i, (w, h, px)), (x, y) in zip(ims, pos):
            im = Image.new('RGBA', (w, h)); im.putdata(px); sheet.paste(im, (x, y), im)
        sheet.save(a[3])
        print('%d of %d chars drawn, sheet %dx%d' % (len(ims), len(chars), sheet.width, sheet.height))
    elif len(a) == 4 and a[1] == 'export':
        # for the Amiga player: "PNC1", u16 chars, u16 bins; per char u16 w, h, u32 offset (0:
        # none); per bin u32 offset, u32 size; then the chars as big-endian RGB565 (0 =
        # transparent) and the bins as they are (big-endian keyframe paths, docs/FINDINGS.md)
        d = open(a[2], 'rb').read()
        rects, chars, bins = tables(d)
        head = 8 + 8 * len(chars) + 8 * len(bins)
        ct, bt, body = b'', b'', bytearray()
        for c in chars:
            im = image(d, rects, c, True)
            if not im:
                ct += struct.pack('>HHI', 0, 0, 0)
                continue
            w, h, px = im
            ct += struct.pack('>HHI', w, h, head + len(body))
            o = bytearray()
            for v in px:
                q = (v & 31) << 11 | ((v >> 5 & 31) << 1 | (v >> 9 & 1)) << 5 | (v >> 10 & 31)
                o += struct.pack('>H', (q or 1) if v else 0)
            body += o
        for off, size in bins:
            bt += struct.pack('>II', head + len(body), size)
            body += d[off:off + size]
        open(a[3], 'wb').write(b'PNC1' + struct.pack('>HH', len(chars), len(bins)) + ct + bt + bytes(body))
        print('%d chars, %d bins, %d bytes' % (len(chars), len(bins), head + len(body)))
    else:
        raise SystemExit(__doc__)
