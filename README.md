# Policenauts for the Amiga

**Policenauts** (Konami, 1996), the Sega Saturn version with the Junker HQ English patch, on
**AmigaOS 3.x** with a graphics card: a new engine for the 68k that plays the game's own scripts,
pictures, movies, music and voices. No emulator.

**Work in progress. Not released.** This repository holds the **DataTool**: the script that makes
the game's data from **your own three discs**. Nothing here is Konami's or Junker HQ's: no code,
no pictures, no sound, no text. Without your own discs there is no game.

## What you need

- **Policenauts for the Sega Saturn**, all three discs, as bin/cue images, with the
  **Junker HQ English patch v1.0.1** applied. Only the data track of each disc is read.
- **Python 3 with numpy and Pillow** on a Mac, Linux or Windows PC (`pip install numpy pillow`).
- **ffmpeg** on the PATH, for the movies.
- About 3 GB of free space for the finished game.
- **An Amiga** with AmigaOS 3.x, a 68060 or comparable, an RTG card (Picasso96 / CyberGraphX,
  15 bit or more) and AHI. Developed on an A4000 with a 68060 and a ZZ9000.

## Making the game data

```
cd datatool
python3 mkpolicenautsdata.py disc1.cue disc2.cue disc3.cue --out path/to/Policenauts
```

The three .cue files may come in any order. The tool unpacks disc 1's archives, converts the
scenes, the effect packs, the action scenes' art and the sound of all three discs, and then the
movies, which take by far the longest. `--steps unpack,copy,scenes,packs,sound` leaves the movies
out; a step that is done is not run again (`--force` does).

At the end every file is compared with `policenautsdata.sha1`, the checksums of the tested build,
and any file that differs or is missing is named. `--check DRAWER` only does that comparison.

## What is still missing

- **The fonts.** The game draws its story text, its menu bubbles and the movie subtitles with
  code, not from a font file on the disc. For the tested build they were captured from the game
  running in an emulator. The tool cannot do that on its own yet; without them the engine falls
  back to a system font and the movies have no subtitles.
- **The engine** is not published yet.

## License

MIT, see [LICENSE](LICENSE), for the tools in this repository. Policenauts is © Konami. The
English translation is the work of the Junker HQ team.
