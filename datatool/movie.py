#!/usr/bin/env python3
"""Convert a Policenauts movie (AVI: TrueMotion 1 + DK4 ADPCM) into the Amiga player's format.

  movie.py IN.avi OUTBASE [--frames N] [--rate 22050]
      -> OUTBASE.pnv (video) and OUTBASE.pna (sound)

PNV (big endian), what amiga/pnplay reads:
  'PNV1'  u16 width  u16 height  u16 fps  u16 flags  u32 frames  u32 sound_rate
  flags bit 0 = 16-bit pixels (RGB565, big endian), no palette -- the default since the source
                is 15-bit and an 8-bit palette needs dithering (moire, visible when doubled)
  8-bit only:  u8 palette[256][3]  (8-bit R,G,B)
  then per frame:  u32 length, then `length` bytes of runs over the w*h pixel buffer:
      repeat { u8 skip, u8 copy, copy pixels (1 or 2 bytes each) }  until the buffer is covered
  Frame 0 is coded against an all-zero buffer, every later frame against the previous one.

PNA: raw signed 16-bit big-endian mono at sound_rate (AHI's AHIST_M16S), no header.

--depth 8: one palette per movie (ffmpeg palettegen over the whole film) and ordered (Bayer)
dithering, so a pixel that does not change in the source keeps its index. Smaller, but it shows.
"""
import argparse
import struct
import subprocess
import sys

import numpy as np

MERGE = 4   # a skip shorter than this between two copies is cheaper copied than restarted


def probe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                          'stream=width,height', '-of', 'csv=p=0', path],
                         capture_output=True, text=True, check=True).stdout.strip()
    w, h = (int(x) for x in out.split(',')[:2])
    return w, h


def runs(prev, cur, changed=None, spans=None):
    """skip/copy runs turning prev into cur (1-D arrays). `changed`: positions to carry (default:
    every position that differs); copied spans are appended to `spans` as (start, end)."""
    if changed is None:
        changed = np.flatnonzero(prev != cur)
    out = bytearray()
    n = len(cur)
    if len(changed) == 0:
        pos = 0
    else:
        # group changed positions into spans, merging short gaps
        gaps = np.flatnonzero(np.diff(changed) > MERGE)
        starts = np.concatenate(([changed[0]], changed[gaps + 1]))
        ends = np.concatenate((changed[gaps] + 1, [changed[-1] + 1]))
        pos = 0
        for s0, e in zip(starts.tolist(), ends.tolist()):
            if spans is not None:
                spans.append((s0, e))
            skip = s0 - pos
            while skip > 255:
                out += b'\xff\x00'
                skip -= 255
            s, copy = s0, e - s0
            first = True
            while copy > 0 or first:
                c = min(copy, 255)
                out += bytes((skip if first else 0, c))
                out += cur[s:s + c].tobytes()
                s += c
                copy -= c
                first = False
            pos = e
    skip = n - pos
    while skip > 0:
        s = min(skip, 255)
        out += bytes((s, 0))
        skip -= s
    return bytes(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src')
    ap.add_argument('out')
    ap.add_argument('--frames', type=int, default=0)
    ap.add_argument('--rate', type=int, default=22050)
    ap.add_argument('--fps', type=int, default=24)
    ap.add_argument('--depth', type=int, choices=(8, 16), default=16)
    ap.add_argument('--threshold', type=int, default=1,
                    help='16-bit: ignore changes up to this many colour steps (0 = exact)')
    ap.add_argument('--settle', type=int, default=1,
                    help='16-bit: a pixel that stays off (within the threshold) for this many frames '
                         'is sent after all; 0 = never (leaves a noisy pattern in fades and gradients)')
    a = ap.parse_args()
    if a.depth == 16:
        return convert16(a)

    w, h = probe(a.src)
    lim = ['-frames:v', str(a.frames)] if a.frames else []
    pal_png = a.out + '.pal.png'
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', a.src, *lim,
                    '-vf', 'palettegen=max_colors=256:stats_mode=full', pal_png], check=True)
    dec = subprocess.Popen(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-i', a.src, '-i', pal_png,
                            *lim, '-lavfi', 'paletteuse=dither=bayer:bayer_scale=4',
                            '-f', 'rawvideo', '-pix_fmt', 'pal8', '-'], stdout=subprocess.PIPE)
    fsz = w * h
    prev = np.zeros(fsz, np.uint8)
    frames = []
    palette = None
    total = 0
    while True:
        buf = dec.stdout.read(fsz + 1024)
        if len(buf) < fsz + 1024:
            break
        cur = np.frombuffer(buf[:fsz], np.uint8)
        if palette is None:
            p = np.frombuffer(buf[fsz:], np.uint8).reshape(256, 4)   # B,G,R,A per entry (ARGB LE)
            palette = p[:, [2, 1, 0]].tobytes()
        data = runs(prev, cur)
        frames.append(data)
        total += len(data)
        prev = cur
    dec.wait()

    with open(a.out + '.pnv', 'wb') as f:
        f.write(b'PNV1' + struct.pack('>HHHHII', w, h, a.fps, 0, len(frames), a.rate))
        f.write(palette)
        for d in frames:
            f.write(struct.pack('>I', len(d)))
            f.write(d)
    finish(a, w, h, frames, total)


