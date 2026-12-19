---
title: crate scan
summary: Find the tracks in your music folders.
command: scan
---

## Usage

<!-- crate:usage -->

## Options

<!-- crate:options -->

There is no option to name the folders. `crate scan` looks in the ones chosen in the app's Library tab, under **Music folders**. [Music folders](../library/music-folders.md) explains how to add and remove them.

## What it does

- It looks through each music folder, and every folder inside it, for `.flac`, `.mp3`, `.aiff`, `.aif`, `.wav` and `.m4a` files. Files whose names start with `._` are skipped.
- It reads each file's tags. Where the artist or title is missing, it works them out from the file name.
- It groups the tracks into releases, ready for [crate discogs](discogs.md).
- A track whose file has gone is taken out of the library, along with its analysis. So is every track in a folder you have removed from **Music folders**.
- Tracks in a music folder that isn't there right now, such as one on a drive that isn't plugged in, are kept. So are tracks in a folder Crate isn't allowed to read, and in a music folder that had tracks and is empty now.

It only reads your music. It never changes, moves or renames a file.

## Examples

Pick up tracks you have added, and notice ones you have removed:

```console
$ crate scan
```

## What it prints

Nothing while it works, then one line. The simplest form:

```text
Found 4,565 tracks
```

More is added when there is more to say:

```text
Found 4,565 tracks, 3 removed
Found 587 tracks; 3,978 more in folders that aren't there
Found 587 tracks; 312 more in folders Crate couldn't read, so check System Settings › Privacy & Security
Found 587 tracks; 312 more in folders that are empty now
Found 12 tracks; 1 release linked to Discogs by their tags
```

| Part | What it means |
| --- | --- |
| `Found 4,565 tracks` | The audio files in the music folders that are there now |
| `3 removed` | Tracks taken out of the library because their files have gone |
| `3,978 more in folders that aren't there` | Tracks kept in the library whose music folder can't be reached at the moment |
| `312 more in folders Crate couldn't read` | Tracks kept in the library because Crate couldn't list their folder, usually because macOS hasn't given it access. [Music folders](../library/music-folders.md#when-a-folder-is-unreadable-or-empty) says what to do |
| `312 more in folders that are empty now` | Tracks kept in the library because their music folder had tracks and now has none, as when a drive comes back under another name |
| `1 release linked to Discogs by their tags` | Releases whose tags carry a Discogs release number or address, which `crate discogs` then fetches directly |

`Found 0 tracks` means no music folders are chosen yet, or there is no audio in them.

## Stopping it

<kbd>Ctrl</kbd>+<kbd>C</kbd> stops it at once, and Python prints an error trace. Nothing from a stopped scan is saved, so run it again.

## See also

- [Music folders](../library/music-folders.md)
- [Formats](../library/formats.md)
- [crate discogs](discogs.md)
- [crate all](all.md)
