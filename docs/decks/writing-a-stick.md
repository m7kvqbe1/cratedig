---
title: Writing a stick
summary: The USB tab writes your crates, Tempo playlists, Roles and runs onto a USB stick, music included, as a library that Pioneer CDJ and XDJ players read directly. Check what a write would do, write, then eject.
---

## Before you start

- Build your crates. Until you have, the tab says `No crates yet. Open Library (Alt+L) and update it first.`
- Quit rekordbox. Crate won't write while it's running, because rekordbox rewrites any device library it can see.
- Format the stick as MS-DOS (FAT32). The next section has the steps.
- Check your player. [Players](players.md) lists which ones read a Crate stick and which need one more step.

The tab's own advice for a first write is `First time? Try a spare stick in the deck before your main one.`

## Format the stick

Every Pioneer player reads MS-DOS (FAT32). Older players like the XDJ-700 can't read exFAT, and none read Mac (APFS) sticks.

1. Open Disk Utility.
2. Choose View › Show All Devices.
3. Select the stick itself, not the volume listed under it.
4. Erase it as MS-DOS (FAT) with the Master Boot Record scheme.

> [!WARNING]
> Erasing a stick deletes everything on it.

What Crate does with a stick depends on its file system:

| File system | What Crate does |
| --- | --- |
| FAT32 or FAT16 | Writes to it |
| Mac OS Extended (HFS+) | Refuses: `MYSTICK is HFS+, where players like the CDJ-3000 can't find Crate's library: format it as MS-DOS (FAT32), which every player reads` |
| exFAT, APFS or anything else | Refuses, naming the file system: `MYSTICK is ExFAT, and only FAT16 or FAT32 sticks work in every Pioneer player` |
| Any, but read-only | Refuses: `MYSTICK is read-only` |

A FAT stick can still be laid out in a way some players may not read. Crate writes to it all the same and shows a note, marked `!`, under **Sound**:

| Note | It ends |
| --- | --- |
| `MYSTICK has no partition table, which some players may not read.` | Erase the whole stick |
| `MYSTICK uses a GUID partition map, which some players may not read.` | Erase the whole stick |
| `MYSTICK isn't the first partition on its stick, and players may read only the first.` | Erase the whole stick |
| `MYSTICK is FAT32 the way a Mac sets it up, which should work.` | Try it in the deck |
| `MYSTICK is set up in a way not yet tried on a real player.` | Try it in the deck |

"Erase the whole stick" is, in full, `Erase the whole stick in Disk Utility with the Master Boot Record scheme to be sure (that deletes everything on it).` "Try it in the deck" is `Try it in the deck before you rely on it.` A stick with none of these notes is laid out the one way that has been tried on a real player.

## Write the stick

1. Plug the stick in and open the **USB** tab (<kbd>Alt</kbd>+<kbd>S</kbd>). The **Sticks** pane lists the sticks and drives your Mac has mounted, each with its file system, its size and its free space. Crate looks again every five seconds, and <kbd>R</kbd> looks at once.
2. Pick the stick with <kbd>↑</kbd> and <kbd>↓</kbd>, or click it. Crate picks the first one it can write to for you. A stick it can't write to has the reason under its name.
3. Under **Sound**, choose **Lossless** or **Smaller**. Each shows about how much new music it would put on the stick you picked, or `no new music`. [AIFF or MP3](aiff-or-mp3.md) explains the choice.
4. Press <kbd>F6</kbd> or <kbd>K</kbd>, or choose **Check first**. Nothing is written.
5. Press <kbd>F5</kbd> or <kbd>W</kbd>, or choose **Write to stick**. Crate asks you to confirm: choose **Write**.
6. When it's done, press <kbd>F7</kbd> or <kbd>E</kbd>, or choose **Eject**, then unplug the stick.

![The USB tab with one FAT32 stick picked, Lossless chosen under Sound, and What a write does listing the tracks to copy, convert, keep and remove](../img/usb-tab-checked.png "The USB tab after Check first")

