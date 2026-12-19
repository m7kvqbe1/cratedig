from dataclasses import replace
from pathlib import Path

import pytest
from fake_sticks import FLAC_BYTES, MINUTES, MP3_BYTES, FakeExport, library, plugged, settle, stick

from crate import sticks
from crate.config import Config
from crate.device import destination, usb, volume
from crate.mix.model import Json
from crate.rekordbox import Sent


def test_lists_the_mounted_volumes_people_can_see(tmp_path: Path) -> None:
    folder = tmp_path / "Volumes"
    for name in ("TOMDJ", ".timemachine", "Macintosh HD", "tomdrive"):
        (folder / name).mkdir(parents=True)
    mounts = {folder / "TOMDJ", folder / ".timemachine", folder / "tomdrive"}
    assert sticks.mounted(folder, lambda path: path in mounts) == [folder / "TOMDJ", folder / "tomdrive"]


@pytest.mark.parametrize("built", [True, False])
def test_says_whether_there_are_crates_to_write(tmp_path: Path, built: bool) -> None:
    config = library(tmp_path, {})
    if not built:
        config.playlists_path.unlink()
    assert sticks.Sticks(inspect=stick, mounts=lambda: []).status(config)["playlists"] is built


def test_lists_nothing_when_there_is_no_volumes_folder(tmp_path: Path) -> None:
    assert sticks.mounted(tmp_path / "missing") == []


def test_describes_a_fat32_stick_with_its_space(tmp_path: Path) -> None:
    config = library(tmp_path, {"/music/a.mp3": (MP3_BYTES, 4 * MINUTES)})
    (path,) = plugged(tmp_path, "TOMDJ")
    found = sticks.Sticks(inspect=lambda target: stick(target), mounts=lambda: [path]).status(config)
    (shown,) = found["volumes"]
    assert shown["path"] == str(path)
    assert (shown["name"], shown["filesystem"], shown["usable"], shown["reason"], shown["warnings"]) == ("TOMDJ", "FAT32", True, None, [])
    assert shown["size"] >= shown["free"] > 0
    assert found["job"]["state"] == "idle"
    assert found["last"] is None


REFORMAT = "TOMDJ is HFS+, where players like the CDJ-3000 can't find Crate's library: format it as MS-DOS (FAT32), which every player reads"


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"file_system": "ExFAT"}, "TOMDJ is ExFAT, and only FAT16 or FAT32 sticks work in every Pioneer player"),
        ({"file_system": "HFS+", "content": "Apple_HFS"}, REFORMAT),
        ({"writable": False}, "TOMDJ is read-only"),
    ],
)
def test_says_why_a_stick_cannot_be_written(tmp_path: Path, changes: dict[str, object], reason: str) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    (shown,) = sticks.Sticks(inspect=lambda target: stick(target, **changes), mounts=lambda: [path]).status(config)["volumes"]
    assert (shown["usable"], shown["reason"]) == (False, reason)


def test_says_it_wont_write_to_a_stick_that_holds_a_music_folder(tmp_path: Path) -> None:
    (path,) = plugged(tmp_path, "TOMDJ")
    config = replace(library(tmp_path, {}), roots=(tmp_path / "music", path / "Contents"))
    (shown,) = sticks.Sticks(inspect=stick, mounts=lambda: [path]).status(config)["volumes"]
    held = f"TOMDJ holds your music folder {path / 'Contents'}, and Crate won't write to it because writing could remove that music"
    advice = "copy the music to your Mac or another drive and use that folder instead, or use another stick"
    assert (shown["usable"], shown["reason"], shown["warnings"]) == (False, f"{held}: {advice}", [])


def test_offers_a_stick_that_already_has_a_library_since_its_library_is_backed_up_first(tmp_path: Path) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    folder = path / "PIONEER" / "rekordbox"
    folder.mkdir(parents=True)
    (folder / "export.pdb").write_bytes(b"rekordbox")
    (shown,) = sticks.Sticks(inspect=stick, mounts=lambda: [path]).status(config)["volumes"]
    assert (shown["usable"], shown["reason"]) == (True, None)


