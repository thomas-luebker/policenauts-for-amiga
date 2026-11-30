#!/usr/bin/env python3
"""Scene files (data/S%04X.XDT) -> pictures the Amiga player loads.

  scene.py scan DATADIR                 list every 288x144 chain picture in every scene file
  scene.py convert DATADIR OUTDIR       write them as S%04X_k.pnp (+ .png for looking at)

A .pnp picture: "PNP2", u16 width, u16 height, s16 x, s16 y (its place in the 288x144 scene
area), then width*height big-endian RGB565 pixels.
A .are file (clickable areas of a scene): "PNR2", u16 count, then per area u16 object id,
u16 second id (a menu label is "#object > #second"), u16 cell the area belongs to (0: any),
u16 flags (bit 0: that is the object's first cell; bit 9: an area of a close-up window, an object
with flag 0x10 -- its second id is what the window's menu names, "#second"), u16 n, n points (s16 x, s16 y) in picture coordinates; a hit is the even-odd rule.
A .ovl file (what objects show over the background): "PNO4", u16 count, then per cell u16 id
(the area's id), u16 id2 (what the scripts' open/close calls name), u16 flags (bit 0: not shown
until the script opens it; 0x8000: the object's first cell; 0x4000: an animation that loops),
u16 cell id (the open call's second argument), s16 x, y, u16 w, h, u16 frames, then per frame u16 duration and w*h RGB565 pixels
(0 = transparent). An animated cell has several frames; the others one, duration 0.

Where the pictures are: chunked files (xdt.chunks) carry them as sub-entries of type 0x30 that
do not start with "PICT"; files that start with 0xFFFFFFFF carry them behind one-entry tables
`8030 0002 00000008`. A candidate counts when tools/bgdec.py decodes it cleanly at 288x144.
"""
import glob
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bgdec
import pictdec
import xdt

W, H = 288, 144
TABLE = bytes.fromhex('8030000200000008')


def candidates(b):
    seen = set()
    for a, s in xdt.chunks(b):
        for t, p, off in xdt.subentries(b[a:a + s]):
            if t == 0x30 and 0 < off < s:
                seen.add(a + off)
    i = b.find(TABLE)
    while i >= 0:
        seen.add(i + 8)
        i = b.find(TABLE, i + 1)
    return sorted(seen)


def frame(b):
    """(x, y, w, h) of a scene's picture: s16 at +0x0C.. of the scene header (288x144 at 0,0
    for most; small or narrow pictures state their own place)."""
    if b[:4] != b'\xff\xff\xff\xff' and len(b) >= 0x14 and b[4:8] == bytes.fromhex('000500fa'):
        x, y, w, h = struct.unpack('>hhhh', b[0x0C:0x14])
        if 0 < w <= 320 and 0 < h <= 240 and -64 <= x < 320 and -64 <= y < 240:
            return x, y, w, h
    return 0, 0, W, H


def pictures(b):
    """[(offset, pixels, bytes consumed, (x, y, w, h))] of the pictures of the scene's size in a
    file: chain pictures through tools/bgdec.py, "PICT" ones through tools/pictdec.py."""
    out = []
    plain = b[:4] != b'\xff\xff\xff\xff'
    fx, fy, fw, fh = frame(b) if plain else (0, 0, W, H)
    for at in candidates(b):
        if b[at:at + 4] == b'PICT':
            if (fw, fh) == (W, H) or not plain:
                continue                      # PICT of full size: item close-ups, not scenes
            r = pictdec.decode(b, at)
            if r and (r[0], r[1]) == (fw, fh) and any(r[2]):
                out.append((at, r[2], 0, (fx, fy, fw, fh)))
            continue
        try:
            px, used, clean = bgdec.decode_ex(b[at:] + bytes(64), fw, fh)
        except IndexError:
            continue
        if clean and at + used <= len(b) + 2 and sum(1 for v in px if v) > fw * fh // 2:
            out.append((at, px, used, (fx, fy, fw, fh)))
    return out


