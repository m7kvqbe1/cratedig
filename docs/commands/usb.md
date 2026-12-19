---
title: crate usb
summary: Export the playlists and their audio to a USB stick for Pioneer CDJ and XDJ players.
command: usb
---

## Usage

<!-- crate:usage -->

## Options

<!-- crate:options -->

- Give the stick or `--stage DIR`, never both. The stick is the folder it is mounted at, such as `/Volumes/MYSTICK`, and must be the root of the volume.
- `--dry-run`, `--backups` and `--restore` can't be combined. With none of them, the command writes the stick.
- `--restore` goes after the stick: `crate usb /Volumes/MYSTICK --restore`. `TIME` is a backup's time as `--backups` lists it. The start of one is enough, such as `20261217`, as long as only one backup begins that way.
- `--workers` sets how many FLAC and ALAC files are converted to AIFF at once. It is 4 by default, or the number of processor cores your Mac has if that is fewer.
- `--stage` writes the same layout into an ordinary folder, for testing. The checks on a stick's format don't apply to it, and there is nothing to eject.

> [!WARNING]
> `--prune` lets a write take off as many tracks as the playlists no longer hold, and any file in the stick's `Contents` folder that Crate didn't put there. Cues you set on the deck for those tracks go with them. Read the `Remove:` list from a dry run first. It never reaches your music: Crate won't write to a stick that holds one of your music folders, with `--prune` or without.

## What it does

It writes your crates, mix and role playlists and saved runs onto the stick as a library the players read, with the audio beside it. It needs the playlists [crate cluster](cluster.md) makes, and baken to do the writing.

- Only what changed is written. Audio already on the stick is kept, and a write that was stopped carries on when you run the same command again.
- FLAC and ALAC go on as AIFF unless you choose `--format mp3`. [AIFF or MP3](../decks/aiff-or-mp3.md) explains the choice.
- Before it replaces the library on the stick, it keeps a copy of the old one on your Mac. [Backups](../decks/backups.md) covers listing and restoring them.
- It refuses to write while rekordbox is running.

[Writing a stick](../decks/writing-a-stick.md) is the full guide, including how to format the stick.

## Examples

See what a write would do, without touching the stick:

```console
$ crate usb /Volumes/MYSTICK --dry-run
```

Write the stick:

```console
$ crate usb /Volumes/MYSTICK
```

Write the stick, converting two FLAC or ALAC files at a time:

```console
$ crate usb /Volumes/MYSTICK --workers 2
```

Write every track as a 320 kbps MP3:

```console
$ crate usb /Volumes/MYSTICK --format mp3
```

Write the stick's layout into a folder, to look at what Crate would put on a stick:

```console
$ crate usb --stage ~/crate-stick
```

List the backups of the stick's library, then put back the one taken at a given time:

```console
$ crate usb /Volumes/MYSTICK --backups
$ crate usb /Volumes/MYSTICK --restore 20261217-104300
```

## What a dry run prints

`--dry-run` plans the write and prints the plan, and writes nothing to the stick. It ends with exit status 0 even when it lists reasons under `Would refuse:`, so read the output.

```text
Export to /Volumes/MYSTICK (MYSTICK)
  1204 tracks: keep 1180, copy 14, convert 10, remove 2
  needs 1.6 GB, 20.3 GB free
  converts 512.0 MB in 2 batches, each cleared from your Mac once on the stick
  backs up 3.4 MB of the library to your Mac first
Remove:
  /Users/you/Music/Example Artist - Old Track.mp3
  /Users/you/Music/Another Artist - Another Old Track.flac
```

| Line | What it means |
| --- | --- |
| `keep` | Tracks already on the stick that haven't changed |
| `copy` | Tracks to be copied as they are |
| `convert` | Tracks to be converted on the way. With `--format mp3`, every track that isn't on the stick yet is counted here |
| `remove` | Tracks to be taken off because your playlists no longer hold them, plus files in `Contents` that Crate didn't put there |
| `needs`, `free` | Space the write needs on the stick, and the space it has |
| `converts` | Shown when FLAC or ALAC files will be converted to AIFF on your Mac first |
| `backs up` | Shown when the stick already holds a library |