ERASE = "Erase the whole stick in Disk Utility with the Master Boot Record scheme to be sure (that deletes everything on it)."
TRY_IT = "Try it in the deck before you rely on it."
BASIC_DATA = "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7"


@pytest.mark.parametrize(
    ("changes", "warnings"),
    [
        ({}, []),
        ({"content": "DOS_FAT_32"}, [f"TOMDJ is FAT32 the way a Mac sets it up, which should work. {TRY_IT}"]),
        ({"content": BASIC_DATA}, [f"TOMDJ uses a GUID partition map, which some players may not read. {ERASE}"]),
        ({"whole_disk": True, "device": "disk4"}, [f"TOMDJ has no partition table, which some players may not read. {ERASE}"]),
        ({"content": "Windows_FAT_16", "file_system": "FAT16"}, [f"TOMDJ is set up in a way not yet tried on a real player. {TRY_IT}"]),
        ({"device": "disk4s2"}, [f"TOMDJ isn't the first partition on its stick, and players may read only the first. {ERASE}"]),
        ({"file_system": "ExFAT", "content": "Windows_NTFS"}, []),
    ],
    ids=["fat32-lba", "fat32-mac", "guid", "whole-disk", "other-type", "later-partition", "refused"],
)
def test_says_in_plain_words_what_might_stop_the_deck_reading_it(tmp_path: Path, changes: dict[str, object], warnings: list[str]) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    (shown,) = sticks.Sticks(inspect=lambda target: stick(target, **changes), mounts=lambda: [path]).status(config)["volumes"]
    assert shown["warnings"] == warnings


def test_tells_sticks_apart_by_their_volume(tmp_path: Path) -> None:
    config = library(tmp_path, {})
    paths = plugged(tmp_path, "NO NAME", "SPARE")
    found = {paths[0]: stick(paths[0], uuid="0B5E-11A1"), paths[1]: stick(paths[1], uuid="")}
    listed = sticks.Sticks(inspect=found.get, mounts=lambda: paths).status(config)["volumes"]
    assert [shown["id"] for shown in listed] == ["0B5E-11A1", destination.folder_key(paths[1])]


def test_leaves_out_volumes_it_cannot_describe(tmp_path: Path) -> None:
    config = library(tmp_path, {})
    paths = plugged(tmp_path, "Share", "TOMDJ")
    found = sticks.Sticks(inspect=lambda target: stick(target) if target.name == "TOMDJ" else None, mounts=lambda: paths).status(config)
    assert [shown["name"] for shown in found["volumes"]] == ["TOMDJ"]


def test_estimates_converted_tracks_larger_as_aiff_than_as_mp3(tmp_path: Path) -> None:
    config = library(tmp_path, {"/music/a.flac": (FLAC_BYTES, 5 * MINUTES)})
    guessed = sticks.Sticks(mounts=lambda: []).status(config)["estimates"]
    assert guessed["aiff"] > 5 * MINUTES * 44_100 * 4 > guessed["mp3"] > 5 * MINUTES * 320_000 / 8


def test_counts_tracks_the_deck_plays_at_their_own_size_unless_every_track_becomes_mp3(tmp_path: Path) -> None:
    config = library(tmp_path, {"/music/a.mp3": (MP3_BYTES, 4 * MINUTES), "/music/b.wav": (FLAC_BYTES, 3 * MINUTES)})
    guessed = sticks.Sticks(mounts=lambda: []).status(config)["estimates"]
    assert guessed["aiff"] > MP3_BYTES + FLAC_BYTES > guessed["mp3"] > 7 * MINUTES * 320_000 / 8


def test_estimates_nothing_before_the_crates_are_built(tmp_path: Path) -> None:
    config = Config(home=tmp_path, roots=())
    assert sticks.Sticks(mounts=lambda: []).status(config)["estimates"] == {"aiff": 0, "mp3": 0}


