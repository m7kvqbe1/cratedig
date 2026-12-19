import argparse
import math
import re
import signal
import sys
import threading
from collections.abc import Callable, Iterator
from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from crate import analyse, cluster, db, discogs, ffmpeg, grids, propose, rekordbox, review, roles, scan, settings, sticks, suggest
from crate.config import Config, leftover_home, move_old_home, unsetting_is_enough
from crate.device import restore, usb
from crate.mix import generate, outputs, plan
from crate.mix.model import MixOptions


@dataclass(frozen=True)
class Command:
    help: str
    run: Callable[[Config, argparse.Namespace], None]
    arguments: Callable[[argparse.ArgumentParser], None] = lambda _: None


def status(config: Config, _: argparse.Namespace) -> None:
    for name, count in db.counts(db.connect(config.database_path)).items():
        print(f"{name.replace('_', ' '):>22}: {count}")
    if ffmpeg.missing():
        print(ffmpeg.message())


def plural(number: int, noun: str) -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


KEPT = {
    "missing": "that aren't there",
    "unread": "Crate couldn't read, so check System Settings › Privacy & Security",
    "empty": "that are empty now",
}


def scan_line(found: dict[str, int]) -> str:
    removed = f", {found['removed']:,} removed" if found["removed"] else ""
    kept = "".join(f"; {found[reason]:,} more in folders {why}" for reason, why in KEPT.items() if found.get(reason))
    linked = f"; {plural(found['linked'], 'release')} linked to Discogs by their tags" if found.get("linked") else ""
    return f"Found {plural(found['tracks'], 'track')}{removed}{kept}{linked}"


HELD_BACK = {"skipped": "No Discogs token yet", "unreachable": "Couldn't reach Discogs", "refused": "Discogs turned down your token"}
DISCOGS_OFF = "Discogs lookup is off: turn it on in the Library tab, or run crate discogs"
CUT_SHORT = {"unreachable": "Discogs stopped answering", "refused": "Discogs turned down your token"}


def lookup_line(looked: dict[str, int]) -> str:
    reason = next((reason for reason in HELD_BACK if looked.get(reason)), None)
    done, matched = looked["looked up"], looked["matched"]
    if reason and done:
        return f"Looked up {done:,} of {plural(done + looked[reason], 'release')} before {CUT_SHORT[reason]}: {matched:,} found"
    if reason:
        left = looked[reason]
        return f"{HELD_BACK[reason]}, so {plural(left, 'release')} {'wasn' if left == 1 else 'weren'}'t looked up"
    if not done:
        return "No new releases to look up"
    return f"Looked up {plural(done, 'release')}: {matched:,} found on Discogs"


def analysis_line(analysed: dict[str, int]) -> str:
    if not analysed["analysed"]:
        return "No new tracks to analyse"
    unreadable = f", {analysed['errors']:,} couldn't be read" if analysed["errors"] else ""
    return f"Analysed {plural(analysed['analysed'], 'track')}{unreadable}"


def cluster_line(proposed: dict[str, int]) -> str:
    if not proposed["tracks"]:
        return "No tracks to sort yet"
    playlists = f"{plural(proposed['mix playlists'], 'mix playlist')} and {plural(proposed['role playlists'], 'role playlist')}"
    if not proposed["crates"]:
        return f"No crates yet, as too few tracks sound alike; made {playlists}"
    unsorted = f"; {plural(proposed['unsorted'], 'track')} left unsorted" if proposed["unsorted"] else ""
    return f"Sorted {plural(proposed['tracks'], 'track')} into {plural(proposed['crates'], 'crate')}, {playlists}{unsorted}"


def export_line(exported: dict[str, int]) -> str:
    playlists = sum(exported[kind] for kind in ("crates", "mix playlists", "role playlists", "runs"))
    return f"Wrote {plural(exported['tracks'], 'track')} in {plural(playlists, 'playlist')} for rekordbox"


def run_scan(config: Config, _: argparse.Namespace) -> None:
    print(scan_line(scan.scan(config)))


def run_discogs(config: Config, args: argparse.Namespace) -> None:
    print(lookup_line(discogs.lookup(config, retry_missing=args.retry_missing)))


def discogs_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("--retry-missing", action="store_true", help="Retry releases that had no match last time")


def run_analyse(config: Config, args: argparse.Namespace) -> None:
    print(analysis_line(analyse.analyse(config, workers=args.workers, limit=args.limit, retry_errors=args.retry_errors)))


def analyse_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("--workers", type=int, help="Parallel processes (default: CPU count minus two)")
    command.add_argument("--limit", type=int, help="Only analyse this many tracks")
    command.add_argument("--retry-errors", action="store_true", help="Retry tracks that failed last time")


def run_cluster(config: Config, _: argparse.Namespace) -> None:
    print(cluster_line(propose.propose(config)))


