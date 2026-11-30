#!/usr/bin/env python3
"""The bomb game's art and Ed's recorded hands for the Amiga player (SUBS2 "bm", docs/SUBS2-bomb.md).

  bmpac.py SHOTPAC_DIR OUT.pnc

Writes a "PNC1" file like `pac.py export` (tools/pac.py) from SHOTPAC/BOMBCHAR.PAC, with two
differences:
- Chars c1, c31, c75, c77, c78, c79, c100, c101, c127 are packed with 16-bit runs whose size
  word counts double (pac.py's "third kind"), but their byte-run decode happens to reach that
  doubled size too, so pac.py takes the byte runs and gets twice the pixels in a wrong shape
  (c1 as 32x2592). Here: when the 16-bit decode, cut at the doubled size, gives the rect's
  w (or w + 256) x h pixels, that is the picture (c1 288x144, c31 48x56, c75 104x80 ...).
- The bins are the trace files BMTRACE1/2/3.DAT (bin 0, 1, 2), as they are (big-endian).
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pac  # noqa: E402


def fixed(d, rects, ch):
    p0, p1, t, fl, r, pr = ch
    if fl & 3 != 2 or not fl & 0x10:
        return None
    size = struct.unpack('<I', d[p0:p0 + 4])[0]
    rw, rh = rects[r][2], rects[r][3]
    raw = pac.unrle16(d, p0, size * 2)
    for w in (rw, rw + 256):
        if w and rh and len(raw) >= w * rh * 2 and len(raw) <= w * rh * 2 + 8 and size == w * rh * 4:
            raw = raw[:w * rh * 2]
            return w, rh, list(struct.unpack('>%dH' % (w * rh), raw))
    return None


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    src, out = sys.argv[1], sys.argv[2]
    d = open(os.path.join(src, 'BOMBCHAR.PAC'), 'rb').read()
    rects, chars, _ = pac.tables(d)
    traces = [open(os.path.join(src, 'BMTRACE%d.DAT' % k), 'rb').read() for k in (1, 2, 3)]
    head = 8 + 8 * len(chars) + 8 * len(traces)
    ct, bt, body = b'', b'', bytearray()
    nfix = 0
    for c in chars:
        im = fixed(d, rects, c)
        if im:
            nfix += 1
        else:
            im = pac.image(d, rects, c, True)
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
    for t in traces:
        bt += struct.pack('>II', head + len(body), len(t))
        body += t
    open(out, 'wb').write(b'PNC1' + struct.pack('>HH', len(chars), len(traces)) + ct + bt + bytes(body))
    print('%d chars (%d re-shaped), %d traces, %d bytes' % (len(chars), nfix, len(traces), head + len(body)))


if __name__ == '__main__':
    main()