def objects(b):
    """Header object records (0x18 bytes from 0x1C up to the chunk table): u16 id, u16 id2,
    u32 flags, s16 x, y, w, h, 8 more bytes. -> [(id, flags, x, y, w, h)]"""
    out = []
    end = struct.unpack('>I', b[:4])[0]
    if end == 0xFFFFFFFF or end > len(b):
        return out
    o = 0x1C
    while o + 0x18 <= end:
        out.append(struct.unpack('>HHIhhhh', b[o:o + 16])[:1] + struct.unpack('>HHIhhhh', b[o:o + 16])[2:])
        o += 0x18
    return out


def polygon(b, idn, start):
    """The polygon record of an object: u16 id, u16 ?, s16 box x0, y0, x1, y1, 3 zero bytes,
    u8 n, n points (s16 x, y)."""
    k = struct.pack('>H', idn)
    i = b.find(k, start)
    while i >= 0:
        if i % 2 == 0 and i + 0x10 < len(b):
            x0, y0, x1, y1 = struct.unpack('>hhhh', b[i + 4:i + 12])
            n = b[i + 15]
            if b[i + 12:i + 15] == b'\0\0\0' and 3 <= n <= 255 and -8 <= x0 < x1 <= 400 \
                    and -8 <= y0 < y1 <= 300 and i + 16 + 4 * n <= len(b):
                pts = [struct.unpack('>hh', b[i + 16 + 4 * j:i + 20 + 4 * j]) for j in range(n)]
                if all(x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1 for x, y in pts):
                    return pts
        i = b.find(k, i + 1)
    return None


def scene_areas(b):
    """Clickable areas in scene coordinates: [(id, [(x, y), ...])]. Flags 0x0E: the polygon is
    absolute (position 0,0); 0x0A: an object at x, y with the polygon relative to it. Objects
    with flag 0x10 (inside close-up windows) are left out for now."""
    out = []
    if b[:4] == b'\xff\xff\xff\xff':
        return out
    start = struct.unpack('>I', b[:4])[0]
    for idn, fl, x, y, w, h in objects(b):
        if fl & 0x10 or not fl & 0x08:
            continue
        pts = polygon(b, idn, start)
        if pts:
            out.append((idn, [(px + x, py + y) for px, py in pts]))
    return out


def _records(b, i, end):
    """Polygon records from i on: a list of u32 offsets ending in 0 (offsets the display fixes
    up; not needed here), then the records one after another: u16 object, u16 second id, s16
    box x0, y0, x1, y1, u16 0, u8 ? (0, 3 or 4), u8 n, n points (s16 x, y)."""
    while i + 4 <= end and b[i:i + 4] != b'\0\0\0\0':
        i += 4
    i += 4
    out = []
    while i + 16 <= end:
        idn, sec, x0, y0, x1, y1 = struct.unpack('>HHhhhh', b[i:i + 12])
        n = b[i + 15]
        if n < 3 or i + 16 + 4 * n > end or b[i + 12:i + 14] != b'\0\0' or \
                not (-400 <= x0 <= x1 <= 400 and -300 <= y0 <= y1 <= 300):
            break
        pts = [struct.unpack('>hh', b[i + 16 + 4 * j:i + 20 + 4 * j]) for j in range(n)]
        if not all(x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1 for x, y in pts):
            break
        out.append((i, idn, sec, pts))
        i += 16 + 4 * n
    return out


