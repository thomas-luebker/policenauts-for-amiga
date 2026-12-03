#!/usr/bin/env python3
"""Policenauts' data files for the Amiga engine, made from your own three Saturn discs (on a Mac/PC).

  mkpolicenautsdata.py disc1.cue disc2.cue disc3.cue                    (fills the Policenauts drawer beside this tool)
  mkpolicenautsdata.py disc1.cue disc2.cue disc3.cue --out Policenauts
  mkpolicenautsdata.py disc1.cue disc2.cue disc3.cue --out Policenauts --steps scenes,packs
  mkpolicenautsdata.py --check Policenauts            (only compare a drawer with the tested build)

Input: bin/cue images of the three discs of Policenauts for the Sega Saturn (Konami 1996) with the
Junker HQ English patch v1.0.1 applied. Only the data track of each disc is read.

Writes the game's data into the drawer --out, which with the engine's files is the complete game:
  GAME1-3/*.SZ  ITP.BIN  PAK/     copied off disc 1 (scripts, the interpreter's tables, two packs)
  Scenes/       backgrounds, clickable areas, object cells, talking mouths      (step scenes)
  Packs/        effect packs, the action scenes' art, glossary, fonts, name tags (step packs)
  Sound/ Sound2/ Sound3/          music, speech and effects of disc 1, 2, 3     (step sound)
  Movies/  OPDEMO.*               the movies and their English subtitles        (step movies)
The steps are: unpack, copy, scenes, packs, sound, movies. A step whose output is there is not
run again unless --force is given. --work DIR keeps the unpacked disc files (default: a folder
"work" beside this tool; about 150 MB, the movies and sound banks pass through it one at a time).

Every file is checked against policenautsdata.sha1 (the files of the tested build); a file that
differs or is missing is named at the end.

Needs Python 3 with numpy and Pillow, and ffmpeg on the PATH (for the movies). Nothing here
contains game data.
"""
import argparse
import concurrent.futures
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RAW, USER = 2352, 2048
STEPS = ("unpack", "copy", "scenes", "packs", "sound", "movies")
DPKS = ("DATA", "DEV", "FONT", "GAME1", "GAME2", "GAME3", "PAK", "PROG", "SHOTPAC")
PACS = ("CARANIM1", "CARANIM2", "CARANIM3", "CARCHAR1", "CARCHAR2", "CARCHAR3", "LBYCHAR", "MASCHAR", "TOKUCHAR")
EXTRA_PAKS = ("MASQ_1", "MBOMBPS")              # packs without scripts that the engine still loads


def msf(s):
    m, sec, f = (int(x) for x in s.split(":"))
    return (m * 60 + sec) * 75 + f


def data_track(cue):
    """-> (path, sector size, user data offset in a sector, byte offset of the track in the file)"""
    folder, path = os.path.dirname(os.path.abspath(cue)), None
    lines = open(cue, encoding="latin1").read().splitlines()
    for i, line in enumerate(lines):
        w = line.split()
        if w and w[0] == "FILE":
            path = os.path.join(folder, re.search(r'FILE\s+"?(.+?)"?\s+\w+\s*$', line.strip()).group(1))
        elif w and w[0] == "TRACK":
            if w[2] not in ("MODE1/2352", "MODE1/2048", "MODE2/2352"):
                sys.exit(f"{cue}: track 1 is {w[2]}, expected a MODE1 data track (is this a Saturn disc?)")
            if not os.path.exists(path):
                sys.exit(f"{cue}: {path} not found")
            index = next((msf(x.split()[2]) for x in lines[i + 1:] if x.split()[:2] == ["INDEX", "01"]), 0)
            size = USER if w[2] == "MODE1/2048" else RAW
            return path, size, {"MODE1/2352": 16, "MODE2/2352": 24, "MODE1/2048": 0}[w[2]], index * size
    sys.exit(f"{cue}: no track found")