def test_needs_only_the_tracks_a_stick_does_not_have_yet(tmp_path: Path) -> None:
    config = library(tmp_path, {"/music/a.flac": (FLAC_BYTES, 5 * MINUTES), "/music/b.flac": (FLAC_BYTES, 5 * MINUTES)})
    (path,) = plugged(tmp_path, "TOMDJ")
    found = stick(path)
    place = usb.Destination(root=path, workspace=usb.workspace(config, path, found), label="TOMDJ")
    place.workspace.mkdir(parents=True)
    usb.remember(place, "aiff", {"/music/a.flac": Sent("/cache/a.aiff", FLAC_BYTES)}, {}, (), {})
    status = sticks.Sticks(inspect=lambda _: found, mounts=lambda: [path]).status(config)
    (shown,) = status["volumes"]
    assert 0 < shown["needed"]["aiff"] < status["estimates"]["aiff"]
    assert shown["needed"]["mp3"] == status["estimates"]["mp3"]


def test_checks_what_a_write_would_do(tmp_path: Path) -> None:
    config = library(tmp_path, {"/music/a.flac": (FLAC_BYTES, MINUTES), "/music/b.mp3": (MP3_BYTES, MINUTES)})
    (path,) = plugged(tmp_path, "TOMDJ")
    layout = usb.Layout(7, 1, ("/music/old.mp3",), 5_000_000, 9_000_000, ("/music/c.mp3 is missing",), ("not enough room",))
    fake = FakeExport(replace(layout, backup=3_200_000, kept=4, copying=2, foreign=("/Contents/Someone/x.mp3",)))
    fake.carry_on.set()
    found = sticks.Sticks(preview=fake.preview, write=fake.write, mounts=lambda: [path])
    started = found.start(config, path, "mp3", check=True)
    assert started is not None and (started.state, started.check, started.target, started.format) == ("running", True, str(path), "mp3")
    job = settle(found)
    assert fake.ran == [(path, usb.Options(format="mp3"))]
    assert (job.state, job.error, job.step, job.current) == ("done", None, None, None)
    assert job.plan == {
        "stick": "6E5F-1A2B",
        "format": "mp3",
        "tracks": 7,
        "playlists": 1,
        "copy": 2,
        "transcode": 1,
        "keep": 4,
        "remove": 2,
        "renamed": 0,
        "cleared": 0,
        "backup": 3_200_000,
        "bytes_needed": 5_000_000,
        "free": 9_000_000,
        "warnings": ["/music/c.mp3 is missing"],
        "problems": ["not enough room"],
        "dropping": 0,
    }
    assert job.log == ("Reading your tracks", "Checked TOMDJ: it can't be written yet", "not enough room")
    assert job.finished is not None


REFUSED = ("not enough room", "rekordbox is running")


@pytest.mark.parametrize(
    ("refusals", "said"),
    [((), ("Checked TOMDJ: 0 tracks, 5.0 MB to write",)), (REFUSED, ("Checked TOMDJ: it can't be written yet", *REFUSED))],
)
def test_says_whether_a_checked_stick_can_be_written(tmp_path: Path, refusals: tuple[str, ...], said: tuple[str, ...]) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    fake = FakeExport(usb.Layout(0, 0, (), 5_000_000, 9_000_000, (), refusals))
    fake.carry_on.set()
    found = sticks.Sticks(preview=fake.preview, write=fake.write, mounts=lambda: [path])
    found.start(config, path, "aiff", check=True)
    assert settle(found).log[1:] == said


