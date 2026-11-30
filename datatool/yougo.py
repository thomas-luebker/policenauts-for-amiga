#!/usr/bin/env python3
"""The glossary (YOUGO) of the original -> one file for pngame.

  yougo.py [--tbl work/d1/FONT/YOUGO.TBL] [--dat work/d1/FONT/YOUGO.DAT] [--out work/packs/YOUGO.bin]
  yougo.py --dump          (list the entries: id, categories, letter group, name, length)

Source (DISPLAY reads it: TBL at 0x0603A0EC, parsed by 0x0603A00C / 0x0603A058 / 0x0603A098):
  YOUGO.TBL, big-endian:
    +0  offset of the name lookup        +4  offset of the menu strings     +8  N entries
    +12 N x 12 bytes: id, category bits (bit k = category k+1), letter group (0-based), 0,
        name offset (from +12+N*12), YOUGO.DAT offset of the text
    lookup: count, count x (entry id, name offset from after the pairs) -- sorted by name, the
        spellings a keyword can have in the story text (0x0603A190 binary search)
    menus: string base (from the file start), then 4 lists of string offsets, each ended by -1:
        the top menu (Recent / Categories / Alphabetical), the categories, the letter groups,
        and the label of the entry window's back button.
  Strings: 0x80 c is the character c; YOUGO.DAT texts are ASCII with '\\n', 0x10 .. 0x11 around
  a cross-reference (its letters 0x80-prefixed), and the 2-byte code D0 06 (a dash).

Output YOUGO.bin (big-endian), "PNY1", u16 N, u16 L, then 4 menus (u8 count, count strings),
then N entries (u8 category bits, u8 letter group, name, text), then L lookups (u8 entry,
name). Strings end with a 0 byte; in texts a cross-reference is \\001 name \\002.
"""
import argparse
import os
import struct
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def be32(d, o):
    return struct.unpack_from(">i", d, o)[0]


def decode(d, o, text=False):
    out = bytearray()
    while o < len(d) and d[o]:
        b = d[o]
        if b == 0x80:
            out.append(d[o + 1]); o += 2
        elif b >= 0x80:
            code = d[o] << 8 | d[o + 1]
            out += b"-" if code == 0xD006 else b"?"
            if code != 0xD006:
                print(f"warning: unknown code {code:04X} at {o:#x}", file=sys.stderr)
            o += 2
        elif b == 0x10 and text:
            out.append(1); o += 1
        elif b == 0x11 and text:
            out.append(2); o += 1
        else:
            out.append(b); o += 1
    return bytes(out)


def load(tbl, dat):
    t = open(tbl, "rb").read()
    x = open(dat, "rb").read()
    look_off, menu_off, n = be32(t, 0), be32(t, 4), be32(t, 8)
    names = 12 + n * 12
    ents = []
    for i in range(n):
        e = t[12 + i * 12:24 + i * 12]
        if e[0] != i:
            print(f"warning: entry {i} has id {e[0]}", file=sys.stderr)
        ents.append((e[1], e[2], decode(t, names + be32(e, 4)), decode(x, be32(e, 8), True)))
    cnt = be32(t, look_off)
    base = look_off + 4 + cnt * 8
    look = [(be32(t, look_off + 4 + k * 8), decode(t, base + be32(t, look_off + 8 + k * 8)).replace(b"\n", b" ")) for k in range(cnt)]
    sbase = be32(t, menu_off)
    menus, o = [], menu_off + 4
    for _ in range(4):
        lst = []
        while be32(t, o) >= 0:
            lst.append(decode(t, sbase + be32(t, o))); o += 4
        o += 4
        menus.append(lst)
    return ents, look, menus


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tbl", default=os.path.join(ROOT, "work/d1/FONT/YOUGO.TBL"))
    ap.add_argument("--dat", default=os.path.join(ROOT, "work/d1/FONT/YOUGO.DAT"))
    ap.add_argument("--out", default=os.path.join(ROOT, "work/packs/YOUGO.bin"))
    ap.add_argument("--dump", action="store_true")
    a = ap.parse_args()
    ents, look, menus = load(a.tbl, a.dat)
    if a.dump:
        for k, m in enumerate(menus):
            print("menu", k, len(m), "entries")
        for i, (cat, grp, name, text) in enumerate(ents):
            print(f"{i:3d} cat {cat:02X} grp {grp} links {text.count(1)} len {len(text)} {name.decode('latin-1')}")
        print(len(look), "lookup names")
        return
    out = bytearray(b"PNY1" + struct.pack(">HH", len(ents), len(look)))
    for m in menus:
        out.append(len(m))
        for s in m:
            out += s + b"\0"
    for cat, grp, name, text in ents:
        out += bytes([cat, grp]) + name + b"\0" + text + b"\0"
    for i, name in look:
        out += bytes([i]) + name + b"\0"
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    open(a.out, "wb").write(out)
    print(f"{a.out}: {len(ents)} entries, {len(look)} lookup names, menus {[len(m) for m in menus]}, {len(out)} bytes")


if __name__ == "__main__":
    main()