With `--stage`, the first line ends `(a staging folder)` in place of the stick's name.

Up to three lists follow, each only when it has something in it:

- `Remove:` names each track and file that would be taken off.
- `Warnings:` are things to know that don't stop the write, such as a partition type that hasn't been tried on a real player, or a track that can't be read.
- `Would refuse:` gives each reason the real write would stop. The reasons are the ones under [Errors](#errors).

## What a write prints

Progress goes to standard error while it works: the step, how far through it is, and the file when it is converting one.

```text
planning 0/1204
converting 3/10  /Users/you/Music/Example Artist - Example Track.flac
 writing 310/1204
```

The steps are `planning`, `converting`, `reading the stick's waveforms` and `writing`. When the conversions don't fit on your Mac in one go, the last three are followed by the batch, as in `converting batch 1 of 3`.

Then the result:

```text
Exported 1204 tracks to /Volumes/MYSTICK: 14 copied, 10 transcoded, 1180 kept, 2 removed, 24 analysed
Kept a copy of the old library on your Mac in /Users/you/.crate/device/<stick>/backups/20261219-140212-482911
Cleared rekordbox's copy of the library: 3 files
Eject MYSTICK before unplugging it.
```

`transcoded` counts the tracks that were converted, and `analysed` the tracks whose waveforms were worked out from the audio this time. The `Kept a copy` and `Cleared` lines appear only when there was something to keep or clear. Any warnings are listed under `Warnings:` before the last line. With `--stage` there is no `Eject` line.

## What --backups and --restore print

`--backups` lists the copies of the stick's library kept on your Mac, newest first, with the time to give `--restore`, when it was taken, its size and what it holds:

```text
Backups of the library on MYSTICK, newest first, kept in /Users/you/.crate/device/<stick>/backups:
  20261219-140212-482911  19 Dec 2026 14:02:12     3.4 MB  export.pdb, exportExt.pdb
  20261217-104300-118204  17 Dec 2026 10:43:00     3.9 MB  export.pdb, exportExt.pdb, rekordbox's OneLibrary copy
Put one back with crate usb /Volumes/MYSTICK --restore TIME, or leave out TIME for the newest.
```

When there are none:

```text
There are no backups of the library on MYSTICK yet: Crate takes one each time it replaces the library.
```

`--restore` puts one back and says what it did:

```text
Restored the library on MYSTICK from the backup taken 17 Dec 2026 10:43:00
Kept the library it replaced on your Mac in /Users/you/.crate/device/<stick>/backups/20261219-151004-220915: crate usb /Volumes/MYSTICK --restore 20261219-151004-220915 puts it back
rekordbox's OneLibrary copy stays on your Mac in /Users/you/.crate/device/<stick>/backups/20261217-104300-118204, so a OneLibrary player can't read an out-of-date library
3 of the 1204 tracks in the restored library aren't on MYSTICK any more, so the deck will list them but can't play them
Eject MYSTICK before unplugging it.
```

The first line is always there, and the last whenever it is a stick and not a `--stage` folder. The others appear when the stick held a library to keep, when the backup holds rekordbox's OneLibrary copy, and when some of the restored library's tracks are no longer on the stick.

## Stopping it

Press <kbd>Ctrl</kbd>+<kbd>C</kbd> once during a write and Crate finishes the conversions already under way, then stops:

```text
Stopping once the tracks already converting finish; press Ctrl-C again to stop at once
```

The command then ends with exit status 1 and a line that says where it stopped, such as:

```text
Export stopped after converting 6 of 10 files. Run the same command again to carry on.
Export stopped while writing, so the stick may hold a half-written track: write it again before you play from it. Run the same command again to carry on.
```

A second <kbd>Ctrl</kbd>+<kbd>C</kbd> stops it at once, with a Python error trace.

> [!WARNING]
> A write stopped part way can leave a track on the stick half written. Run the same command again and let it finish before you play from the stick.

## Errors

A write that can't go ahead ends with `Couldn't export:` and each reason on a line of its own. `--backups` and `--restore` do the same under `Couldn't list the backups:` and `Couldn't restore:`.

```text
Couldn't export:
  rekordbox is running: quit it first, because it rewrites any device library it can see
  /Volumes/MYSTICK/Music is not the root of a volume: export to /Volumes/MYSTICK instead
```

| Reason | What to do |
| --- | --- |
| `rekordbox is running: quit it first, because it rewrites any device library it can see` | Quit rekordbox |
| `… is not the root of a mounted volume` | Check the stick is plugged in and the path is right |
| `… is not the root of a volume: export to … instead` | Use the path it gives |
| `MYSTICK is …, and only FAT16 or FAT32 sticks work in every Pioneer player` | Format the stick as MS-DOS (FAT32). The message names the format the stick has now |
| `MYSTICK is HFS+, where players like the CDJ-3000 can't find Crate's library: format it as MS-DOS (FAT32), which every player reads` | Format the stick as MS-DOS (FAT32) |
| `MYSTICK is read-only` | Use a stick your Mac can write to |
| `MYSTICK holds your music folder /Volumes/MYSTICK/Contents, and Crate won't write to it because writing could remove that music: copy the music to your Mac or another drive and use that folder instead, or use another stick` | Copy the music off the stick and use that folder instead, or use another stick. `--prune` doesn't override it |
| `/Users/you/Music/stage is inside your music folder /Users/you/Music, and Crate won't write to it because writing could remove that music: write somewhere outside your music folders` | Give `--stage` a folder outside your music folders |
| `MYSTICK needs 31.2 GB but has 20.3 GB free` | Shown by a dry run. Make room, or use a bigger stick |
| `there are no playlists yet: run crate cluster first` | Run [crate cluster](cluster.md) or [crate all](all.md) |
| `another export to this stick is already running` | Wait for the other write, in Terminal or the app, to finish |
| `converting a FLAC or ALAC file to AIFF needs up to … on your Mac, but it has … free` | Free some space on your Mac, or use `--format mp3` |
| `backing up the library on MYSTICK needs … on your Mac, but it has … free` | Free some space on your Mac |
| `this would remove 240 of the 1204 tracks on MYSTICK, with any cues set on the deck: check the music is reachable and the playlists are the ones you meant` | Plug in the drive your music is on, or check the playlists. If you do mean it, add `--prune` |
| `MYSTICK holds 12 files Crate didn't put there, which writing would remove: use another stick, or move them off it` | Move the files off, use another stick, or add `--prune` to remove them |
| `Crate needs ffmpeg. Install it with Homebrew: brew install ffmpeg` | Install ffmpeg |
| `Crate needs baken to write USB sticks. Install it with Homebrew: brew install M-Igashi/tap/baken` | Install baken |
| `… is the root of MYSTICK: export to it with crate usb …` | You gave `--stage` a stick. Leave `--stage` out |

Two of these are guards against losing music from the stick. When either stops a write, the list ends with `pass --prune to remove them anyway`:

- **Too many tracks would go.** The guard trips when a write would remove every track on the stick, or more than a tenth of them and more than five.
- **Files Crate didn't put there.** Any file in the stick's `Contents` folder that Crate has no record of writing.

`--restore` has reasons of its own:

| Reason | What it means |
| --- | --- |
| `there are no backups of the library on MYSTICK yet` | Crate hasn't replaced a library on this stick |
| `there's no backup of the library on MYSTICK taken at 20261201: --backups lists them` | No backup's time starts that way |
| `20261217 matches 2 backups of the library on MYSTICK: give more of the time, as --backups lists it` | Give enough of the time to pick one |
| `the backup taken 17 Dec 2026 10:43:00 can't be put back: …` | The backup is damaged or incomplete. Choose another |

Putting `--restore` before the stick is turned down with `give the stick first, then the time of a backup as --backups lists it, for example 20261217-104300`.

## See also

- [Writing a stick](../decks/writing-a-stick.md)
- [Backups](../decks/backups.md)
- [AIFF or MP3](../decks/aiff-or-mp3.md)
- [Players](../decks/players.md)
- [crate grids](grids.md)
- [Recipes](recipes.md)
