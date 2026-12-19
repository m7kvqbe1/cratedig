<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img src="docs/logo-light.svg" alt="Crate" width="356">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/m7kvqbe1/crate/actions/workflows/release.yml"><img src="https://github.com/m7kvqbe1/crate/actions/workflows/release.yml/badge.svg?branch=main" alt="Release"></a>
  <img src="https://github.com/m7kvqbe1/crate/raw/badges/coverage-engine.svg" alt="Engine coverage">
  <img src="https://github.com/m7kvqbe1/crate/raw/badges/coverage-ui.svg" alt="UI coverage">
</p>

Crate listens to your library using neural networks and sorts it into crates of tracks that sound alike. It also mixes them for you: real DJ mixes, beatmatched, key-matched and mastered. Take your crates to rekordbox or straight onto a USB stick for your CDJs.

- **Crates**: grouped by sound, style and mood, and yours to edit
- **Roles**: warm-up, peak-time and closing playlists for each style you own
- **Mixes**: pick a style, length and energy arc; vocals never clash
- **What goes next**: tracks that mix well after any track
- **To the decks**: rekordbox, or a USB stick CDJs and XDJs read directly

A keyboard-driven Mac app with a text-mode look, plus a `crate` command line. Everything runs on your Mac: your music never leaves it, and the only service it talks to is Discogs, with your own token.

## How it works

1. **Listen**: [Essentia](https://essentia.upf.edu/) models tag every track's styles, mood, energy and danceability
2. **Look up**: Discogs adds each release's styles (optional and off until you turn it on; it helps most when files have no genre tags)
3. **Sort**: tracks that sound alike are clustered into crates and named from their styles
4. **Mix**: [beat_this](https://github.com/CPJKU/beat_this) finds every beat and bar, [Demucs](https://github.com/adefossez/demucs) finds the vocals, and tracks are ordered by key, tempo and energy, then beatmatched, gain-matched and limited

## Keys

| Key | |
|---|---|
| Space | Play or pause |
| n / p | Next or previous track |
| Shift+S | Shuffle |
| F3 | What goes next |
| F5 | Make a mix, from the Mixes tab |
| Alt+letter | Switch tab |
| ? | All the keys |

## Install

Download [Crate for Mac](https://github.com/m7kvqbe1/crate/releases/latest/download/Crate_aarch64.dmg), open the DMG and drag Crate into Applications. Every version is on the [releases page](https://github.com/m7kvqbe1/crate/releases). You need an Apple silicon Mac on macOS 15+. The app comes with its own ffmpeg and baken.

It isn't notarised yet, so the first time macOS says it can't verify Crate: click **Done**, then **Open Anyway** in System Settings › Privacy & Security. The first launch downloads the engine (about 1 GB), then asks for your music folders and builds your crates. More in [Install](https://m7kvqbe1.github.io/crate/docs/start/install.html).

## Docs

The manual is at **[m7kvqbe1.github.io/crate/docs](https://m7kvqbe1.github.io/crate/docs/)**. It covers everything Crate does:

- [Start here](https://m7kvqbe1.github.io/crate/docs/start/install.html): installing, the first launch and a tour of the screen
- [Crates](https://m7kvqbe1.github.io/crate/docs/crates/how-crates-are-made.html) and [mixes](https://m7kvqbe1.github.io/crate/docs/mixes/make-a-mix.html): sorting, editing, what goes next and making a mix
- [To the decks](https://m7kvqbe1.github.io/crate/docs/decks/rekordbox.html): rekordbox and USB sticks for CDJs and XDJs
- [Command line](https://m7kvqbe1.github.io/crate/docs/commands/getting-the-command.html): every `crate` command and its options
- [Help](https://m7kvqbe1.github.io/crate/docs/help/troubleshooting.html): troubleshooting, upgrading and what's new

The pages live in [docs/](docs) as Markdown. [Development](docs/development.md) covers building, testing, releases and the website. Agents can use [.claude/skills/crate/SKILL.md](.claude/skills/crate/SKILL.md).

## Licence

[AGPL-3.0-or-later](LICENSE), because Crate builds on [Essentia](https://essentia.upf.edu/). The Essentia models it downloads are non-commercial only. [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) lists everything else, including the IBM VGA font (CC BY-SA 4.0) and [baken](https://github.com/M-Igashi/baken) (MIT).
