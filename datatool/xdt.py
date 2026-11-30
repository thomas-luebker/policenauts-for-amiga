#!/usr/bin/env python3
"""Look into Policenauts (Saturn) scene files, data/S%04X.XDT (DATA.DPK). Work in progress.

  xdt.py pics FILE OUTDIR          every type-3 picture in a file (XDT or PAK) -> PNG
  xdt.py areas FILE.XDT            the clickable areas (object id, box, polygon)
  xdt.py cells FILE.XDT OUTDIR     (old experiment)

Layout (docs/FINDINGS.md): u32 offset of the chunk table; header; table of (u32 offset | 0x80000000
on the last entry, u32 size); a chunk starts with its own table of (u16 type | 0x8000 on the last,
u16 param, u32 offset from the chunk start).

Cells (DISPLAY.BIN 0x0603FCAC): +4 u32 flags (low 3 bits = 3: 4 bits a pixel), height in the flags
(mask below), +8 width - 1 (& 0x3FF), +0x0C 16 colours (u16, Saturn BGR555, bit 15 set), pixels from
+0x4C: raw (w*h/2 bytes) or, with flag 0x80000000, compressed (0x0604A0A4):
  a row: head byte, ops: op = byte, n = (op & 0x3F) + 1
     11xxxxxx: next byte, its high nibble n times      01xxxxxx: n nibbles follow (packed)
     10xxxxxx: n transparent                           00: end of row
  next row = row start + (head + 2) * 4
"""
import os
import struct
import sys

from PIL import Image


def chunks(b):
    h = struct.unpack('>I', b[:4])[0]
    out = []
    if h == 0xFFFFFFFF or h >= len(b):
        return out
    o = h
    while o + 8 <= len(b) and len(out) < 400:
        off, sz = struct.unpack('>II', b[o:o + 8])
        out.append((off & 0x7FFFFFFF, sz))
        o += 8
        if off & 0x80000000:
            break
    return out


def subentries(c):
    out = []
    o = 0
    while o + 8 <= len(c) and len(out) < 256:
        t, p, off = struct.unpack('>HHI', c[o:o + 8])
        out.append((t & 0x7FFF, p, off))
        o += 8
        if t & 0x8000:
            break
    return out


def colour(v):
    r, g, b = v & 31, (v >> 5) & 31, (v >> 10) & 31
    return (r << 3 | r >> 2, g << 3 | g >> 2, b << 3 | b >> 2, 255)


def decode_rows(data, w, h):
    """Rows of a type-3 picture (DISPLAY 0x0604A0A4, verified against it with tools/sh2.py): a row
    is a head byte (next row = row start + (head + 2) * 4) and then a NIBBLE stream of operations:
    op = 2 nibbles, n = (op & 0x3F) + 1:  11 = the next nibble n times, 01 = n nibbles follow,
    10 = n pixels of colour 0, 00 = the rest of the row is colour 0. (The PS1 version's format.)"""
    px = []
    pos = 0
    for y in range(h):
        if pos >= len(data):
            px += [0] * (w * (h - y))
            break
        head = data[pos]
        q = (pos + 1) * 2                    # nibble index
        row = []

        def nib(i):
            b = data[i >> 1] if (i >> 1) < len(data) else 0
            return b >> 4 if i % 2 == 0 else b & 15
        while len(row) < w:
            op = nib(q) << 4 | nib(q + 1)
            q += 2
            n = (op & 0x3F) + 1
            kind = op & 0xC0
            if kind == 0xC0:
                row += [nib(q)] * n
                q += 1
            elif kind == 0x40:
                row += [nib(q + k) for k in range(n)]
                q += n
            elif kind == 0x80:
                row += [0] * n
            else:
                break
        px += row[:w] + [0] * max(0, w - len(row))
        pos += (head + 2) * 4
    return px


