import json
import os
import shutil
import threading
import traceback
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Literal

from crate import db, setup, tree
from crate.config import Config
from crate.device import media, usb, volume
from crate.files import staged
from crate.mix.model import Json, encode
from crate.pipeline import now
from crate.rekordbox import Sent

JobState = Literal["idle", "running", "done", "failed", "stopped"]
Previewer = Callable[[Config, Path, usb.Options, usb.Report], usb.Preview]
Exporter = Callable[[Config, Path, usb.Options, usb.Report, threading.Event | None], usb.Summary]
Inspector = Callable[[Path], volume.Volume | None]
Change = Callable[["Job"], "Job"]

FORMATS: dict[str, media.Target] = {"aiff": "aiff", "mp3": "mp3"}
VOLUMES = Path("/Volumes")
LOG_LINES = 400
EJECT_SECONDS = 60
TYPICAL_CLUSTER = 32 * 1024
STOPPING = "Stopping"
STEPS = {
    "planning": "Reading your tracks",
    "converting": "Converting FLAC and ALAC to AIFF",
    "reading the stick's waveforms": "Reusing the waveforms already on the stick",
    "writing": "Writing to the stick",
}
KINDS: dict[str, media.Kind] = {
    ".mp3": "mp3",
    ".wav": "wav",
    ".aif": "aiff",
    ".aiff": "aiff",
    ".flac": "flac",
    ".m4a": "aac",
    ".mp4": "aac",
    ".aac": "aac",
}
NOT_PLUGGED_IN = "that stick isn't plugged in"
ERASE = "Erase the whole stick in Disk Utility with the Master Boot Record scheme to be sure (that deletes everything on it)."
TRY_IT = "Try it in the deck before you rely on it."


def step_label(step: str) -> str:
    name, batched, count = step.partition(" batch ")
    return STEPS.get(name, name.capitalize()) + (f" (batch {count})" if batched else "")


@dataclass(frozen=True)
class Job:
    state: JobState = "idle"
    check: bool = False
    target: str | None = None
    format: media.Target | None = None
    stick: str | None = None
    step: str | None = None
    done: int = 0
    total: int = 0
    current: str | None = None
    started: str | None = None
    finished: str | None = None
    error: str | None = None
    dropping: int = 0
    plan: dict[str, Json] | None = None
    warnings: tuple[str, ...] = ()
    left_off: int = 0
    log: tuple[str, ...] = ()


@dataclass(frozen=True)
class Sized:
    path: str
    size: int
    mtime: float
    duration: float


@dataclass(frozen=True)
class Request:
    target: str
    format: media.Target
    check: bool
    prune: int = 0
    stick: str | None = None


def mounted(folder: Path = VOLUMES, is_mount: Callable[[Path], bool] = os.path.ismount) -> list[Path]:
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        return []
    return [entry for entry in entries if not entry.name.startswith(".") and is_mount(entry)]


def library_files(config: Config) -> list[Sized]:
    try:
        wanted = set(tree.paths(tree.load(config)))
    except (OSError, ValueError, KeyError):
        return []
    with closing(db.connect(config.database_path)) as connection:
        rows = connection.execute(
            "SELECT tracks.path, tracks.size, tracks.mtime, analysis.duration FROM tracks LEFT JOIN analysis ON analysis.path = tracks.path"
        ).fetchall()
    return [Sized(path, size, mtime, duration or 0.0) for path, size, mtime, duration in rows if path in wanted]


def source(found: Sized) -> media.Source:
    path = Path(found.path)
    return media.Source(path, KINDS.get(path.suffix.lower(), "other"), media.OTHER_RATE, media.TARGET_DEPTH, 2, found.duration, found.size)


def sent_size(found: Sized, target: media.Target) -> int:
    plan = media.plan(source(found), target)
    return media.SIZES["mp3"](plan) if target == "mp3" else media.delivered_size(plan)


def needed(files: Sequence[Sized], before: tuple[str, dict[str, Sent]], target: media.Target, cluster: int) -> int:
    used, sent = before
    fresh = [found for found in files if used != target or found.path not in sent]
    return sum(volume.Space(0, cluster).footprint(sent_size(found, target)) for found in fresh)


def estimates(files: Sequence[Sized], before: tuple[str, dict[str, Sent]], cluster: int) -> dict[str, Json]:
    return {name: needed(files, before, target, cluster) for name, target in FORMATS.items()}


def destination_of(config: Config, path: Path, found: volume.Volume) -> usb.Destination:
    return usb.Destination(root=path, workspace=usb.workspace(config, path, found), label=found.label)


