---
title: Troubleshooting
summary: Find the message Crate showed you, or the symptom, and what to do about it. The last section shows where the log is and how to read it.
---

## Crate won't open

### macOS won't open Crate

Crate isn't notarised by Apple, so macOS won't open it the first time. Click **Open Anyway** in System Settings › Privacy & Security, then open Crate again. If macOS still refuses, or blocks part of Crate while it sets up, run this in Terminal and try again:

```console
$ xattr -dr com.apple.quarantine "/Applications/Crate.app"
```

[Install](../start/install.md) has the steps in full.

### The window stays on Starting…

The first launch downloads Crate's engine. Under **Starting…** the window says `Setting up Crate for the first time. It downloads about 1 GB, so this takes a few minutes.`, and then every five seconds a line such as `Setting up Crate: 412 MB downloaded so far`. While that number climbs, Crate is working: leave it running.

If the number hasn't moved for a long while, check your internet connection. Quitting Crate and opening it again is safe: it keeps what it has already downloaded.

You see the same lines the first time you open a new version, because each version sets its engine up again. It reuses what an earlier version downloaded.

### The review server went quiet for 3 minutes before it was ready.

Crate heard nothing from its engine for three minutes while it was starting, so it stopped it.

1. Press <kbd>O</kbd>, or choose **Open log**, to see how far the start got.
2. Check your internet connection, in case the engine was still downloading.
3. Press <kbd>T</kbd>, or choose **Try again**. Crate keeps what it has already downloaded.

![The start screen after a failed start: the problem, some advice, a box with the last lines of the log, and Try again and Open log buttons](../img/boot-failed.png "When Crate can't start")

### The review server stopped before it was ready (exit code 1).

The engine stopped while it was starting. The exit code can be another number. The box headed **Last lines of the log** on the same screen shows the last 20 lines, and the cause is usually among them.

