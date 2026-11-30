#!/usr/bin/env python3
"""The shooting-mode art of DISPLAY (PAK/SHOTSS.DAT, .CPK, .MON) as a pack for the Amiga player.

  shotss.py PAKDIR OUTDIR      -> OUTDIR/SHOTSS.pnk (from SHOTSS.CPK)

DISPLAY's 055 init_shooting(flags) loads SHOTSS.CPK when flags bit 0 is set (SHOTSS.MON with bit
3 too, SHOTSS.DAT without bit 0; 0x060469B8) and takes its first twelve pictures (0x060456C4).
The two story scenes on disc 1 (GAME17:01C1, 17:1025) call 055(3) and 055(1): SHOTSS.CPK.
What the entries are (DISPLAY 0x06046760, 0x06046D9C, 0x06045B30, 0x06046350):
   0 the sight (8x8), drawn at the cursor - 3     1 a round of the magazine (8x24), ten in a row
   2 the LIFE gauge (248x16)                      3 the piece that covers the lost life (16x16)
   4-8 the impact of a shot (24x24)               9, 10 the muzzle flash (56x64)
  11 the enemy's shot (64x64), scaled as it comes
The file format is tools/pak.py's "PNK1" (pictures as RGB565, 0 transparent); pak.py's own
export skips packs without scripts, which this one is.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pak  # noqa: E402


KEEP = 12                                   # what 0x060456C4 loads; the rest (a hand with a gun) is not used here


def first(pnk, n):
    """the same PNK1 with only its first n entries"""
    cnt = struct.unpack('>H', pnk[4:6])[0]
    offs = [struct.unpack('>I', pnk[6 + 4 * i:10 + 4 * i])[0] for i in range(cnt)] + [len(pnk)]
    n = min(n, cnt)
    head = 6 + 4 * n
    body = pnk[offs[0]:offs[n]]
    return b'PNK1' + struct.pack('>H', n) + b''.join(struct.pack('>I', head + o - offs[0]) for o in offs[:n]) + body


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 1
    b = open(os.path.join(argv[1], 'SHOTSS.CPK'), 'rb').read()
    out, np_, ns = pak.export(b)
    out = first(out, KEEP)
    np_ = min(np_, KEEP)
    os.makedirs(argv[2], exist_ok=True)
    open(os.path.join(argv[2], 'SHOTSS.pnk'), 'wb').write(out)
    print('SHOTSS.pnk: %d pictures, %d bytes' % (np_, len(out)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
