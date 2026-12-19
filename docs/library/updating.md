---
title: Update your library
summary: After you add, change or remove music, run an update. Crate finds what's new, looks it up, listens to it, sorts it into your crates and rewrites the rekordbox library.
---

## Run an update

1. Open the **Library** tab (<kbd>Alt</kbd>+<kbd>L</kbd>). The **Update** window is on the right.
2. Press <kbd>F5</kbd> or <kbd>U</kbd>, or choose **Update the library**.
3. Wait for `Library updated` to show.

Scan, Analyse, Cluster and Export are ticked to begin with. **Discogs** is ticked only while the Discogs lookup is on: see [Turn the lookup on and off](discogs.md#turn-the-lookup-on-and-off). Tick or untick the steps you want before you start: at least one has to stay ticked, and the ticks can't be changed while an update runs.

![The Library tab during an update: Scan is done, Discogs is unticked, Analyse is running with a bar, Cluster and Export are waiting, and the Output box shows the latest lines](../img/library-update-running.png "An update part-way through")

## The five steps

| Step | What the app says it does | How much it does each time |
| --- | --- | --- |
| **Scan** | Find new, changed and removed music files | Reads the tags of every file in your [music folders](music-folders.md) |
| **Discogs** | Look up each release's styles on Discogs | Only releases it hasn't looked up before, and only when ticked. See [Discogs](discogs.md) |
| **Analyse** | Measure tempo, key, energy and sound | Only tracks that are new or whose file has changed. See [How Crate listens](listening.md) |
| **Cluster** | Sort tracks into crates, keeping your changes | Every track, each time |
| **Export** | Write the rekordbox library | The whole of `rekordbox.xml`, each time |

Scan runs first. Discogs and Analyse then run at the same time. Cluster starts when both have finished, and Export comes last. The steps you tick always run in that order.

The first update analyses every track, so it can take a while. Later updates only look up and analyse what's new.

## Watch it run

Each step in the run gets a line of its own: a marker, a bar and a percentage while it runs, what it's doing, and the time it has taken.

| Marker | The step is |
| --- | --- |
| `·` | Waiting |
| `►` | Running |
| `√` | Done |
| `!` | Failed |
| `-` | Skipped |
| `■` | Stopped |

While a step runs, its line says where it has got to, such as `scanning 120/587`, `looking up 12/48` or `analysing 30/54, ~2 min left`. When the step is done, the line becomes its result.

| Step | Its result reads |
| --- | --- |
| Scan | `Found 4,565 tracks`, with `, 3 removed`, `; 3,978 more in folders that aren't there`, `; 1 release linked to Discogs by their tags` or another of the parts in [crate scan](../commands/scan.md#what-it-prints) added when they apply |
| Discogs | `Looked up 48 releases: 40 found on Discogs`, or one of the lines on the [Discogs](discogs.md) page |
| Analyse | `Analysed 54 tracks`, with `, 1 couldn't be read` added when some failed, or `No new tracks to analyse` |
| Cluster | `Sorted 4,512 tracks into 38 crates, 12 mix playlists and 9 role playlists; 14 tracks left unsorted`, or `No tracks to sort yet`, or `No crates yet, as too few tracks sound alike; made 3 mix playlists and 1 role playlist` |
| Export | `Wrote 4,512 tracks in 60 playlists for rekordbox` |

Under the buttons, **Output** shows everything the steps print. It keeps the last 400 lines.

## The numbers on the left

The **Library** window sums up your library, and its figures refresh as each step finishes.

| Line | What it counts |
| --- | --- |
| **Tracks** | Music files found in your folders |
| **Analysed** | Tracks Crate has listened to |
| **Couldn't analyse** | Tracks whose analysis failed. The line only shows when there are some. See [File formats](formats.md) |
| **Releases** | Releases your tracks belong to |
| **With Discogs styles** | Releases that Discogs gave styles for |
| **Crates** | `Built` or `Not built yet` |
| **rekordbox library** | When `rekordbox.xml` was last written, or `Not written yet` |

## Stop an update

Press <kbd>F8</kbd>, or choose **Stop**. The steps that are running are told to stop, and are ended after five seconds if they haven't. Steps that hadn't started are skipped, and Crate shows `Update stopped`.

What you keep depends on the step that was running.

| Step stopped | What's kept |
| --- | --- |
| Scan | Nothing from this scan. It saves once, at the end |
| Discogs | Every release looked up so far. It saves after each one |
| Analyse | Every track analysed so far. It saves after each one |
| Cluster | Your crates as they were. It writes the new ones once, at the end |
| Export | Don't rely on `rekordbox.xml` if Export was stopped part-way. Run Export again before you import it |

Run the update again to carry on. Discogs and Analyse pick up where they stopped.

Quitting during an update stops it the same way. Crate asks first: `Your library is still being updated. If you quit now, the next update picks up where this one stopped.`

## If a step fails

The step is marked `!`, the steps after it are skipped, and a line such as `Analyse failed with exit code 1` appears under the buttons. The reason is in **Output**. [Troubleshooting](../help/troubleshooting.md) covers the common ones.

Discogs and Analyse run together, so when one of them fails the other still finishes before the update ends.

A missing Discogs token, or Discogs not answering, doesn't fail the update. The Discogs step says what happened and the rest carries on.

## What an update keeps

- **Crates you've saved** with <kbd>F9</kbd> keep their names, their folders and their tracks. New tracks join the crate they sound closest to, and the rest become new crates or go to **Unsorted**. Until you save for the first time, each update sorts every track afresh. [How crates are made](../crates/how-crates-are-made.md) explains this.
- **Unsaved crate changes** aren't known to Cluster. If you start an update with Cluster ticked while you have some, Crate asks `You have unsaved changes to your crates. Save them first so the update keeps them?` Choose **Save and update**, or **Cancel** to go back.
- **The Tempo and Roles playlists** are rebuilt every time Cluster runs.
- **Your runs** aren't changed.

If you still have unsaved crate changes when an update finishes, for instance because you edited a crate while it ran, it ends with `Library updated, but your unsaved crate changes are still showing`. The screen keeps your version and doesn't load the rebuilt crates. Save with <kbd>F9</kbd>, then update again with only **Cluster** and **Export** ticked.

## When you can't update

- **A stick is being written or checked.** **Update the library** is greyed out, with a line such as `MYSTICK is being written. You can update the library once that's done.`
- **An update is already running.** Crate runs one at a time, and **Update the library** stays greyed out until it ends. Asking for a second one gives `The library is already being updated.`

The `crate` command runs the same steps, skipping Discogs while the lookup is off. Don't run them from the command line while the app is updating: see [Getting the command](../commands/getting-the-command.md).

## See also

- [Music folders](music-folders.md)
- [Discogs](discogs.md)
- [How Crate listens](listening.md)
- [rekordbox](../decks/rekordbox.md)
- [crate all](../commands/all.md)