def run_export(config: Config, _: argparse.Namespace) -> None:
    print(export_line(rekordbox.export(config)))


def run_review(config: Config, args: argparse.Namespace) -> None:
    db.connect(config.database_path).close()
    review.serve(config, args.port, sys.stdin.fileno() if args.stop_with_stdin else None)


def review_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("--port", type=int, default=8765, help="Port to serve the interface on (default: 8765)")
    command.add_argument("--stop-with-stdin", action="store_true", help="Stop when standard input closes, as when the desktop app quits")


def describe(track: cluster.Track) -> str:
    return f"{track.artist or '?'} — {track.title or track.path}  ({track.bpm:.1f} BPM, {track.key or '?'})"


def run_next(config: Config, args: argparse.Namespace) -> None:
    library = suggest.load(config)
    matches = suggest.search(library, " ".join(args.query))
    if not matches:
        print("No track matches that search")
        return
    current = matches[0]
    print(f"After {describe(current)}" + (f"  [{len(matches) - 1} other matches, search more precisely to pick one]" if len(matches) > 1 else ""))
    tracks = {track.path: track for track in library.tracks}
    for item in suggest.suggestions(library, current.path, args.count):
        print(f"  {item['score']:.2f}  {describe(tracks[item['path']])}  ·  {item['key']}, {item['tempo']}, energy {item['energy']}")


def next_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("query", nargs="+", help="words from the artist, title or file name")
    command.add_argument("--count", type=int, default=12, help="How many tracks to suggest (default: 12)")


def print_progress(stage: str, share: float) -> None:
    print(f"{share:>5.0%}  {stage}", flush=True)


def mix_options(args: argparse.Namespace) -> MixOptions:
    return MixOptions(
        family=args.family,
        minutes=args.minutes,
        arc=args.arc,
        start=" ".join(args.start) if args.start else None,
        run=args.run,
        seed=args.seed,
        name=args.name,
        plan_only=args.plan_only,
        preview=args.preview,
        stems=not args.no_stems,
        loudness=args.loudness,
        save_run=args.save_run,
    )


def mix_summary(document: outputs.Document, folder: Path) -> str:
    minutes = round(document["seconds"] / 60)
    heading = f"{document['name']}: {minutes} min, {len(document['tracks'])} tracks"
    return "\n".join((heading, "", outputs.tracklist(document).rstrip("\n"), "", outputs.quality(document), f"Saved in {folder}"))


def run_mix(config: Config, args: argparse.Namespace) -> None:
    try:
        folder = generate.generate(config, mix_options(args), print_progress)
    except generate.MixError as error:
        sys.exit(f"Couldn't make the mix: {error}")
    document = outputs.load(config.mixes_dir, folder.name)
    print("\n" + (mix_summary(document, folder) if document else f"Saved in {folder}"))


def positive(text: str) -> float:
    value = float(text)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("must be a number more than 0")
    return value


