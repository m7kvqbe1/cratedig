import fcntl
import hashlib
import os
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from crate import ffmpeg, tree
from crate.config import Config
from crate.device import volume
from crate.device.volume import Volume
from crate.tree import Node

DROP_SHARE = 0.1
DROP_FLOOR = 5
PRUNE_HINT = "pass --prune to remove them anyway"
SWAPPED = "the {label} plugged in now isn't the stick you picked: look again and pick it"
DEFAULT_WORKERS = min(4, os.cpu_count() or 1)
UNITS = ("bytes", "KB", "MB", "GB", "TB")
RUNNING = "rekordbox is running: quit it first, because it rewrites any device library it can see"
WONT = "and Crate won't write to it because writing could remove that music"
ELSEWHERE = "copy the music to your Mac or another drive and use that folder instead, or use another stick"
HOLDS = f"{{label}} holds your music folder {{folder}}, {WONT}: {ELSEWHERE}"
INSIDE = f"{{label}} is inside your music folder {{folder}}, {WONT}: write somewhere outside your music folders"


class ExportError(Exception):
    def __init__(self, problems: Sequence[str], dropping: int = 0) -> None:
        super().__init__("\n".join(problems))
        self.problems = tuple(problems)
        self.dropping = dropping


class Stopped(Exception):
    pass


@dataclass(frozen=True)
class Progress:
    step: str
    file: str
    done: int
    total: int


Report = Callable[[Progress], None]


def quiet(_: Progress) -> None:
    return None


@dataclass(frozen=True)
class Destination:
    root: Path
    workspace: Path
    label: str
    refusals: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    stick: bool = True

    @property
    def manifest_path(self) -> Path:
        return self.workspace / "manifest.json"

    @property
    def backups(self) -> Path:
        return self.workspace / "backups"


@dataclass(frozen=True)
class Summary:
    root: Path
    label: str
    stick: bool
    tracks: int
    copied: int
    transcoded: int
    kept: int
    removed: int
    analysed: int
    warnings: tuple[str, ...]
    stick_warnings: tuple[str, ...] = ()
    left_off: int = 0
    cleared: int = 0
    backup: Path | None = None


def size_text(count: int) -> str:
    power = next((power for power in reversed(range(len(UNITS))) if count >= 1000**power), 0)
    return f"{count} bytes" if power == 0 else f"{count / 1000**power:.1f} {UNITS[power]}"


def folder_key(target: Path) -> str:
    return "folder-" + hashlib.sha256(str(target).encode()).hexdigest()[:12]


def workspace(config: Config, target: Path, found: Volume | None) -> Path:
    return config.home / "device" / (found.uuid if found and found.uuid else folder_key(target))


def stick(config: Config, target: Path) -> Destination:
    found = volume.inspect(target)
    return Destination(
        root=target,
        workspace=workspace(config, target, found),
        label=found.label if found else str(target),
        refusals=(*([RUNNING] if volume.rekordbox_running() else []), *volume.refusals(target, found)),
        warnings=tuple(volume.warnings(found)) if found else (),
    )


def staged_folder(config: Config, target: Path) -> Destination:
    found = volume.inspect(target)
    mounted = found is not None and Path(found.mount_point) == target
    refusals = (f"{target} is the root of {found.label}: export to it with crate usb {target}",) if found and mounted else ()
    return Destination(target, config.home / "device" / folder_key(target), str(target), refusals=refusals, stick=False)


def folded_parts(path: Path) -> tuple[str, ...]:
    return tuple(unicodedata.normalize("NFC", part).casefold() for part in Path(os.path.realpath(path.expanduser())).parts)


def within(path: Path, folder: Path) -> bool:
    inner, outer = folded_parts(path), folded_parts(folder)
    return inner[: len(outer)] == outer


def music_refusal(folder: Path, target: Path, label: str) -> str:
    if within(folder, target):
        return HOLDS.format(label=label, folder=folder)
    return INSIDE.format(label=label, folder=folder) if within(target, folder) else ""


def music_refusals(roots: Iterable[Path], target: Path, label: str) -> list[str]:
    return [text for text in (music_refusal(folder, target, label) for folder in roots) if text]


def destination(config: Config, target: Path, stage: bool, chosen: str | None) -> Destination:
    resolved = target.expanduser().resolve()
    place = staged_folder(config, resolved) if stage else stick(config, resolved)
    missing = [ffmpeg.message()] if ffmpeg.missing() else []
    swapped = [] if chosen is None or chosen == place.workspace.name else [SWAPPED.format(label=place.label)]
    return replace(place, refusals=(*place.refusals, *missing, *swapped))


def library(config: Config) -> Node:
    if not config.playlists_path.exists():
        raise ExportError(["there are no playlists yet: run crate cluster first"])
    return tree.load(config)


@contextmanager
def locked(folder: Path) -> Iterator[None]:
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ExportError(["another export to this stick is already running"]) from error
        yield


def too_many(gone: int, total: int) -> bool:
    return gone > 0 and (gone == total or gone > max(DROP_FLOOR, total * DROP_SHARE))


def listed(items: Sequence[str]) -> list[str]:
    return [f"  {item}" for item in items]


def summarise(summary: Summary) -> str:
    counts = ", ".join(
        f"{number} {name}"
        for name, number in (
            ("copied", summary.copied),
            ("transcoded", summary.transcoded),
            ("kept", summary.kept),
            ("removed", summary.removed),
            ("analysed", summary.analysed),
        )
    )
    noted = (*summary.stick_warnings, *summary.warnings)
    warnings = ["Warnings:", *listed(noted)] if noted else []
    files = "file" if summary.cleared == 1 else "files"
    cleared = [f"Cleared rekordbox's copy of the library: {summary.cleared} {files}"] if summary.cleared else []
    kept = [f"Kept a copy of the old library on your Mac in {summary.backup}"] if summary.backup else []
    eject = [f"Eject {summary.label} before unplugging it."] if summary.stick else []
    return "\n".join([f"Exported {summary.tracks} tracks to {summary.root}: {counts}", *kept, *cleared, *warnings, *eject])
