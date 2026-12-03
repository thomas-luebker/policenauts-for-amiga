#!/usr/bin/env python3
"""Talking mouths of the scene cells (Policenauts, Saturn) -> Scenes/Snnnn.pnm for pngame.

  mouth.py convert DATADIR OUTDIR     every scene with talking cells -> OUTDIR/S%04X.pnm
  mouth.py eyes DATADIR OUTDIR        their eyes (the blink) -> OUTDIR/S%04X.pne, same layout
  mouth.py ls FILE.XDT                list a scene's mouths

What the original does (read in BOOT.BIN and DISPLAY.BIN):
* A cell whose record has flag 0x0100 (u16 at +4) can talk. Its chunk starts with an entry of
  "type 0" that is really two u32 offsets into the chunk: +0 the MOUTH, +4 the EYES (0 = none).
  DISPLAY 0x0603CABC (obj, shape, slot) takes slot 0 for the mouth (service 0 fn 0x0D, called at
  0x06034F9x) and slot 1 for the eyes (the blink runner 0x0603F0D0). Both point at: s16 x, s16 y
  (scene coordinates, absolute -- the sprite is placed there unless an object flag says not to),
  u16 w, u16 h, u32 n (3 in every one), then n frames of w*h raw 15-bit pixels (red in the high
  bits, 0 = transparent); shape s shows frame s - 1, shape 0 hides it (the cell's own picture).
  (Until 2026-11-28 this tool read the +4 offset, i.e. the eyes, as the mouth.)
* Checked over all 216 mouths of disc 1: the edge pixels of the closed frame equal the scene
  picture beneath at (x, y) in every one, so position and colour order are right. 10 talking
  cells have no mouth (offset 0); their eyes still blink in the original.
* The cell record's own x, y, w, h (+0x0C) are NOT the face's box, so "inside the cell" is no test.

.pnm: "PNM1", u16 count, then per mouth u16 id2, u16 cell, s16 x, s16 y, u16 w, u16 h, u16 n,
n * w * h big-endian RGB565 pixels (0 = transparent).
"""
import glob
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scene
import xdt


def mouths(b, slot=0):
    """[(id2, cell, x, y, w, h, [frame pixels as BGR555 lists])] of a scene file's talking cells.
    slot 0: the mouths; slot 1: the eyes (the blink)."""
    out = []
    b = scene.embedded(b)
    if b[:4] == b'\xff\xff\xff\xff' or len(b) < 0x20:
        return out
    ch = xdt.chunks(b)
    tbl, first = struct.unpack('>I', b[:4])[0], struct.unpack('>I', b[0x18:0x1C])[0]
    o = 0x1C
    seen = set()
    while o + 0x18 <= first <= len(b):
        idn, id2, fl = struct.unpack('>HHI', b[o:o + 8])
        ptr = struct.unpack('>I', b[o + 20:o + 24])[0]
        o += 0x18
        if not first <= ptr < tbl:
            continue
        for cid, cfl, cx, cy, cw, chh, k in scene._cell_list(b, ptr, min(tbl, len(b))):
            if not cfl & 0x100 or k >= len(ch) or (id2, cid) in seen:
                continue
            a, s = ch[k]
            if s < 8:
                continue
            off = struct.unpack('>I', b[a + 4 * slot:a + 4 * slot + 4])[0]   # +0 mouth (slot 0); +4 = eyes (slot 1)
            if not 8 <= off <= s - 12:
                continue
            x, y, w, h, n = struct.unpack('>hhhhI', b[a + off:a + off + 12])
            if not (0 < w <= 320 and 0 < h <= 224 and 0 < n < 16 and off + 12 + n * w * h * 2 <= s):
                continue
            frames = []
            for f in range(n):
                q = a + off + 12 + f * w * h * 2
                px = struct.unpack(f'>{w * h}H', b[q:q + w * h * 2])
                # raw 15 bits, red high: -> the converter's BGR555 (red low); keep 0 transparent
                frames.append([((v >> 10 & 31) | (v & 0x3E0) | (v & 31) << 10) if v & 0x7FFF else 0 for v in px])
            out.append((id2, cid, x, y, w, h, frames))
            seen.add((id2, cid))
    return out


def rgb565(px):
    o = bytearray()
    for v in px:
        if not v:
            o += b'\0\0'
            continue
        r, g, bl = v & 31, v >> 5 & 31, v >> 10 & 31
        c = r << 11 | (g << 1 | g >> 4) << 5 | bl
        o += struct.pack('>H', c or 0x0020)      # black stays visible (0 is transparent)
    return bytes(o)


def main(argv):
    if len(argv) >= 3 and argv[1] == 'ls':
        for id2, cid, x, y, w, h, fr in mouths(open(argv[2], 'rb').read()):
            print(f'object {id2} cell {cid}: {len(fr)} frames {w}x{h} at {x},{y}')
        return
    if len(argv) < 4 or argv[1] not in ('convert', 'eyes'):
        raise SystemExit(__doc__)
    slot, ext, what = (1, '.pne', 'eyes') if argv[1] == 'eyes' else (0, '.pnm', 'mouths')
    os.makedirs(argv[3], exist_ok=True)
    files = total = 0
    for f in sorted(glob.glob(os.path.join(argv[2], 'S*.XDT'))):
        name = os.path.basename(f)[:-4]
        ms = mouths(open(f, 'rb').read(), slot)
        if not ms:
            continue
        o = bytearray(b'PNM1' + struct.pack('>H', len(ms)))
        for id2, cid, x, y, w, h, fr in ms:
            o += struct.pack('>HHhhHHH', id2, cid, x, y, w, h, len(fr))
            for px in fr:
                o += rgb565(px)
        open(os.path.join(argv[3], name + ext), 'wb').write(o)
        files += 1
        total += len(ms)
        print(name, len(ms), what, flush=True)
    print(files, 'files,', total, what)


if __name__ == '__main__':
    main(sys.argv)
