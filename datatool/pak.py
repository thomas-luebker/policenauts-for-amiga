#!/usr/bin/env python3
"""Effect packs of Policenauts (Saturn): PAK/*.PAK, and the pack in front of scene files that
start with 0xFFFFFFFF. docs/FINDINGS.md.

  pak.py ls FILE.PAK              entries: pictures (type, size) and scripts (disassembled)
  pak.py survey DIR               every *.PAK in a directory, one line each
  pak.py png FILE.PAK N OUT.png   one picture
  pak.py export PAKDIR DATADIR OUTDIR   packs for the Amiga player (*.pnk)

A pack: u32 count, count u32 offsets from the end of that table; an entry is a picture or a
script. The scripts' "show n" names another entry of the same pack.

Picture (DISPLAY 0x060480DC): +0 u32 flags (bits 0-2 type: 3 = 16 colours, 6 = 15 bits; bits
6-15 height - 1; bit 31 compressed), +4 u32 (low 10 bits width - 1), +8 16 colours (type 3),
+0x48 pixels. Type 3 compressed: tools/xdt.py decode_rows. Type 6 compressed: the game's own
routine 0x06047BB0, run from PROG/DISPLAY.BIN in tools/sh2.py (not written out yet).

Script (DISPLAY 0x06044B64), bytes; s16 = 16 bits big-endian at any offset:
  00 00        end                      00 nn (nn != 0)  go round again from the loop point
  01 n         show entry n (signed byte; negative: hide)
  02 w         wait w frames (s16; with bit 15 set a second s16 r follows: w +- r/2 at random)
  03 a b c     a brightness effect (three bytes)
  04 r g b     fill the whole picture with a colour (three bytes)
  05 x y       put the object at x, y (s16)
  06 dx dy n   move it by dx, dy over n frames (s16; n = 0: at once)
  07 n         shake it for n frames (s16)
  08 a b       (two s16, not used)      09 f   flip bits (byte)      0A n   play effect n (byte)
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import xdt

DISPLAY = os.environ.get('PN_DISPLAY') or os.path.join(HERE, '..', 'work', 'd1', 'PROG', 'DISPLAY.BIN')   # the game's program: its own unpacker runs in sh2.py
_disp = None


def entries(b):
    n = struct.unpack('>I', b[:4])[0]
    if not 0 < n < 512 or 4 + 4 * n > len(b):
        return []
    offs = struct.unpack('>%dI' % n, b[4:4 + 4 * n])
    base = 4 + 4 * n
    out = []
    for i, o in enumerate(offs):
        nxt = min([x for x in offs if x > o] + [len(b) - base])
        if base + o > len(b):
            return []
        out.append(b[base + o:base + nxt])
    return out


def picture(e):
    """(type, w, h, compressed) if the entry looks like a picture, else None."""
    if len(e) < 0x4C:
        return None
    fl, wf = struct.unpack('>II', e[:8])
    t = fl & 7
    if t not in (3, 6) or (fl >> 16) & 0x6FFF:
        return None
    w, h = (wf & 0x3FF) + 1, ((fl >> 6) & 0x3FF) + 1
    if not (1 <= w <= 640 and 1 <= h <= 480):
        return None
    if not fl >> 31 and len(e) < 0x48 + (w * h // 2 if t == 3 else w * h * 2):
        return None
    return t, w, h, fl >> 31


def decode(e):
    """Pixels of a picture entry, Saturn order (0 = transparent), or None."""
    global _disp
    p = picture(e)
    if not p:
        return None
    t, w, h, comp = p
    if t == 3:
        pal = struct.unpack('>16H', e[8:0x28])
        idx = xdt.decode_rows(e[0x48:], w, h) if comp else [n for x in e[0x48:0x48 + w * h // 2] for n in (x >> 4, x & 15)]
        return [pal[i] if i else 0 for i in idx[:w * h]]
    if not comp:
        return list(struct.unpack('>%dH' % (w * h), e[0x48:0x48 + w * h * 2]))
    from sh2 import SH2
    if _disp is None:
        _disp = open(DISPLAY, 'rb').read()
    cpu = SH2()
    cpu.map(0x06034540, _disp)
    # the kernel's arithmetic-shift ladder (libgcc's __ashiftrt_r4_n): entering at
    # 0x0602210C shifts r4 right by 12, every 2 bytes further by one less; then rts
    cpu.map(0x060220E4, bytes.fromhex('4421') * 32 + bytes.fromhex('000b0009'))
    cpu.map(0x06400000, e[0x48:] + bytes(4096))
    cpu.map(0x06200000, bytes(w * h * 2 + 4096))
    try:
        cpu.call(0x06047BB0, r4=0x06200000, r5=0x06400000, r6=w, r7=h, maxsteps=200_000_000)
    except Exception:
        return None
    raw = cpu.read(0x06200000, w * h * 2)
    return list(struct.unpack('>%dH' % (w * h), raw))


def script(e):
    """[(offset, text)] or None if the bytes are no script."""
    out, p, n = [], 0, len(e)

    def s16(o):
        return struct.unpack('>h', e[o:o + 2])[0]
    while p < n:
        op, at = e[p], p
        p += 1
        try:
            if op == 0:
                v = e[p]; p += 1
                out.append((at, 'end' if v == 0 else 'loop'))
                if v == 0 or n - p < 4:              # (a loop may be followed by padding)
                    return out
            elif op == 1:
                v = struct.unpack('b', e[p:p + 1])[0]; p += 1
                out.append((at, 'show %d' % v if v >= 0 else 'hide'))
            elif op == 2:
                v = s16(p) & 0xFFFF; p += 2
                if v & 0x8000:
                    r = s16(p); p += 2
                    out.append((at, 'wait %d +- %d/2' % (v & 0x7FFF, r)))
                else:
                    out.append((at, 'wait %d' % v))
            elif op in (3, 4):
                out.append((at, '%s %d %d %d' % ('bright' if op == 3 else 'fill', e[p], e[p + 1], e[p + 2]))); p += 3
            elif op == 5:
                out.append((at, 'at %d,%d' % (s16(p), s16(p + 2)))); p += 4
            elif op == 6:
                out.append((at, 'move %d,%d over %d' % (s16(p), s16(p + 2), s16(p + 4)))); p += 6
            elif op == 7:
                out.append((at, 'shake %d' % s16(p))); p += 2
            elif op == 8:
                out.append((at, 'op8 %d %d' % (s16(p), s16(p + 2)))); p += 4
            elif op == 9:
                out.append((at, 'flip %d' % e[p])); p += 1
            elif op == 10:
                out.append((at, 'sound %d' % e[p])); p += 1
            else:
                return None
        except (IndexError, struct.error):
            return None
    return None


def describe(b):
    pics = scr = other = 0
    for e in entries(b):
        if picture(e):
            pics += 1
        elif script(e) is not None:
            scr += 1
        else:
            other += 1
    return pics, scr, other


def rgb565(px):
    o = bytearray()
    for v in px:
        r, g, bl = v & 31, v >> 5 & 31, v >> 10 & 31
        o += struct.pack('>H', (r << 11 | (g << 1 | g >> 4) << 5 | bl) if v else 0)
    return bytes(o)


def export(b):
    """A pack for the Amiga player: "PNK1", u16 count, count u32 offsets from the file start,
    then per entry u8 kind (0 nothing we know, 1 script, 2 picture), u8 0, and for a script u16
    length + its bytes as they are; for a picture u16 width, u16 height, RGB565 pixels
    (0 = transparent; a real black is 0x0001). Returns (bytes, pictures, scripts)."""
    es = entries(b)
    body, offs, np_, ns = bytearray(), [], 0, 0
    head = 6 + 4 * len(es)
    for e in es:
        offs.append(head + len(body))
        px = decode(e) if picture(e) else None
        if px is not None:
            t, w, h, c = picture(e)
            data = bytearray(rgb565(px))
            body += struct.pack('>BBHH', 2, 0, w, h) + data
            np_ += 1
        elif script(e) is not None:
            body += struct.pack('>BBH', 1, 0, len(e)) + e + (b'\0' if len(e) & 1 else b'')
            ns += 1
        else:
            body += struct.pack('>BBH', 0, 0, 0)
    return b'PNK1' + struct.pack('>H', len(es)) + b''.join(struct.pack('>I', o) for o in offs) + bytes(body), np_, ns


if __name__ == '__main__':
    a = sys.argv
    if len(a) == 3 and a[1] == 'ls':
        for i, e in enumerate(entries(open(a[2], 'rb').read())):
            p = picture(e)
            s = None if p else script(e)
            if p:
                print('%3d picture type %d %dx%d%s (%d bytes)' % (i, p[0], p[1], p[2], ' compressed' if p[3] else '', len(e)))
            elif s is not None:
                print('%3d script: %s' % (i, '; '.join(t for _, t in s)))
            else:
                print('%3d ? %d bytes: %s' % (i, len(e), e[:16].hex(' ')))
    elif len(a) == 3 and a[1] == 'survey':
        tot = [0, 0, 0]
        for f in sorted(os.listdir(a[2])):
            if f.upper().endswith('.PAK'):
                d = describe(open(os.path.join(a[2], f), 'rb').read())
                tot = [x + y for x, y in zip(tot, d)]
                print('%-14s pictures %3d scripts %3d other %3d' % (f, *d))
        print('total: pictures %d, scripts %d, other %d' % tuple(tot))
    elif len(a) == 5 and a[1] == 'export':
        # export PAKDIR DATADIR OUTDIR: every *.PAK, and the pack in front of each scene file
        os.makedirs(a[4], exist_ok=True)
        tot = n = 0
        for f in sorted(os.listdir(a[2])):
            if not f.upper().endswith('.PAK'):
                continue
            b = open(os.path.join(a[2], f), 'rb').read()
            pics, scr, other = describe(b)
            if not scr:                          # art for the action programs: nothing to run
                continue
            out, np_, ns = export(b)
            open(os.path.join(a[4], f[:-4].upper() + '.pnk'), 'wb').write(out)
            tot += len(out); n += 1
        for f in sorted(os.listdir(a[3])):
            if not (f.startswith('S') and f.endswith('.XDT')):
                continue
            b = open(os.path.join(a[3], f), 'rb').read()
            if b[:4] != b'\xff\xff\xff\xff':
                continue
            front = b[8:8 + struct.unpack('>I', b[4:8])[0]]
            if describe(front)[1]:
                out, np_, ns = export(front)
                open(os.path.join(a[4], f[:-4] + '.pnk'), 'wb').write(out)
                tot += len(out); n += 1
        print('%d packs, %.1f MB' % (n, tot / 1e6))
    elif len(a) == 5 and a[1] == 'png':
        from PIL import Image
        e = entries(open(a[2], 'rb').read())[int(a[3])]
        t, w, h, c = picture(e)
        px = decode(e)
        im = Image.new('RGB', (w, h))
        im.putdata([((v & 31) << 3, (v >> 5 & 31) << 3, (v >> 10 & 31) << 3) for v in px])
        im.save(a[4])
    else:
        raise SystemExit(__doc__)
