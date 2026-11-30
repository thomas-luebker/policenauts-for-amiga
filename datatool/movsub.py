#!/usr/bin/env python3
"""English subtitles of the movies (Junker HQ patch) -> .sub files for amiga/pnplay.

  movsub.py tx MOVIE.MOV OUT.tx              the movie's text stream (see below), raw
  movsub.py font HARVEST.json OUT.font       build the subtitle font from emulator captures
  movsub.py sub IN.tx FONT OUT.sub           one movie's .sub (IN may also be the .MOV)
  movsub.py all TXDIR FONT OUTDIR            every TXDIR/*.tx with something to show
  movsub.py show IN.sub OUT.png              contact sheet of a .sub, to look at

Where the subtitles are: **inside the movies**. A patched MOVIE/MV*.MOV (AVI, TrueMotion 1 +
DK4) has a third stream, '02tx', listed in the file's own index chunk 'iddx' (16-byte entries:
fourcc, flags, offset from 'movi', size). MV.BIN (the projector, base 0x06066550) queues each
record (0x060669C4) and plays it by the video frame (0x06066AF8). A record:
  'DLOG' u32 start frame, u32 duration (frames), u32 length, text   -- the subtitle text, drawn by
         code (kernel 0x06004DD4) below the picture if 0x0606F0F8 is set; removed at start +
         duration (0x06004E1C). '\\n' breaks lines; two-byte codes 0x80xx / 0xC0xx (& 0x9FFF):
         0x8023 '#', 0x8052 'R', 0x807B '{', 0x807D '}' mark a glossary word; the game draws
         '}' as '*' (seen in the emulator) and nothing for the others. A record of length 0 = clear.
  'CELL' u32 frame, u32 1, u32 size, picture  -- an overlay over the movie (DISPLAY 0x060363D8):
         a 288x144 type-3 picture (u32 size, then tools/xdt.py's header: flags, width-1, 16
         colours, 4-bit pixels, compressed), colour 0 transparent. English credits and place
         names. 12-byte CELL records (0x80000001 ...) are control (start / end).
  'CELG' / 'CELM' -- the same picture twice, one taken by a flag (0x0606F0FC); we use CELG.
Frames are the movie's 24 fps video frames = pnplay's frame numbers (checked in the emulator:
starts and durations of the opening's lines to within a capture step of 15 fields).

The text font is not in a file we can read (not found in FONT/, SHOTPAC/ or RAM as a plain
bitmap); `font` takes it from the game itself: tools/movsub_harvest.py pokes test strings into the
projector's text record in a save state and captures what the game draws (12 lines, 2-bit grey:
64/128/200).

Layout (emulator, 330x240 frame): picture at (21,16); text lines at y 170, 190, 210; the block is
centred on the picture's centre (x 165) by its widest line, lines left-aligned.

Cell durations are not in the record. Measured in the emulator they are 36..78 frames (most 66);
the projector also ends one when a DLOG ends. We use: until the next cell, at most CELL_FRAMES, and
not past the end of a DLOG that is showing at that point.

.sub (big endian), read by pnplay:
  'PNS1' u16 count, u16 0; per entry 24 bytes: u8 type, u8 0, u16 0, u32 first frame, u32 end
  frame (exclusive), s16 x, s16 y (relative to the picture's top left), u16 w, u16 h, u32 offset.
  type 0 text: 2 bits a pixel, rows padded to a byte. type 1 overlay: u32 runs; per run
  u16 y, u16 x, u16 n, n x RGB565 BE.
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CELL_FRAMES = 66
TEXT_Y, LINE_PITCH, CENTRE_X = 170 - 16, 20, 165 - 21     # relative to the picture


# ---- the movie's text stream ---------------------------------------------------------------------

def tx_from_mov(data):
    """bytes of a .tx: u32 usec per frame, then records u32 video frame, u32 size, body."""
    i = data.find(b'iddx')
    avih = data.find(b'avih')
    out = bytearray(struct.pack('>I', struct.unpack('<I', data[avih + 8:avih + 12])[0]))
    if i < 0:
        return bytes(out)                       # a plain AVI: no text stream
    n = struct.unpack('<I', data[i + 4:i + 8])[0]
    movi = data.find(b'movi')
    v = 0
    for k in range(n // 16):
        t, _f, o, s = struct.unpack('<4sIII', data[i + 8 + k * 16:i + 24 + k * 16])
        if t == b'00dc':
            v += 1
        elif t == b'02tx':
            p = movi + o
            if data[p:p + 4] != b'02tx':
                raise ValueError('index does not point at a 02tx chunk')
            out += struct.pack('>II', v, s) + data[p + 8:p + 8 + s]
    return bytes(out)


def records(tx):
    p, out = 4, []
    while p + 8 <= len(tx):
        v, s = struct.unpack('>II', tx[p:p + 8])
        out.append((v, tx[p + 8:p + 8 + s]))
        p += 8 + s
    return out


def clean(t):
    """DLOG text -> what the game shows (see the docstring)."""
    o, i = [], 0
    while i < len(t):
        c = t[i]
        if c == 0:
            break
        if c >= 0x80:
            code = (c << 8 | (t[i + 1] if i + 1 < len(t) else 0)) & 0x9FFF
            i += 2
            if code == 0x807D:
                o.append('*')
            continue
        o.append(chr(c))
        i += 1
    return ''.join(o)


def events(tx):
    """(texts, cells): texts [(start, end, str)], cells [(start, end, picture bytes)]."""
    texts, cells = [], []
    recs = records(tx)
    has_celg = any(b[:4] == b'CELG' for _, b in recs)
    for v, b in recs:
        tag = b[:4]
        if tag == b'DLOG':
            st, du, ln = struct.unpack('>3I', b[4:16])
            texts.append((st, st + du, clean(b[16:16 + ln])))
        elif tag in (b'CELL', b'CELG', b'CELM') and len(b) > 40:
            if tag == b'CELM' and has_celg:
                continue
            cells.append([struct.unpack('>I', b[4:8])[0], None, b[20:]])
    cells.sort(key=lambda c: c[0])
    for i, c in enumerate(cells):
        end = c[0] + CELL_FRAMES
        if i + 1 < len(cells):
            end = min(end, cells[i + 1][0])
        for st, en, s in texts:                 # an (empty) DLOG ending meanwhile takes it away
            if not s and c[0] < en < end:
                end = en
        c[1] = end
    return texts, [tuple(c) for c in cells]


# ---- font ------------------------------------------------------------------------------------------

def build_font(harvest):
    """HARVEST.json (movsub_harvest.py): {chars: [line rows]} with line 0 = 'M' x 10 as the
    reference and line i = chars[i-1] x 10; each line 12 rows of 330 levels 0..3.
    -> {'adv': {c: n}, 'bits': {c: [12 rows of levels]}, 'space': n, 'lb': n}"""
    def ink(rows):
        cols = [x for x in range(len(rows[0])) if any(r[x] for r in rows)]
        return (cols[0], cols[-1]) if cols else None

    def period(rows, a, b):
        for p in range(2, 20):
            if all(rows[y][x] == rows[y][x + p] for y in range(12) for x in range(a, b - p + 1)):
                return p
        return None
    font = {'adv': {}, 'bits': {}, 'off': {}}

    def glyph(c, rows, x0):
        """ink of one repetition: left part from the first, right part from the last (the
        repetitions can overlap by a column or two: negative bearings, wide letters)"""
        iv = ink(rows)
        if not iv:
            font['adv'][c], font['bits'][c], font['off'][c] = 4, [[] for _ in range(12)], 0
            return
        p = period(rows, iv[0], iv[1])
        if p is None:
            print('no period for %r' % c, file=sys.stderr)
            return
        L, R = iv[0] - x0, iv[1] - (x0 + 9 * p)
        cols = []
        for k in range(L, R + 1):
            x = x0 + k if k < p + L else x0 + 9 * p + k
            cols.append([rows[y][x] for y in range(12)])
        font['adv'][c], font['off'][c] = p, L
        font['bits'][c] = [[col[y] for col in cols] for y in range(12)]
    for chars, lines in harvest.items():
        x0 = ink(lines[0])[0]                   # cell start = M's ink start (cx absorbs the rest)
        glyph('M', lines[0], x0)
        for c, rows in zip(chars, lines[1:]):
            glyph(c, rows, x0)
    return font


def text_width(font, line):
    return sum(font['adv'].get(c, font['space']) if c != ' ' else font['space'] for c in line)


def render_text(font, s):
    """-> (x, y, w, h, levels) relative to the picture."""
    lines = s.split('\n')
    W = max(text_width(font, ln) for ln in lines)
    h = LINE_PITCH * (len(lines) - 1) + 12
    px = [[0] * W for _ in range(h)]
    for r, ln in enumerate(lines):
        x = 0
        for c in ln:
            if c != ' ' and c in font['bits']:
                g, o = font['bits'][c], font['off'][c]
                for y in range(12):
                    for gx, v in enumerate(g[y]):
                        X = x + o + gx
                        if v and 0 <= X < W and v > px[r * LINE_PITCH + y][X]:
                            px[r * LINE_PITCH + y][X] = v
            x += font['space'] if c == ' ' else font['adv'].get(c, font['space'])
    x0 = CENTRE_X + font.get('cx', 0) - W // 2 - font.get('lb', 0)
    return x0, TEXT_Y, W, h, px


# ---- .sub ------------------------------------------------------------------------------------------

def overlay_runs(pic):
    import xdt
    fl, wf = struct.unpack('>II', pic[:8])
    w, h = (wf & 0x3FF) + 1, ((fl >> 6) & 0x3FF) + 1
    pal = struct.unpack('>16H', pic[8:0x28])
    data = pic[0x48:]
    idx = xdt.decode_rows(data, w, h) if fl >> 31 else [n for x in data[:w * h // 2] for n in (x >> 4, x & 15)]
    runs = []
    for y in range(h):
        x = 0
        while x < w:
            if idx[y * w + x]:
                s = x
                while x < w and idx[y * w + x]:
                    x += 1
                cols = []
                for i in idx[y * w + s:y * w + x]:
                    v = pal[i]                                     # Saturn BGR555
                    r, g, b = v & 31, (v >> 5) & 31, (v >> 10) & 31
                    cols.append(r << 11 | (g << 1 | g >> 4) << 5 | b)
                runs.append((y, s, cols))
            else:
                x += 1
    return runs


def make_sub(tx, font):
    texts, cells = events(tx)
    ents, blobs = [], []
    for st, en, s in texts:
        if not s.strip() or en <= st:
            continue
        x, y, w, h, px = render_text(font, s)
        rb = (w + 3) // 4
        d = bytearray(rb * h)
        for yy in range(h):
            for xx in range(w):
                d[yy * rb + xx // 4] |= px[yy][xx] << (6 - 2 * (xx & 3))
        ents.append((0, st, en, x, y, w, h))
        blobs.append(bytes(d))
    for st, en, pic in cells:
        runs = overlay_runs(pic)
        if not runs or en <= st:
            continue
        d = bytearray(struct.pack('>I', len(runs)))
        for y, x, cols in runs:
            d += struct.pack('>HHH', y, x, len(cols)) + b''.join(struct.pack('>H', c) for c in cols)
        ents.append((1, st, en, 0, 0, 288, 144))
        blobs.append(bytes(d))
    order = sorted(range(len(ents)), key=lambda i: (ents[i][1], ents[i][0]))
    head = 8 + 24 * len(ents)
    out = bytearray(b'PNS1' + struct.pack('>HH', len(ents), 0))
    body = bytearray()
    for i in order:
        t, st, en, x, y, w, h = ents[i]
        out += struct.pack('>BBHIIhhHHI', t, 0, 0, st, en, x, y, w, h, head + len(body))
        body += blobs[i]
    return bytes(out + body), len(texts), len(cells)


def show(sub, path):
    from PIL import Image
    n = struct.unpack('>H', sub[4:6])[0]
    tiles = []
    for i in range(n):
        t, _, _, st, en, x, y, w, h, off = struct.unpack('>BBHIIhhHHI', sub[8 + 24 * i:32 + 24 * i])
        im = Image.new('RGB', (330, 240))
        if t == 0:
            rb = (w + 3) // 4
            lv = (0, 64, 128, 200)
            for yy in range(h):
                for xx in range(w):
                    v = (sub[off + yy * rb + xx // 4] >> (6 - 2 * (xx & 3))) & 3
                    if v:
                        im.putpixel((21 + x + xx, 16 + y + yy), (lv[v],) * 3)
        else:
            runs = struct.unpack('>I', sub[off:off + 4])[0]
            p = off + 4
            for _ in range(runs):
                yy, xx, k = struct.unpack('>HHH', sub[p:p + 6])
                p += 6
                for j in range(k):
                    c = struct.unpack('>H', sub[p:p + 2])[0]
                    p += 2
                    im.putpixel((21 + xx + j, 16 + yy), ((c >> 11) << 3, ((c >> 5) & 63) << 2, (c & 31) << 3))
        tiles.append(im)
    cols = 3
    sheet = Image.new('RGB', (330 * cols, 240 * ((len(tiles) + cols - 1) // cols or 1)), (40, 0, 0))
    for i, im in enumerate(tiles):
        sheet.paste(im, ((i % cols) * 330, (i // cols) * 240))
    sheet.save(path)


def load_tx(path):
    d = open(path, 'rb').read()
    return tx_from_mov(d) if d[:4] == b'RIFF' else d


def main(a):
    if len(a) >= 3 and a[0] == 'tx':
        open(a[2], 'wb').write(tx_from_mov(open(a[1], 'rb').read()))
    elif len(a) >= 3 and a[0] == 'font':
        f = build_font(json.load(open(a[1])))
        f.setdefault('space', 4)
        json.dump(f, open(a[2], 'w'))
        print('%d glyphs' % len(f['adv']))
    elif len(a) >= 4 and a[0] == 'sub':
        out, nt, nc = make_sub(load_tx(a[1]), json.load(open(a[2])))
        open(a[3], 'wb').write(out)
        print('%s: %d texts, %d cells, %d bytes' % (a[3], nt, nc, len(out)))
    elif len(a) >= 4 and a[0] == 'all':
        font = json.load(open(a[2]))
        for fn in sorted(os.listdir(a[1])):
            if not fn.endswith('.tx'):
                continue
            out, nt, nc = make_sub(open(os.path.join(a[1], fn), 'rb').read(), font)
            if struct.unpack('>H', out[4:6])[0] == 0:
                print('%s: nothing to show' % fn[:-3])
                continue
            open(os.path.join(a[3], fn[:-3] + '.sub'), 'wb').write(out)
            print('%s: %d entries (%d texts, %d cells), %d bytes' % (fn[:-3], struct.unpack('>H', out[4:6])[0], nt, nc, len(out)))
    elif len(a) >= 3 and a[0] == 'show':
        show(open(a[1], 'rb').read(), a[2])
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
