import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

import audio_files
import fake_grids
import fake_pdb
import fakes
import pytest
from fake_pdb import DeviceAudio, DeviceTrack, Library

from crate import db
from crate.config import Config
from crate.device import baken, media, usb
from crate.device.usb import ExportError, Options, Progress, Stopped
from crate.mix import analysis

SOURCES = {"Eple.flac": "flac44_16.flac", "Track.mp3": "cbr_lavc.mp3", "Lossless.m4a": "alac.m4a"}
FAKE = f'FAKE_RUNS="$(dirname "$0")/runs" exec "{sys.executable}" "{Path(__file__).parent / "fake_baken.py"}" "$@"\n'


@pytest.fixture(scope="module")
def sounds(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("sounds")
    return {name: audio_files.RECIPES[name](folder / name) for name in set(SOURCES.values())}


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    found = fakes.tool(tmp_path / "fake", monkeypatch, "baken", FAKE)
    monkeypatch.setenv(baken.VARIABLE, str(found))
    return found.parent / "runs"


def crate(config: Config, names: list[str]) -> None:
    tracks = [str(config.roots[0] / name) for name in names]
    config.playlists_path.write_text(
        json.dumps({"vibes": [{"name": "Deep", "folder": "House", "tracks": tracks}], "mixes": [], "roles": []})
    )


@pytest.fixture
def config(tmp_path: Path, sounds: dict[str, Path]) -> Config:
    music = tmp_path / "music"
    music.mkdir()
    found = Config(home=tmp_path / "home", roots=(music,))
    with closing(db.connect(found.database_path)) as connection:
        for name, recipe in SOURCES.items():
            path = shutil.copyfile(sounds[recipe], music / name)
            row = (str(path), str(music), path.stat().st_size, path.stat().st_mtime, "Artist", path.stem, "Album", "House", str(path))
            connection.execute("INSERT INTO tracks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
        connection.commit()
    crate(found, list(SOURCES))
    return found


@pytest.fixture(params=["fake", "real"])
def writer(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    if request.param == "real":
        if shutil.which("baken") is None:
            pytest.skip("baken isn't installed")
        monkeypatch.delenv(baken.VARIABLE, raising=False)
        return "real"
    found = fakes.tool(tmp_path / "fake", monkeypatch, "baken", FAKE)
    monkeypatch.setenv(baken.VARIABLE, str(found))
    return "fake"


def add(config: Config, name: str, recipe: str) -> str:
    path = config.roots[0] / name
    path.parent.mkdir(parents=True, exist_ok=True)
    audio_files.RECIPES[recipe](path)
    row = (str(path), str(config.roots[0]), path.stat().st_size, path.stat().st_mtime, "Artist", path.stem, "Album", "House", str(path))
    with closing(db.connect(config.database_path)) as connection:
        connection.execute("INSERT INTO tracks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
        connection.commit()
    return str(path)


def record(config: Config) -> dict[str, dict[str, str | int]]:
    return json.loads(next(config.home.glob("device/*/sent.json")).read_text())["tracks"]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def on_the_stick(stick: Path, item: dict[str, str | int]) -> Path:
    return stick / str(item["stick"]).lstrip("/")


def audio(stick: Path) -> list[Path]:
    return sorted(path for path in (stick / "Contents").rglob("*") if path.is_file() and not path.name.startswith("."))


def collection(runs: Path, run: int = 0) -> dict[str, dict[str, str]]:
    tracks = ET.parse(runs / str(run) / "collection.xml").getroot().iter("TRACK")
    return {Path(track.get("Name", "")).name: dict(track.attrib) for track in tracks if track.get("Location")}


def args(runs: Path, run: int = 0) -> list[str]:
    return (runs / str(run) / "args").read_text().splitlines()


def location(track: dict[str, str]) -> Path:
    return Path(urllib.parse.unquote(track["Location"].removeprefix("file://localhost")))


def plain(path: Path) -> Path:
    return path.with_name(re.sub(r"^[0-9a-f]{8} ", "", path.name))


def offered(runs: Path, run: int) -> dict[str, str]:
    return json.loads((runs / str(run) / "anlz.json").read_text())


def test_writes_flac_and_alac_as_aiff_and_keeps_only_the_sticks_copy(config: Config, tmp_path: Path, fake: Path) -> None:
    stick = tmp_path / "stick"
    (stick / usb.PDB_PATH).parent.mkdir(parents=True)
    (stick / usb.PDB_PATH).write_bytes(b"old library")
    summary = usb.export(config, stick, Options(stage=True))
    assert summary.backup is not None and (summary.backup / "export.pdb").read_bytes() == b"old library"
    sent = collection(fake)
    assert {name: (plain(location(sent[name])).name, sent[name]["Kind"]) for name in ("Eple", "Lossless")} == {
        "Eple": ("Eple.aiff", "AIFF File"),
        "Lossless": ("Lossless.aiff", "AIFF File"),
    }
    assert location(sent["Track"]) == config.roots[0] / "Track.mp3"
    root = str(next(config.home.glob("device/*")) / "analysis")
    assert args(fake)[2:] == [
        "--device",
        str(stick),
        "--device-name",
        "stick",
        "--no-settings",
        "--generate-analysis",
        "--anlz-dir",
        root,
        "--prune",
    ]
    assert sorted(plain(path).name for path in audio(stick)) == ["Eple.aiff", "Lossless.aiff", "Track.mp3"]
    assert [path.name for path in audio(stick) if path == plain(path)] == ["Track.mp3"]
    assert list(config.home.glob("device/*/aiff/*")) == []
    assert (summary.tracks, summary.copied, summary.transcoded, summary.kept) == (3, 3, 2, 0)
    assert summary.warnings == ("Skipped Gone: the source file is missing", f"3 of them {usb.GRIDLESS}: {usb.GRIDLESS_EFFECT}")


def test_converts_in_batches_and_prunes_only_on_the_last_pass(
    config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(usb.BATCH_BYTES, "1")
    seen: list[Progress] = []
    summary = usb.export(config, tmp_path / "stick", Options(stage=True), seen.append)
    assert [args(fake, run)[-1] for run in (0, 1)] == [str(next(config.home.glob("device/*")) / "analysis"), "--prune"]
    assert sorted(plain(Path(path)) for path in offered(fake, 1).values()) == [
        config.roots[0] / "Track.mp3",
        tmp_path / "stick/Contents/Artist/Album/Eple.aiff",
    ]
    assert summary.analysed == 3
    assert sorted(collection(fake)) == ["Eple", "Track"]
    assert plain(location(collection(fake, 1)["Eple"])) == tmp_path / "stick/Contents/Artist/Album/Eple.aiff"
    assert list(dict.fromkeys(item.step for item in seen))[1:] == [
        "converting batch 1 of 2",
        "writing batch 1 of 2",
        "converting batch 2 of 2",
        "reading the stick's waveforms batch 2 of 2",
        "writing batch 2 of 2",
    ]
    assert (summary.tracks, summary.copied, summary.transcoded, summary.kept) == (3, 3, 2, 0)
    assert list(config.home.glob("device/*/aiff/*")) == []


def test_reruns_convert_nothing_until_the_source_or_the_sticks_copy_changes(config: Config, tmp_path: Path, fake: Path) -> None:
    stick = tmp_path / "stick"
    usb.export(config, stick, Options(stage=True))
    again = usb.export(config, stick, Options(stage=True))
    assert plain(location(collection(fake, 1)["Lossless"])) == stick / "Contents/Artist/Album/Lossless.aiff"
    assert (again.copied, again.transcoded, again.kept) == (0, 0, 3)
    changed = config.roots[0] / "Eple.flac"
    os.utime(changed, (changed.stat().st_atime, changed.stat().st_mtime + 60))
    location(collection(fake, 1)["Lossless"]).unlink()
    assert usb.export(config, stick, Options(stage=True)).transcoded == 2


def test_keeps_the_sticks_copy_of_a_track_waiting_for_a_later_batch_in_the_library(
    config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stick = tmp_path / "stick"
    usb.export(config, stick, Options(stage=True))
    old = record(config)[str(config.roots[0] / "Lossless.m4a")]
    for name in ("Eple.flac", "Lossless.m4a"):
        changed = config.roots[0] / name
        os.utime(changed, (changed.stat().st_atime, changed.stat().st_mtime + 60))
    monkeypatch.setenv(usb.BATCH_BYTES, "1")
    usb.export(config, stick, Options(stage=True))
    assert sorted(collection(fake, 1)) == ["Eple", "Lossless", "Track"]
    assert location(collection(fake, 1)["Lossless"]) == on_the_stick(stick, old)
    assert location(collection(fake, 2)["Lossless"]) != on_the_stick(stick, old)
    after = record(config)[str(config.roots[0] / "Lossless.m4a")]
    assert (after["stick"], after["key"] == old["key"], len(audio(stick))) == (old["stick"], False, 3)


def test_later_writes_hand_baken_the_sticks_analysis_until_a_source_changes(config: Config, tmp_path: Path, fake: Path) -> None:
    stick = tmp_path / "stick"
    first = usb.export(config, stick, Options(stage=True))
    again = usb.export(config, stick, Options(stage=True))
    sent = collection(fake, 1)
    assert offered(fake, 0) == {}
    assert offered(fake, 1) == {location(track).name: str(location(track)) for track in sent.values()}
    assert {name: (track.get("SampleRate"), track.get("BitRate"), track.get("TotalTime")) for name, track in sent.items()} == {
        name: ("44100", "1411", "3") for name in ("Eple", "Lossless", "Track")
    }
    assert "SampleRate" not in collection(fake, 0)["Track"]
    assert (first.analysed, again.analysed) == (3, 0)
    assert not list(config.home.glob("device/*/analysis"))
    changed = config.roots[0] / "Track.mp3"
    os.utime(changed, (changed.stat().st_atime, changed.stat().st_mtime + 60))
    assert usb.export(config, stick, Options(stage=True)).analysed == 1
    assert sorted(plain(Path(name)).name for name in offered(fake, 2)) == ["Eple.aiff", "Lossless.aiff"]
    assert usb.export(config, stick, Options(stage=True)).analysed == 0


@pytest.mark.parametrize(
    ("before", "after", "analysed"),
    [("baken 4.20.0", "baken 4.20.0", 0), ("baken 4.20.0", "baken 4.21.0", 3), ("", "", 3)],
    ids=["same baken", "upgraded baken", "unknown version"],
)
def test_reuses_the_sticks_analysis_only_from_the_same_baken(
    config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch, before: str, after: str, analysed: int
) -> None:
    monkeypatch.setenv("FAKE_BAKEN_VERSION", before)
    usb.export(config, tmp_path / "stick", Options(stage=True))
    monkeypatch.setenv("FAKE_BAKEN_VERSION", after)
    assert usb.export(config, tmp_path / "stick", Options(stage=True)).analysed == analysed
    assert len(offered(fake, 1)) == 3 - analysed


@pytest.mark.parametrize("writes", [1, 2], ids=["first write", "reusing the stick's analysis"])
def test_counts_every_track_on_the_stick_without_a_beat_grid(config: Config, tmp_path: Path, writer: str, writes: int) -> None:
    gridded = str(config.roots[0] / "Eple.flac")
    with closing(db.connect(config.database_path)) as connection:
        analysis.store(connection, gridded, analysis.file_mtime(gridded), fake_grids.steady(gridded))
    found = [usb.export(config, tmp_path / "stick", Options(stage=True)) for _ in range(writes)][-1]
    assert [warning.split(":")[0] for warning in found.warnings if "beat grid" in warning] == [
        "2 of them have no beat grid in the XML (no TEMPO)"
    ]


@pytest.mark.parametrize(
    ("script", "expected"),
    [('echo "baken 4.20.0"', "baken 4.20.0"), ('echo "baken 4.20.0"; exit 1', ""), ("exit 0", "")],
    ids=["answers", "fails", "says nothing"],
)
def test_reads_the_baken_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: str, expected: str) -> None:
    monkeypatch.setenv(baken.VARIABLE, str(fakes.tool(tmp_path, monkeypatch, "baken", script + "\n")))
    assert baken.version() == expected


def test_reads_no_version_without_baken(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(baken.VARIABLE, str(tmp_path / "nothing"))
    assert baken.version() == ""


def test_reads_the_version_of_the_baken_crate_comes_with(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = tmp_path / "baken"
    script.write_text(f"#!{sys.executable}\nimport os\nprint(os.environ.get('DYLD_FALLBACK_LIBRARY_PATH', ''))\n")
    script.chmod(0o755)
    monkeypatch.setenv(baken.VARIABLE, str(script))
    monkeypatch.setenv("CRATE_LIBRARIES", "/app/engine/lib")
    monkeypatch.delenv("DYLD_FALLBACK_LIBRARY_PATH", raising=False)
    assert baken.version() == "/app/engine/lib:/usr/local/lib:/usr/lib"


def test_never_hands_baken_analysis_for_mp3_sticks(config: Config, tmp_path: Path, fake: Path) -> None:
    usb.export(config, tmp_path / "stick", Options(format="mp3", stage=True))
    assert usb.export(config, tmp_path / "stick", Options(format="mp3", stage=True)).analysed == 3
    assert offered(fake, 1) == {}


def test_carries_on_after_a_failed_batch_without_converting_what_is_on_the_stick(
    config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(usb.BATCH_BYTES, "1")
    monkeypatch.setenv("FAKE_FAIL_AT", "1")
    with pytest.raises(ExportError):
        usb.export(config, tmp_path / "stick", Options(stage=True))
    monkeypatch.delenv("FAKE_FAIL_AT")
    summary = usb.export(config, tmp_path / "stick", Options(stage=True))
    assert summary.transcoded == 1
    assert plain(location(collection(fake, 2)["Eple"])) == tmp_path / "stick/Contents/Artist/Album/Eple.aiff"
    assert list(config.home.glob("device/*/aiff/*")) == []


def test_refuses_when_the_mac_has_no_room_for_one_converted_file(
    config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fakes.statvfs(monkeypatch, 4096)
    with pytest.raises(ExportError) as raised:
        usb.export(config, tmp_path / "stick", Options(stage=True))
    assert raised.value.problems[0].startswith("converting a FLAC or ALAC file to AIFF needs up to ")
    assert not fake.exists()


def test_a_new_track_of_the_same_name_never_overwrites_a_converted_track_kept_only_on_the_stick(
    config: Config, tmp_path: Path, writer: str
) -> None:
    stick = tmp_path / "stick"
    first, second = add(config, "a/Song.flac", "flac44_16.flac"), add(config, "b/Song.flac", "bursts44.flac")
    crate(config, ["a/Song.flac", "Track.mp3"])
    usb.export(config, stick, Options(stage=True))
    kept = digest(on_the_stick(stick, record(config)[first]))
    crate(config, ["b/Song.flac", "a/Song.flac", "Track.mp3"])
    usb.export(config, stick, Options(stage=True))
    after = record(config)
    assert digest(on_the_stick(stick, after[first])) == kept
    assert digest(on_the_stick(stick, after[second])) != kept
    assert len(audio(stick)) == 3


def path_prefix(source: str) -> str:
    return hashlib.sha256(source.encode()).hexdigest()[:8]


def test_overwrites_a_converted_track_in_place_when_its_source_changes(config: Config, tmp_path: Path, writer: str) -> None:
    stick = tmp_path / "stick"
    source = config.roots[0] / "Eple.flac"
    usb.export(config, stick, Options(stage=True))
    item = record(config)[str(source)]
    kept = digest(on_the_stick(stick, item))
    audio_files.RECIPES["bursts44.flac"](source)
    usb.export(config, stick, Options(stage=True))
    after = record(config)[str(source)]
    assert (after["stick"], after["key"] == item["key"]) == (item["stick"], False)
    assert Path(str(after["stick"])).name == f"{path_prefix(str(source))} Eple.aiff"
    assert digest(on_the_stick(stick, after)) != kept
    assert len(audio(stick)) == 3


def named_without_its_key(config: Config, stick: Path, source: str, name: str = "Song.aiff") -> tuple[Path, dict[str, str | int]]:
    path = next(config.home.glob("device/*/sent.json"))
    found = json.loads(path.read_text())
    item = found["tracks"][source]
    old = on_the_stick(stick, item).rename(on_the_stick(stick, item).with_name(name))
    found["tracks"][source] = {**item, "stick": f"/{old.relative_to(stick)}"}
    path.write_text(json.dumps({"format": found["format"], "tracks": found["tracks"]}))
    return old, item


@pytest.mark.parametrize("name", ["Song.aiff", "0123abcd Song.aiff"])
def test_renames_a_converted_track_an_earlier_write_named_another_way(config: Config, tmp_path: Path, writer: str, name: str) -> None:
    stick = tmp_path / "stick"
    first, second = add(config, "a/Song.flac", "flac44_16.flac"), add(config, "b/Song.flac", "bursts44.flac")
    crate(config, ["a/Song.flac", "Track.mp3"])
    usb.export(config, stick, Options(stage=True))
    old, _ = named_without_its_key(config, stick, first, name)
    kept = digest(old)
    crate(config, ["b/Song.flac", "a/Song.flac", "Track.mp3"])
    usb.export(config, stick, Options(stage=True))
    after = on_the_stick(stick, record(config)[first])
    assert (after.name, digest(after)) == (f"{path_prefix(first)} Song.aiff", kept)
    assert digest(on_the_stick(stick, record(config)[second])) != kept
    assert len(audio(stick)) == 3


def unreadable(source: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source.write_bytes(source.read_bytes()[:200])


def unconvertible(source: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def failing(plan: media.Plan, target: Path) -> None:
        raise media.MediaError(f"ffmpeg couldn't convert {plan.source.path}")

    os.utime(source, (source.stat().st_atime, source.stat().st_mtime + 60))
    monkeypatch.setattr(usb.media, "transcode", failing)


def test_puts_a_renamed_track_back_when_the_write_after_renaming_it_fails(
    config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stick = tmp_path / "stick"
    first = add(config, "a/Song.flac", "flac44_16.flac")
    crate(config, ["a/Song.flac", "Track.mp3"])
    usb.export(config, stick, Options(stage=True))
    old, _ = named_without_its_key(config, stick, first)
    monkeypatch.setenv("FAKE_FAIL_AT", "1")
    with pytest.raises(ExportError):
        usb.export(config, stick, Options(stage=True))
    assert (old.is_file(), on_the_stick(stick, record(config)[first])) == (True, old)


def unchanged(source: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    return None


@pytest.mark.parametrize("broken", [unchanged, unreadable])
def test_keeps_a_renamed_track_it_couldnt_put_back_when_the_write_after_renaming_it_fails(
    config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch, broken: Callable[[Path, pytest.MonkeyPatch], None]
) -> None:
    stick = tmp_path / "stick"
    first = add(config, "a/Song.flac", "flac44_16.flac")
    crate(config, ["a/Song.flac", "Track.mp3"])
    usb.export(config, stick, Options(stage=True))
    old, _ = named_without_its_key(config, stick, first)
    moved = old.with_name(usb.converted_name(first))
    rename = Path.rename

    def stuck(path: Path, target: str | Path) -> Path:
        if Path(target) == old:
            raise OSError(30, "Read-only file system")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", stuck)
    monkeypatch.setenv("FAKE_FAIL_AT", "1")
    with pytest.raises(ExportError):
        usb.export(config, stick, Options(stage=True))
    monkeypatch.delenv("FAKE_FAIL_AT")
    broken(Path(first), monkeypatch)
    summary = usb.export(config, stick, Options(stage=True))
    assert (moved.is_file(), record(config).get(first, {}).get("stick"), summary.transcoded) == (True, f"/{moved.relative_to(stick)}", 0)


@pytest.mark.parametrize("broken", [unreadable, unconvertible])
def test_keeps_the_sticks_copy_when_a_changed_source_cant_be_converted(
    config: Config, tmp_path: Path, writer: str, monkeypatch: pytest.MonkeyPatch, broken: Callable[[Path, pytest.MonkeyPatch], None]
) -> None:
    stick = tmp_path / "stick"
    usb.export(config, stick, Options(stage=True))
    source = config.roots[0] / "Eple.flac"
    item = record(config)[str(source)]
    kept = digest(on_the_stick(stick, item))
    broken(source, monkeypatch)
    summary = usb.export(config, stick, Options(stage=True))
    assert record(config)[str(source)] == item
    assert digest(on_the_stick(stick, item)) == kept
    assert [warning for warning in summary.warnings if "Eple" in warning]


def reconverted(source: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    audio_files.RECIPES["bursts44.flac"](source)


@pytest.mark.parametrize(("change", "same"), [(reconverted, False), (unconvertible, True)])
def test_moves_a_track_an_earlier_write_named_another_way_to_its_stable_name_when_its_source_changes(
    config: Config,
    tmp_path: Path,
    fake: Path,
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[Path, pytest.MonkeyPatch], None],
    same: bool,
) -> None:
    stick = tmp_path / "stick"
    source = config.roots[0] / "Eple.flac"
    usb.export(config, stick, Options(stage=True))
    old, _ = named_without_its_key(config, stick, str(source), "Eple.aiff")
    kept = digest(old)
    change(source, monkeypatch)
    usb.export(config, stick, Options(stage=True))
    after = on_the_stick(stick, record(config)[str(source)])
    assert (after.name, digest(after) == kept, old.exists()) == (f"{path_prefix(str(source))} Eple.aiff", same, False)
    assert len(audio(stick)) == 3


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("Eple.aiff", "Eple.aiff"),
        ("What Is Love?.aiff", "What Is Love_.aiff"),
        ('a:b*c"d<e>f|g.aiff', "a_b_c_d_e_f_g.aiff"),
        ("Cafe\u0301.aiff", "Caf\u00e9.aiff"),
        (f"{'x' * 60}.aiff", f"{'x' * 43}.aiff"),
        (" .aiff", "track.aiff"),
    ],
)
def test_names_files_the_way_baken_names_them_on_the_stick(name: str, shown: str) -> None:
    assert usb.stick_name(name) == shown


@pytest.mark.parametrize("name", ["What Is Love?.flac", "Cafe\u0301.flac", f"{'Long Title ' * 6}(Original Mix).flac"])
def test_keeps_converted_tracks_whose_names_baken_changes(
    config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setenv(usb.BATCH_BYTES, "1")
    stick = tmp_path / "stick"
    source = add(config, name, "bursts44.flac")
    crate(config, [name, "Eple.flac", "Track.mp3"])
    summary = usb.export(config, stick, Options(stage=True))
    assert on_the_stick(stick, record(config)[source]).is_file()
    assert (summary.tracks, summary.left_off, len(audio(stick))) == (3, 0, 3)


def test_hands_every_track_to_baken_as_mp3_when_asked(config: Config, tmp_path: Path, fake: Path) -> None:
    usb.export(config, tmp_path / "stick", Options(format="mp3", stage=True))
    assert "--cdjsafe" in args(fake)
    assert collection(fake)["Eple"]["Location"].endswith("/music/Eple.flac")


def test_reports_baken_progress(config: Config, tmp_path: Path, fake: Path) -> None:
    seen: list[Progress] = []
    usb.export(config, tmp_path / "stick", Options(stage=True), seen.append)
    assert [(item.step, item.done, item.total) for item in seen if item.step == "writing"] == [("writing", 1, 3), ("writing", 3, 3)]
    assert [item.done for item in seen if item.step == "converting"] == [1, 2]


def test_keeps_tracks_with_a_missing_source_where_they_were(config: Config, tmp_path: Path, fake: Path) -> None:
    usb.export(config, tmp_path / "stick", Options(stage=True))
    (config.roots[0] / "Eple.flac").unlink()
    (config.roots[0] / "Track.mp3").unlink()
    usb.export(config, tmp_path / "stick", Options(stage=True))
    after = collection(fake, 1)
    assert plain(location(after["Eple"])) == tmp_path / "stick/Contents/Artist/Album/Eple.aiff"
    assert location(after["Track"]) == config.roots[0] / "Track.mp3"


@pytest.mark.parametrize(
    ("options", "refused"),
    [(Options(stage=True), True), (Options(stage=True, prune_up_to=3), False), (Options(stage=True, prune=True), False)],
    ids=["refused", "allowed up to the count", "pruning"],
)
def test_refuses_to_take_most_tracks_off_the_stick_unless_allowed(
    config: Config, tmp_path: Path, fake: Path, options: Options, refused: bool
) -> None:
    usb.export(config, tmp_path / "stick", Options(stage=True))
    crate(config, [])
    if not refused:
        usb.export(config, tmp_path / "stick", options)
        assert args(fake, 1)[-1] == "--prune"
        return
    with pytest.raises(ExportError) as raised:
        usb.export(config, tmp_path / "stick", options)
    assert (raised.value.dropping, len(list(fake.iterdir()))) == (3, 1)
    assert raised.value.problems[0].startswith(f"this would remove 3 of the 3 tracks on {tmp_path / 'stick'}")


def someone_elses(stick: Path) -> Path:
    theirs = stick / "Contents/Someone/Their Album/Theirs.mp3"
    theirs.parent.mkdir(parents=True)
    audio_files.RECIPES["cbr_lavc.mp3"](theirs)
    track = DeviceTrack(1, "Theirs", DeviceAudio("/Contents/Someone/Their Album/Theirs.mp3", "MP3", 44100, 16, 1411, 3.0, 1))
    (stick / usb.PDB_PATH).parent.mkdir(parents=True)
    (stick / usb.PDB_PATH).write_bytes(fake_pdb.export(Library("2026-12-01", (track,))))
    return theirs


@pytest.mark.parametrize(
    ("options", "refused"),
    [(Options(stage=True), True), (Options(stage=True, prune_up_to=1), False), (Options(stage=True, prune=True), False)],
    ids=["refused", "allowed up to the count", "pruning"],
)
def test_asks_before_removing_files_crate_did_not_put_on_the_stick(
    config: Config, tmp_path: Path, writer: str, options: Options, refused: bool
) -> None:
    stick = tmp_path / "stick"
    theirs = someone_elses(stick)
    if not refused:
        usb.export(config, stick, options)
        assert not theirs.exists()
        return
    found = usb.preview(config, stick, options) if writer == "fake" else None
    with pytest.raises(ExportError) as raised:
        usb.export(config, stick, options)
    assert raised.value.dropping == 1
    assert raised.value.problems[0].startswith(f"{stick} holds 1 file Crate didn't put there")
    assert theirs.exists() and not (stick / "Contents/Artist").exists()
    assert found is None or found.layout.foreign == ("/Contents/Someone/Their Album/Theirs.mp3",)
    assert found is None or {"  3 tracks: keep 0, copy 1, convert 2, remove 1", "  /Contents/Someone/Their Album/Theirs.mp3"} <= set(
        usb.describe(found).splitlines()
    )


def contents(stick: Path) -> Path:
    return stick / "Contents"


def whole(stick: Path) -> Path:
    return stick


def other_case(stick: Path) -> Path:
    return stick / "CONTENTS"


def linked(stick: Path) -> Path:
    link = stick.parent / "linked"
    link.symlink_to(stick / "Contents", target_is_directory=True)
    return link


def music_on(stick: Path, sounds: dict[str, Path], home: Path, folder: Callable[[Path], Path]) -> tuple[Config, Path, dict[Path, str]]:
    album = stick / "Contents" / "Artist" / "Album"
    album.mkdir(parents=True)
    found = Config(home=home, roots=(folder(stick),))
    sources = [shutil.copyfile(sounds[recipe], album / name) for name, recipe in SOURCES.items()]
    with closing(db.connect(found.database_path)) as connection:
        for path in sources:
            row = (str(path), str(found.roots[0]), path.stat().st_size, path.stat().st_mtime, "Artist", path.stem, "Album", "House", str(path))
            connection.execute("INSERT INTO tracks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
        connection.commit()
    found.playlists_path.write_text(
        json.dumps({"vibes": [{"name": "Deep", "folder": "House", "tracks": [str(path) for path in sources]}], "mixes": [], "roles": []})
    )
    return found, found.roots[0], {path: digest(path) for path in sources}


WONT = "and Crate won't write to it because writing could remove that music"
HOLDS = f"{WONT}: copy the music to your Mac or another drive and use that folder instead, or use another stick"
INSIDE = f"{WONT}: write somewhere outside your music folders"


def attempted(config: Config, stick: Path, options: Options) -> tuple[tuple[str, ...], int] | usb.Summary:
    try:
        return usb.export(config, stick, options)
    except ExportError as error:
        return error.problems, error.dropping


def kept(before: dict[Path, str]) -> dict[Path, str | None]:
    return {path: digest(path) if path.exists() else None for path in before}


@pytest.mark.parametrize("folder", [contents, whole, other_case, linked], ids=["contents", "the whole stick", "other case", "linked"])
@pytest.mark.parametrize(
    "options",
    [Options(stage=True), Options(stage=True, prune_up_to=99), Options(stage=True, prune=True)],
    ids=["asked", "allowed up to the count", "pruning"],
)
def test_never_writes_to_a_stick_that_holds_a_music_folder(
    tmp_path: Path, sounds: dict[str, Path], fake: Path, folder: Callable[[Path], Path], options: Options
) -> None:
    stick = tmp_path / "stick"
    config, root, before = music_on(stick, sounds, tmp_path / "home", folder)
    refusal = f"{stick.resolve()} holds your music folder {root}, {HOLDS}"
    found = usb.preview(config, stick, options)
    outcome = attempted(config, stick, options)
    assert kept(before) == before
    assert outcome == ((refusal,), 0)
    assert (found.refusals, found.layout.dropping, found.layout.foreign) == ((refusal,), 0, ())
    assert usb.describe(found).splitlines()[-2:] == ["Would refuse:", f"  {refusal}"]
    assert not fake.exists() and not (stick / "PIONEER").exists()


def test_never_writes_to_a_folder_inside_a_music_folder(config: Config, fake: Path) -> None:
    stick = config.roots[0] / "stick"
    outcome = attempted(config, stick, Options(stage=True, prune=True))
    assert outcome == ((f"{stick.resolve()} is inside your music folder {config.roots[0]}, {INSIDE}",), 0)
    assert not (stick / "Contents").exists() and not fake.exists()


def test_counts_what_a_failed_write_put_on_the_stick_as_crates(
    config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stick = tmp_path / "stick"
    monkeypatch.setenv("FAKE_FAIL_AFTER", "0")
    with pytest.raises(ExportError):
        usb.export(config, stick, Options(stage=True))
    assert len(audio(stick)) == 3
    monkeypatch.delenv("FAKE_FAIL_AFTER")
    usb.export(config, stick, Options(stage=True))
    assert len(audio(stick)) == 3


def test_takes_files_off_a_stick_crate_wrote_before_it_kept_a_list_of_them(config: Config, tmp_path: Path, fake: Path) -> None:
    stick = tmp_path / "stick"
    usb.export(config, stick, Options(stage=True))
    path = next(config.home.glob("device/*/sent.json"))
    found = json.loads(path.read_text())
    path.write_text(json.dumps({"format": found["format"], "tracks": found["tracks"]}))
    crate(config, ["Eple.flac", "Track.mp3"])
    usb.export(config, stick, Options(stage=True))
    assert sorted(plain(path).name for path in audio(stick)) == ["Eple.aiff", "Track.mp3"]


def test_says_why_baken_could_not_write(config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_FAIL_AT", "0")
    with pytest.raises(ExportError) as raised:
        usb.export(config, tmp_path / "stick", Options(stage=True))
    assert raised.value.problems == (f"baken couldn't write {tmp_path / 'stick'}:", "Error: the stick went away", usb.AGAIN.capitalize())


def test_stops_baken_when_asked(config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_SLOW", "1")
    stop = threading.Event()

    def report(progress: Progress) -> None:
        if progress.step == "writing":
            stop.set()

    started = time.monotonic()
    with pytest.raises(Stopped) as raised:
        usb.export(config, tmp_path / "stick", Options(stage=True), report, stop)
    assert time.monotonic() - started < 15
    assert str(raised.value) == f"stopped while writing, so {usb.AGAIN}"
    assert record(config) == {}


@pytest.mark.parametrize(
    ("needed", "refusal"),
    [("1.5 MB", None), ("3.1 GB", "needs 3.1 GB but has 2.0 GB free"), ("1999.5 MB", "needs 2.0 GB but has 2.0 GB free")],
    ids=["fits", "too big", "too big once converted to AIFF"],
)
def test_previews_with_a_baken_dry_run(
    config: Config, tmp_path: Path, fake: Path, monkeypatch: pytest.MonkeyPatch, needed: str, refusal: str | None
) -> None:
    monkeypatch.setenv("FAKE_NEEDED", needed)
    found = usb.preview(config, tmp_path / "stick", Options(stage=True))
    assert args(fake)[-1] == "--dry-run"
    assert collection(fake)["Eple"]["Location"].endswith("/music/Eple.flac")
    assert (found.layout.tracks, found.layout.converting, found.layout.free) == (3, 2, 2_000_000_000)
    assert found.layout.skipped == ("3 of them have no beat grid in the XML (no TEMPO)",)
    assert [text.split(" ", 1)[1] for text in found.refusals] == ([refusal] if refusal else [])
    assert not list(config.home.glob("device/*/aiff"))


def grown(source: Path) -> None:
    source.write_bytes(source.read_bytes() + b"\0" * 4096)


def touched(source: Path) -> None:
    os.utime(source, (1, 1))


CHANGES: dict[str, Callable[[Path], None]] = {".mp3": grown, ".flac": touched}


@pytest.mark.parametrize(
    ("written", "chosen", "changed", "counts"),
    [
        (None, "aiff", None, (0, 1, 2)),
        ("aiff", "aiff", None, (3, 0, 0)),
        ("aiff", "aiff", "Eple.flac", (2, 0, 1)),
        ("aiff", "aiff", "Track.mp3", (2, 1, 0)),
        (None, "mp3", None, (0, 0, 3)),
        ("mp3", "mp3", "Track.mp3", (2, 0, 1)),
        ("aiff", "mp3", None, (0, 0, 3)),
    ],
    ids=["first aiff", "again", "a converted source changed", "a copied source changed", "first mp3", "mp3 again", "aiff to mp3"],
)
def test_counts_what_a_write_keeps_copies_and_converts(
    config: Config,
    tmp_path: Path,
    fake: Path,
    written: media.Target | None,
    chosen: media.Target,
    changed: str | None,
    counts: tuple[int, int, int],
) -> None:
    stick = tmp_path / "stick"
    if written:
        usb.export(config, stick, Options(format=written, stage=True))
    if changed:
        CHANGES[Path(changed).suffix](config.roots[0] / changed)
    found = usb.preview(config, stick, Options(format=chosen, stage=True)).layout
    assert (found.kept, found.copying, found.converting) == counts


def test_previews_without_touching_the_xml_a_write_hands_to_baken(config: Config, tmp_path: Path, fake: Path) -> None:
    stick = tmp_path / "stick"
    usb.export(config, stick, Options(stage=True))
    written = Path(args(fake)[1])
    kept = written.read_bytes()
    changed = config.roots[0] / "Eple.flac"
    os.utime(changed, (changed.stat().st_atime, changed.stat().st_mtime + 60))
    usb.preview(config, stick, Options(stage=True))
    assert collection(fake, 1)["Eple"]["Location"].endswith("/music/Eple.flac")
    assert (Path(args(fake, 1)[1]) != written, written.read_bytes() == kept) == (True, True)


@pytest.mark.parametrize(
    ("variable", "on_path", "expected"),
    [("set", False, "set"), ("missing", True, None), (None, True, "path"), (None, False, None)],
    ids=["from CRATE_BAKEN", "CRATE_BAKEN names nothing", "from PATH", "nowhere"],
)
def test_finds_baken(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variable: str | None, on_path: bool, expected: str | None) -> None:
    named = {"set": fakes.tool(tmp_path / "named", monkeypatch, "baken", ""), "missing": tmp_path / "nothing"}
    found = fakes.tool(tmp_path / "path", monkeypatch, "baken", "")
    monkeypatch.setenv("PATH", str(found.parent) if on_path else str(tmp_path))
    if variable is None:
        monkeypatch.delenv(baken.VARIABLE, raising=False)
    else:
        monkeypatch.setenv(baken.VARIABLE, str(named[variable]))
    assert baken.binary() == {"set": str(named["set"]), "path": str(found), None: None}[expected]


@pytest.mark.parametrize(
    ("bundled", "expected"),
    [
        ("1", "Crate can't find the baken it comes with. Reinstall Crate from the latest release"),
        ("", "Crate needs baken to write USB sticks. Install it with Homebrew: brew install M-Igashi/tap/baken"),
    ],
    ids=["in the app", "on the command line"],
)
def test_refuses_without_baken(config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bundled: str, expected: str) -> None:
    monkeypatch.setenv(baken.VARIABLE, str(tmp_path / "nothing"))
    monkeypatch.setenv("CRATE_BUNDLED_FFMPEG", bundled)
    with pytest.raises(ExportError) as raised:
        usb.export(config, tmp_path / "stick", Options(stage=True))
    assert expected in raised.value.problems


@pytest.mark.parametrize(
    ("libraries", "inherited", "expected"),
    [
        ("/app/engine/lib", None, "/app/engine/lib:/usr/local/lib:/usr/lib"),
        ("/app/engine/lib", "/elsewhere", "/app/engine/lib:/elsewhere"),
        (None, None, ""),
    ],
    ids=["in the app", "in the app with a fallback already set", "on the command line"],
)
def test_lets_baken_load_the_lame_crate_comes_with(
    monkeypatch: pytest.MonkeyPatch, libraries: str | None, inherited: str | None, expected: str
) -> None:
    monkeypatch.setenv(baken.VARIABLE, sys.executable)
    for name, value in {"CRATE_LIBRARIES": libraries, "DYLD_FALLBACK_LIBRARY_PATH": inherited}.items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    shown = "import os; print(os.environ.get('DYLD_FALLBACK_LIBRARY_PATH', ''))"
    finished = baken.run(["-c", shown], lambda done, total: None, lambda: False)
    assert finished is not None
    assert finished.lines == (expected,)


@pytest.mark.skipif(shutil.which("baken") is None, reason="baken isn't installed")
def test_plans_with_the_real_baken(config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(baken.VARIABLE, raising=False)
    found = usb.preview(config, tmp_path / "stick", Options(stage=True))
    assert (found.layout.tracks, found.layout.converting) == (3, 2)
    assert 0 < found.layout.needed < found.layout.free
    assert not (tmp_path / "stick" / "PIONEER").exists()
