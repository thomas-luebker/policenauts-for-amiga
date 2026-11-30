#!/usr/bin/env python3
"""Sound banks of Policenauts (Saturn): PN_BGMn.PAC with DEV/PCMBGMn.TBL (music), likewise SE, VOX.

  snd.py extract PAC TBL OUTDIR PREFIX    every table entry -> OUTDIR/PREFIXxxxxxx.kdp
  snd.py extract-se PAC TBL OUTDIR PREFIX the effects bank (entries without a size field)
  snd.py wav FILE.kdp OUT.wav             decode one music entry (for checking)

A table is u32 entries: bank type in the top byte (E0 music, FE effects, F0 speech) and the
entry's sector (2048 bytes) in the bank; the scripts pass exactly these values (sd_bgm ...).
The extracted file is named by the sector: music E0000272 -> B000272.kdp.

Music entry ("KDPC"): u32 header size (0x800), u32 data bytes, u32 loop start in samples
(FFFFFFFF = none), u32 ?, u16 pitch word (FC00: one octave down = 22050 Hz), mono.
Data: 24-bit big-endian words: 4-bit scale s, then four 5-bit signed steps d (highest first);
each step gives one sample: x += d << s (16-bit).

Speech entry ("SX9%"): u32 header size, u32 data bytes; IMA ADPCM, high nibble first, mono.
Effects entry: u32 count, records of 0x20 bytes (u32 offset, u32 bytes, u32 loop, u32 volume,
u16 pitch word (7800 = 22050 Hz, 7971 = about 30 kHz), u16 0, name[8], u32 0); the samples, IMA
ADPCM, start at 0x800. The scripts load an entry with sd_efct(id) and play sample n with
sd_efct_play(n).
"""
import os
import struct
import sys


def entries(tbl):
    t = open(tbl, 'rb').read()
    return sorted({v & 0xFFFFFF for v in struct.unpack('>%dI' % (len(t) // 4), t[:len(t) // 4 * 4]) if v})


def decode(kdp):
    hs, ln = struct.unpack('>II', kdp[4:12])
    d = kdp[hs:hs + ln // 3 * 3]
    out = []
    x = 0
    for i in range(0, len(d), 3):
        w = d[i] << 16 | d[i + 1] << 8 | d[i + 2]
        s = w >> 20
        for k in (15, 10, 5, 0):
            v = w >> k & 31
            x += (v - 32 if v > 15 else v) << s
            out.append(max(-32768, min(32767, x)))
    return out


def main(argv):
    if len(argv) >= 6 and argv[1] == 'extract':
        os.makedirs(argv[4], exist_ok=True)
        pac = open(argv[2], 'rb')
        n = total = 0
        for sec in entries(argv[3]):
            pac.seek(sec * 2048)
            h = pac.read(16)
            if len(h) < 16:
                continue
            hs, ln = struct.unpack('>II', h[4:12])
            if not (0 < hs <= 0x10000 and 0 < ln < 1 << 28):
                print(f'sector {sec:#x}: not an entry I know ({h[:4]!r})')
                continue
            pac.seek(sec * 2048)
            data = pac.read(hs + ln)
            open(os.path.join(argv[4], f'{argv[5]}{sec:06X}.kdp'), 'wb').write(data)
            n += 1
            total += len(data)
        print(n, 'entries,', total >> 10, 'KB')
    elif len(argv) >= 6 and argv[1] == 'extract-se':
        # an effects entry has no size of its own: u32 count, count records of 0x20 bytes
        # (u32 offset, u32 bytes, u32 loop, u32 volume, u16 pitch, u16 0, name[8], u32 0),
        # the samples (IMA ADPCM) from 0x800 on
        os.makedirs(argv[4], exist_ok=True)
        pac = open(argv[2], 'rb')
        n = total = 0
        for sec in entries(argv[3]):
            pac.seek(sec * 2048)
            head = pac.read(0x800)
            cnt = struct.unpack('>I', head[:4])[0]
            if not 0 < cnt <= 63:
                print(f'sector {sec:#x}: count {cnt}?')
                continue
            end = 0
            for k in range(cnt):
                off, ln = struct.unpack('>II', head[4 + k * 0x20:12 + k * 0x20])
                end = max(end, off + ln)
            pac.seek(sec * 2048)
            data = pac.read(0x800 + end)
            open(os.path.join(argv[4], f'{argv[5]}{sec:06X}.kdp'), 'wb').write(data)
            n += 1
            total += len(data)
        print(n, 'entries,', total >> 10, 'KB')
    elif len(argv) >= 4 and argv[1] == 'wav':
        import wave
        px = decode(open(argv[2], 'rb').read())
        w = wave.open(argv[3], 'wb')
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
        w.writeframes(struct.pack('<%dh' % len(px), *px))
        w.close()
        print(len(px), 'samples,', round(len(px) / 22050, 1), 's')
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main(sys.argv)
