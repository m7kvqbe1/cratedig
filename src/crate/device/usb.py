import hashlib
import json
import os
import re
import shutil
import sqlite3
import struct
import threading
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, replace
from functools import reduce
from itertools import groupby
from operator import attrgetter
from pathlib import Path, PurePosixPath

from crate import db, rekordbox, tree
from crate.config import Config
from crate.device import backups, baken, media, reuse, verify, volume
from crate.device.destination import (
    DEFAULT_WORKERS,
    PRUNE_HINT,
    RUNNING,
    Destination,
    ExportError,
    Progress,
    Report,
    Stopped,
    Summary,
    library,
    listed,
    locked,
    music_refusals,
    quiet,
    size_text,
    summarise,
    too_many,
    workspace,
)
from crate.device.destination import destination as place_of
from crate.device.manifest import ManifestError
from crate.device.manifest import recorded as manifest_of
from crate.device.reuse import Held
from crate.files import staged
from crate.rekordbox import Sent
from crate.tree import Node

__all__ = ["PRUNE_HINT", "RUNNING", "ExportError", "Progress", "Report", "Stopped", "Summary", "locked", "summarise", "workspace"]

PDB_PATH = "PIONEER/rekordbox/export.pdb"
REKORDBOX_COPY = tuple(f"PIONEER/rekordbox/{name}" for name in backups.REKORDBOX)
NOT_ROOT = "is not the root of a mounted volume"
GRIDLESS = "have no beat grid in the XML (no TEMPO)"
GRIDLESS_EFFECT = "the player shows their BPM only after detecting it while playing, and quantize and beat sync cannot use them"
AGAIN = "the stick may hold a half-written track: write it again before you play from it"
MAX_NAME = 48
PREFIX = 8
FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
SCALES = {"MB": 1e6, "GB": 1e9}
MARGIN = 10 * 1000**3
BATCH_BYTES = "CRATE_BATCH_BYTES"
CONVERTED: frozenset[media.Kind] = frozenset({"flac", "alac"})
PROBED = frozenset({".flac", ".m4a", ".mp4"})
FLAGS: dict[media.Target, tuple[str, ...]] = {"aiff": (), "mp3": ("--cdjsafe",)}
COUNTS = {
    "audio files copied": "copied",
    "audio files transcoded": "transcoded",
    "audio files already on the stick": "kept",
    "stale files removed": "removed",
    "tracks with analysis computed from the audio": "analysed",
    "files of rekordbox's old library removed": "cleared",
}


@dataclass(frozen=True)
class Options:
    format: media.Target = "aiff"
    workers: int = DEFAULT_WORKERS
    stage: bool = False
    prune: bool = False
    prune_up_to: int = 0
    stick: str | None = None


@dataclass(frozen=True)
class Conversion:
    source: str
    plan: media.Plan
    target: Path
    key: str


@dataclass(frozen=True)
class Kept:
    sent: Sent
    problem: str


@dataclass(frozen=True)
class Layout:
    tracks: int
    converting: int
    removed: tuple[str, ...]
    needed: int
    free: int
    skipped: tuple[str, ...]
    refusals: tuple[str, ...]
    dropping: int = 0
    backup: int = 0
    cache: int = 0
    batches: int = 0
    foreign: tuple[str, ...] = ()
    kept: int = 0
    copying: int = 0

    @property
    def removing(self) -> int:
        return len(self.removed) + len(self.foreign)


@dataclass(frozen=True)
class Preview:
    destination: Destination
    layout: Layout

    @property
    def refusals(self) -> tuple[str, ...]:
        return (*self.destination.refusals, *self.layout.refusals)


@dataclass(frozen=True)
class Sending:
    sent: dict[str, Sent]
    pending: tuple[Conversion, ...]
    problems: tuple[str, ...]
    keys: dict[str, str]


def located(config: Config, target: Path, options: Options) -> Destination:
    return place_of(config, target, options.stage, options.stick)


def destination(config: Config, target: Path, options: Options) -> Destination:
    place = located(config, target, options)
    missing = [baken.message()] if baken.binary() is None else []
    return replace(place, refusals=(*place.refusals, *music_refusals(config.roots, place.root, place.label), *missing))