def _polygons(b, a, size, idn):
    """Polygon records of object idn inside one chunk: [(second id, [(x, y), ...])]. They sit
    in the chunk's type-1 entry (u32 offset of the list, the list, the records) or behind the
    picture of a type-0x31 entry (u32 length, picture, the list, the records). The byte before
    the point count is not always 0 (3 or 4 in 201 records, S0038's people among them). A
    search for record-shaped bytes catches the one record outside these places (S0039).
    Second id 7 is never reported (DISPLAY 0x0603CDD8 ends the object's list there): left out."""
    found = {}
    subs = xdt.subentries(b[a:a + size])
    for j, (t, p, off) in enumerate(subs):
        end = a + (subs[j + 1][2] if j + 1 < len(subs) else size)
        if t == 1 and a + off + 4 <= end:
            for r in _records(b, a + off + struct.unpack('>I', b[a + off:a + off + 4])[0], end):
                found[r[0]] = r
        elif t == 0x31 and a + off + 4 <= end:
            for r in _records(b, a + off + 4 + struct.unpack('>I', b[a + off:a + off + 4])[0], end):
                found[r[0]] = r
    key = struct.pack('>H', idn)
    i, end = a, a + size
    while i + 0x10 < end:
        if b[i:i + 2] == key and b[i + 12:i + 15] == b'\0\0\0' and 3 <= b[i + 15] <= 255:
            x0, y0, x1, y1 = struct.unpack('>hhhh', b[i + 4:i + 12])
            n = b[i + 15]
            if -400 <= x0 < x1 <= 400 and -300 <= y0 < y1 <= 300 and i + 16 + 4 * n <= end:
                pts = [struct.unpack('>hh', b[i + 16 + 4 * j:i + 20 + 4 * j]) for j in range(n)]
                if all(x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1 for x, y in pts):
                    found.setdefault(i, (i, idn, struct.unpack('>H', b[i + 2:i + 4])[0], pts))
                    i += 16 + 4 * n
                    continue
        i += 2
    return [(sec, pts) for _, rid, sec, pts in sorted(found.values()) if rid == idn and sec != 7]


def scene_areas2(b):
    """Clickable areas by cell: [(id, second, cell, first, [(x, y), ...])]. A polygon record is
    u16 object, u16 second id -- the pair the display reports and a menu label "#object >
    #second" names -- and sits in the chunk of the cell it belongs to, relative to that cell's
    place (objects with flags 0x0E: absolute). An object whose other cell is open has that
    cell's polygons (S000E: one part of a person at first, four once the other cell shows).
    Objects whose chunks hold no polygon fall back to the old search (cell 0)."""
    out = []
    if b[:4] == b'\xff\xff\xff\xff' or len(b) < 0x20:
        return out
    ch = xdt.chunks(b)
    tbl, first = struct.unpack('>I', b[:4])[0], struct.unpack('>I', b[0x18:0x1C])[0]
    # the background is an object too (header +4 id, +8 flags, +0x0C place, +0x18 its cells):
    # a person in a close-up has her parts as its polygons (S0097, object 63)
    bid, = struct.unpack('>H', b[4:6])
    bfl, = struct.unpack('>I', b[8:12])
    if first < tbl:
        for n, (cid, cfl, cx, cy, cw, chh, k) in enumerate(_cell_list(b, first, min(tbl, len(b)))):
            ox, oy = (0, 0) if (bfl & 0x0E) == 0x0E else (cx, cy)
            if k < len(ch):
                for second, pts in _polygons(b, ch[k][0], ch[k][1], bid):
                    out.append((bid, second, cid, 1 if n == 0 else 0, [(px + ox, py + oy) for px, py in pts]))
    o = 0x1C
    while o + 0x18 <= first <= len(b):
        idn, id2, fl, x, y, w, h = struct.unpack('>HHIhhhh', b[o:o + 16])
        ptr = struct.unpack('>I', b[o + 20:o + 24])[0]
        o += 0x18
        win = 2 if fl & 0x10 else 0              # a close-up window's own areas
        # objects without flag 0x08 have polygons too (374 records: S0008's monitors, ...) and
        # the scripts' menus name them: taken like the others
        got = 0
        if first <= ptr < tbl:
            for n, (cid, cfl, cx, cy, cw, chh, k) in enumerate(_cell_list(b, ptr, min(tbl, len(b)))):
                if k >= len(ch):
                    continue
                ox, oy = (0, 0) if (fl & 0x0E) == 0x0E else (cx, cy) if cw > 0 else (x, y)
                for second, pts in _polygons(b, ch[k][0], ch[k][1], idn):
                    out.append((idn, second, cid, (1 if n == 0 else 0) | win << 8, [(px + ox, py + oy) for px, py in pts]))
                    got += 1
        if not got and not win:
            pts = polygon(b, idn, struct.unpack('>I', b[:4])[0])
            if pts:
                out.append((idn, 0, 0, 1, [(px + x, py + y) for px, py in pts]))
    return out