class Disc:
    """the ISO 9660 file system of a disc's data track"""
    def __init__(self, cue):
        self.cue = cue
        path, self.size, self.skip, self.base = data_track(cue)
        self.f = open(path, "rb")
        if self.read(16, 6)[1:6] != b"CD001":
            sys.exit(f"{cue}: track 1 has no ISO 9660 file system")
        self.files = dict(self._walk(*self._ext(self.read(16, USER)[156:190]), "/"))

    def read(self, lba, n):
        out = bytearray()
        if self.size == USER:
            self.f.seek(self.base + lba * USER)
            return self.f.read(n)
        while len(out) < n:
            self.f.seek(self.base + lba * RAW + self.skip)
            out += self.f.read(USER)
            lba += 1
        return bytes(out[:n])

    @staticmethod
    def _ext(rec):
        return struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0]

    def _walk(self, lba, size, prefix):
        d, i = self.read(lba, size), 0
        while i < len(d):
            n = d[i]
            if n == 0:
                i = (i // USER + 1) * USER
                continue
            rec = d[i:i + n]
            i += n
            name = rec[33:33 + rec[32]]
            if name in (b"\0", b"\1"):
                continue
            name = name.decode("latin1").split(";")[0].upper()
            if rec[25] & 2:
                yield from self._walk(*self._ext(rec), prefix + name + "/")
            else:
                yield prefix + name, self._ext(rec)

    def get(self, path):
        if path not in self.files:
            sys.exit(f"{self.cue}: {path} is not on this disc")
        return self.read(*self.files[path])

    def save(self, path, out):
        """copy one file off the disc without holding it in memory"""
        lba, size = self.files[path]
        with open(out, "wb") as f:
            while size > 0:
                n = min(size, 512 * USER)
                f.write(self.read(lba, n))
                lba += 512
                size -= n


def which_disc(d):
    """1, 2 or 3 by the sound bank the disc carries"""
    for n in (1, 2, 3):
        if f"/NAUTS/PN_BGM{n}.PAC" in d.files:
            return n
    sys.exit(f"{d.cue}: no /NAUTS/PN_BGMn.PAC -- not a Policenauts (Saturn) disc")


def dpk(blob, outdir):
    """unpack a DIRF archive: 'DIRF', u32 count at 0x0C, entries of 0x18 bytes from 0x20 (name[12], offset, size, sum)"""
    if blob[:4] != b"DIRF":
        sys.exit("not a DIRF archive")
    os.makedirs(outdir, exist_ok=True)
    n = struct.unpack_from(">I", blob, 12)[0]
    for k in range(n):
        e = blob[0x20 + k * 0x18:0x38 + k * 0x18]
        off, size = struct.unpack_from(">II", e, 12)
        with open(os.path.join(outdir, e[:12].split(b"\0")[0].decode("latin1")), "wb") as f:
            f.write(blob[off:off + size])
    return n


def sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def tool(name, *args, quiet=True):
    r = subprocess.run([sys.executable, os.path.join(HERE, name + ".py"), *map(str, args)],
                       stdout=subprocess.PIPE if quiet else None, stderr=subprocess.STDOUT if quiet else None, text=True)
    if r.returncode:
        sys.exit(f"{name}.py {' '.join(map(str, args))} failed:\n{r.stdout or ''}")
    return r.stdout or ""


def last_line(text):
    lines = text.strip().splitlines()
    return lines[-1] if lines else ""


def step_unpack(a, discs, d1):
    for name in DPKS:
        n = dpk(discs[1].get(f"/NAUTS/{name}.DPK"), os.path.join(d1, name))
        print(f"  {name}.DPK: {n} files")


def step_copy(a, discs, d1):
    for g in ("GAME1", "GAME2", "GAME3"):
        os.makedirs(os.path.join(a.out, g), exist_ok=True)
        for f in sorted(os.listdir(os.path.join(d1, g))):
            if f.upper().endswith(".SZ"):
                shutil.copyfile(os.path.join(d1, g, f), os.path.join(a.out, g, f))
    shutil.copyfile(os.path.join(d1, "PROG", "ITP.BIN"), os.path.join(a.out, "ITP.BIN"))
    os.makedirs(os.path.join(a.out, "PAK"), exist_ok=True)
    for f in ("CREDITSS.PAK", "MASQ_2.TIM"):
        shutil.copyfile(os.path.join(d1, "PAK", f), os.path.join(a.out, "PAK", f))
    print("  scripts, ITP.BIN, PAK")


def step_scenes(a, discs, d1):
    out, tmp = os.path.join(a.out, "Scenes"), os.path.join(a.work, "scenes")
    os.makedirs(out, exist_ok=True)
    print("  " + last_line(tool("scene", "convert", os.path.join(d1, "DATA"), tmp)), flush=True)
    for f in sorted(os.listdir(tmp)):                # the converter also writes PNGs to look at: not for the Amiga
        if f.endswith((".pnp", ".are", ".ovl")):
            shutil.copyfile(os.path.join(tmp, f), os.path.join(out, f))
    shutil.rmtree(tmp)
    print("  " + last_line(tool("mouth", "convert", os.path.join(d1, "DATA"), out)), flush=True)
    print("  " + last_line(tool("mouth", "eyes", os.path.join(d1, "DATA"), out)), flush=True)   # the blink


def step_packs(a, discs, d1):
    os.environ["PN_DISPLAY"] = os.path.join(d1, "PROG", "DISPLAY.BIN")   # pak.py runs the game's own unpacker from it
    out, pakdir, shot = os.path.join(a.out, "Packs"), os.path.join(d1, "PAK"), os.path.join(d1, "SHOTPAC")
    os.makedirs(out, exist_ok=True)
    print("  effect packs: " + last_line(tool("pak", "export", pakdir, os.path.join(d1, "DATA"), out)), flush=True)
    sys.path.insert(0, HERE)
    import pak
    for n in EXTRA_PAKS:
        with open(os.path.join(out, n + ".pnk"), "wb") as f:
            f.write(pak.export(open(os.path.join(pakdir, n + ".PAK"), "rb").read())[0])
    tool("shotss", pakdir, out)
    for n in PACS:
        tool("pac", "export", os.path.join(shot, n + ".PAC"), os.path.join(out, n + ".pnc"))
    tool("shotpac", "export", shot, out)
    tool("bmpac", shot, os.path.join(out, "BOMBCHAR.pnc"))
    tool("carchase", d1, os.path.join(out, "CARCHASE.bin"))
    tool("yougo", "--tbl", os.path.join(d1, "FONT", "YOUGO.TBL"), "--dat", os.path.join(d1, "FONT", "YOUGO.DAT"),
         "--out", os.path.join(out, "YOUGO.bin"))
    tool("textfont", "tags", os.path.join(d1, "GAME1", "NAMEID1.DAT"), os.path.join(out, "NAMETAGS.bin"))
    # the insect sheet of the masquerade scene: 16x6 little-endian 15-bit words inside MASQ1.BIN
    words = struct.unpack("<96H", open(os.path.join(d1, "PROG", "MASQ1.BIN"), "rb").read()[0x2210:0x2210 + 192])
    o = bytearray()
    for v in words:
        r, g, b = v & 31, v >> 5 & 31, v >> 10 & 31
        o += struct.pack(">H", (r << 11 | (g << 1 | g >> 4) << 5 | b) or 1) if v else b"\0\0"
    with open(os.path.join(out, "MASQ1INS.bin"), "wb") as f:
        f.write(b"PNI1" + struct.pack(">HH", 16, 6) + o)
    rb = os.path.join(d1, "FONT", "KPRFONT.RB")      # the game's own font: story text and menu bubbles
    tool("kprfont", "text", rb, os.path.join(out, "TEXTFONT.bin"))
    tool("kprfont", "bubble", rb, os.path.join(out, "BUBFONT.bin"))
    print(f"  {len(os.listdir(out))} files in Packs")


def step_sound(a, discs, d1):
    tmp = os.path.join(a.work, "snd")
    os.makedirs(tmp, exist_ok=True)
    for n in (1, 2, 3):
        out = os.path.join(a.out, "Sound" if n == 1 else f"Sound{n}")
        os.makedirs(out, exist_ok=True)
        for bank, cmd, prefix in (("BGM", "extract", "B"), ("VOX", "extract", "V"), ("SE", "extract-se", "E")):
            pac = os.path.join(tmp, f"PN_{bank}{n}.PAC")
            discs[n].save(f"/NAUTS/PN_{bank}{n}.PAC", pac)
            tool("snd", cmd, pac, os.path.join(d1, "DEV", f"PCM{bank}{n}.TBL"), out, prefix)
            os.remove(pac)
        print(f"  disc {n}: {len(os.listdir(out))} sound files", flush=True)
    shutil.rmtree(tmp)


def one_movie(job):
    cue, path, out, font = job
    name = os.path.basename(path)[:-4]
    base = os.path.join(out, name)
    if os.path.exists(base + ".pnv") and os.path.exists(base + ".pna"):
        return name + " (there already)"
    mov = base + ".MOV.tmp"
    Disc(cue).save(path, mov)
    try:
        tool("movie", mov, base + ".tmp")
        os.replace(base + ".tmp.pna", base + ".pna")
        if font:
            tool("movsub", "sub", mov, font, base + ".sub")
            if struct.unpack(">H", open(base + ".sub", "rb").read()[4:6])[0] == 0:
                os.remove(base + ".sub")                 # a movie without text
        os.replace(base + ".tmp.pnv", base + ".pnv")     # last: the mark that this movie is done
    finally:
        os.remove(mov)
        for e in (".tmp.pal.png",):
            if os.path.exists(base + e):
                os.remove(base + e)
    return name


def step_movies(a, discs, d1):
    if not shutil.which("ffmpeg"):
        sys.exit("the movies need ffmpeg on the PATH (https://ffmpeg.org)")
    out, font = os.path.join(a.out, "Movies"), os.path.join(a.work, "subfont.json")
    os.makedirs(out, exist_ok=True)
    tool("kprfont", "json", os.path.join(d1, "FONT", "KPRFONT.RB"), font)   # the subtitles are drawn with the text font
    jobs, seen = [], set()
    for n in (1, 2, 3):
        for p in sorted(discs[n].files):
            if p.startswith("/NAUTS/MOVIE/") and p.endswith(".MOV") and p not in seen:
                seen.add(p)
                jobs.append((discs[n].cue, p, out, font))
    print(f"  {len(jobs)} movies, {a.jobs} at a time (this takes a while)", flush=True)
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as ex:
        for k, name in enumerate(ex.map(one_movie, jobs), 1):
            print(f"  {k}/{len(jobs)} {name}", flush=True)
    for e in (".pnv", ".pna", ".sub"):               # the opening demo is also started by its own icon
        if os.path.exists(os.path.join(out, "OPDEMO" + e)):
            shutil.copyfile(os.path.join(out, "OPDEMO" + e), os.path.join(a.out, "OPDEMO" + e))


def check(out):
    ref = [line.split(None, 1) for line in open(os.path.join(HERE, "policenautsdata.sha1")).read().splitlines() if line.strip()]
    miss, bad = [], []
    for k, (h, rel) in enumerate(ref):
        p = os.path.join(out, *rel.split("/"))
        if not os.path.exists(p):
            miss.append(rel)
        elif sha1(p) != h:
            bad.append(rel)
    known = {rel for _, rel in ref}
    extra = sorted(os.path.relpath(os.path.join(r, f), out).replace(os.sep, "/") for r, _, fs in os.walk(out) for f in fs
                   if os.path.relpath(os.path.join(r, f), out).replace(os.sep, "/") not in known
                   and not r.endswith("Save") and "/" in os.path.relpath(os.path.join(r, f), out).replace(os.sep, "/"))
    print(f"\nchecked against the tested build: {len(ref) - len(miss) - len(bad)} of {len(ref)} files are the same")
    for title, lst in (("differ", bad), ("missing", miss), ("not in the tested build", extra)):
        if lst:
            print(f"{len(lst)} {title}: {' '.join(lst[:40])}{' ...' if len(lst) > 40 else ''}")
    return not (miss or bad)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cue", nargs="*", help="the three discs' .cue files, in any order")
    ap.add_argument("--out", help="the Policenauts drawer to fill (default: the one beside this tool's drawer)")
    ap.add_argument("--work", default=os.path.join(HERE, "work"))
    ap.add_argument("--steps", default=",".join(STEPS), help="comma-separated: " + ", ".join(STEPS))
    ap.add_argument("--force", action="store_true", help="run a step even if its output is there")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2), help="movies converted at a time")
    ap.add_argument("--check", metavar="DRAWER", help="only compare DRAWER with the tested build")
    a = ap.parse_args()
    if a.check:
        return 0 if check(a.check) else 1
    if len(a.cue) != 3:
        ap.error("give the three discs' .cue files")
    if not a.out:                                    # as the engine package unpacks: the drawer beside this tool
        a.out = os.path.join(os.path.dirname(HERE), "Policenauts")
        if not os.path.exists(os.path.join(a.out, "pngame")):
            sys.exit(f"no Policenauts drawer at {a.out}: unpack the whole package, or give --out")
    steps = a.steps.split(",")
    if set(steps) - set(STEPS):
        ap.error("unknown step: " + " ".join(sorted(set(steps) - set(STEPS))))
    discs = {}
    for c in a.cue:
        d = Disc(c)
        discs[which_disc(d)] = d
    if len(discs) != 3:
        sys.exit("these are not the three different discs: found disc " + ", ".join(str(n) for n in sorted(discs)))
    os.makedirs(a.out, exist_ok=True)
    os.makedirs(a.work, exist_ok=True)
    d1 = os.path.join(a.work, "d1")
    for s in STEPS:
        if s not in steps:
            continue
        mark = os.path.join(a.work, "done." + s)
        if os.path.exists(mark) and not a.force:
            print(f"{s}: done before (--force runs it again)")
            continue
        if s != "unpack" and not os.path.exists(os.path.join(a.work, "done.unpack")):
            sys.exit(f"{s}: the disc files are not unpacked yet -- run the step unpack first")
        print(f"{s}:", flush=True)
        globals()["step_" + s](a, discs, d1)
        open(mark, "w").close()
    ok = check(a.out)
    print(f"\n{a.out}: done -- with the engine's files this drawer is the game; copy it to the Amiga.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