def partition_advice(found: volume.Volume) -> str:
    label = found.label
    checks = (
        (found.whole_disk, f"{label} has no partition table, which some players may not read. {ERASE}"),
        (bool(volume.GUID.fullmatch(found.content)), f"{label} uses a GUID partition map, which some players may not read. {ERASE}"),
        (found.content == "DOS_FAT_32", f"{label} is FAT32 the way a Mac sets it up, which should work. {TRY_IT}"),
        (found.partition_type != volume.FAT32_LBA, f"{label} is set up in a way not yet tried on a real player. {TRY_IT}"),
    )
    return next((text for failed, text in checks if failed), "")


def advice(found: volume.Volume) -> list[str]:
    later = f"{found.label} isn't the first partition on its stick, and players may read only the first. {ERASE}"
    return [text for text in (partition_advice(found), "" if found.partition in (None, 1) else later) if text]


def described(config: Config, path: Path, found: volume.Volume, files: Sequence[Sized]) -> dict[str, Json] | None:
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    place = destination_of(config, path, found)
    refused = [*volume.refusals(path, found), *usb.music_refusals(config.roots, path, found.label)]
    return {
        "id": place.workspace.name,
        "path": str(path),
        "name": found.label,
        "filesystem": found.file_system,
        "size": usage.total,
        "free": usage.free,
        "usable": not refused,
        "reason": "; ".join(refused) or None,
        "warnings": [] if refused else advice(found),
        "needed": estimates(files, usb.recorded(place), found.cluster or TYPICAL_CLUSTER),
    }


def last_path(config: Config) -> Path:
    return config.home / "device" / "last.json"


def last_write(config: Config) -> Json:
    try:
        found = json.loads(last_path(config).read_text())
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def remember(config: Config, summary: usb.Summary, target: media.Target) -> None:
    path = last_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"target": str(summary.root), "name": summary.label, "finished": now(), "tracks": summary.tracks, "format": target}
    with staged(path, ".json") as temporary:
        temporary.write_text(json.dumps(record))


def playlists(node: tree.Node) -> int:
    return (node.tracks is not None) + sum(playlists(child) for child in node.children)


def plan_of(found: usb.Preview, target: media.Target, count: int) -> dict[str, Json]:
    layout = found.layout
    return {
        "stick": found.destination.workspace.name,
        "format": target,
        "tracks": layout.tracks,
        "playlists": count,
        "copy": layout.copying,
        "transcode": layout.converting,
        "keep": layout.kept,
        "remove": layout.removing,
        "renamed": 0,
        "cleared": 0,
        "backup": layout.backup,
        "bytes_needed": layout.needed,
        "free": layout.free,
        "warnings": list(layout.skipped),
        "problems": list(found.refusals),
        "dropping": layout.dropping,
    }


def check_lines(found: usb.Preview) -> tuple[str, ...]:
    label = found.destination.label
    if found.refusals:
        return (f"Checked {label}: it can't be written yet", *found.refusals)
    return (f"Checked {label}: {found.layout.tracks} tracks, {usb.size_text(found.layout.needed)} to write",)


def noted(log: tuple[str, ...], *lines: str) -> tuple[str, ...]:
    return (*log, *lines)[-LOG_LINES:]


def summed_up(problems: Sequence[str]) -> str:
    if len(problems) < 2 or not problems[0].endswith(":"):
        return "; ".join(problems)
    heading, first, *more = problems
    return f"{heading} {first}" + (f" (see Output for {len(more)} more)" if more else "")


def failed(problems: Sequence[str], dropping: int = 0) -> Change:
    return lambda job: replace(job, state="failed", error=summed_up(problems), dropping=dropping, log=noted(job.log, *problems))


def stopped(reason: str) -> Change:
    return lambda job: replace(job, state="stopped", step=None, log=noted(job.log, f"{reason[:1].upper()}{reason[1:]}"))


def request_from(payload: Json) -> Request | str:
    if not isinstance(payload, dict):
        return "send the stick, the format and whether to check first"
    target, chosen, check, prune = payload.get("target"), payload.get("format"), payload.get("check", False), payload.get("prune", 0)
    picked = payload.get("stick")
    found = FORMATS.get(chosen) if isinstance(chosen, str) else None
    if not isinstance(target, str) or not target:
        return "target must be the folder of a stick that's plugged in"
    if found is None:
        return f"format must be one of {', '.join(FORMATS)}"
    if not isinstance(check, bool):
        return "check must be true or false"
    if isinstance(prune, bool) or not isinstance(prune, int) or prune < 0:
        return "prune must be how many tracks the write may take off"
    if picked is not None and (not isinstance(picked, str) or not picked):
        return "stick must be the id of a stick from the list"
    return Request(target, found, check, prune, picked)


def eject(run: setup.Run, path: Path) -> None:
    finished = run(["diskutil", "eject", str(path)], EJECT_SECONDS)
    if finished.returncode != 0:
        raise setup.failure(finished)