def sprites(b):
    """Object sprites drawn over the background: [(id, id2, flags, x, y, w, h, pixels)], Saturn
    order (0 = transparent). An object record's last u32 points at a second record (0x1C bytes)
    whose u32 at +0x14 is the chunk index; a chunk of sub-entry type 0x31 holds u32 length and
    a chain picture of the object's w x h (then its polygon)."""
    out = []
    if b[:4] == b'\xff\xff\xff\xff':
        return out
    ch = xdt.chunks(b)
    first = struct.unpack('>I', b[0x18:0x1C])[0]
    o = 0x1C
    while o + 0x18 <= first <= len(b):
        idn, id2, fl, x, y, w, h = struct.unpack('>HHIhhhh', b[o:o + 16])
        ptr = struct.unpack('>I', b[o + 20:o + 24])[0]
        o += 0x18
        if ptr + 0x1C > len(b):
            continue
        k = struct.unpack('>I', b[ptr + 20:ptr + 24])[0]
        if k >= len(ch):
            continue
        a, size = ch[k]
        subs = xdt.subentries(b[a:a + size])
        if not subs:
            continue
        off = subs[0][2]
        # objects with flag 0x1000 carry something else first (type 0: an animated part?) and
        # their sprite as a later entry
        spr = [e for e in subs if e[0] == 0x31]
        if spr and not fl & 0x10 and w > 0 and h > 0:
            off = spr[0][2]
            ln = struct.unpack('>I', b[a + off:a + off + 4])[0]
            try:
                px, used, clean = bgdec.decode_ex(b[a + off + 4:a + off + 4 + ln] + bytes(64), w, h)
            except IndexError:
                continue
            if clean and used <= ln:
                out.append((idn, id2, fl & 0xFFFF, x, y, w, h, px))
        else:
            # a picture of its own (close-up window, first frame of an animated object, or the
            # picture behind a type-0 entry): shown when the script opens it -- the scripts
            # open 111 of the 112 two-entry ones and 115 of the 117 single ones by name. Size
            # and place: the object record's, else the second record's (whichever decodes).
            pic = [e for e in subs if e[0] == 0x30]
            if not pic or b[a + pic[0][2]:a + pic[0][2] + 4] == b'PICT':
                continue
            off = pic[0][2]
            x2, y2, w2, h2 = struct.unpack('>hhhh', b[ptr + 12:ptr + 20])
            tries = [(x2, y2, w2, h2)] if subs[0][0] == 0x30 else [(x, y, w, h), (x2, y2, w2, h2)]
            for tx, ty, tw, th in tries:
                if not (0 < tw <= 288 and 0 < th <= 144) or (tw, th) == (288, 144):
                    continue
                try:
                    px, used, clean = bgdec.decode_ex(b[a + off:a + size] + bytes(64), tw, th)
                except IndexError:
                    continue
                if clean:
                    out.append((idn, id2, (fl & 0xFFFF) | 1, tx, ty, tw, th, px))
                    break
    return out


