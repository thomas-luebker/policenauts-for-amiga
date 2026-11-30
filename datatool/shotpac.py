#!/usr/bin/env python3
"""The shooting trainer's packs (SHOTPAC/SHOTCH*.PAC, HISCORE.PAC) for the Amiga player.

  shotpac.py export SHOTPACDIR OUTDIR   every trainer pack -> OUTDIR/NAME.pnc; STTRACEn.DAT and the
                                        program SUBS1S.BIN (from SHOTPACDIR/../PROG) copied as they are
  shotpac.py sheet FILE.pnc OUT.png     the chars of an exported pack on one sheet (for checking)

Same PNC1 format as `pac.py export`. One difference in the decoding: SHOTCH1/1E store some
raw 16-bit compressed chars (the side strips, the backdrops, the gauge, the digits) with a
size field that counts double (13824 for 24x144) over the same packed data SHOTCH2 has with the
right size. pac.py then takes the byte packer, whose output happens to have that doubled
length -- the garbled pictures. Here the 16-bit packer wins whenever it gives half the
declared size (+ up to 4 bytes of padding), which is checked before the byte packer.
"""
import os
import shutil
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pac  # noqa: E402

PACKS = ['SHOTCH0', 'SHOTCH1', 'SHOTCH1E', 'SHOTCH2', 'SHOTCH2E', 'SHOTCH2D', 'SHOTCH2M', 'SHOTCH2R',
         'SHOTCH3', 'SHOTCH3E', 'SHOTCH4', 'HISCORE']


def image(d, rects, ch):
    p0, p1, t, fl, r, pr = ch
    if fl & 3 == 2 and fl & 0x10 and r < len(rects) and p0 < len(d):
        size = struct.unpack('<I', d[p0:p0 + 4])[0]
        u16 = pac.unrle16(d, p0)
        if len(u16) != size and size // 2 <= len(u16) <= size // 2 + 4:
            raw = u16[:size // 2]
            h = rects[r][3]
            if h and len(raw) % (2 * h) == 0:
                w = len(raw) // (2 * h)
                return w, h, list(struct.unpack('>%dH' % (w * h), raw))
    return pac.image(d, rects, ch, True)


def export(src, dst):
    d = open(src, 'rb').read()
    rects, chars, bins = pac.tables(d)
    head = 8 + 8 * len(chars) + 8 * len(bins)
    ct, bt, body = b'', b'', bytearray()
    for c in chars:
        im = image(d, rects, c)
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
    open(dst, 'wb').write(b'PNC1' + struct.pack('>HH', len(chars), len(bins)) + ct + bt + bytes(body))
    return len(chars), head + len(body)


def sheet(pnc, out):
    from PIL import Image, ImageDraw
    d = open(pnc, 'rb').read()
    nch = struct.unpack('>H', d[4:6])[0]
    ims = []
    for i in range(nch):
        w, h, off = struct.unpack('>HHI', d[8 + 8 * i:16 + 8 * i])
        if not off:
            continue
        im = Image.new('RGBA', (w, h))
        px = struct.unpack('>%dH' % (w * h), d[off:off + w * h * 2])
        im.putdata([((v >> 11) << 3, (v >> 5 & 63) << 2, (v & 31) << 3, 255 if v else 0) for v in px])
        ims.append((i, im))
    W, x, y, rowh, pos = 1400, 0, 0, 0, []
    for i, im in ims:
        if x + im.width + 4 > W:
            x, y, rowh = 0, y + rowh + 12, 0
        pos.append((x, y)); x += max(im.width, 18) + 4; rowh = max(rowh, im.height)
    s = Image.new('RGBA', (W, y + rowh + 12), (40, 40, 60, 255))
    dr = ImageDraw.Draw(s)
    for (i, im), (x, y) in zip(ims, pos):
        s.paste(im, (x, y + 10), im)
        dr.text((x, y), str(i), fill=(255, 255, 0, 255))
    s.save(out)


if __name__ == '__main__':
    a = sys.argv
    if len(a) == 4 and a[1] == 'export':
        os.makedirs(a[3], exist_ok=True)
        for n in PACKS:
            src = os.path.join(a[2], n + '.PAC')
            if os.path.exists(src):
                print(n, '%d chars, %d bytes' % export(src, os.path.join(a[3], n + '.pnc')))
        for n in ('STTRACE1.DAT', 'STTRACE2.DAT', 'STTRACE3.DAT', os.path.join('..', 'PROG', 'SUBS1S.BIN')):
            if os.path.exists(os.path.join(a[2], n)):
                shutil.copy(os.path.join(a[2], n), os.path.join(a[3], os.path.basename(n)))
    elif len(a) == 4 and a[1] == 'sheet':
        sheet(a[2], a[3])
    else:
        raise SystemExit(__doc__)
