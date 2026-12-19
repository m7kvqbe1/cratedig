---
title: Music folders
summary: Tell Crate which folders your music is in. It looks through each one and every folder inside it, and it only reads the files it finds there.
---

## Where the list is

Open the **Library** tab (<kbd>Alt</kbd>+<kbd>L</kbd>). Your folders are under **Music folders** in the left-hand window. A long path is cut short from the left: hold the pointer over it to see the whole path.

Beside each folder is one of three things.

| Beside the folder | What it means |
| --- | --- |
| A number | How many tracks in your library are in this folder |
| `not scanned yet` | The folder is there, but your library is still empty |
| `missing` | Crate can't find the folder, usually because its drive isn't plugged in |

![The left of the Library tab: counts of tracks and releases, then the Music folders list with two folders and their track counts, and a third marked missing](../img/library-music-folders.png "Music folders on the Library tab, with one folder missing")

## Add a folder

1. Press <kbd>A</kbd>, or choose **Add a folder…**.
2. Pick the folder in the macOS chooser headed "Choose a music folder". Cancelling changes nothing.
3. [Update the library](updating.md) so Crate scans it. Until then a new folder shows `0`, or `not scanned yet` if your library is empty.

While the chooser is open the button reads **Choosing…**. A chooser left open for five minutes closes as if you'd cancelled.

The rules:

- You can have from 1 to 20 folders. A twenty-first is refused with `Roots must be a list of 1 to 20 different absolute folder paths`.
- A folder has to exist when you add it.
- You can't add the same folder twice. Crate says `That folder is already in the list.`
- Crate looks in every folder inside the one you add, so don't add a folder that sits inside another one on the list. If you do, the scan counts those files twice in its `Found … tracks` line.

Folders are only chosen here and on the Welcome screen. The `crate` command has no option for them: it uses the ones you chose in the app.

## Remove a folder

Choose the **✕** beside it. When there is only one folder the **✕** is greyed out, because Crate needs at least one: add another first.

Removing a folder doesn't touch the folder or the files in it. At the next update, the scan takes that folder's tracks out of your library and counts them in its `removed` figure.

> [!WARNING]
> Once the next update has run, the removed folder's tracks are gone from your crates and their analysis is thrown away. If you add the folder again, Crate has to analyse every track in it again.

## When a drive isn't plugged in

A folder Crate can't find shows `missing`, and its tracks are left alone:

- The scan keeps them, and says so: `Found 587 tracks; 3,978 more in folders that aren't there`.
- They stay in your crates with their tempo, key and styles.
- Playing one gives `Couldn't play that. Is the file still there?`
- Any of them that hadn't been analysed yet wait until the drive is back.

Plug the drive in and update again, and everything carries on as before.

Crate can't tell an unplugged drive from a folder you've deleted or renamed, so it keeps those tracks too. To clear them, remove the folder from the list and update.

> [!NOTE]
> While a folder is missing, Crate won't save a list that still includes it. Adding a folder, or removing a different one, gives `Can't find the folder` and the missing folder's path. Plug the drive in first, or remove the missing folder. If two folders are missing, neither can be removed until one of them is back. If the missing folder is the only one in the list, the **✕** is greyed out as well: bring the folder back, or quit Crate and change `roots` in `~/.crate/settings.json` (see [Settings](../reference/settings.md)).

## When a folder is unreadable or empty

The scan keeps tracks, with their analysis, in two more cases:

| What the scan finds | What it says |
| --- | --- |
| A music folder, or a folder inside it, that Crate isn't allowed to read | `312 more in folders Crate couldn't read, so check System Settings › Privacy & Security` |
| A music folder that had tracks and is empty now | `312 more in folders that are empty now` |

macOS asks before an app reads your Desktop, Documents and Downloads folders, and external and network drives. If you said no when Crate asked, open System Settings › Privacy & Security › Files and Folders, turn those folders and drives on for Crate, and update again. If you run `crate` in Terminal, it's Terminal that needs the access. A network drive that drops out part way through a scan gives the same line. Only what Crate couldn't read is kept as it was: the rest of the folder is scanned as usual.

A music folder that comes up empty is usually a drive that came back under another name, such as `MUSIC 1`, leaving an empty `/Volumes/MUSIC` behind. Check in Finder where the drive is now, and update again once it's back where Crate expects it. If you emptied the folder on purpose, remove it from the list and update to clear its tracks.

## Files that change, move or go

Crate knows a track by its full path, and tells that a file has changed by its modified time. The next update deals with each case like this.

| What happened | What the update does |
| --- | --- |
| You added a file | Finds it, looks up its release, analyses it and puts it in a crate |
| You deleted a file | Takes the track out of your library and your crates, and drops its analysis |
| You deleted every file in a music folder | Keeps the tracks, as it does for a drive that comes back empty: see [When a folder is unreadable or empty](#when-a-folder-is-unreadable-or-empty) |
| You replaced a file with another of the same name in the same place | Reads its tags again and analyses it again. It keeps its place in the crates you've saved |
| You changed a file's tags | Reads the new tags. If the file's modified time changed, the track is analysed again |
| You moved or renamed a file | Treats it as one track removed and one new track: it's analysed again and placed like any new track, not where you had put it |

Moving a whole folder works the same way. Add the folder in its new place and remove the old one, and Crate analyses everything in it again.

## Where the list is kept

The folders are saved as `roots` in `~/.crate/settings.json`. [Settings](../reference/settings.md) has the details.

## See also

- [Update your library](updating.md)
- [File formats](formats.md)
- [First launch](../start/first-launch.md)