def _decode_cell(b, ch, k, sizes):
    """The first picture of chunk k at one of the given (x, y, w, h): -> (x, y, w, h, pixels,
    type) or None. Type 0x31: u32 length + chain picture; 0x30: chain picture or "PICT"."""
    if k >= len(ch):
        return None
    a, size = ch[k]
    subs = xdt.subentries(b[a:a + size])
    ent = [e for e in subs if e[0] == 0x31] or [e for e in subs if e[0] == 0x30] or \
        [e for e in subs if e[0] == 0x10]
    if not ent:
        return None
    t, _, off = ent[0]
    if t == 0x10:                                # raw 15-bit pixels, red in the high bits (S007D:
        for x, y, w, h in sizes:                 # its object cells match it exactly read this way)
            if 0 < w <= W and 0 < h <= H and off + w * h * 2 <= size:
                px = struct.unpack(f'>{w * h}H', b[a + off:a + off + w * h * 2])
                return x, y, w, h, [(v >> 10 & 31) | (v & 0x3E0) | (v & 31) << 10 for v in px], t
        return None
    for x, y, w, h in sizes:
        if not (0 < w <= W and 0 < h <= H):
            continue
        pat = a + off + 4 if t == 0x31 else a + off  # 0x31: u32 length first
        if b[pat:pat + 4] == b'PICT':                # states its own size
            r = pictdec.decode(b, pat)
            if r and any(r[2]) and r[0] <= W and r[1] <= H:
                return x, y, r[0], r[1], r[2], t
            return None
        elif t == 0x31:
            ln = struct.unpack('>I', b[a + off:a + off + 4])[0]
            data = b[a + off + 4:a + off + 4 + ln]
        else:
            ln = size - off
            data = b[a + off:a + size]
        try:
            px, used, clean = bgdec.decode_ex(data + bytes(64), w, h)
        except IndexError:
            continue
        if clean and used <= ln + 2:
            return x, y, w, h, px, t
    return None


def _frames(b, ch, k, w, h):
    """The further frames of an animated cell: a chunk with several type-0x30 entries holds one
    chain picture each, all of the cell's size; the entry's param is how long the frame stays.
    Only the first is a whole picture: each later one is a CHANGE, drawn into the same buffer
    over the frame before (skipped pixels keep it) and with the colour cache going on from where
    the previous frame left it -- DISPLAY's cell runner (0x0603F4A4) expands the next entry
    (0x0604A014) without re-initialising the cache, and calls the init (0x06049A50) only when
    a looping cell starts over. Decoded on their own the later frames are coloured noise (the
    blobs on S00E0's TV news). A looping cell starts over by drawing the first entry, with a
    fresh cache, over the LAST frame (the buffer is not cleared); for all 51 looping cells that
    second round comes out the same as the first, so one round is returned. -> [(duration,
    whole picture)] for every frame, or [] when the cell has only one."""
    a, size = ch[k]
    fr = [e for e in xdt.subentries(b[a:a + size]) if e[0] == 0x30]
    if len(fr) < 2:
        return []
    out = []
    cache, px = bgdec.new_cache(), None
    for i, (t, p, off) in enumerate(fr):
        end = fr[i + 1][2] if i + 1 < len(fr) else size
        try:
            px, used, clean = bgdec.decode_ex(b[a + off:a + end] + bytes(64), w, h, px, cache)
        except IndexError:
            return []
        if not clean:
            return []
        out.append((p, px))
    return out


def _cell_list(b, o, limit):
    """Cell records (0x1C bytes) from o until one flagged 0x8000 at +4: u16 0, u16 cell id,
    u16 flags, ..., +0x0C s16 x, y, w, h, +0x14 u32 chunk index."""
    out = []
    while o + 0x1C <= limit and len(out) < 256:
        cid, cfl = struct.unpack('>HH', b[o + 2:o + 6])
        x, y, w, h = struct.unpack('>hhhh', b[o + 12:o + 20])
        out.append((cid, cfl, x, y, w, h, struct.unpack('>I', b[o + 20:o + 24])[0]))
        o += 0x1C
        if cfl & 0x8000:
            break
    return out