def record_path(place: Destination) -> Path:
    return place.workspace / "sent.json"


def cache_folder(place: Destination) -> Path:
    return place.workspace / "aiff"


def analysis_folder(place: Destination) -> Path:
    return place.workspace / "analysis"


def record(place: Destination) -> tuple[str, dict[str, dict[str, str | int]]]:
    try:
        found = json.loads(record_path(place).read_text())
        return str(found["format"]), {source: item for source, item in found["tracks"].items() if isinstance(item, dict)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "", {}


def analysed(place: Destination) -> dict[str, Held]:
    try:
        found = json.loads(record_path(place).read_text()).get("analysis", {})
        return {source: Held(str(item["file"]), str(item["print"])) for source, item in found.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def entry(place: Destination, item: Mapping[str, str | int]) -> Sent:
    path = str(place.root / str(item["stick"]).lstrip("/")) if "stick" in item else str(item["path"])
    return Sent(path, int(item["size"]))


def recorded(place: Destination) -> tuple[str, dict[str, Sent]]:
    target, tracks = record(place)
    try:
        return target, {source: entry(place, item) for source, item in tracks.items()}
    except (KeyError, TypeError, ValueError):
        return "", {}


def converted_keys(place: Destination) -> dict[str, str]:
    return {source: str(item["key"]) for source, item in record(place)[1].items() if "key" in item}


def listed_files(place: Destination) -> frozenset[str] | None:
    try:
        found = json.loads(record_path(place).read_text())["files"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return frozenset(str(path) for path in found) if isinstance(found, list) else None


def stored(
    place: Destination, target: str, tracks: Mapping[str, Mapping[str, str | int]], files: Collection[str], analysis: Mapping[str, Held]
) -> None:
    held = {source: {"file": item.file, "print": item.print} for source, item in analysis.items()}
    with staged(record_path(place), ".json") as temporary:
        temporary.write_text(json.dumps({"format": target, "tracks": tracks, "files": sorted(files), "analysis": held}))


def remember(
    place: Destination,
    target: media.Target,
    sent: Mapping[str, Sent],
    keys: Mapping[str, str],
    files: Collection[str],
    analysis: Mapping[str, Held],
) -> None:
    def item(source: str, found: Sent) -> dict[str, str | int]:
        path = Path(found.path)
        if source in keys and path.is_relative_to(place.root):
            return {"stick": f"/{path.relative_to(place.root)}", "size": found.size, "key": keys[source]}
        return {"path": found.path, "size": found.size}

    stored(place, target, {source: item(source, found) for source, found in sent.items()}, files, analysis)


def remember_files(place: Destination, files: Collection[str]) -> None:
    target, tracks = record(place)
    stored(place, target, tracks, files, analysed(place))


def folded(path: str) -> str:
    return unicodedata.normalize("NFC", f"/{path.lstrip('/')}").lower()


def stick_files(place: Destination) -> dict[str, str]:
    try:
        found = [path for path in (place.root / "Contents").rglob("*") if not path.name.startswith(".") and path.is_file()]
    except OSError:
        return {}
    shown = (f"/{path.relative_to(place.root)}" for path in found)
    return {folded(path): path for path in shown}


def written_by_old_crate(place: Destination) -> set[str]:
    try:
        return {folded(path) for path in manifest_of(place).audio}
    except (ManifestError, OSError):
        return set()


def owned_files(place: Destination) -> frozenset[str]:
    listed = listed_files(place)
    sticks = {folded(str(item["stick"])) for item in record(place)[1].values() if "stick" in item}
    legacy = {folded(row.file_path) for row in stick_rows(place)} if listed is None and record_path(place).is_file() else set()
    return frozenset({*(listed or ()), *sticks, *legacy, *written_by_old_crate(place)})


def owned_after(place: Destination, owned: Collection[str], snapshot: Collection[str], rows: Collection[str]) -> frozenset[str]:
    return frozenset(key for key in stick_files(place) if key in owned or key in rows or key not in snapshot)


def source_key(source: str, found: os.stat_result) -> str:
    return hashlib.sha256(f"{source}\0{found.st_size}\0{found.st_mtime}".encode()).hexdigest()[:16]


def stick_name(name: str) -> str:
    found = unicodedata.normalize("NFC", name)
    dot = found.rfind(".")
    stem, ext = (found[:dot], found[dot:]) if dot > 0 else (found, "")
    safe = FORBIDDEN.sub("_", ext)
    return FORBIDDEN.sub("_", stem if stem.strip() else "track")[: MAX_NAME - len(safe)] + safe


def name_prefix(source: str) -> str:
    return hashlib.sha256(source.encode()).hexdigest()[:PREFIX]


def converted_name(source: str) -> str:
    return stick_name(f"{name_prefix(source)} {Path(source).stem}.aiff")


def named_for(source: str, found: Sent) -> bool:
    return Path(found.path).name.startswith(f"{name_prefix(source)} ")


def still_there(found: Sent | None) -> bool:
    return found is not None and Path(found.path).is_file() and Path(found.path).stat().st_size == found.size


def held_on(place: Destination, found: Sent | None) -> bool:
    return found is not None and Path(found.path).is_relative_to(place.root) and still_there(found)


def kept_copy(place: Destination, problem: str, found: Sent | None) -> Kept | str:
    return Kept(found, f"{problem}, so the copy already on the stick stays") if found is not None and held_on(place, found) else problem


def problem_of(item: Kept | str) -> str:
    return item.problem if isinstance(item, Kept) else item


def conversion(
    place: Destination, source: str, found: os.stat_result, before: Mapping[str, Sent], keys: Mapping[str, str]
) -> Sent | Kept | Conversion | str:
    key = source_key(source, found)
    if keys.get(source) == key and still_there(before.get(source)):
        return before[source]
    try:
        probed = media.source(Path(source))
    except (media.MediaError, OSError) as error:
        return kept_copy(place, f"can't read {source}: {error}", before.get(source))
    target = cache_folder(place) / key / converted_name(source)
    return Conversion(source, media.plan(probed, "aiff"), target, key) if probed.kind in CONVERTED else Sent(source, found.st_size)


def sending(place: Destination, sources: Sequence[str], options: Options, before: Mapping[str, Sent]) -> Sending:
    keys = converted_keys(place)

    def one(source: str) -> Sent | Kept | Conversion | str:
        try:
            found = os.stat(source)
        except OSError:
            return before.get(source, Sent(source, 0))
        if options.format == "mp3" or Path(source).suffix.lower() not in PROBED:
            return Sent(source, found.st_size)
        return conversion(place, source, found, before, keys)

    planned = {source: one(source) for source in sources}
    sent = {source: item.sent if isinstance(item, Kept) else item for source, item in planned.items() if isinstance(item, Sent | Kept)}
    return Sending(
        sent,
        tuple(item for item in planned.values() if isinstance(item, Conversion)),
        tuple(problem_of(item) for item in planned.values() if isinstance(item, str | Kept)),
        {source: key for source, key in keys.items() if source in sent and sent[source] == before.get(source)},
    )


def convert(item: Conversion) -> Sent | str:
    item.target.parent.mkdir(parents=True, exist_ok=True)
    try:
        media.transcode(item.plan, item.target)
    except media.MediaError as error:
        return str(error)
    return Sent(str(item.target), item.target.stat().st_size)


def convert_all(
    pending: Sequence[Conversion], options: Options, step: str, report: Report, stop: threading.Event | None
) -> tuple[dict[str, Sent], dict[str, str]]:
    def collected(done: int, item: Conversion, future: Future[Sent | str | None]) -> tuple[str, Sent | str | None]:
        found = future.result()
        report(Progress(step, item.source, done, len(pending)))
        return item.source, found

    with ThreadPoolExecutor(max_workers=max(options.workers, 1)) as pool:
        futures = [(item, pool.submit(lambda item: None if halted(stop) else convert(item), item)) for item in pending]
        outcomes = [collected(done, item, future) for done, (item, future) in enumerate(futures, 1)]
    if halted(stop):
        raise Stopped(f"stopped after converting {sum(isinstance(found, Sent) for _, found in outcomes)} of {len(pending)} files")
    return {source: found for source, found in outcomes if isinstance(found, Sent)}, {
        source: found for source, found in outcomes if isinstance(found, str)
    }


def halted(stop: threading.Event | None) -> bool:
    return stop is not None and stop.is_set()


def ticker(step: str, report: Report, stop: threading.Event | None) -> baken.Tick:
    def tick(done: int, total: int) -> None:
        if halted(stop):
            raise Stopped(f"stopped while {step}")
        report(Progress(step, "", done, total))

    return tick


def size_of(item: Conversion) -> int:
    return media.delivered_size(item.plan)


def batched(pending: Sequence[Conversion], room: int) -> list[tuple[Conversion, ...]]:
    def add(groups: list[tuple[Conversion, ...]], item: Conversion) -> list[tuple[Conversion, ...]]:
        if groups and sum(map(size_of, groups[-1])) + size_of(item) <= room:
            return [*groups[:-1], (*groups[-1], item)]
        return [*groups, (item,)]

    return reduce(add, pending, [])


def batch_room(free: int, backup: int) -> int:
    chosen = os.environ.get(BATCH_BYTES, "")
    return int(chosen) if chosen.isdigit() else free - backup - MARGIN


def stick_rows(place: Destination) -> list[verify.TrackRow]:
    try:
        return verify.tracks((place.root / PDB_PATH).read_bytes())
    except (OSError, ValueError, IndexError, KeyError, struct.error):
        return []


def held_as(found: Sent) -> tuple[str, int]:
    return Path(found.path).name[: PREFIX + 1], found.size


def on_stick(place: Destination, rows: Sequence[verify.TrackRow], converted: Mapping[str, Sent]) -> dict[str, Sent]:
    found = sorted((Sent(str(place.root / row.file_path.lstrip("/")), row.size) for row in rows), key=held_as)
    held = {key: tuple(group) for key, group in groupby(found, key=held_as)}

    def claim(source: str) -> Sent | None:
        return next((item for item in held.get((f"{name_prefix(source)} ", converted[source].size), ()) if still_there(item)), None)

    return {source: match for source in converted for match in [claim(source)] if match}


def matching(stem: str, shown: str) -> bool:
    base = re.sub(r"-\d+$", "", shown)
    return stem == shown or (bool(base) and stem.startswith(base))


def anything(row: verify.TrackRow) -> bool:
    return True


def by_size(rows: Iterable[verify.TrackRow]) -> dict[int, list[verify.TrackRow]]:
    return {size: list(group) for size, group in groupby(sorted(rows, key=attrgetter("size")), key=attrgetter("size"))}


def claimed(
    rows: Sequence[verify.TrackRow], wanted: Mapping[str, Sent], fits: Callable[[verify.TrackRow], bool] = anything
) -> dict[str, verify.TrackRow]:
    sized = by_size(rows)

    def claim(held: dict[str, verify.TrackRow], source: str) -> dict[str, verify.TrackRow]:
        stem, taken = Path(wanted[source].path).stem, {row.file_path for row in held.values()}
        shown = (row for row in sized.get(wanted[source].size, ()) if row.file_path not in taken)
        named = (row for row in shown if matching(stem, PurePosixPath(row.file_path).stem))
        candidates = sorted(named, key=lambda row: PurePosixPath(row.file_path).stem != stem)
        match = next((row for row in candidates if fits(row)), None)
        return {**held, source: match} if match else held

    groups = groupby(sorted(wanted, key=lambda source: wanted[source].size), key=lambda source: wanted[source].size)
    return {source: row for _, sources in groups for source, row in reduce(claim, sources, {}).items()}


def analysis_on_stick(rows: Sequence[verify.TrackRow], files: Mapping[str, Sent], marks: Mapping[str, str]) -> dict[str, Held]:
    found = claimed([row for row in rows if row.analyze_path], {source: files[source] for source in marks})
    return {source: Held(row.file_path, marks[source]) for source, row in found.items()}


def renamed(place: Destination, sources: Collection[str], before: Mapping[str, Sent], keys: Mapping[str, str]) -> dict[str, Sent]:
    def moved(source: str) -> Sent:
        found = before[source]
        target = Path(found.path).with_name(converted_name(source))
        if target.exists():
            return found
        try:
            Path(found.path).rename(target)
        except OSError:
            return found
        return Sent(str(target), found.size)

    old = (
        source
        for source in sources
        if source in keys and still_there(before.get(source)) and Path(before[source].path).is_relative_to(place.root)
    )
    return {source: moved(source) for source in old if not named_for(source, before[source])}


def moved_back(found: Sent, original: Sent) -> bool:
    try:
        Path(found.path).rename(original.path)
    except OSError:
        return False
    return True


def renamed_back(moved: Mapping[str, Sent], before: Mapping[str, Sent]) -> frozenset[str]:
    return frozenset(source for source, found in moved.items() if moved_back(found, before[source]))


def xml_writer(
    config: Config, connection: sqlite3.Connection, place: Destination, everything: Collection[str], name: str = "collection.xml"
) -> Callable[[Mapping[str, Sent]], Path]:
    playlists = json.loads(config.playlists_path.read_text())
    rows = [row for row in connection.execute(rekordbox.TRACK_QUERY).fetchall() if row["path"] in everything]
    deck = rekordbox.deck_notes(config, connection, playlists["vibes"])
    saved = tree.saved_runs(config.runs_path, config.backups_dir)
    beats = rekordbox.timings(config, [row["path"] for row in rows])

    def write(sent: Mapping[str, Sent]) -> Path:
        chosen = [row for row in rows if row["path"] in sent]
        xml = rekordbox.document(playlists["vibes"], playlists["mixes"], playlists.get("roles", []), saved, chosen, deck, beats, sent)
        path = place.workspace / name
        path.parent.mkdir(parents=True, exist_ok=True)
        xml.write(path, encoding="UTF-8", xml_declaration=True)
        return path

    return write


def held_library(place: Destination) -> list[Path]:
    return [place.root / path for path in (PDB_PATH, *REKORDBOX_COPY) if (place.root / path).is_file()]


def backup_problems(place: Destination, needed: int, room: volume.Space) -> list[str]:
    if needed <= room.free:
        return []
    return [f"backing up the library on {place.label} needs {size_text(needed)} on your Mac, but it has {size_text(room.free)} free"]


def backed_up(place: Destination, spare: Collection[Path] = ()) -> Path | None:
    held = held_library(place)
    if not held:
        return None
    try:
        return backups.take(place.backups, held, spare=spare)
    except OSError as error:
        problem = f"couldn't back up the library on {place.label} to your Mac ({(error.strerror or str(error)).lower()}), so it was left as it was"
        raise ExportError([problem]) from error


def pruning(place: Destination, gone: Sequence[str], foreign: Sequence[str], total: int, options: Options) -> tuple[int, list[str]]:
    removing, many = len(gone) + len(foreign), too_many(len(gone), total)
    if options.prune or removing <= options.prune_up_to or not (foreign or many):
        return 0, []
    check = "check the music is reachable and the playlists are the ones you meant"
    files = "file" if len(foreign) == 1 else "files"
    return removing, [
        *(
            [f"this would remove {len(gone)} of the {total} tracks on {place.label}, with any cues set on the deck: {check}"]
            if many
            else []
        ),
        *(
            [
                f"{place.label} holds {len(foreign)} {files} Crate didn't put there, which writing would remove: use another stick, or move them off it"
            ]
            if foreign
            else []
        ),
    ]


def arguments(xml: Path, place: Destination, options: Options, extra: Sequence[str]) -> list[str]:
    device = [
        "expressport",
        str(xml),
        "--device",
        str(place.root),
        "--device-name",
        place.label if place.stick else place.root.name,
        "--no-settings",
        "--generate-analysis",
    ]
    return [*device, *FLAGS[options.format], *extra]


def bytes_of(text: str) -> int:
    number, unit = text.split()
    return round(float(number) * SCALES.get(unit, 1))


def said(lines: Sequence[str], mark: str) -> list[str]:
    return [
        line.removeprefix(mark).strip()
        for line in lines
        if line.startswith(mark) and NOT_ROOT not in line and "rekordbox is running" not in line
    ]


def planned(lines: Sequence[str]) -> dict[str, int]:
    notes = said(lines, "▸")
    space = next(
        (note.removeprefix("Space: up to ").split(" to write, ") for note in notes if note.startswith("Space:")), ["0 MB", "0 MB free"]
    )
    return {"needed": bytes_of(space[0]), "free": bytes_of(space[-1].removesuffix(" free"))}


def counted(lines: Sequence[str]) -> dict[str, int]:
    pairs = (line.strip().removeprefix("•").strip().split(" ", 1) for line in lines if line.strip().startswith("•"))
    found = {COUNTS[label]: int(number) for number, label in (pair for pair in pairs if len(pair) == 2) if label in COUNTS}
    done = next((line for line in lines if "Done!" in line), "")
    return {**found, "tracks": int(done.split("Done!")[1].split()[0]) if done else -1}


def ran(arguments: list[str], step: str, report: Report, stop: threading.Event | None) -> baken.Finished:
    try:
        finished = baken.run(arguments, lambda done, total: report(Progress(step, "", done, total)), lambda: halted(stop))
    except (baken.BakenError, OSError) as error:
        raise ExportError([str(error)]) from error
    if finished is None:
        raise Stopped(f"stopped while {step}, so {AGAIN}")
    return finished


@dataclass(frozen=True)
class Plan:
    place: Destination
    sources: tuple[str, ...]
    sending: Sending
    layout: Layout
    batches: tuple[tuple[Conversion, ...], ...]
    owned: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Written:
    sent: dict[str, Sent]
    keys: dict[str, str]
    files: frozenset[str]
    analysis: dict[str, Held]
    runs: tuple[baken.Finished, ...] = ()
    converted: int = 0
    failed: tuple[str, ...] = ()
    gridless: int = 0


def layout(place: Destination, options: Options, connection: sqlite3.Connection, root: Node, report: Report) -> Plan:
    known = {row[0] for row in connection.execute("SELECT path FROM tracks")}
    sources = tuple(path for path in dict.fromkeys(tree.paths(root)) if path in known)
    written, before = recorded(place)
    report(Progress("planning", "", 0, len(sources)))
    found = sending(place, sources, options, before)
    unchanged = {source for source, item in found.sent.items() if written == options.format and item == before.get(source)}
    fresh = sum(1 for source, item in found.sent.items() if source not in unchanged and item.size > 0)
    copying, converting = {"aiff": (fresh, len(found.pending)), "mp3": (0, fresh)}[options.format]
    gone = tuple(sorted(set(before) - set(sources)))
    owned = owned_files(place)
    foreign = tuple(sorted(path for key, path in stick_files(place).items() if key not in owned))
    dropping, guarded = pruning(place, gone, foreign, len(before), options)
    mac = volume.space(place.workspace)
    backup = backups.needed(held_library(place), mac)
    largest = max(map(size_of, found.pending), default=0)
    groups = tuple(batched(found.pending, max(batch_room(mac.free, backup), largest)))
    short = f"converting a FLAC or ALAC file to AIFF needs up to {size_text(largest)} on your Mac, but it has {size_text(mac.free)} free"
    refusals = (*([short] if largest and largest + backup > mac.free else []), *backup_problems(place, backup, mac), *guarded)
    unknown = tuple(f"{path} isn't in the library" for path in dict.fromkeys(tree.paths(root)) if path not in known)
    cache = sum(map(size_of, found.pending))
    problems = (*unknown, *found.problems)
    plan = Layout(
        len(sources), converting, gone, 0, 0, problems, refusals, dropping, backup, cache, len(groups), foreign, len(unchanged), copying
    )
    return Plan(place, sources, found, plan, groups, owned)


def untouched(found: Layout) -> Layout:
    return replace(found, removed=(), foreign=(), refusals=(), dropping=0)


def preview(config: Config, target: Path, options: Options, report: Report = quiet) -> Preview:
    place = destination(config, target, options)
    with closing(db.connect(config.database_path)) as connection:
        plan = layout(place, options, connection, library(config), report)
        if place.refusals:
            holds_music = bool(music_refusals(config.roots, place.root, place.label))
            return Preview(place, untouched(plan.layout) if holds_music else plan.layout)
        place.root.mkdir(parents=True, exist_ok=True)
        originals = {item.source: Sent(item.source, item.plan.source.size) for item in plan.sending.pending}
        xml = xml_writer(config, connection, place, plan.sources, "preview.xml")({**plan.sending.sent, **originals})
    finished = ran(arguments(xml, place, options, ["--dry-run"]), "planning", report, None)
    if finished.code != 0:
        raise ExportError(["baken couldn't plan the export:", *finished.errors])
    shown = planned(finished.lines)
    needed = shown["needed"] + sum(size_of(item) - item.plan.source.size for item in plan.sending.pending)
    short = [f"{place.label} needs {size_text(needed)} but has {size_text(shown['free'])} free"] if needed > shown["free"] else []
    found = replace(
        plan.layout,
        needed=needed,
        free=shown["free"],
        skipped=(*plan.layout.skipped, *said(finished.lines, "⚠")),
        refusals=(*plan.layout.refusals, *short),
    )
    return Preview(place, found)


def gridless(xml: Path, rows: Sequence[verify.TrackRow]) -> int:
    tracks = ET.parse(xml).getroot().iter("TRACK")
    bare = {track.get("TrackID") for track in tracks if track.get("Location") and track.find("TEMPO") is None}
    return sum(1 for row in rows if str(row.content_id) in bare)


def grid_warnings(lines: Sequence[str], count: int) -> list[str]:
    kept = [line for line in said(lines, "⚠") if GRIDLESS not in line]
    return [*kept, *([f"{count:,} of them {GRIDLESS}: {GRIDLESS_EFFECT}"] if count else [])]


def finished_writing(place: Destination, finished: baken.Finished) -> baken.Finished:
    if counted(finished.lines)["tracks"] < 0:
        raise ExportError([f"baken couldn't write {place.label}:", *finished.errors, *said(finished.lines, "⚠"), AGAIN.capitalize()])
    return finished


def summary(place: Destination, plan: Plan, written: Written, backup: Path | None) -> Summary:
    every = [counted(finished.lines) for finished in written.runs]
    counts = every[-1]
    errors = (line for finished in written.runs if finished.code for line in finished.errors)
    warnings = dict.fromkeys((*grid_warnings(written.runs[-1].lines, written.gridless), *errors))
    return Summary(
        root=place.root,
        label=place.label,
        stick=place.stick,
        tracks=counts["tracks"],
        copied=sum(found.get("copied", 0) for found in every),
        transcoded=sum(found.get("transcoded", 0) for found in every) + written.converted,
        kept=max(counts.get("kept", 0) - sum(found.get("copied", 0) + found.get("transcoded", 0) for found in every[:-1]), 0),
        removed=counts.get("removed", 0),
        analysed=sum(found.get("analysed", 0) for found in every),
        warnings=(*plan.layout.skipped, *written.failed, *warnings),
        stick_warnings=place.warnings,
        left_off=max(len(plan.sources) - counts["tracks"], 0),
        cleared=counts.get("cleared", 0),
        backup=backup,
    )


def export(config: Config, target: Path, options: Options, report: Report = quiet, stop: threading.Event | None = None) -> Summary:
    place = destination(config, target, options)
    if place.refusals:
        raise ExportError(place.refusals)
    with locked(place.workspace), closing(db.connect(config.database_path)) as connection:
        place.root.mkdir(parents=True, exist_ok=True)
        plan = layout(place, options, connection, library(config), report)
        if plan.layout.refusals:
            raise ExportError(plan.layout.refusals, plan.layout.dropping)
        shutil.rmtree(cache_folder(place), ignore_errors=True)
        shutil.rmtree(analysis_folder(place), ignore_errors=True)
        write = xml_writer(config, connection, place, plan.sources)
        backup = backed_up(place)
        _, recorded_before = recorded(place)
        earlier = converted_keys(place)
        moved = renamed(place, plan.sources, recorded_before, earlier)
        before = {**recorded_before, **moved}
        owned = plan.owned | {folded(str(Path(found.path).relative_to(place.root))) for found in moved.values()}
        reused = analysed(place)
        if moved:
            remember(place, options.format, before, earlier, owned, reused)
        start = {
            source: moved.get(source, found) if found == recorded_before.get(source) else found
            for source, found in plan.sending.sent.items()
        }
        passes = plan.batches or ((),)
        root = analysis_folder(place)
        version = baken.version()

        def one(state: Written, numbered: tuple[int, tuple[Conversion, ...]]) -> Written:
            number, batch = numbered
            final = number == len(passes)
            label = f" batch {number} of {len(passes)}" if len(passes) > 1 else ""
            snapshot = frozenset(stick_files(place))
            try:
                converted, failed = convert_all(batch, options, f"converting{label}", report, stop)
                fallback = {source: before[source] for source in failed if held_on(place, before.get(source))}
                waiting = {
                    item.source: before[item.source]
                    for later in passes[number:]
                    for item in later
                    if held_on(place, before.get(item.source))
                }
                handed = {**state.sent, **waiting, **fallback, **converted}
                xml = write(handed)
                marks = reuse.offer(
                    xml,
                    handed,
                    state.analysis,
                    place.root,
                    stick_rows(place),
                    root,
                    target=options.format,
                    version=version,
                    workers=options.workers,
                    tick=ticker(f"reading the stick's waveforms{label}", report, stop),
                )
                extra = ["--anlz-dir", str(root), *(["--prune"] if final else [])]
                finished = finished_writing(place, ran(arguments(xml, place, options, extra), f"writing{label}", report, stop))
                rows = stick_rows(place)
                held = on_stick(place, rows, converted)
                found = analysis_on_stick(rows, handed, marks)
            except (ExportError, Stopped):
                undone = moved if number == 1 else {}
                restored = renamed_back(undone, recorded_before)
                files = owned_after(place, state.files, snapshot, ())
                if undone:
                    back = {**before, **{source: recorded_before[source] for source in restored}}
                    remember(place, options.format, back, earlier, files, state.analysis)
                else:
                    remember_files(place, files)
                raise
            finally:
                for item in batch:
                    shutil.rmtree(item.target.parent, ignore_errors=True)
                shutil.rmtree(root, ignore_errors=True)
            files = owned_after(place, state.files, snapshot, {folded(row.file_path) for row in rows})
            kept = {
                item.source: before[item.source] for item in batch if item.source not in held and held_on(place, before.get(item.source))
            }
            keys = {
                **state.keys,
                **{item.source: item.key for item in batch if item.source in held},
                **{source: earlier[source] for source in kept if source in earlier},
            }
            sent = {**state.sent, **kept, **held}
            failures = tuple(problem_of(kept_copy(place, problem, before.get(source))) for source, problem in failed.items())
            analysis = found if final else {**state.analysis, **found}
            remember(
                place,
                options.format,
                sent if final else {**before, **sent},
                keys if final else {**earlier, **keys},
                files,
                analysis,
            )
            return Written(
                sent,
                keys,
                files,
                analysis,
                (*state.runs, finished),
                state.converted + len(held),
                (*state.failed, *failures),
                gridless(xml, rows),
            )

        written = reduce(one, enumerate(passes, 1), Written(start, plan.sending.keys, owned, reused))
        return summary(place, plan, written, backup)


def describe(found: Preview) -> str:
    plan, place = found.layout, found.destination
    kind = f"{place.label}" if place.stick else "a staging folder"
    head = [
        f"Export to {place.root} ({kind})",
        f"  {plan.tracks} tracks: keep {plan.kept}, copy {plan.copying}, convert {plan.converting}, remove {plan.removing}",
        f"  needs {size_text(plan.needed)}, {size_text(plan.free)} free",
        *(
            [f"  converts {size_text(plan.cache)} in {plan.batches} batches, each cleared from your Mac once on the stick"]
            if plan.cache
            else []
        ),
        *([f"  backs up {size_text(plan.backup)} of the library to your Mac first"] if plan.backup else []),
    ]
    sections = {
        "Remove": [*plan.removed, *plan.foreign],
        "Warnings": [*place.warnings, *plan.skipped],
        "Would refuse": [*found.refusals, *([PRUNE_HINT] if plan.dropping else [])],
    }
    return "\n".join([*head, *(line for title, items in sections.items() if items for line in (f"{title}:", *listed(items)))])
