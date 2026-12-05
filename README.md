# Policenauts for the Amiga

**[Policenauts](https://en.wikipedia.org/wiki/Policenauts)** (Konami, 1996) is Hideo Kojima's
adventure after Snatcher. It was never released outside Japan; the Junker HQ fan translation made
it playable in English. This project runs the Sega Saturn version with that English patch on
**AmigaOS 3.x**: a new engine for the 68k that plays the game's own scripts, pictures, movies,
music and voices. No emulator.

This is a **test version** (0.9.2, December 2026). The whole story can be played, but it has not
been played from start to finish on an Amiga yet: see
[What works and what doesn't](#what-works-and-what-doesnt).

This repository holds the **DataTool**: the script that makes the game's data from **your own
three discs**. The Amiga engine comes as a download under [Releases](../../releases). Neither
contains anything of Konami's or of Junker HQ's: no code, no pictures, no sound, no text. Without
your own discs there is no game.

## What's new in 0.9.2

- **Faces blink**, with the original's timing.
- **The glossary remembers** what you have read: it is kept in your saves.
- **The shooting scenes** (floor 20, the mass driver, the lobby) show the original's life gauge,
  bullets and crosshair.
- Music pauses and resumes where the story asks for it, and effect overlays draw faster.

**Coming from 0.9.1:** replace `pngame`, `pnplay` and the start icons in your `Policenauts`
drawer and keep your saves. Run the DataTool's scenes step once more for the eye pictures:

```
python3 mkpolicenautsdata.py disc1.cue disc2.cue disc3.cue --steps unpack,scenes --force
```

Saves from earlier versions load and start with an empty glossary.

## What you need

- **Policenauts for the Sega Saturn**, all three discs, as bin/cue images, with the
  **Junker HQ English patch v1.0.1** applied. Only the data track of each disc is read.
- **Python 3 with numpy and Pillow** on a Mac, Linux or Windows PC (`pip install numpy pillow`),
  and **ffmpeg** on the PATH for the movies. About 3 GB of free space.
- **An Amiga** with AmigaOS 3.x, a **68060 at 50 MHz**, a graphics card (Picasso96 or
  CyberGraphX, 15 bit or more), AHI and about 2.5 GB free on a hard drive. This is a Saturn game
  with a lot of full-motion video: a 68040 at 40 MHz may do (untested), a 68030 starts it but
  cannot keep up.

## Making the game

1. Download the engine archive from [Releases](../../releases) and unpack it on your Mac or PC.
   It holds the `Policenauts` drawer (the engine, without game data) and `Policenauts-DataTool`
   (this repository's `datatool/`).
2. Open a terminal in `Policenauts-DataTool` and run:

   ```
   python3 mkpolicenautsdata.py path/to/disc1.cue path/to/disc2.cue path/to/disc3.cue
   ```

   The three discs may come in any order. The tool fills the `Policenauts` drawer: it unpacks the
   discs' archives and converts the scenes, the effects, the action scenes' art, the fonts, the
   sound and the movies. That took under five minutes on a recent Mac. At the end every file is
   checked against `policenautsdata.sha1`, the checksums of the tested build, and any file that
   differs or is missing is named.
3. Copy the `Policenauts` drawer and `Policenauts.info` to the Amiga. The drawer must stay
   writable, because the saves go there. Then double-click one of the start icons.

With a clone of this repository instead of the archive, add `--out path/to/Policenauts`. A step
that is done is not run again (`--force` does), `--steps` picks single steps, and `--check DRAWER`
only compares a drawer with the checksums. `python3 mkpolicenautsdata.py --help` lists it all.

## Start icons

| Icon | |
|---|---|
| **PlayGame** | a 320x240 screen of its own; the fastest |
| **Policenauts_Window** | a window on the Workbench (15 bit or more); as fast |
| **Policenauts_Window2x**, **Policenauts_Window4x** | the same window at two or four times the size |
| **PlayGame2x**, **PlayGame4x** | a screen of its own at 640x480 or 1280x960 with the picture enlarged |
| **PlayOPDEMO** | only plays the opening demo movie |

- **If the monitor stays dark with PlayGame**, it cannot show the 320x240 screen mode. Use
  Policenauts_Window.
- **The enlarged sizes are slow.** Four or sixteen times the pixels go to the graphics card. Use
  them for looking, not for playing, and not at all on a slow card (see the table below).
- In a window on a 15- or 16-bit Workbench the movies play inside the window. On a 24- or 32-bit
  Workbench they open a 320x240 screen of their own.

## How it runs

Seen on real machines and one emulator. "Full speed" is a busy scene (the shuttle cockpit) measured against the
clock.

| Machine | Start icon | |
|---|---|---|
| A4000, 68060 at 50 MHz, ZZ9000 | PlayGame, Policenauts_Window | full speed; movies play; the first act played; the three shooting scenes run |
| A4000, 68060 at 50 MHz, ZZ9000 | PlayGame2x | under half speed in a busy scene |
| A3000, 68060 at 50 MHz, ZZ9000 | Policenauts_Window2x | starts, the intro and the opening demo play; not timed |
| A1200, 68060 (TF1260), pVision | Policenauts_Window | full speed; a movie shows about 15 of its 24 pictures a second, the sound stays in step |
| A1200, 68060 (TF1260), pVision | the enlarged sizes | stall the machine: do not use them with this card |
| A1200, 68030 (ACA1234), pVision | PlayGame | title and text at full speed; movies are a slide show under their sound |
| FS-UAE, 68040, uaegfx (emulated) | Policenauts_Window | the 0.9.2 changes seen working: blink, glossary in saves, the shooting scenes; too slow to judge speed |

A real 68040 has not been tested. The DataTool has been run on a Mac only.

## Playing

| | |
|---|---|
| Mouse | point at things and people; the left button chooses |
| Right mouse button | back, or the Move / System menu where there is no way back |
| Return, Space | the next page of text |
| Help | the glossary |
| Esc, or the window's close gadget | quit (asks first); Y quits and keeps your progress in file 20 |

Many people only offer *Look* at first; *Talk* comes after you have looked. Saving and loading
are in the game's own System menu. Voices are on; `pngame TEXT` in a Shell starts without them.

## What works and what doesn't

- **Works:** the story's scenes, texts, menus and glossary, the movies with the patch's
  subtitles, music, voices and effects, saving and loading, the change between the three discs
  (no swapping: all three are on the hard drive), and the action parts: the shooting scenes, the
  shooting trainer, the bomb and the car chase.
- **Not checked:** nobody has played it from the first scene to the last on an Amiga yet. A
  test program on the Mac walks the scripts from start to end, and the Amiga has loaded a save
  from a later act, but that is not the same.
- **Never seen on an Amiga yet:** discs 2 and 3 in real play, and the action scenes played by
  hand to the end.

If something goes wrong, `pngame.log` in the game's drawer says what the game did. Please send
it along with your Amiga's configuration (CPU, graphics card, Workbench screen mode) and the
start icon you used: [Issues](../../issues).

## Related projects

- **[Snatcher for the Amiga](https://github.com/thomas-luebker/snatcher-for-amiga):** Kojima's
  earlier adventure, the English Sega CD version, native on AmigaOS 3.x (AGA, OCS/ECS or RTG).
  This project follows its model: an engine without game data, and a DataTool for your own disc.
- **[Snatcher CD-ROMantic in English](https://github.com/thomas-luebker/snatcher-pce-en-build):**
  builds an English version of the PC Engine release from discs you own.
- **[OpenRCT2 for the Amiga](https://github.com/thomas-luebker/openrct2-amiga):** RollerCoaster
  Tycoon 2 on 68k AmigaOS 3.x with a graphics card and AHI.
- **[amimcp](https://github.com/thomas-luebker/amimcp):** the tool that let this port be tested
  on real Amigas over the network: shell, files, screen capture, mouse and keyboard.
- **[amipkg](https://github.com/thomas-luebker/amipkg):** a package manager for AmigaOS 3.x.
- **[Amigo](https://github.com/thomas-luebker/Amigo):** the Amiga on iPad, iPhone and Apple
  Silicon Macs.

## Notes

- *Policenauts* is © Konami. This project is not affiliated with or endorsed by Konami. It is a
  fan port for people who own the original discs.
- The English text and subtitles are the work of the Junker HQ translation team. They are not
  part of this project either: the DataTool reads them from your own patched discs.

## License

The DataTool scripts in this repository are released under the [MIT License](LICENSE). The
engine binaries under Releases are free to download and use with your own discs. *Policenauts*
itself, its code, pictures, music and text, belongs to Konami and is not part of this project.