def background(b):
    """The scene's own picture: the first cell of the list the header points at (+0x18). The
    header's +4 is not a constant but the background's own object (u16 id, u16 id2): 5 / 250
    in most scenes, a person in the close-ups (S0097: 63 / 96, with the polygons of her parts)."""
    if b[:4] == b'\xff\xff\xff\xff' or len(b) < 0x20 or struct.unpack('>I', b[:4])[0] >= len(b):
        return None
    tbl, first = struct.unpack('>I', b[:4])[0], struct.unpack('>I', b[0x18:0x1C])[0]
    cl = _cell_list(b, first, min(tbl, len(b)))
    if not cl:
        return None
    cid, cfl, x, y, w, h, k = cl[0]
    return _decode_cell(b, xdt.chunks(b), k, [(x, y, w, h)])


def cells(b):
    """Every picture an object can show: [(id, id2, flags, cell, x, y, w, h, pixels)], Saturn
    order (0 = transparent). An object's record points at its list of cells; the script's
    open call names the object (id2) and a cell (0: the first). flags: the object's low 16 bits;
    bit 0 set = not shown until the script opens it (also set here for pictures of type 0x30,
    which the scripts open by name); 0x8000 = the object's first cell."""
    out = []
    if b[:4] == b'\xff\xff\xff\xff' or len(b) < 0x20:
        return out
    ch = xdt.chunks(b)
    tbl, first = struct.unpack('>I', b[:4])[0], struct.unpack('>I', b[0x18:0x1C])[0]
    o = 0x1C
    while o + 0x18 <= first <= len(b):
        idn, id2, fl, x, y, w, h = struct.unpack('>HHIhhhh', b[o:o + 16])
        ptr = struct.unpack('>I', b[o + 20:o + 24])[0]
        o += 0x18
        # Flag 0x10: close-up windows. The scripts open and close 0x10 / 0x11 by name (04D / 026),
        # the 0x12 ones (large pictures in the middle: clippings, photos) with 013 windowon2 /
        # 015 windowoff2 (ITP 0x0605A9B4 / 0x0605AA4C: the same display calls as 04D(n, 0, 1) /
        # 026(n, 2)). Not shown until opened (bit 0 below).
        if not first <= ptr < tbl:
            continue
        mine, empty = [], []
        for n, (cid, cfl, cx, cy, cw, chh, k) in enumerate(_cell_list(b, ptr, min(tbl, len(b)))):
            r = _decode_cell(b, ch, k, [(x, y, w, h), (cx, cy, cw, chh)] if n == 0 else [(cx, cy, cw, chh), (x, y, w, h)])
            if not r:
                # a cell without a picture: the object shows nothing while it is open, but its
                # polygons count (S0008: the lamps' cell 11584); kept, 0 x 0, for objects that
                # have pictures in other cells
                empty.append(len(mine))
                mine.append((idn, id2, (fl & 0x3FFF) | (1 if fl & 0x10 else 0) | (0x8000 if n == 0 else 0),
                             cid, cx, cy, 0, 0, [], []))
                continue
            rx, ry, rw, rh, px, t = r
            # 0x4000: the cell record's flag bit 1 -- on the one animated cell watched in the
            # original (S0104, the two-frame light) it means "loops"; 51 animated cells have it
            f = (fl & 0x3FFF) | (1 if t == 0x30 or fl & 0x10 else 0) | (0x8000 if n == 0 else 0) | \
                (0x4000 if cfl & 2 else 0)
            fr = _frames(b, ch, k, rw, rh)
            # A first cell that is a looping animation shows from the start although nothing
            # opens it: the original's frame of S0104 has the light (object 387, flags 9) on
            # top of the background, blinking, and none of the scene's other cells.
            if n == 0 and cfl & 2 and fr and not fl & 0x10:
                f &= ~1
            mine.append((idn, id2, f, cid, rx, ry, rw, rh, px, fr))
        if len(empty) < len(mine):
            out += mine
    return out


