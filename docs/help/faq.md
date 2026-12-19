---
title: Common questions
summary: Short answers about privacy, what Crate runs on, what it costs, what it does to your files, rekordbox and how long things take, each with a link to the page that covers it.
---

## Privacy

### Does my music leave my Mac?

No. Crate scans, analyses, sorts and mixes on your Mac. The only thing it sends anywhere about your library is the artist, title, label and catalogue number of each release, to Discogs, and only while the Discogs lookup is on. [What leaves your Mac](licence.md#what-leaves-your-mac) lists every connection Crate makes.

### Does Crate need the internet?

Only to fetch things: its engine on the first launch, each model the first time it's needed, and Discogs lookups if you use them. Everything else works offline. With no connection, the Discogs step of an update says `Couldn't reach Discogs` and the rest carries on.

### Does Crate report how I use it, or check for updates?

No. There are no accounts, no usage reports and no update check. [What's new](whats-new.md) lists the releases.

### Where is my Discogs token kept?

In a plain text file on your Mac, `~/.config/discogs/token`. Crate sends it only to Discogs. See [Discogs](../library/discogs.md).

## What it runs on

### Is there a version for Windows or an Intel Mac?

No. Crate needs a Mac with Apple silicon and macOS 15 or later. See [Install](../start/install.md).

### Can I use Crate without the app?

Yes. The `crate` command runs each step from Terminal, and `crate review` opens the same interface in a browser. Today it needs a checkout of the source code and uv. See [Getting the command](../commands/getting-the-command.md).

## Cost and licence

### What does Crate cost?

Nothing. Crate is free software under the AGPL, and a Discogs personal token is free too.

### Can I use Crate commercially?

Crate's own licence allows it. The Essentia models that Crate downloads to listen to your tracks are licensed for non-commercial use only, and Crate can't sort a library without them. [The models](licence.md#the-models) says what that covers.

## Your files

### Does Crate change my music files?

No. Crate reads your files' tags and audio and never writes to them. It doesn't retag, rename, move or delete anything in your music folders, and it won't write to a USB stick that holds one, because a write could remove that music. A USB stick gets copies, and FLAC and ALAC are converted into new files on the way. See [AIFF or MP3](../decks/aiff-or-mp3.md).

### Where does Crate keep its own files?

Your library is in `~/.crate` and the app's engine is in `~/Library/Application Support/Crate`. [Files](../reference/files.md) lists everything, and [Uninstalling](uninstalling.md) says how to remove it.

### Are my crate edits backed up?

Crate keeps the last 10 saves of your crate edits and of your runs, and puts the newest good one back if either file is damaged. It doesn't back up anything else. See [Upgrading](upgrading.md#what-crate-backs-up-by-itself).

### What happens if I move or rename my music?

Crate knows each track by its full path. A file that moves looks like one track gone and a new one added. See [Music folders](../library/music-folders.md).

### Can I move my library to another Mac?

Yes. Copy `~/.crate` and keep your music at the same paths. See [Moving to another Mac](upgrading.md#moving-to-another-mac).

## rekordbox and the decks

### Do I need rekordbox?

Not for most players. Crate writes a USB stick that the CDJ-3000, XDJ-XZ, XDJ-RX3 and older Pioneer players read directly. The newest players need OneLibrary, which means connecting the stick to rekordbox 7.3 or later once after writing. See [Players](../decks/players.md).

If you do use rekordbox, Crate writes a rekordbox XML file you can import as playlists. See [rekordbox](../decks/rekordbox.md).

### Does Crate change my rekordbox collection?

No. Crate writes its own file, `~/.crate/rekordbox.xml`, and rekordbox changes only when you import from it. Crate won't write a stick while rekordbox is running.

### Does a stick need to be empty?

No, but it needs to be formatted as MS-DOS (FAT32). Crate asks before it removes music it didn't put there. See [Writing a stick](../decks/writing-a-stick.md).

## How long things take

### How long does the first launch take?

It downloads about 1 GB, which takes a few minutes. The window counts the megabytes as they arrive.

### How long does the first build take?

It depends on how much music you have. Analysing is the long step, and while it runs it shows an estimate such as `~12 min left`. Each track is looked up and analysed once, so later updates only do what's new. You can stop an update and carry on later. See [Updating](../library/updating.md).

### Why is my first mix slow?

Before Crate can mix a track it finds its beats and bars, and it keeps what it finds. The first mixes from a family take longest. [Preparing](../mixes/preparing.md) does that work ahead of time.

### How long does crate grids take?

Hours for a whole library. It carries on where it stopped, so you can run it in parts. See [Beat grids](../decks/beat-grids.md).

## See also

- [Troubleshooting](troubleshooting.md)
- [Licence and privacy](licence.md)
- [What Crate is](../start/what-crate-is.md)