Below **Sound**, one line says how much room the write needs and how much the stick has, such as `Needs about 1.2 GB · MYSTICK has 28 GB free`. It adds `· not enough room` when the music won't fit, and reads `No new music to copy (writing still updates the playlists)` when every track is already there.

If you have unsaved changes, the confirmation asks `You have unsaved changes. Save them first so MYSTICK gets them?` and its button is **Save and write**.

## What the check shows

**Check first** works out what a write would do without touching the stick. The result appears under **What a write does**:

| Line | What it counts |
| --- | --- |
| **Tracks** | The tracks the stick would hold, and the playlists they're in |
| **Copy as they are** | New or changed tracks that go on unconverted |
| **Convert** | New or changed tracks that are converted on the way. With **Lossless** that's FLAC and ALAC. With **Smaller** it's every one |
| **Already on the stick** | Tracks that haven't changed since the last write, which stay as they are |
| **Remove from the stick** | Tracks that have left your playlists, and files in the stick's `Contents` folder that Crate didn't put there |
| **Back up the old library** | How much Crate copies to your Mac first. Shown when the stick already has a library. See [Backups of a stick](backups.md) |

After a check, the room line drops its "about": the figure is now measured for this stick. Lines marked `!` under the list are warnings, such as a track Crate can't read or how many tracks have no beat grid.

If something would stop the write, the reason is shown above the list and the heading becomes **What a write would do once that's fixed**. The **Output** box gets one of these lines, the second followed by the reasons:

```text
Checked MYSTICK: 842 tracks, 1.2 GB to write
Checked MYSTICK: it can't be written yet
```

The result belongs to the stick and the **Sound** it was made for, so it's hidden when you pick another. Starting a library update clears it.

## While it writes

The tab shows the step Crate is on, how far through it is, and a bar:

| Step | What's happening |
| --- | --- |
| **Reading your tracks** | Working out what has to go on and come off |
| **Converting FLAC and ALAC to AIFF** | Converting on your Mac, with the name of the file it has reached |
| **Reusing the waveforms already on the stick** | Collecting the waveforms of tracks that haven't changed, so they aren't worked out again |
| **Writing to the stick** | Copying music and writing the library |

When the conversion is done in batches, the last three steps repeat for each batch and say which, such as `(batch 2 of 5)`.

Crate writes one stick at a time. You can't update your library while a stick is being written or checked, and you can't write a stick while the library is updating: the tab says `Your library is being updated. You can write to a stick once that's done.`

When the write finishes, the menu bar says `Written to MYSTICK. Eject it before you unplug it.` and **Output** says what was done:

```text
Exported 842 tracks to /Volumes/MYSTICK: 37 copied, 12 transcoded, 793 kept, 3 removed, 49 analysed
Kept a copy of the old library on your Mac in /Users/you/.crate/device/6E5F-1A2B/backups/20261219-140212-482913
Eject MYSTICK before unplugging it.
```

If some tracks couldn't go on, the menu bar says `Written to MYSTICK, but 2 tracks were left off: see USB`, and the tab lists why under `2 tracks were left off MYSTICK.` The **Sticks** pane remembers the last stick you wrote, when, and how many tracks it took.

## What a write changes

The confirmation says it in one sentence: `Crate replaces what it wrote there before, clears rekordbox's OneLibrary copy if there is one, and leaves everything else on the stick alone.`

- The music goes into the stick's `Contents` folder, in a folder for each artist and album. The library goes into `PIONEER`.
- Only music that's new or has changed is copied. Tracks that have left your playlists are taken off.
- A track whose music can't be found, say on a drive that isn't plugged in, stays on the stick as the last write left it.
- Before the old library is replaced, Crate copies it to your Mac. See [Backups of a stick](backups.md).
- Crate tells sticks apart by the volume's ID, not its name, so two sticks called the same thing each keep their own record and backups in `~/.crate/device`.