def convert16(a):
    w, h = probe(a.src)
    lim = ['-frames:v', str(a.frames)] if a.frames else []
    dec = subprocess.Popen(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-i', a.src, *lim,
                            '-f', 'rawvideo', '-pix_fmt', 'rgb565be', '-'], stdout=subprocess.PIPE)
    n = w * h
    # rec = what the player shows. A pixel is sent when it differs from rec by more than
    # --threshold steps in any channel (green in 5-bit steps): TrueMotion leaves +-1 flicker
    # that is not worth disk and card bandwidth. Error never builds up: we compare with rec.
    rec = np.zeros(n, np.dtype('>u2'))
    off = np.zeros(n, np.uint8)               # for how many frames a pixel has been off by a little
    frames = []
    total = 0
    while True:
        buf = dec.stdout.read(n * 2)
        if len(buf) < n * 2:
            break
        cur = np.frombuffer(buf, np.dtype('>u2'))
        if a.threshold:
            c, r = cur.astype(np.int32), rec.astype(np.int32)
            diff = np.maximum(np.maximum(abs((c >> 11) - (r >> 11)), abs(((c >> 5) & 63) - ((r >> 5) & 63)) >> 1),
                              abs((c & 31) - (r & 31)))
            # Without the settle rule a slow fade leaves every pixel one step behind and the
            # ones that happened to be refreshed stand out as a pattern (measured: 77% of the
            # pixels of a frame off by one step). TrueMotion's one-frame +-1 flicker is still
            # skipped: such a pixel is back in line on the next frame and never counts up.
            small = (diff > 0) & (diff <= a.threshold)
            off = np.where(small, np.minimum(off + 1, 250), 0).astype(np.uint8)
            send = diff > a.threshold
            if a.settle:
                send |= off > a.settle
            changed = np.flatnonzero(send)
        else:
            changed = np.flatnonzero(cur != rec)
        spans = []
        data = runs(rec, cur, changed, spans)
        rec = rec.copy()
        for s0, e in spans:
            rec[s0:e] = cur[s0:e]
            if a.threshold:
                off[s0:e] = 0
        frames.append(data)
        total += len(data)
    dec.wait()
    with open(a.out + '.pnv', 'wb') as f:
        f.write(b'PNV1' + struct.pack('>HHHHII', w, h, a.fps, 1, len(frames), a.rate))
        for d in frames:
            f.write(struct.pack('>I', len(d)))
            f.write(d)
    finish(a, w, h, frames, total)


def finish(a, w, h, frames, total):
    dur = ['-t', '%.3f' % (len(frames) / a.fps)]
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', a.src, *dur, '-vn',
                    '-ac', '1', '-ar', str(a.rate), '-f', 's16be', a.out + '.pna'], check=True)

    secs = len(frames) / a.fps
    print(f'{a.out}.pnv: {w}x{h}, {len(frames)} frames ({secs:.1f} s), video {total / 1024:.0f} KB '
          f'= {total / secs / 1024:.0f} KB/s, largest frame {max(map(len, frames))} bytes')


if __name__ == '__main__':
    sys.exit(main())