class Sticks:
    def __init__(
        self,
        preview: Previewer = usb.preview,
        write: Exporter = usb.export,
        inspect: Inspector = volume.inspect,
        mounts: Callable[[], list[Path]] = mounted,
    ) -> None:
        self.preview = preview
        self.write = write
        self.inspect = inspect
        self.mounts = mounts
        self.lock = threading.Lock()
        self.job = Job()
        self.stopping = threading.Event()
        self.worker: threading.Thread | None = None
        self.surveyed: tuple[list[Json], dict[str, Json]] | None = None

    def current(self) -> Job:
        with self.lock:
            return self.job

    def update(self, change: Change) -> None:
        with self.lock:
            self.job = change(self.job)

    def find(self, target: object) -> Path | None:
        return next((path for path in self.mounts() if str(path) == target), None)

    def survey(self, config: Config) -> tuple[list[Json], dict[str, Json]]:
        files = library_files(config)
        found = [(path, self.inspect(path)) for path in self.mounts()]
        listed: list[Json] = [shown for path, each in found if each is not None for shown in [described(config, path, each, files)] if shown]
        self.surveyed = (listed, estimates(files, ("", {}), TYPICAL_CLUSTER))
        return self.surveyed

    def status(self, config: Config) -> dict[str, Json]:
        job = self.current()
        listed, guessed = self.surveyed if job.state == "running" and self.surveyed else self.survey(config)
        crates = config.playlists_path.exists()
        return {"volumes": listed, "playlists": crates, "estimates": guessed, "last": last_write(config), "job": encode(job)}

    def start(
        self, config: Config, target: Path, chosen: media.Target, check: bool, prune: int = 0, stick: str | None = None
    ) -> Job | None:
        with self.lock:
            if self.job.state == "running":
                return None
            self.stopping.clear()
            self.job = Job("running", check, str(target), chosen, stick, started=now())
            started = self.job
            options = usb.Options(format=chosen, prune_up_to=prune, stick=stick)
            self.worker = threading.Thread(target=self.work, args=(config, target, options, check), name="usb-job", daemon=True)
        self.worker.start()
        return started

    def outdate(self) -> None:
        self.update(lambda job: job if job.state == "running" else replace(job, plan=None, dropping=0))

    def reporter(self, halting: bool) -> usb.Report:
        def report(progress: usb.Progress) -> None:
            if halting and self.stopping.is_set():
                raise usb.Stopped(f"stopped after {progress.done} of {progress.total} files ({progress.step})")
            label = STOPPING if self.stopping.is_set() else step_label(progress.step)
            name = PurePosixPath(progress.file).name
            self.update(
                lambda job: replace(
                    job,
                    step=label,
                    done=progress.done,
                    total=progress.total,
                    current=name,
                    log=job.log if job.step == label else noted(job.log, label),
                )
            )

        return report

    def checked(self, config: Config, target: Path, options: usb.Options) -> Change:
        found = self.preview(config, target, options, self.reporter(halting=True))
        plan = plan_of(found, options.format, playlists(tree.load(config)))
        return lambda job: replace(job, state="done", step=None, plan=plan, log=noted(job.log, *check_lines(found)))

    def written(self, config: Config, target: Path, options: usb.Options) -> Change:
        summary = self.write(config, target, options, self.reporter(halting=False), self.stopping)
        remember(config, summary, options.format)
        lines = usb.summarise(replace(summary, stick_warnings=())).splitlines()
        return lambda job: replace(
            job, state="done", step=None, warnings=summary.warnings, left_off=summary.left_off, log=noted(job.log, *lines)
        )

    def outcome(self, config: Config, target: Path, options: usb.Options, check: bool) -> Change:
        try:
            return self.checked(config, target, options) if check else self.written(config, target, options)
        except usb.ExportError as error:
            return failed(error.problems, error.dropping)
        except usb.Stopped as error:
            return stopped(str(error))
        except Exception as error:
            traceback.print_exc()
            return failed([str(error) or type(error).__name__])

    def work(self, config: Config, target: Path, options: usb.Options, check: bool) -> None:
        change = self.outcome(config, target, options, check)
        self.update(lambda job: replace(change(job), current=None, finished=now()))

    def halt(self) -> Job:
        self.stopping.set()
        self.update(lambda job: replace(job, step=STOPPING, log=noted(job.log, STOPPING)) if job.state == "running" and job.step != STOPPING else job)
        return self.current()

    def stop(self) -> None:
        self.halt()
        with self.lock:
            worker = self.worker
        if worker is not None:
            worker.join()

    def busy_with(self, target: Path) -> bool:
        job = self.current()
        return job.state == "running" and job.target == str(target)