The writing itself is done by [baken](https://github.com/M-Igashi/baken), which the Mac app comes with.

## When a write would take a lot off

Two things make Crate stop and ask before it writes anything.

### Too many tracks would go

If the write would take off every track Crate put on the stick, or more than a tenth of them and more than five, it stops with:

```text
This would remove 212 of the 842 tracks on MYSTICK, with any cues set on the deck: check the music is reachable and the playlists are the ones you meant
```

### Files Crate didn't put there

Any file in the stick's `Contents` folder that Crate didn't write, such as another rekordbox library's music or tracks copied on by hand, would be removed by a write. Crate stops with:

```text
MYSTICK holds 12 files Crate didn't put there, which writing would remove: use another stick, or move them off it
```

Files elsewhere on the stick, outside `Contents` and `PIONEER`, are left alone. Music in one of your music folders is never counted here: Crate won't write to a stick that holds one at all. See [A stick that holds your music](#a-stick-that-holds-your-music).

### Going ahead anyway

Do what the tab says under the message: `Press F5 to write anyway and take them off MYSTICK.` The confirmation counts the tracks and files together and asks once more:

```text
This write takes 224 tracks off MYSTICK, along with any cues set on the deck for them. Check your music is reachable and your crates are the ones you meant. It keeps a copy of the old library, rekordbox's copy included, on your Mac. Write anyway?
```

Its button is **Remove and write**. Your go-ahead covers that many removals. If more would go by the time Crate writes, it stops and asks again.

> [!WARNING]
> **Remove and write** deletes those tracks and files from the stick. The backup Crate takes first holds the stick's library, not its music.

With `crate usb`, the same go-ahead is `--prune`.

## A stick that holds your music

You may have added a stick as a music folder, or its `Contents` folder, where a stick rekordbox wrote keeps its music. Crate won't write to a stick that holds any of your music folders, because a write could remove that music: it replaces and takes files off in `Contents`. The reason shows under the stick's name, and **Write to stick** and **Check first** are greyed out:

```text
MYSTICK holds your music folder /Volumes/MYSTICK/Contents, and Crate won't write to it because writing could remove that music: copy the music to your Mac or another drive and use that folder instead, or use another stick
```

Nothing overrides this. There's no <kbd>F5</kbd> to write anyway, and `crate usb --prune` refuses too. To play that music from a Crate stick, copy it to your Mac or another drive, add that folder and remove the one on the stick in [Music folders](../library/music-folders.md), then update your library. Or write to another stick.

## When Crate won't write

The reason shows under the buttons, or under the stick's name in the **Sticks** pane. `crate usb` prints the same reasons after `Couldn't export:`, without the capital letter the app gives them.

| Message | What to do |
| --- | --- |
| `Rekordbox is running: quit it first, because it rewrites any device library it can see` | Quit rekordbox and write again |
| `MYSTICK is HFS+, where players like the CDJ-3000 can't find Crate's library: format it as MS-DOS (FAT32), which every player reads` | [Format the stick](#format-the-stick) |
| `MYSTICK is ExFAT, and only FAT16 or FAT32 sticks work in every Pioneer player` | [Format the stick](#format-the-stick) |
| `MYSTICK is read-only` | Use a stick your Mac can write to |
| `MYSTICK holds your music folder /Volumes/MYSTICK/Contents, and Crate won't write to it because writing could remove that music: …` | See [A stick that holds your music](#a-stick-that-holds-your-music) |
| `MYSTICK needs 31.2 GB but has 28.4 GB free` | Choose **Smaller**, make room on the stick, or use a bigger one. Only **Check first** measures this |
| `Converting a FLAC or ALAC file to AIFF needs up to 1.1 GB on your Mac, but it has 600.0 MB free` | Free some space on your Mac. See [AIFF or MP3](aiff-or-mp3.md) |
| `Backing up the library on MYSTICK needs 4.2 MB on your Mac, but it has 1.0 MB free` | Free some space on your Mac |
| `Couldn't back up the library on MYSTICK to your Mac (…), so it was left as it was` | Fix what the brackets name, then write again. Nothing on the stick was changed |
| `The MYSTICK plugged in now isn't the stick you picked: look again and pick it` | Press <kbd>R</kbd> and pick the stick again |
| `The MYSTICK you picked isn't plugged in any more, so nothing was written.` | Plug it back in |
| `That stick isn't plugged in` | Plug it back in and press <kbd>R</kbd> |
| `A stick is already being written.` | Wait for it to finish, or stop it |
| `Your library is being updated: try again once that's done` | Wait for the update to finish |
| `Another export to this stick is already running` | `crate usb` is writing the same stick in Terminal. Wait for it |
| `Crate can't find the baken it comes with. Reinstall Crate from the latest release` | [Install](../start/install.md) Crate again |
| `Crate can't find the ffmpeg it comes with. Reinstall Crate from the latest release` | [Install](../start/install.md) Crate again |
| `Baken couldn't plan the export: …` | Read the reason that follows, and **Output** for the rest |
| `Baken couldn't write MYSTICK: …` | Read the reason that follows. The stick may hold a half-written track, so write it again before you play from it |

Four more come only from `crate usb`:

| Message | What to do |
| --- | --- |
| `/Volumes/MYSTICK/Contents is not the root of a volume: export to /Volumes/MYSTICK instead` | Give the stick itself, not a folder on it |
| `/Volumes/MYSTICK is not the root of a mounted volume` | Plug the stick in, and check its name |
| `there are no playlists yet: run crate cluster first` | Build your crates first |
| `/Users/you/Music/stage is inside your music folder /Users/you/Music, and Crate won't write to it because writing could remove that music: write somewhere outside your music folders` | Give `--stage` a folder outside your music folders |

On the command line, baken and ffmpeg are things you install yourself, and the messages say how: `Crate needs baken to write USB sticks. Install it with Homebrew: brew install M-Igashi/tap/baken` and `Crate needs ffmpeg. Install it with Homebrew: brew install ffmpeg`. See [Getting the command](../commands/getting-the-command.md).

## Stop a write

Press <kbd>F8</kbd>, or choose **Stop**. The step changes to **Stopping**.

- While Crate is converting, the tracks already being converted finish first.
- While it's writing to the stick, it stops straight away, and a track can be left half written.

The menu bar says `Stopped writing MYSTICK. It may hold a half-written track, so write it again before you play from it.` Write the stick again to carry on. Batches that had finished aren't converted again, and music that's already on the stick isn't copied again.

Stopping a check changes nothing: `Stopped checking MYSTICK.`

> [!WARNING]
> Don't play from a stick whose write was stopped or failed. Write it again first.

If you quit Crate during a write, it asks first: `MYSTICK is still being written. If you quit now, it keeps the crates it had before this write.` Quitting stops the write the same way **Stop** does, so write the stick again afterwards.

## Eject

Press <kbd>F7</kbd> or <kbd>E</kbd>, or choose **Eject**, with the stick picked. When the menu bar says `Ejected MYSTICK. You can unplug it now.`, unplug it.

You can't eject while a stick is being written or checked. If macOS refuses, the tab says `Couldn't eject it:` with the reason.

## From the command line

`crate usb` does the same job. Check with a dry run, which writes nothing, then write:

```console
$ crate usb /Volumes/MYSTICK --dry-run
$ crate usb /Volumes/MYSTICK
```

There's no eject command: eject the stick in Finder. [crate usb](../commands/usb.md) has every option and what it prints.

## See also

- [Players](players.md)
- [AIFF or MP3](aiff-or-mp3.md)
- [Backups of a stick](backups.md)
- [On the deck](on-the-deck.md)
- [crate usb](../commands/usb.md)