def cell(c, at):
    """(w, h, rgba pixels) of a cell at offset `at` of chunk c, or None."""
    if at + 0x4C > len(c):
        return None
    flags, wfield = struct.unpack('>II', c[at + 4:at + 12])
    if flags & 7 != 3:
        return None
    w = (wfield & 0x3FF) + 1
    h = ((flags >> 16) & 0x3FF) + 1            # guess: height in the high half of the flags
    if not (2 <= w <= 640 and 2 <= h <= 480):
        return None
    pal = [colour(v) for v in struct.unpack('>16H', c[at + 0x0C:at + 0x2C])]
    data = c[at + 0x4C:]
    if flags & 0x80000000:
        idx = decode_rows(data, w, h)
    else:
        raw = data[:w * h // 2]
        idx = [n for b in raw for n in (b >> 4, b & 15)]
    return w, h, [(0, 0, 0, 0) if i is None else pal[i] for i in idx[:w * h]]


# ---- picture headers anywhere in a file (DISPLAY 0x060480DC: +0 flags, +4 width-1, +8 palette,
#      +0x48 pixels); a compressed candidate is kept only if its row framing stays inside the file
def pics(b):
    out=[]
    for at in range(0,len(b)-0x50,2):
        fl,wf=struct.unpack('>II',b[at:at+8])
        t=fl&7
        if t not in (3,6) or fl&0x38 or (fl>>16)&0x7fff: continue
        w=(wf&0x3ff)+1; h=((fl>>6)&0x3ff)+1
        if not (8<=w<=512 and 8<=h<=480): continue
        if fl>>31:   # compressed: row framing must stay inside the file and end near the next data
            pos=at+0x48; okk=True
            for y in range(h):
                if pos>=len(b): okk=False; break
                head=b[pos]
                if t==6: head=b[pos]<<8|b[pos+1]; pos+=head*4+8
                else: pos+=(head+2)*4
            if not okk or pos>len(b)+4: continue
            size=pos-at
        else:
            size=0x48+(w*h//2 if t==3 else w*h*2)
            if at+size>len(b): continue
        out.append((at,t,w,h,size,fl>>31))
    # drop candidates inside an accepted picture
    res=[]; end=-1
    for p in out:
        if p[0]>=end: res.append(p); end=p[0]+p[4]
    return res


def areas(b):
    """Clickable areas (DISPLAY's hit test 0x0603CBD4): +0 u16 object id, +4 bounding box x0, y0,
    x1, y1 (s16), +0x0F point count, +0x10 the polygon's (x, y) points; a hit is the even-odd
    rule. Found by layout: box inside the scene, points inside the box and touching its edges.
    Returns [(offset, id, (x0, y0, x1, y1), points)]."""
    out = []
    for o in range(0, len(b) - 0x30, 2):
        x0, y0, x1, y1 = struct.unpack('>hhhh', b[o + 4:o + 12])
        if not (0 <= x0 < x1 <= 400 and 0 <= y0 < y1 <= 300):
            continue
        n = b[o + 0x0F]
        if not 3 <= n <= 32 or o + 0x10 + 4 * n > len(b):
            continue
        pts = [struct.unpack('>hh', b[o + 0x10 + 4 * k:o + 0x14 + 4 * k]) for k in range(n)]
        if all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in pts) and \
                min(x for x, _ in pts) == x0 and max(y for _, y in pts) == y1:
            out.append((o, struct.unpack('>H', b[o:o + 2])[0], (x0, y0, x1, y1), pts))
    return out


def render(b, at):
    """A type-3 picture at offset `at` as an RGB image (type 6: run tools/sh2.py on 0x06047BB0)."""
    fl, wf = struct.unpack('>II', b[at:at + 8])
    w, h = (wf & 0x3FF) + 1, ((fl >> 6) & 0x3FF) + 1
    pal = [colour(v)[:3] for v in struct.unpack('>16H', b[at + 8:at + 0x28])]
    data = b[at + 0x48:]
    idx = decode_rows(data, w, h) if fl >> 31 else [n for x in data[:w * h // 2] for n in (x >> 4, x & 15)]
    im = Image.new('RGB', (w, h))
    im.putdata([pal[i] for i in idx[:w * h]])
    return im


def main(argv):
    if len(argv) >= 3 and argv[1] == 'areas':
        for o, idn, box, pts in areas(open(argv[2], 'rb').read()):
            print(f'{o:#07x} id {idn:4} box {box} points {len(pts)}')
        return
    if len(argv) >= 4 and argv[1] == 'pics':
        b = open(argv[2], 'rb').read()
        os.makedirs(argv[3], exist_ok=True)
        n = 0
        for at, t, w, h, size, comp in pics(b):
            if t == 3:
                render(b, at).save(os.path.join(argv[3], f'{at:06x}_{w}x{h}.png'))
                n += 1
        print(f'{n} type-3 pictures written')
        return
    if len(argv) < 4 or argv[1] != 'cells':
        raise SystemExit(__doc__)
    b = open(argv[2], 'rb').read()
    os.makedirs(argv[3], exist_ok=True)
    found = []
    for ci, (a, s) in enumerate(chunks(b)):
        c = b[a:a + s]
        for si, (t, p, off) in enumerate(subentries(c)):
            try:
                r = cell(c, off)
            except (IndexError, struct.error):
                r = None
            if r:
                w, h, px = r
                im = Image.new('RGBA', (w, h))
                im.putdata(px)
                name = f'c{ci:02d}_{si:02d}_t{t:02x}_{w}x{h}.png'
                im.save(os.path.join(argv[3], name))
                found.append((name, im))
    print(f'{len(found)} cells')
    if found:
        sw = 6
        tw, th = 144, 108
        sheet = Image.new('RGBA', (sw * tw, ((len(found) + sw - 1) // sw) * th), (40, 40, 40, 255))
        for i, (n, im) in enumerate(found):
            t = im.copy(); t.thumbnail((tw - 4, th - 4))
            sheet.paste(t, ((i % sw) * tw + 2, (i // sw) * th + 2), t)
        sheet.save(os.path.join(argv[3], 'sheet.png'))


if __name__ == '__main__':
    main(sys.argv)