def test_names_each_step_of_a_write_for_what_it_does(tmp_path: Path) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    steps = ("planning", "converting", "reading the stick's waveforms", "writing")

    def write(config: Config, target: Path, options: usb.Options, report: usb.Report, *_: object) -> usb.Summary:
        for step in steps:
            report(usb.Progress(step, "/Contents/a.aiff", 1, 1))
        return usb.Summary(target, target.name, True, 1, 1, 0, 0, 0, 1, ())

    found = sticks.Sticks(write=write, inspect=stick, mounts=lambda: [path])
    found.start(config, path, "aiff", check=False)
    assert settle(found).log[: len(steps)] == (
        "Reading your tracks",
        "Converting FLAC and ALAC to AIFF",
        "Reusing the waveforms already on the stick",
        "Writing to the stick",
    )


@pytest.mark.parametrize(
    ("step", "label"),
    [
        ("converting batch 1 of 2", "Converting FLAC and ALAC to AIFF (batch 1 of 2)"),
        ("writing batch 2 of 2", "Writing to the stick (batch 2 of 2)"),
        ("tidying", "Tidying"),
    ],
)
def test_names_a_batched_step_for_what_it_does(tmp_path: Path, step: str, label: str) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")

    def write(config: Config, target: Path, options: usb.Options, report: usb.Report, *_: object) -> usb.Summary:
        report(usb.Progress(step, "/Contents/a.aiff", 1, 1))
        return usb.Summary(target, target.name, True, 1, 1, 0, 0, 0, 1, ())

    found = sticks.Sticks(write=write, inspect=stick, mounts=lambda: [path])
    found.start(config, path, "aiff", check=False)
    assert settle(found).log[0] == label


def test_keeps_what_a_write_left_off_on_the_job(tmp_path: Path) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    warnings = ("/music/a.flac is missing", "/music/b.flac isn't in the library")

    def write(config: Config, target: Path, *_: object) -> usb.Summary:
        return usb.Summary(target, target.name, True, 1, 1, 0, 0, 0, 1, warnings, stick_warnings=("TOMDJ is partition 2",), left_off=2)

    found = sticks.Sticks(write=write, inspect=stick, mounts=lambda: [path])
    found.start(config, path, "aiff", check=False)
    job = settle(found)
    assert (job.state, job.warnings, job.left_off) == ("done", warnings, 2)
    assert found.status(config)["job"]["warnings"] == list(warnings)


def test_keeps_partition_jargon_out_of_a_writes_output(tmp_path: Path) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    jargon = "TOMDJ has partition type 0x0B (DOS_FAT_32); only an MBR partition of type 0x0C (FAT32 LBA) is confirmed on real XDJ-700s"

    def write(config: Config, target: Path, *_: object) -> usb.Summary:
        return usb.Summary(target, target.name, True, 1, 1, 0, 0, 0, 1, ("/music/a.flac is missing",), stick_warnings=(jargon,))

    found = sticks.Sticks(write=write, inspect=stick, mounts=lambda: [path])
    found.start(config, path, "aiff", check=False)
    log = settle(found).log
    assert jargon not in "\n".join(log)
    assert log[-3:] == ("Warnings:", "  /music/a.flac is missing", "Eject TOMDJ before unplugging it.")


def test_writes_the_stick_and_remembers_it(tmp_path: Path) -> None:
    config = library(tmp_path, {"/music/a.flac": (FLAC_BYTES, MINUTES)})
    (path,) = plugged(tmp_path, "TOMDJ")
    fake = FakeExport()
    found = sticks.Sticks(preview=fake.preview, write=fake.write, mounts=lambda: [path])
    found.start(config, path, "aiff", check=False)
    assert fake.reached.wait(5)
    running = found.current()
    shown = (running.state, running.step, running.done, running.total, running.current)
    assert shown == ("running", "Converting FLAC and ALAC to AIFF", 1, 2, "a.flac")
    fake.carry_on.set()
    job = settle(found)
    assert (job.state, job.error) == ("done", None)
    assert job.log[:2] == ("Converting FLAC and ALAC to AIFF", "Writing to the stick")
    assert job.log[2].startswith(f"Exported 2 tracks to {path}")
    assert job.log[-1] == "Eject TOMDJ before unplugging it."
    last = sticks.Sticks(mounts=lambda: []).status(config)["last"]
    assert {key: last[key] for key in ("target", "name", "tracks", "format")} == {"target": str(path), "name": "TOMDJ", "tracks": 2, "format": "aiff"}


