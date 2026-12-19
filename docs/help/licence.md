---
title: Licence and privacy
summary: Crate is free software under the AGPL and runs entirely on your Mac. This page lists the few things that go over the internet, the licences of the models Crate downloads, and the work Crate builds on.
---

## What leaves your Mac

Your music never does. Crate scans, analyses, sorts and mixes on your Mac, and the window talks only to Crate's own engine on the same Mac. There are no accounts, no usage reports and no check for new versions.

Crate's own code goes online for three things only: Discogs, its engine and its models.

| When | Where | What is sent |
| --- | --- | --- |
| A Discogs lookup, if you've saved a token and the lookup is on | `api.discogs.com` | For each release: the artist, title, label and catalogue number read from your tags, file names and folder names, or the release's Discogs number if a tag holds one. Your token goes with every request |
| Saving a Discogs token | `api.discogs.com` | The token, to check that Discogs accepts it |
| Setting up the engine, on the first launch and the first launch of each new version | `pypi.org` and `files.pythonhosted.org`, for the Python libraries. uv, the installer inside the app, also fetches Python 3.12 from `releases.astral.sh` or `github.com`, whichever that version of uv uses | Download requests only |
| Downloading the analysis models | `essentia.upf.edu` | Download requests only |
| The first time Crate finds a track's beats: for a mix, when preparing a family, or with `crate grids` | `cloud.cp.jku.at`, for the beat model | Download requests only |
| The first mix that has to take a vocal out | `huggingface.co`, for the stem model | Download requests only |

Without a Discogs token, or with the lookup turned off, Crate sends nothing about your library to anyone. [Discogs](../library/discogs.md) explains what the lookups add.

A new version of Crate is a DMG you download yourself from GitHub. The app doesn't fetch it.

Crate checks every model file it downloads against a checksum it already holds, and deletes any file that doesn't match.

## Crate's licence

Crate is free software under the [GNU Affero General Public License, version 3 or later](https://github.com/m7kvqbe1/crate/blob/main/LICENSE). It costs nothing. You may use it, read its source, change it and share it. If you pass Crate on, changed or not, or let other people use a changed version over a network, the licence requires you to offer them the source under the same terms. It comes with no warranty.

The source is at [github.com/m7kvqbe1/crate](https://github.com/m7kvqbe1/crate).

Crate is under the AGPL because it builds on [Essentia](https://essentia.upf.edu/), the audio analysis library, which is under the AGPL too.

## The models

The models aren't part of Crate's code or its releases. Crate downloads them the first time it needs them and keeps them in `~/.crate/models`. Each has its own licence.

| Model | What Crate uses it for | From | Licence |
| --- | --- | --- | --- |
| discogs-effnet-bsdynamic-1, with its voice, mood and danceability heads | Each track's styles and overall sound, its moods, and where its vocals are | [Essentia models](https://essentia.upf.edu/models.html), Music Technology Group, Universitat Pompeu Fabra | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/): non-commercial use only |
| beat_this final0 | Beats and bars, for mixes and beat grids | [beat_this](https://github.com/CPJKU/beat_this), Institute of Computational Perception, JKU Linz | MIT |
| HTDemucs-ft | Taking a vocal out where two would clash in a mix | [Demucs](https://github.com/adefossez/demucs), Meta AI | MIT |

### What non-commercial covers

Crate's own licence puts no limit on commercial use. The Essentia models do: their licence allows non-commercial use only. It defines that as use "not primarily intended for or directed towards commercial advantage or monetary compensation".

Those models do the listening that the rest of Crate depends on.

- **Crates** are sorted by the styles and sound the models hear.
- **Families and roles** come from the same styles and from the mood models.
- **Mixes** use the voice model to find where each track's vocals are.

BPM, key and energy don't come from these models. Essentia's own algorithms measure them. The beat and stem models are under the MIT licence, which has no such limit.

So you can't use Crate without the non-commercial models. If you want to use Crate as part of something you're paid for, read the [licence](https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode) and decide whether your use fits it. This page can't decide that for you. [Listening](../library/listening.md) describes what each model measures.

## What Crate builds on

The full list, with every version and licence, is in [THIRD_PARTY_NOTICES.md](https://github.com/m7kvqbe1/crate/blob/main/THIRD_PARTY_NOTICES.md). These are the main parts.

| Part | Used for | Licence |
| --- | --- | --- |
| [Essentia](https://essentia.upf.edu/) | Analysing audio | AGPL-3.0-only |
| [Demucs](https://github.com/adefossez/demucs), [beat_this](https://github.com/CPJKU/beat_this), ONNX Runtime and PyTorch | Running the models | MIT, and for PyTorch the permissive licences the notices list |
| NumPy, SciPy and scikit-learn | The arithmetic, and sorting tracks into crates | BSD-3-Clause |
| mutagen | Reading tags | GPL-2.0-or-later |
| pedalboard | Audio processing in mixes | GPL-3.0-only |
| [FFmpeg](https://ffmpeg.org/) 8.1.4 with [LAME](https://lame.sourceforge.io/) 3.100, inside the Mac app | Decoding, converting and MP3 encoding | LGPL-2.1-or-later, and LGPL-2.0-or-later for LAME |
| [baken](https://github.com/M-Igashi/baken) 4.20.0, inside the Mac app | Writing USB sticks | MIT |
| [uv](https://github.com/astral-sh/uv), inside the Mac app, and the Python 3.12 it downloads | Setting up the engine | MIT or Apache-2.0, and PSF-2.0 for Python |
| [Tauri](https://tauri.app/) and [Svelte](https://svelte.dev/) | The app and its window | MIT or Apache-2.0, and MIT |
| The IBM VGA font, "WebPlus IBM VGA 8x16" from VileR's [Ultimate Oldschool PC Font Pack](https://int10h.org/oldschool-pc-fonts/) | The text on screen | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |

The Python libraries aren't inside the app. It downloads them into `~/Library/Application Support/Crate` on the first launch.

### FFmpeg and LAME source

The app runs FFmpeg and LAME as separate programs and is built without any GPL or non-free part of FFmpeg. Every [release on GitHub](https://github.com/m7kvqbe1/crate/releases) carries the exact FFmpeg and LAME source the app was built from, beside the DMG. The notices file says how they're built and how to swap in your own build.

### The licence texts

The full licence texts are inside the app, in `Crate.app/Contents/Resources/engine/licences`: Crate's own licence and the notices file, and the licences of FFmpeg, LAME, uv and baken, with those of the code built into baken.

## See also

- [What Crate is](../start/what-crate-is.md)
- [Discogs](../library/discogs.md)
- [Listening](../library/listening.md)
- [Uninstalling](uninstalling.md)