| In the last lines | What happened | What to do |
| --- | --- | --- |
| `This library was made by a newer Crate. Update Crate to open it.` | You opened your library with an older Crate than the one that last used it | Install the [latest release](https://github.com/m7kvqbe1/crate/releases/latest). See [Upgrading](upgrading.md#going-back-a-version) |
| `CRATE_SORT_HOME is set to …` | An environment variable from before Crate was renamed is still set | See [CRATE_SORT_HOME is set](#crate-sort-home-is-set-to) |
| Lines about a download or the network, during the first setup | The engine's download failed part way | Check your connection, then press **Try again** |

If the lines don't explain it, [read the log](#the-log).

### The review server stopped unexpectedly (exit code 1).

The engine stopped while you were using Crate. The window goes back to the start screen and shows this message with the last lines of the log. The part in brackets can also name a signal, such as `signal 9`.

Press **Try again** to start the engine again. Crate edits you hadn't saved with <kbd>F9</kbd> are gone, and so is a mix that was still being made. If a stick was being written, write it again before you play from it.

### Crate couldn't start a background task

Press **Try again**. If it keeps happening, quit Crate and open it again.

### uv isn't installed, or Can't find the checkout

`uv isn't installed, so the review server can't start.` and `Can't find the checkout at …` only appear in a copy of the app built from the source code. The app from the DMG carries its own engine and never shows them. If you built the app yourself, follow the advice on the screen.

## Crate stops answering

### Crate isn't answering. Is it still running?

The window asked the engine for something and got no reply. The same thing shows as `Couldn't save. Is Crate still running?`, `Couldn't play that. Is Crate still running?`, `Couldn't look for sticks. Is Crate still running?`, `Couldn't read the library's numbers. Is Crate still running?` and `Couldn't stop the update. Is Crate still running?`.

Try the action once more. If the engine has stopped, the app goes back to its start screen, where **Try again** starts it. If nothing changes, quit Crate and open it again.

If you use `crate review` in a browser instead of the app, check that the Terminal window running it is still open.

### Crate couldn't read your library

The engine answered, but with an error. The reason follows the colon. Quit Crate, open it again, and if the message comes back, [read the log](#the-log).

## Music folders

### A folder shows missing

A folder marked **missing** under **Music folders** isn't there now: its drive isn't plugged in, or the folder was moved or renamed. The Scan step says so too, for example `Found 1,204 tracks; 312 more in folders that aren't there`.

Crate keeps those tracks and everything it knows about them. Plug the drive in and update the library. [Music folders](../library/music-folders.md) explains what happens to tracks when a folder goes.

### Folders Crate couldn't read, or that are empty now

The Scan step ends with `312 more in folders Crate couldn't read, so check System Settings › Privacy & Security` when macOS stopped Crate from reading a music folder, or a folder inside it. It ends with `312 more in folders that are empty now` when a music folder that had tracks has none. Either way Crate keeps those tracks and everything it knows about them. [Music folders](../library/music-folders.md#when-a-folder-is-unreadable-or-empty) says how to give Crate access, and what an empty folder usually means.

### Can't find the folder …

You see this under **Music folders** when you add or remove a folder while another folder in the list is missing. Crate checks every folder in the list each time the list changes.

Plug the missing drive back in, then make your change.

> [!WARNING]
> You can remove the missing folder instead, but the next update then forgets its tracks and their analysis.

### Roots must be a list of 1 to 20 different absolute folder paths

Crate takes up to 20 music folders, and always needs one. Remove a folder before you add another, or add a folder that contains several of them.

## Discogs

Discogs is optional, and the lookup is off until you turn it on. When a lookup doesn't happen, Crate still builds your crates from what it hears. [Discogs](../library/discogs.md) covers tokens and lookups in full.

| Message | What happened | What to do |
| --- | --- | --- |
| `Discogs lookup is off: turn it on in the Library tab, or run crate discogs` | `crate all` skipped the lookup because it's turned off | Tick **Look up styles on Discogs** on the **Library** tab, or run `crate discogs` |
| `No Discogs token yet, so 212 releases weren't looked up` | No token is saved | Save one under **Discogs** on the **Library** tab, then update again |
| `Couldn't reach Discogs, so 212 releases weren't looked up` | Discogs didn't answer after five tries | Check your connection and update again later |
| `Looked up 40 of 212 releases before Discogs stopped answering: 31 found` | Discogs stopped answering part way | Update again. Crate carries on with the releases it didn't reach |
| `Discogs turned down your token, so 212 releases weren't looked up` | Discogs refused the saved token | Choose **Change** under **Discogs** and save a new token |
| `That doesn't look like a Discogs token` | What you pasted has a space or another character a token can't hold | Paste the token on its own |
| `Discogs didn't accept that token` | Discogs checked the token and refused it. It isn't saved | Copy it again from `discogs.com/settings/developers` |
| `Couldn't reach Discogs to check the token, so it was saved unchecked.` | Discogs didn't answer in time | Nothing. The next update shows whether the token works |

While a lookup runs, **Output** may show `Discogs isn't answering, so trying again in 5 s` or `Discogs asked Crate to slow down, so waiting 15 s`. Both are normal: Crate waits and carries on.

A release that ends in `no match` isn't looked up again by later updates. `crate discogs --retry-missing` tries those again: see [crate discogs](../commands/discogs.md).

## Downloading the models

### The download failed

Under **Analysis models** you see, for example, `The download failed: discogs-effnet-bsdynamic-1.onnx didn't arrive (…). Try again later.` The words in brackets are the network's reason. When the network is at fault, Crate tries a file up to three times before it gives up.

Check your connection and choose **Download the models** again. Files that already arrived are kept.

### It didn't match its checksum, so it was thrown away

Crate checks every model file against the checksum it expects and deletes any file that doesn't match. The file arrived damaged, or the copy on the server has changed. Try again later.

The models a mix needs download the first time a mix needs them, and fail with the same two messages. There the file is `beat_this-final0.ckpt` or `htdemucs_ft-vocals-04573f0d.safetensors`. Make the mix again once you're back online.

## Updating the library

### A step failed with exit code 1

When a step of an update stops with an error, the update ends with `Scan failed with exit code 1`, or the same for **Discogs**, **Analyse**, **Cluster** or **Export**. The steps after it show **Skipped**.

Read **Output** under the steps: its last lines say what went wrong. Then start the update again. Tracks already looked up and analysed aren't done twice.

`Analyse couldn't start: …`, or the same for another step, means the engine couldn't launch the step at all. Quit Crate and open it again.

### The library is already being updated

Crate runs one update at a time, and doesn't update the library while a stick is being checked or written. You may also see `A stick is being written: try again once that's done`, or on the **USB** tab `Your library is being updated: try again once that's done`. Wait for the first job to finish.

### Library updated, but your unsaved crate changes are still showing

The update rebuilt your crates while you had crate edits you hadn't saved, so the screen still shows your edited version. [Editing crates](../crates/editing.md) explains saving and what an update keeps.

### No crates yet

`No crates yet, as too few tracks sound alike` means the Cluster step found no group of tracks close enough to make a crate. It still makes the tempo and role playlists. `No tracks to sort yet` means no track has been analysed. [How crates are made](../crates/how-crates-are-made.md) explains what a crate needs.

## Tracks are missing or won't play

### A track isn't in any crate

Check these in order.

1. The file is in one of your music folders, and you've updated the library since you added it.
2. The file is a kind Crate reads: `.flac`, `.mp3`, `.aiff`, `.aif`, `.wav` or `.m4a`. Crate skips everything else, and any file whose name starts with `._`.
3. The track was analysed. The **Library** tab shows a **Couldn't analyse** count when some tracks weren't.
4. The track isn't in **Unsorted**, the list of tracks that didn't sit well with any group.

### Couldn't analyse

The Analyse step ends with a line such as `Analysed 1,204 tracks, 3 couldn't be read`, and the **Library** tab counts those tracks under **Couldn't analyse**. They stay out of your crates, playlists and mixes.

A track fails when it can't be decoded, when it's shorter than 10 seconds, when analysing it takes longer than 600 seconds, or when it crashes the decoder twice. `Retrying 3 tracks that crashed the decoder, using ffmpeg` in **Output** is Crate's second attempt at those.

An update doesn't try a failed track again unless its file has changed. To try them all again, run `crate analyse --retry-errors`: see [crate analyse](../commands/analyse.md). [Formats](../library/formats.md) has more on files Crate can't read.

### Couldn't play that. Is the file still there?

The player couldn't load the track. Its file has been moved, renamed or deleted, or its drive isn't plugged in. Put the file back or plug the drive in, then update the library so Crate knows what's there.

### That file isn't in your library any more.

You asked Crate to show a file in Finder that it no longer knows about. Update the library.

### Crate can't find the ffmpeg it comes with

`Crate can't find the ffmpeg it comes with. Reinstall Crate from the latest release` means the copy of ffmpeg inside the app is missing. Crate needs it to play clips, to read some files and to convert tracks for a stick. Download the DMG again, replace the app in Applications, then choose **Try again**.

On the command line the message is `Crate needs ffmpeg. Install it with Homebrew: brew install ffmpeg`.

## Mixes

### None of your dance families has enough tracks to mix yet.

A family needs 40 tracks before Crate offers it in **Make a mix**. On the command line the same rule reads `Only 12 of your tracks are Techno: a family needs 40 to mix, choose from House, Trance`. Add more music from that family and update the library, or mix another family. [Make a mix](../mixes/make-a-mix.md) lists the families.

### The last mix failed

When a mix fails, the pane says `The last mix failed while analysing:` and then the reason. What follows `while` is the step the mix had reached. On the command line the same reason follows `Couldn't make the mix:`.

| Reason | What to do |
| --- | --- |
| `Can't start with …: its tempo isn't steady enough to beatmatch` | Pick another opener. Crate only mixes tracks with a steady beat |
| `Can't start with …: it's shorter than 64 bars` | Pick a longer opener |
| `Can't start with …: its file has gone` | Put the file back, or plug its drive in |
| `Can't start with …: it couldn't be analysed` | Pick another opener |
| `No House tracks left that can be mixed` | Too few tracks in that family can be beatmatched. Mix another family, or add music |
| `Only 9 of 60 minutes could be planned: nothing in House follows …` | Crate couldn't get past the first track. Change the opener, the arc or the seed |
| `None of the chosen House tracks can be beatmatched` | No track picked for the mix has a steady enough beat. If you're mixing a run, change its tracks |
| `No track matches 'words'` | The search for an opener found nothing. Use fewer or other words |
| `No saved run called 'name'` | Check the run's name on the **Runs** tab |
| A model file `didn't arrive` | See [Downloading the models](#downloading-the-models) |

The family in these messages is whichever one you chose.

### Another mix is still being made. Wait for it to finish first.

Crate makes one mix at a time.

### Couldn't load this mix.

The mix's folder in `~/.crate/mixes` has gone, or its `mix.json` can't be read. If you moved the folder, put it back.

## USB sticks

The **USB** tab shows why a stick can't be written, beside the stick or after **Check first**. [Writing a stick](../decks/writing-a-stick.md) explains each check in full.

| Message | What to do |
| --- | --- |
| `No sticks plugged in.` | Plug the stick in and press <kbd>R</kbd> to look again |
| `MYSTICK is ExFAT, and only FAT16 or FAT32 sticks work in every Pioneer player` | Erase the stick in Disk Utility as MS-DOS (FAT) with the Master Boot Record scheme. That deletes everything on it |
| `MYSTICK is read-only` | Use a stick your Mac can write to |
| `Rekordbox is running: quit it first, because it rewrites any device library it can see` | Quit rekordbox, then check again |
| `MYSTICK needs 31.2 GB but has 12.0 GB free` | Make room on the stick or use a bigger one. The sizes beside **Sound** show what each choice needs |
| `Backing up the library on MYSTICK needs … on your Mac, but it has … free` | Free some space on your Mac |
| `Converting a FLAC or ALAC file to AIFF needs up to … on your Mac, but it has … free` | Free some space on your Mac |
| `This would remove 240 of the 800 tracks on MYSTICK, with any cues set on the deck: check the music is reachable and the playlists are the ones you meant` | Plug in the drive your music is on and check again. If you do mean to take the tracks off, press <kbd>F5</kbd> to write anyway |
| `MYSTICK holds 12 files Crate didn't put there, which writing would remove: use another stick, or move them off it` | Move those files out of the stick's `Contents` folder, or use another stick. <kbd>F5</kbd> writes anyway and removes them |
| `The MYSTICK plugged in now isn't the stick you picked: look again and pick it` | Press <kbd>R</kbd> and pick the stick again |
| `The MYSTICK you picked isn't plugged in any more, so nothing was written.` | Plug it back in |
| `Another export to this stick is already running` | Wait for it to finish |
| `Crate can't find the baken it comes with. Reinstall Crate from the latest release` | Download the DMG again and replace the app |
| `Wait until the stick has been written before ejecting it` | Wait, or choose **Stop** first |

The file system in the second message is whatever the stick has, and the sizes and counts are your own.

### The stick may hold a half-written track

If a write stops part way, because you stopped it, Crate quit or the writer failed, Crate says `It may hold a half-written track, so write it again before you play from it.` Write the stick again. Crate copies only what's missing.

### Tracks were left off

After a write, `3 tracks were left off MYSTICK.` means fewer tracks reached the stick than your playlists hold. The warnings under it say why. [Writing a stick](../decks/writing-a-stick.md) explains what happens to tracks whose files can't be found or read.

## On the deck

- **The player doesn't see the stick, or shows no Crate playlists.** The stick needs to be FAT32. The **USB** tab warns when a stick has a GUID partition map, no partition table, or a layout that hasn't been tried on a player. Erase it in Disk Utility as MS-DOS (FAT) with the Master Boot Record scheme, then write it again. [Players](../decks/players.md) lists what reads a Crate stick.
- **A newer player finds no library.** The CDJ-3000X, CDJ-1500X, XDJ-AZ, XDJ-AN, OPUS-QUAD and OMNIS-DUO need OneLibrary. Connect the stick to rekordbox 7.3 or later once after writing.
- **A track shows no BPM until it plays, and sync or quantise ignore it.** It has no beat grid on the stick. After a write, Crate warns how many tracks `have no beat grid in the XML (no TEMPO)`. [Beat grids](../decks/beat-grids.md) explains which tracks get one and how `crate grids` adds them.
- **Something else is missing.** See [On the deck](../decks/on-the-deck.md).

## The command line

### CRATE_SORT_HOME is set to …

Crate used to be called Crate Sort and kept its library in `~/.crate-sort`. It now uses `~/.crate`, and reads another place from `CRATE_HOME`. While only the old variable is set, the `crate` command stops with one of two messages.

- `…the old default, but Crate now keeps its library in ~/.crate and moves ~/.crate-sort there itself: unset CRATE_SORT_HOME`. Remove the variable from your shell's start-up file.
- `…but Crate now reads its library folder from CRATE_HOME: set CRATE_HOME instead`. Rename the variable to `CRATE_HOME`.

[Environment](../reference/environment.md) lists every variable Crate reads.

### This library was made by a newer Crate. Update Crate to open it.

The library in `~/.crate` was last used by a newer version than the one you're running. Update the app, or your checkout. See [Upgrading](upgrading.md#going-back-a-version).

### Couldn't export

`crate usb` prints `Couldn't export:` and then the same reasons the **USB** tab gives. `Export stopped …. Run the same command again to carry on.` means you pressed Ctrl-C. See [crate usb](../commands/usb.md).

### There are no playlists yet: run crate cluster first

`crate grids` and `crate usb` need the playlists that `crate cluster`, or an update in the app, makes.

## The log

The app writes everything it and its engine say to `~/.crate/app.log`. If you set `CRATE_HOME`, the log is in that folder instead.

To open it, choose **Open log** on the start screen when a start fails, or run this in Terminal:

```console
$ open ~/.crate/app.log
```

Each line has the time, who wrote it, and what was said.

```text
2026-12-15 19:30:01.123 shell  Crate 1.11.1 is starting
2026-12-15 19:30:01.208 shell  Starting the review server: /bin/sh /Applications/Crate.app/Contents/Resources/engine/start.sh
2026-12-15 19:30:03.512 server Review page: http://127.0.0.1:53211/  (Ctrl+C to stop)
```

- `shell` lines come from the app: starting, stopping, quitting, zooming, saving a download.
- `server` lines come from the engine: its start-up, and any error it reports.

Read from the bottom. The last `server` lines before a `shell` line such as `The review server stopped (exit code 1)` usually name the problem. A Python traceback ends with the line that matters.

When the log passes 5 MB, Crate renames it `app.log.1` and starts a new one. It keeps one older file.

The log doesn't hold everything. An update's own output is under **Output** on the **Library** tab, a stick's is under **Output** on the **USB** tab, and each keeps its last 400 lines until the next job starts or Crate quits. The `crate` command prints to the Terminal and writes no log.

## See also

- [Install](../start/install.md)
- [Upgrading](upgrading.md)
- [Files](../reference/files.md)
- [Recipes](../commands/recipes.md)