def test_writes_one_stick_at_a_time(tmp_path: Path) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    fake = FakeExport()
    found = sticks.Sticks(preview=fake.preview, write=fake.write, mounts=lambda: [path])
    found.start(config, path, "aiff", check=False)
    assert fake.reached.wait(5)
    assert found.start(config, path, "mp3", check=True) is None
    assert found.busy_with(path)
    fake.carry_on.set()
    assert settle(found).state == "done"
    assert not found.busy_with(path)


@pytest.mark.parametrize(
    ("check", "said"), [(True, "Stopped after 2 of 2 files (planning)"), (False, "Stopped after converting 1 of 2 files")], ids=["check", "write"]
)
def test_stops_when_asked(tmp_path: Path, check: bool, said: str) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    fake = FakeExport()
    found = sticks.Sticks(preview=fake.preview, write=fake.write, mounts=lambda: [path])
    found.start(config, path, "aiff", check=check)
    assert fake.reached.wait(5)
    halted = found.halt()
    assert (halted.state, halted.step) == ("running", sticks.STOPPING)
    fake.carry_on.set()
    job = settle(found)
    assert (job.state, job.error, job.log[-1]) == ("stopped", None, said)
    assert sticks.Sticks(mounts=lambda: []).status(config)["last"] is None


FAILED_CHECKS = "the new library failed its checks, so export.pdb and the analysis files were left as they were:"
MISCOUNTED = "export.pdb has 2 tracks, but 3 were delivered"
NOT_THERE = "/Contents/a.mp3 isn't on the stick under exactly that name"


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        (usb.ExportError(["rekordbox is running", "TOMDJ needs 9 GB but has 2 GB free"]), "rekordbox is running; TOMDJ needs 9 GB but has 2 GB free"),
        (OSError(28, "No space left on device"), "[Errno 28] No space left on device"),
        (usb.ExportError([FAILED_CHECKS, MISCOUNTED]), f"{FAILED_CHECKS} {MISCOUNTED}"),
        (usb.ExportError([FAILED_CHECKS, MISCOUNTED, NOT_THERE, NOT_THERE]), f"{FAILED_CHECKS} {MISCOUNTED} (see Output for 2 more)"),
    ],
)
def test_says_why_a_write_failed(tmp_path: Path, failure: Exception, error: str) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    fake = FakeExport(failure=failure)
    fake.carry_on.set()
    found = sticks.Sticks(preview=fake.preview, write=fake.write, mounts=lambda: [path])
    found.start(config, path, "aiff", check=False)
    job = settle(found)
    assert (job.state, job.error) == ("failed", error)


GUARD = "this would remove 480 of the 4264 tracks on TOMDJ, with any cues set on the deck"


def test_says_how_many_tracks_a_check_found_only_pruning_would_take_off(tmp_path: Path) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    fake = FakeExport(usb.Layout(0, 0, (), 0, 0, (), (GUARD,), dropping=480))
    fake.carry_on.set()
    found = sticks.Sticks(preview=fake.preview, write=fake.write, mounts=lambda: [path])
    found.start(config, path, "aiff", check=True)
    job = settle(found)
    assert job.plan is not None and (job.plan["dropping"], job.plan["problems"]) == (480, [GUARD])


def test_says_how_many_tracks_a_refused_write_would_take_off(tmp_path: Path) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    fake = FakeExport(failure=usb.ExportError([GUARD], dropping=480))
    fake.carry_on.set()
    found = sticks.Sticks(preview=fake.preview, write=fake.write, mounts=lambda: [path])
    found.start(config, path, "aiff", check=False)
    job = settle(found)
    assert (job.state, job.error, job.dropping) == ("failed", GUARD, 480)