def embedded(b):
    """Files that start with 0xFFFFFFFF (a sequence in front) carry a regular scene at
    (u32 at +4) + 8 (all 67 of them; the scene's +4 is its background object, not a constant);
    other files are that scene themselves."""
    if b[:4] == b'\xff\xff\xff\xff' and len(b) > 16:
        o = struct.unpack('>I', b[4:8])[0] + 8
        if o + 0x20 < len(b) and 0x1C <= struct.unpack('>I', b[o:o + 4])[0] < len(b) - o:
            return b[o:]
    return b


def rgb565(px):
    o = bytearray()
    for v in px:
        r, g, bl = v & 31, v >> 5 & 31, v >> 10 & 31
        o += struct.pack('>H', r << 11 | (g << 1 | g >> 4) << 5 | bl)
    return bytes(o)


def main(argv):
    if len(argv) < 3 or argv[1] not in ('scan', 'convert'):
        raise SystemExit(__doc__)
    total = 0
    for f in sorted(glob.glob(os.path.join(argv[2], 'S*.XDT'))):
        name = os.path.basename(f)[:-4]
        data = open(f, 'rb').read()
        pics = pictures(data)
        inner = embedded(data)
        ars = scene_areas2(inner)
        if ars and argv[1] == 'convert':
            os.makedirs(argv[3], exist_ok=True)
            o = b'PNR2' + struct.pack('>H', len(ars))
            for idn, second, cid, fst, pts in ars:
                o += struct.pack('>HHHHH', idn, second, cid, fst, len(pts)) + b''.join(struct.pack('>hh', x, y) for x, y in pts)
            open(os.path.join(argv[3], name + '.are'), 'wb').write(o)
        if ars:
            print(name, len(ars), 'areas', flush=True)
        sps = cells(inner)
        if sps:
            print(name, len(sps), 'cells of', len({c[1] for c in sps}), 'objects', flush=True)
            if argv[1] == 'convert':
                o = bytearray(b'PNO4' + struct.pack('>H', len(sps)))
                for idn, id2, fl, cid, x, y, w, h, px, frames in sps:
                    fr = frames or [(0, px)]
                    o += struct.pack('>HHHHhhHHH', idn, id2, fl, cid, x, y, w, h, len(fr))
                    for dur, fpx in fr:
                        o += struct.pack('>H', dur) + rgb565(fpx)
                open(os.path.join(argv[3], name + '.ovl'), 'wb').write(o)
        bg = background(inner)
        if bg:                                   # the scene's own picture goes first (_0)
            bx, by, bw, bh, bpx, _ = bg
            pics = [(0, bpx, 0, (bx, by, bw, bh))] + [p for p in pics if p[1] != bpx]
        if not pics:
            continue
        total += len(pics)
        print(name, ' '.join(f'{p[0]:#x}' for p in pics),
              '' if pics[0][3] == (0, 0, W, H) else f'(picture {pics[0][3][2]}x{pics[0][3][3]} at {pics[0][3][0]},{pics[0][3][1]})', flush=True)
        if argv[1] == 'convert':
            from PIL import Image
            os.makedirs(argv[3], exist_ok=True)
            for k, (at, px, _, (fx, fy, fw, fh)) in enumerate(pics):
                base = os.path.join(argv[3], f'{name}_{k}')
                open(base + '.pnp', 'wb').write(b'PNP2' + struct.pack('>HHhh', fw, fh, fx, fy) + rgb565(px))
                im = Image.new('RGB', (fw, fh))
                im.putdata([((v & 31) << 3, (v >> 5 & 31) << 3, (v >> 10 & 31) << 3) for v in px])
                im.save(base + '.png')
    print(total, 'pictures')


if __name__ == '__main__':
    main(sys.argv)
