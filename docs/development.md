# Development

## Command line

The `crate` command runs from a checkout with [uv](https://docs.astral.sh/uv/). `uv run crate --help` lists the commands with a line on each, and `uv run crate <command> --help` shows its options. Set `CRATE_HOME` to use a library other than `~/.crate`.

`.claude/skills/crate/SKILL.md` is the playbook for an agent using the `crate` command: where the library lives, what each command does, building and updating crates, exporting to rekordbox or a USB stick, making mixes and keeping the user's music and sticks safe.

## Development

`src/crate` holds the engine and the `crate` command (Python 3.12), `ui` the interface (Svelte 5 and TypeScript) and `desktop` the Mac app shell (Tauri 2). You need uv, Node 24.15 or later and ffmpeg (`brew install uv node ffmpeg`), and Rust from [rustup](https://rustup.rs). The `crate` command and the tests use the ffmpeg on your PATH. The Mac app comes with its own: `desktop/scripts/build-ffmpeg.sh` builds an audio-only, LGPL ffmpeg and ffprobe from pinned FFmpeg and LAME source (about a minute, with Xcode's command line tools), and `install.sh` and releases reuse that build from `desktop/build/ffmpeg` until the script changes. `desktop/scripts/fetch-baken.sh` downloads a pinned baken release, checks it against its SHA-256 and keeps it in `desktop/build/baken`; the `crate` command uses the baken on your PATH (`brew install M-Igashi/tap/baken`).

```sh
npm --prefix ui ci && npm --prefix ui run build           # build the interface into src/crate/web
uv run crate review                                       # serve it at http://127.0.0.1:8765
npm --prefix ui run dev                                   # alongside it, a hot-reloading interface at http://localhost:5173
npm --prefix desktop ci && npm --prefix desktop run dev   # the app shell, running crate review from this checkout
sh desktop/scripts/install.sh                             # build the app and replace /Applications/Crate.app
```

Tests and lint:

```sh
uv run pytest && uvx ruff check --select F,I --line-length 140 src tests scripts
npm --prefix ui run lint && npm --prefix ui test
(cd desktop/src-tauri && cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test)
```

## Releases

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/). Every merge to `main` runs CI, then [semantic-release](https://semantic-release.gitbook.io/) works out the next version from the commits (`fix:` and `perf:` bump the patch, `feat:` the minor, `!` the major) and, when there is one, builds the DMG and publishes a GitHub release with it attached, along with the FFmpeg and LAME source the app's ffmpeg was built from. The DMG is always attached as `Crate_aarch64.dmg`, without the version, so the website's download buttons can link to [releases/latest/download/Crate_aarch64.dmg](https://github.com/m7kvqbe1/crate/releases/latest/download/Crate_aarch64.dmg) and always get the newest one.

## Website and docs

The website lives in `site/` and the docs in `docs/`: one Markdown file a page, in the order `docs/nav.json` gives. `scripts/site-docs.py` copies the site into `_site/` and renders the docs into `_site/docs/`, and stops with a list of what's wrong if a link, heading or picture is missing. The site deploys to GitHub Pages whenever either folder changes on `main`, and again after each release, so the What's new page keeps up. [docs/_writing.md](_writing.md) says how a page is written.

```sh
uv run scripts/site-docs.py --check                                # check the docs without building
uv run scripts/site-docs.py && python3 -m http.server --directory _site   # build, then read it at http://localhost:8000
npx --yes pagefind@1.5.2 --site _site --glob "docs/**/*.html"      # add the search index (without it, search matches page titles)
uv run python scripts/docs-data.py                                 # after a command, an option or an energy arc changes
```

The command pages take their usage and options from `docs/_data/commands.json`, and the energy arc pictures come from the arcs themselves; `scripts/docs-data.py` writes both from the code, and a test fails when they fall behind. The Keys page and the app's Help window share one list, `ui/src/lib/help.json`.

The pictures in the docs are captures of the real interface. `uv run scripts/docs-shots.py /tmp/crate-shots --channel chrome` retakes them all from a copy of a library (make one with `cp -cR ~/.crate /tmp/crate-shots`), with folder paths and the Discogs token replaced by made-up ones; name one or more captures after the folder to retake only those.

The landing page's tracks, crates, mix and suggestions come from a real library: `uv run python scripts/site-data.py` rewrites `site/data/` from the library at `~/.crate`, or at `CRATE_HOME` if set.