@pytest.mark.parametrize("prune", [0, 480])
def test_takes_tracks_off_only_when_asked_to(tmp_path: Path, prune: int) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    fake = FakeExport()
    fake.carry_on.set()
    found = sticks.Sticks(preview=fake.preview, write=fake.write, mounts=lambda: [path])
    found.start(config, path, "aiff", check=False, prune=prune)
    settle(found)
    assert fake.ran == [(path, usb.Options(format="aiff", prune_up_to=prune))]


@pytest.mark.parametrize("check", [False, True], ids=["write", "check"])
def test_hands_the_stick_the_page_picked_to_the_export_and_keeps_it_on_the_job(tmp_path: Path, check: bool) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    fake = FakeExport()
    fake.carry_on.set()
    found = sticks.Sticks(preview=fake.preview, write=fake.write, mounts=lambda: [path])
    found.start(config, path, "aiff", check=check, stick="6E5F-1A2B")
    job = settle(found)
    assert (job.stick, fake.ran) == ("6E5F-1A2B", [(path, usb.Options(format="aiff", stick="6E5F-1A2B"))])


def test_keeps_the_stick_list_still_while_writing(tmp_path: Path) -> None:
    config = library(tmp_path, {})
    (path,) = plugged(tmp_path, "TOMDJ")
    looked: list[Path] = []
    fake = FakeExport()

    def inspect(target: Path) -> volume.Volume:
        looked.append(target)
        return stick(target)

    found = sticks.Sticks(preview=fake.preview, write=fake.write, inspect=inspect, mounts=lambda: [path])
    found.status(config)
    found.start(config, path, "aiff", check=False)
    assert fake.reached.wait(5)
    assert [shown["name"] for shown in found.status(config)["volumes"]] == ["TOMDJ"]
    assert looked == [path]
    fake.carry_on.set()
    settle(found)
    found.status(config)
    assert looked == [path, path]


PRUNE = "prune must be how many tracks the write may take off"


@pytest.mark.parametrize(
    ("payload", "parsed"),
    [
        ({"target": "/Volumes/TOMDJ", "format": "mp3", "check": True}, sticks.Request("/Volumes/TOMDJ", "mp3", True)),
        ({"target": "/Volumes/TOMDJ", "format": "aiff"}, sticks.Request("/Volumes/TOMDJ", "aiff", False)),
        ([], "send the stick, the format and whether to check first"),
        ({"format": "aiff"}, "target must be the folder of a stick that's plugged in"),
        ({"target": "/Volumes/TOMDJ", "format": "flac"}, "format must be one of aiff, mp3"),
        ({"target": "/Volumes/TOMDJ", "format": ["aiff"]}, "format must be one of aiff, mp3"),
        ({"target": "/Volumes/TOMDJ", "format": "aiff", "check": "yes"}, "check must be true or false"),
        ({"target": "/Volumes/TOMDJ", "format": "aiff", "prune": 480}, sticks.Request("/Volumes/TOMDJ", "aiff", False, 480)),
        ({"target": "/Volumes/TOMDJ", "format": "aiff", "prune": True}, PRUNE),
        ({"target": "/Volumes/TOMDJ", "format": "aiff", "prune": -1}, PRUNE),
        ({"target": "/Volumes/TOMDJ", "format": "aiff", "prune": "480"}, PRUNE),
        ({"target": "/Volumes/TOMDJ", "format": "aiff", "stick": "6E5F"}, sticks.Request("/Volumes/TOMDJ", "aiff", False, 0, "6E5F")),
        ({"target": "/Volumes/TOMDJ", "format": "aiff", "stick": ""}, "stick must be the id of a stick from the list"),
        ({"target": "/Volumes/TOMDJ", "format": "aiff", "stick": 7}, "stick must be the id of a stick from the list"),
    ],
)
def test_reads_what_to_write_from_the_page(payload: Json, parsed: sticks.Request | str) -> None:
    assert sticks.request_from(payload) == parsed