def non_negative(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return value


def mix_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--family", choices=list(roles.FAMILIES), help="Dance family to mix (default: the start track's, else House or your biggest)"
    )
    command.add_argument("--minutes", type=positive, default=60.0, help="Length of the mix (default: 60)")
    command.add_argument("--arc", choices=list(plan.ARCS), default="journey", help="Energy shape across the mix")
    opening = command.add_mutually_exclusive_group()
    opening.add_argument("--start", nargs="+", metavar="QUERY", help="Open with the track that best matches these words, or a full path")
    opening.add_argument("--run", metavar="NAME", help="Mix a saved run in its own order, by id or name")
    command.add_argument("--seed", type=non_negative, default=0, help="Another seed gives another mix from the same settings")
    command.add_argument("--name", help="Name of the mix (default: family and arc, or the run's name)")
    command.add_argument("--plan-only", action="store_true", help="Plan the tracklist and transitions without rendering audio")
    command.add_argument("--preview", action="store_true", help="Faster, lower-quality time-stretch")
    command.add_argument("--no-stems", action="store_true", help="Don't take vocals out where two vocals would clash")
    command.add_argument("--loudness", type=float, default=-14.0, help="Target loudness in LUFS (default: -14)")
    command.add_argument("--save-run", action="store_true", help="Also save the tracklist as a run")


def mix_state(item: outputs.Summary) -> str:
    return item["verdict"] or ("unchecked" if item["file"] else "plan only")


def mix_line(item: outputs.Summary) -> str:
    minutes = round(float(item["seconds"] or 0) / 60)
    created = (item["created"] or "").replace("T", " ")[:16]
    return f"{created}  {item['name']}  ·  {minutes} min, {item['tracks']} tracks, {mix_state(item)}  [{item['id']}]"


def run_mixes(config: Config, _: argparse.Namespace) -> None:
    found = outputs.list_mixes(config.mixes_dir)
    print("\n".join(mix_line(item) for item in found) if found else "No mixes yet: make one with crate mix")


def prepare_line(tallied: dict[str, int]) -> str:
    return f"{sum(tallied.values())} tracks: " + ", ".join(f"{number} {note}" for note, number in tallied.items())


def run_prepare(config: Config, args: argparse.Namespace) -> None:
    try:
        prepared = generate.prepare(config, args.family, args.limit, print_progress)
    except generate.MixError as error:
        sys.exit(f"Couldn't prepare the tracks: {error}")
    print(prepare_line(generate.tally(prepared)))


def prepare_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("--family", choices=list(roles.FAMILIES), help="Dance family to prepare (default: House, else your biggest)")
    command.add_argument("--limit", type=int, help="Only analyse this many tracks, the most driving first")


def usb_progress(progress: usb.Progress) -> None:
    print(f"{progress.step:>8} {progress.done}/{progress.total}  {progress.file}", file=sys.stderr, flush=True)


@contextmanager
def interruptible(stopping: str = "once the tracks already converting finish") -> Iterator[threading.Event]:
    stop = threading.Event()

    def interrupted(signum: int, frame: object) -> None:
        if stop.is_set():
            raise KeyboardInterrupt
        stop.set()
        print(f"Stopping {stopping}; press Ctrl-C again to stop at once", file=sys.stderr, flush=True)

    previous = signal.signal(signal.SIGINT, interrupted)
    try:
        yield stop
    finally:
        signal.signal(signal.SIGINT, previous)


def usb_options(args: argparse.Namespace) -> usb.Options:
    stage = args.stage is not None
    return usb.Options(format=args.format, workers=args.workers or usb.DEFAULT_WORKERS, stage=stage, prune=args.prune)


def run_usb(config: Config, args: argparse.Namespace) -> None:
    target, options = args.stage or args.target, usb_options(args)
    if args.backups:
        run_backups(config, target, options)
        return
    if args.restore is not None:
        run_restore(config, target, options, args.restore)
        return
    try:
        if args.dry_run:
            print(usb.describe(usb.preview(config, target, options, usb_progress)))
            return
        with interruptible() as stop:
            summary = usb.export(config, target, options, usb_progress, stop)
        if summary.stick:
            sticks.remember(config, summary, options.format)
        print(usb.summarise(summary))
    except usb.ExportError as error:
        reasons = [*error.problems, *([usb.PRUNE_HINT] if error.dropping else [])]
        sys.exit("\n".join(["Couldn't export:", *(f"  {reason}" for reason in reasons)]))
    except usb.Stopped as error:
        sys.exit(f"Export {error}. Run the same command again to carry on.")
    except OSError as error:
        sys.exit(f"Couldn't export: {error}")


def run_backups(config: Config, target: Path, options: usb.Options) -> None:
    try:
        print(restore.listing(config, target, options))
    except usb.ExportError as error:
        sys.exit("\n".join(["Couldn't list the backups:", *(f"  {problem}" for problem in error.problems)]))


def run_restore(config: Config, target: Path, options: usb.Options, wanted: str) -> None:
    try:
        print(restore.summarise(restore.restore(config, target, options, wanted)))
    except usb.ExportError as error:
        sys.exit("\n".join(["Couldn't restore:", *(f"  {problem}" for problem in error.problems)]))
    except OSError as error:
        sys.exit(f"Couldn't restore: {error}")


def taken_at(text: str) -> str:
    if not re.fullmatch(r"[\d-]*", text):
        raise argparse.ArgumentTypeError("give the stick first, then the time of a backup as --backups lists it, for example 20261217-104300")
    return text


def at_least_one(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def usb_arguments(command: argparse.ArgumentParser) -> None:
    where = command.add_mutually_exclusive_group(required=True)
    where.add_argument("target", nargs="?", type=Path, help="Root of the mounted stick, for example /Volumes/MYSTICK")
    where.add_argument("--stage", type=Path, metavar="DIR", help="Write the stick's layout into a plain folder instead, for testing")
    formats = "aiff turns FLAC and ALAC into AIFF; mp3 makes every track a 320 kbps MP3 (default: aiff)"
    command.add_argument("--format", choices=["aiff", "mp3"], default="aiff", help=formats)
    action = command.add_mutually_exclusive_group()
    action.add_argument("--dry-run", action="store_true", help="Show what would be written, converted and removed; write nothing")
    action.add_argument("--backups", action="store_true", help="List the backups of the stick's library kept on your Mac")
    action.add_argument(
        "--restore",
        nargs="?",
        const="",
        type=taken_at,
        metavar="TIME",
        help="Put back the newest backup of the stick's library, or the one taken at TIME; rekordbox's OneLibrary copy stays on your Mac",
    )
    command.add_argument("--workers", type=at_least_one, help="Files to convert at once (default: one a CPU core, up to 4)")
    command.add_argument("--prune", action="store_true", help="Remove tracks even when that's all of them or more than a tenth")


def grids_head(tally: grids.Tally) -> str:
    if tally.analysed + tally.failed + tally.crashed + tally.timedout:
        return f"Analysed {plural(tally.analysed, 'track')}, {tally.steady:,} with a steady beat grid"
    return "Analysed no tracks" if tally.left else "No new tracks to analyse"


def grids_line(tally: grids.Tally) -> str:
    notes = [
        (tally.failed, f"{tally.failed:,} couldn't be analysed"),
        (tally.crashed, f"{plural(tally.crashed, 'track')} crashed the analysis and will be tried again"),
        (
            tally.timedout,
            f"{plural(tally.timedout, 'track')} took longer than {grids.TIMEOUT_SECONDS // 60} minutes and will be tried again",
        ),
        (tally.missing, f"{plural(tally.missing, 'track')} couldn't be found"),
        (tally.left, f"stopped with {tally.left:,} to go: run crate grids again to carry on"),
    ]
    return "; ".join([grids_head(tally), *(note for count, note in notes if count)])


def run_grids(config: Config, args: argparse.Namespace) -> None:
    if not config.playlists_path.exists():
        sys.exit("There are no playlists yet: run crate cluster first")
    try:
        with interruptible("after the tracks in progress") as stop:
            tally = grids.analysed(config, args.workers or grids.default_workers(), stop)
    except BrokenProcessPool:
        sys.exit("Couldn't load the beat and voice models: see the error above")
    print(grids_line(tally))


def grids_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("--workers", type=at_least_one, help="Tracks to analyse at once (default: a third of the CPU cores)")


def run_all(config: Config, _: argparse.Namespace) -> None:
    steps = {
        "scan": lambda: scan_line(scan.scan(config)),
        "discogs": lambda: lookup_line(discogs.lookup(config)) if settings.discogs_on(config.settings_path) else DISCOGS_OFF,
        "analyse": lambda: analysis_line(analyse.analyse(config)),
        "cluster": lambda: cluster_line(propose.propose(config)),
        "export": lambda: export_line(rekordbox.export(config)),
    }
    for name, step in steps.items():
        print(f"== {name}", flush=True)
        print(step(), flush=True)


COMMANDS: dict[str, Command] = {
    "all": Command("Scan, look up, analyse, cluster and export in one go", run_all),
    "scan": Command("Find the tracks in your music folders", run_scan),
    "discogs": Command("Look up Discogs genres and styles for each release", run_discogs, discogs_arguments),
    "analyse": Command("Analyse BPM, key, energy, style predictions and embeddings", run_analyse, analyse_arguments),
    "cluster": Command("Propose crates, mix and set-role playlists", run_cluster),
    "review": Command("Review and edit playlists in the browser", run_review, review_arguments),
    "export": Command("Write the playlists to rekordbox.xml", run_export),
    "usb": Command("Export the playlists and their audio to a USB stick for Pioneer CDJ and XDJ players", run_usb, usb_arguments),
    "next": Command("Suggest tracks to mix into after a given track", run_next, next_arguments),
    "mix": Command("Make a DJ mix from one dance family or a saved run", run_mix, mix_arguments),
    "mixes": Command("List the mixes made so far", run_mixes),
    "prepare": Command("Analyse a crate's beat grids and structure ahead of mixing", run_prepare, prepare_arguments),
    "grids": Command(
        "Find the beat grid of every track in your playlists, for the decks; takes hours, and carries on where it stopped",
        run_grids,
        grids_arguments,
    ),
    "status": Command("Show what has been scanned, looked up and analysed", status),
}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="crate")
    sub = root.add_subparsers(dest="command", required=True)
    for name, command in COMMANDS.items():
        command.arguments(sub.add_parser(name, help=command.help))
    return root


UNSET_OLD_HOME = "the old default, but Crate now keeps its library in ~/.crate and moves ~/.crate-sort there itself: unset CRATE_SORT_HOME"
SET_CRATE_HOME = "but Crate now reads its library folder from CRATE_HOME: set CRATE_HOME instead"


def main(argv: list[str] | None = None) -> None:
    args = parser().parse_args(sys.argv[1:] if argv is None else argv)
    leftover = leftover_home()
    if leftover is not None:
        advice = UNSET_OLD_HOME if unsetting_is_enough(leftover) else SET_CRATE_HOME
        sys.exit(f"CRATE_SORT_HOME is set to {leftover}, {advice}")
    moved = move_old_home()
    if moved is not None:
        print(f"Moved your library from ~/.crate-sort to {moved}", flush=True)
    try:
        COMMANDS[args.command].run(Config.load(), args)
    except db.NewerLibrary as error:
        sys.exit(str(error))
