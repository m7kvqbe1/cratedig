---
title: Recipes
summary: The commands in the order you would use them, for the jobs that come up most. Each recipe links to the pages that explain its steps.
---

These pages write `crate` for short. In a checkout, type `uv run crate`: see [Getting the command](getting-the-command.md).

## First build

1. Choose your music folders in the app's Library tab, under **Music folders**. If you want Discogs styles, save your token there too. No command sets either. Without the app, run [crate review](review.md) and choose them in the page it serves.
2. Check you are looking at the library you expect. A new one shows all zeros:

   ```console
   $ crate status
   ```

3. Build it. This scans, looks up, analyses, clusters and exports, and the first time it takes a while, because every track has to be listened to:

   ```console
   $ crate all
   ```

4. Look at the counts again. `tracks` and `analysed` should be close, and `analysis errors` low:

   ```console
   $ crate status
   ```

If `crate all` is stopped part way, run it again. It carries on from the tracks and releases already done.

## After new music

Put the new files in one of your music folders, then:

```console
$ crate all
```

Only the new and changed tracks are looked up and analysed. They join the crates they fit, and your edits to the crates stay as they are. The scan line tells you how many tracks it found and how many it removed because their files had gone.

Then take the change to where you play:

- For rekordbox, import `~/.crate/rekordbox.xml` again. [rekordbox](../decks/rekordbox.md) has the steps.
- For a stick, follow [Write a stick safely](#write-a-stick-safely).

## Rebuild the crates only

To sort the tracks again without scanning or analysing, for instance after `crate analyse --retry-errors`:

```console
$ crate cluster
$ crate export
```

## Write a stick safely

A dry run first, every time. It shows what a write would do and changes nothing on the stick.

1. Quit rekordbox. Crate won't write a stick while it is running.
2. Give every track in your playlists a beat grid, so the decks show BPM at once and sync works. The first run takes hours, and you can stop it and carry on later:

   ```console
   $ crate grids
   ```

3. Plan the write:

   ```console
   $ crate usb /Volumes/MYSTICK --dry-run
   ```

4. Read the plan. Check the `remove` count and the `Remove:` list are what you expect, read any `Warnings:`, and fix anything under `Would refuse:`. [crate usb](usb.md#errors) lists each reason and what to do about it.
5. Write it, with the same options you gave the dry run:

   ```console
   $ crate usb /Volumes/MYSTICK
   ```

6. Check the last lines: `Exported … tracks to /Volumes/MYSTICK` and any `Warnings:`.
7. Run the dry run again. With nothing left to do it shows `copy 0, convert 0, remove 0` and no `Would refuse:`.
8. Eject the stick in the Finder before you unplug it.

> [!WARNING]
> If a write is stopped part way, a track on the stick may be half written. Run the same command again and let it finish before you play from the stick.

> [!WARNING]
> Only add `--prune` when the `Remove:` list is what you mean to take off. The tracks go from the stick along with any cues you set for them on the deck.

## Put a stick's old library back

Crate keeps a copy of a stick's library on your Mac each time it replaces it. To go back to one:

```console
$ crate usb /Volumes/MYSTICK --backups
$ crate usb /Volumes/MYSTICK --restore 20261217-104300
```

Leave the time out to put back the newest. The restore keeps a copy of the library it replaces, and its output gives the command that undoes it. [Backups](../decks/backups.md) explains what a restore does and doesn't bring back.

## Try out a stick's layout without a stick

```console
$ crate usb --stage ~/crate-stick --dry-run
$ crate usb --stage ~/crate-stick
```

`--stage` writes what would go onto a stick into an ordinary folder, audio included, so leave room for it.

## Plan a mix, then render it

A plan skips the rendering, so settle the tracklist before you spend the time on the audio.

1. Prepare the family ahead, so the planning doesn't stop to analyse each track it picks:

   ```console
   $ crate prepare --family House
   ```

2. If you want to open on a particular track, check which track your words find:

   ```console
   $ crate next rick wade 2 am detroit
   ```

3. Plan it. This prints the tracklist and each handover, and renders no audio:

   ```console
   $ crate mix --family House --minutes 45 --arc rise --start rick wade 2 am detroit --plan-only
   ```

4. Not the tracklist you want? Another seed gives another one from the same settings:

   ```console
   $ crate mix --family House --minutes 45 --arc rise --start rick wade 2 am detroit --plan-only --seed 1
   ```

5. Render the one you like, by running it again without `--plan-only`:

   ```console
   $ crate mix --family House --minutes 45 --arc rise --start rick wade 2 am detroit --seed 1
   ```

6. See it in the list, with its verdict and the name of its folder:

   ```console
   $ crate mixes
   ```

Each plan is saved as a mix of its own and shows in `crate mixes` as `plan only`. [crate mix](mix.md) has every option.

## Try things on a copy of your library

To experiment without touching your real library, copy it and point `CRATE_HOME` at the copy:

```console
$ home="$(mktemp -d)/home"
$ cp -cR ~/.crate "$home"
$ CRATE_HOME="$home" crate status
```

The copy still looks in your real music folders and uses your real Discogs token, so `crate discogs` still goes online. It also still writes to a real stick if you give it one: use `--stage` for that.

## When something's wrong

Start with the counts:

```console
$ crate status
```

| What you see | What to do |
| --- | --- |
| All zeros, when you expected tracks | You may be looking at another library. Check `CRATE_HOME` |
| `Found 0 tracks` from `crate scan` | No music folders are chosen, or they hold no audio. Choose them in the app's Library tab |
| `3,978 more in folders that aren't there` | A music folder can't be reached. Plug in the drive it is on and scan again |
| `312 more in folders Crate couldn't read` | Give Crate, or Terminal, access in System Settings › Privacy & Security › Files and Folders, then scan again |
| `312 more in folders that are empty now` | A drive may have come back under another name. See [Music folders](../library/music-folders.md#when-a-folder-is-unreadable-or-empty) |
| `analysis errors` above zero | `crate analyse --retry-errors` |
| `releases with styles` well below `releases` | Check your token is saved, then `crate discogs --retry-missing` |
| `No Discogs token yet` | Save a token in the app. [Discogs](../library/discogs.md) explains how |
| `Discogs turned down your token` | The saved token is wrong or has been withdrawn. Save a new one |
| `Crate needs ffmpeg` | `brew install ffmpeg` |
| `Crate needs baken to write USB sticks` | `brew install M-Igashi/tap/baken` |
| `There are no playlists yet: run crate cluster first` | `crate cluster`, or `crate all` |
| `Couldn't export:` and a list | Fix each reason, then run a dry run again. [crate usb](usb.md#errors) lists them |
| `Couldn't make the mix:` and a reason | The reason says what to change. Often the family has fewer than 40 tracks, or no track matches the words you gave |
| `This library was made by a newer Crate. Update Crate to open it.` | Bring the checkout up to date with `git pull` |
| `CRATE_SORT_HOME is set to …` | [Getting the command](getting-the-command.md#an-older-library-in-crate-sort) explains both forms |

When a command ends in a Python error trace, its last line is the one that says what went wrong. For problems in the app, read the end of `~/.crate/app.log`. [Troubleshooting](../help/troubleshooting.md) goes through them by symptom.

## See also

- [Getting the command](getting-the-command.md)
- [Using Crate with an agent](agents.md)
- [Updating your library](../library/updating.md)
- [Writing a stick](../decks/writing-a-stick.md)
- [Make a mix](../mixes/make-a-mix.md)
