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
- **An Amiga** with AmigaOS 3.x, a 68060 at 50 MHz (the target; a 68040 at 40 MHz may do,
  untested), an RTG card (Picasso96 / CyberGraphX, 15 bit or more) and AHI. Developed on an
  A4000 with a 68060 and a ZZ9000. This is a Saturn game: a 68030 starts it but cannot keep up.

## Making the game

1. Unpack the engine archive on your Mac or PC. It holds the `Policenauts` drawer (the engine,
   without game data) and `Policenauts-DataTool` (this repository's `datatool/`).
2. Open a terminal in `Policenauts-DataTool` and run:

   ```
   python3 mkpolicenautsdata.py path/to/disc1.cue path/to/disc2.cue path/to/disc3.cue
   ```

   The three .cue files may come in any order. The tool unpacks disc 1's archives, converts the
   scenes, the effect packs, the action scenes' art, the fonts and the sound of all three discs,
   and then the movies, which take by far the longest. A step that is done is not run again
   (`--force` does); `--steps unpack,copy,scenes,packs,sound` leaves the movies out. With a clone
   of this repository, add `--out path/to/Policenauts`.

   At the end every file is compared with `policenautsdata.sha1`, the checksums of the tested
   build, and any file that differs or is missing is named. `--check DRAWER` only does that
   comparison.
3. Copy the `Policenauts` drawer and `Policenauts.info` to the Amiga. The drawer must stay
   writable, because the saves go there. Then double-click one of these:
   - **PlayGame:** a 320x240 screen of its own. The fastest.
   - **Policenauts_Window:** a window on an RTG Workbench (15 bit or more). As fast.
   - **Policenauts_Window2x**, **Policenauts_Window4x:** the same window at two or four times
     the size (640x480, 1280x960).
   - **PlayGame2x**, **PlayGame4x:** a screen of its own at 640x480 or 1280x960 with the picture
     enlarged, for monitors that cannot show 320x240.

   The enlarged sizes are slow: four or sixteen times the pixels go to the graphics card. On an
   A4000 with a ZZ9000 a busy scene runs at under half speed at 2x. On a pVision card they stall
   the machine; use the plain window there.

## What is still missing

- **The engine** is not published yet.

## License

MIT, see [LICENSE](LICENSE), for the tools in this repository. Policenauts is © Konami. The
English translation is the work of the Junker HQ team.
