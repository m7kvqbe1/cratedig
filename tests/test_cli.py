import argparse
import json
import os
import re
import signal
import subprocess
import sys
import urllib.request
from collections.abc import Callable
from concurrent.futures.process import BrokenProcessPool
from contextlib import closing
from pathlib import Path

import fakes
import pytest
import seeded

from crate import cli, db, grids, pipeline, review, settings, sticks
from crate.config import Config
from crate.device import backups, baken, restore, usb
from crate.mix import generate, outputs
from crate.mix.model import MixOptions, encode

UNSET_IT = "the old default, but Crate now keeps its library in ~/.crate and moves ~/.crate-sort there itself: unset CRATE_SORT_HOME"
SET_CRATE_HOME = "but Crate now reads its library folder from CRATE_HOME: set CRATE_HOME instead"


def options(argv: list[str]) -> MixOptions:
    return cli.mix_options(cli.parser().parse_args(["mix", *argv]))


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        ([], MixOptions()),
        (["--family", "Electro & Breaks", "--arc", "warm-up"], MixOptions(family="Electro & Breaks", arc="warm-up")),
        (["--start", "octave", "one", "black", "water"], MixOptions(start="octave one black water")),
        (["--start", "/music/Deep/a b.flac"], MixOptions(start="/music/Deep/a b.flac")),
        (["--run", "Friday warm-up", "--save-run"], MixOptions(run="Friday warm-up", save_run=True)),
        (
            ["--family", "Techno", "--minutes", "30", "--arc", "rise", "--seed", "3", "--name", "Late one", "--plan-only", "--preview",
             "--no-stems", "--loudness", "-12"],
            MixOptions(family="Techno", minutes=30.0, arc="rise", seed=3, name="Late one", plan_only=True, preview=True, stems=False,
                       loudness=-12.0),
        ),
    ],
)
def test_turns_mix_arguments_into_options(argv: list[str], expected: MixOptions) -> None:
    assert options(argv) == expected


@pytest.mark.parametrize(
    "argv",
    [
        ["--family", "Disco"],
        ["--minutes", "0"],
        ["--minutes", "-5"],
        ["--minutes", "inf"],
        ["--minutes", "nan"],
        ["--minutes", "1e309"],
        ["--arc", "sideways"],
        ["--seed", "one"],
        ["--seed", "-1"],
        ["--start"],
        ["--run", "Friday warm-up", "--start", "burnin", "dub"],
    ],
)
def test_rejects_bad_mix_arguments(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        options(argv)


@pytest.mark.parametrize(
    ("argv", "family", "limit"),
    [(["prepare"], None, None), (["prepare", "--family", "Techno", "--limit", "40"], "Techno", 40)],
)
def test_parses_prepare_arguments(argv: list[str], family: str | None, limit: int | None) -> None:
    parsed = cli.parser().parse_args(argv)
    assert (parsed.family, parsed.limit) == (family, limit)


@pytest.mark.parametrize(
    ("command", "argv", "said"),
    [
        (cli.run_mix, ["mix", "--family", "Trance"], "Couldn't make the mix: only 3 of your tracks are Trance"),
        (cli.run_prepare, ["prepare", "--family", "Trance"], "Couldn't prepare the tracks: only 3 of your tracks are Trance"),
    ],
)
def test_says_why_a_family_cannot_be_mixed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: Callable[[Config, argparse.Namespace], None],
    argv: list[str],
    said: str,
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise generate.MixError("only 3 of your tracks are Trance")

    monkeypatch.setattr(generate, "generate", refuse)
    monkeypatch.setattr(generate, "prepare", refuse)
    with pytest.raises(SystemExit) as raised:
        command(Config(home=tmp_path, roots=()), cli.parser().parse_args(argv))
    assert str(raised.value) == said


def document(mix_id: str, name: str, created: str, verdict: str | None) -> outputs.Document:
    check = {"index": 1, "alignment_ms": 1.2, "drift_ms": 0.4, "double_bass_beats": 3, "loudness_dev_lu": 0.6, "peak_dbtp": -1.1,
             "beat_rms_ms": None, "verdict": verdict, "notes": ["two basslines for 3 beats"]}
    return {
        "id": mix_id,
        "name": name,
        "created": created,
        "options": encode(MixOptions(family=name.split()[0])),
        "seconds": 612.5,
        "file": "mix.mp3" if verdict else None,
        "tracks": [
            {"index": 1, "path": "/music/a.flac", "artist": "Artist A", "title": "Opener", "key": "8A", "played_key": "8A", "shift": 0,
             "bpm": 124.0, "tempo": 124.0, "stretch": 0.0, "enters": 0.0, "start": 0.0, "leaves": 330.0, "phase": "warm-up",
             "energy": 0.3, "reason": "start"},
            {"index": 2, "path": "/music/b.flac", "artist": "Artist B", "title": "Lifter", "key": "10A", "played_key": "9A",
             "shift": -1, "bpm": 124.6, "tempo": 124.0, "stretch": -0.48, "enters": 299.0, "start": 314.5, "leaves": 612.5,
             "phase": "build", "energy": 0.5, "reason": "+1 key, sound 0.86, lifts"},
        ],
        "transitions": [
            {"index": 1, "kind": "blend", "label": "bass swap", "origin": 299.0, "swap": 314.5, "end": 330.0, "bars": 16,
             "reasons": ["B's bass drops on the swap"], "check": check if verdict else None},
        ],
        "report": {"seconds": 612.5, "lufs": -14.0, "peak_dbtp": -1.1, "transitions": [check], "verdict": verdict} if verdict else None,
    }


def test_lists_the_mixes_newest_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path))
    made = {
        "20261213-2100-house-journey": ("House journey", "2026-12-13T21:00:00", "fair"),
        "20261215-0900-techno-rise": ("Techno rise", "2026-12-15T09:00:00", None),
    }
    for mix_id, (name, created, verdict) in made.items():
        (tmp_path / "mixes" / mix_id).mkdir(parents=True)
        (tmp_path / "mixes" / mix_id / "mix.json").write_text(json.dumps(document(mix_id, name, created, verdict)))
    cli.main(["mixes"])
    assert capsys.readouterr().out.splitlines() == [
        "2026-12-15 09:00  Techno rise  ·  10 min, 2 tracks, plan only  [20261215-0900-techno-rise]",
        "2026-12-13 21:00  House journey  ·  10 min, 2 tracks, fair  [20261213-2100-house-journey]",
    ]


def test_says_when_there_are_no_mixes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path))
    cli.main(["mixes"])
    assert capsys.readouterr().out == "No mixes yet: make one with crate mix\n"


def test_runs_commands_with_the_saved_music_folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path))
    settings.update(tmp_path / "settings.json", {"roots": ["/Volumes/DJ USB/Music"]})
    given: list[Config] = []
    monkeypatch.setitem(cli.COMMANDS, "status", cli.Command("Show status", lambda config, _: given.append(config)))
    cli.main(["status"])
    assert [(config.home, config.roots) for config in given] == [(tmp_path, (Path("/Volumes/DJ USB/Music"),))]

def test_shows_what_has_been_scanned_looked_up_and_analysed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path))
    seeded.database(tmp_path / "state.db")
    cli.main(["status"])
    assert capsys.readouterr().out.splitlines() == [
        "                tracks: 4",
        "              releases: 3",
        "  releases with styles: 1",
        "              analysed: 2",
        "       analysis errors: 1",
    ]


CRATES = {"tracks": 54, "crates": 6, "unsorted": 0, "mix playlists": 3, "role playlists": 1}


@pytest.mark.parametrize(
    ("line", "result", "expected"),
    [
        (cli.scan_line, {"tracks": 54, "removed": 0, "tags": 54}, "Found 54 tracks"),
        (cli.scan_line, {"tracks": 4565, "removed": 3, "folder": 4000, "tags": 565}, "Found 4,565 tracks, 3 removed"),
        (cli.scan_line, {"tracks": 587, "removed": 0, "missing": 3978, "folder": 3978}, "Found 587 tracks; 3,978 more in folders that aren't there"),
        (cli.scan_line, {"tracks": 12, "removed": 0, "linked": 1, "tags": 12}, "Found 12 tracks; 1 release linked to Discogs by their tags"),
        (cli.lookup_line, {"looked up": 48, "matched": 40}, "Looked up 48 releases: 40 found on Discogs"),
        (cli.lookup_line, {"looked up": 1, "matched": 0}, "Looked up 1 release: 0 found on Discogs"),
        (cli.lookup_line, {"looked up": 0, "matched": 0}, "No new releases to look up"),
        (cli.lookup_line, {"looked up": 0, "matched": 0, "skipped": 2}, "No Discogs token yet, so 2 releases weren't looked up"),
        (cli.lookup_line, {"looked up": 0, "matched": 0, "skipped": 1}, "No Discogs token yet, so 1 release wasn't looked up"),
        (cli.lookup_line, {"looked up": 0, "matched": 0, "skipped": 0}, "No new releases to look up"),
        (cli.lookup_line, {"looked up": 0, "matched": 0, "unreachable": 48}, "Couldn't reach Discogs, so 48 releases weren't looked up"),
        (cli.lookup_line, {"looked up": 0, "matched": 0, "refused": 1}, "Discogs turned down your token, so 1 release wasn't looked up"),
        (
            cli.lookup_line,
            {"looked up": 12, "matched": 10, "unreachable": 36},
            "Looked up 12 of 48 releases before Discogs stopped answering: 10 found",
        ),
        (
            cli.lookup_line,
            {"looked up": 1, "matched": 0, "refused": 1},
            "Looked up 1 of 2 releases before Discogs turned down your token: 0 found",
        ),
        (cli.analysis_line, {"analysed": 54, "errors": 0}, "Analysed 54 tracks"),
        (cli.analysis_line, {"analysed": 1, "errors": 1}, "Analysed 1 track, 1 couldn't be read"),
        (cli.analysis_line, {"analysed": 0, "errors": 0}, "No new tracks to analyse"),
        (cli.cluster_line, CRATES, "Sorted 54 tracks into 6 crates, 3 mix playlists and 1 role playlist"),
        (cli.cluster_line, {**CRATES, "tracks": 0, "crates": 0, "mix playlists": 0, "role playlists": 0}, "No tracks to sort yet"),
        (
            cli.cluster_line,
            {**CRATES, "tracks": 3, "crates": 0, "unsorted": 3},
            "No crates yet, as too few tracks sound alike; made 3 mix playlists and 1 role playlist",
        ),
        (
            cli.cluster_line,
            {**CRATES, "unsorted": 5},
            "Sorted 54 tracks into 6 crates, 3 mix playlists and 1 role playlist; 5 tracks left unsorted",
        ),
        (
            cli.export_line,
            {"tracks": 54, "crates": 6, "mix playlists": 3, "role playlists": 4, "runs": 1, "vocal tracks": 9},
            "Wrote 54 tracks in 14 playlists for rekordbox",
        ),
    ],
)
def test_sums_up_each_step_in_a_sentence(line: Callable[[dict[str, int]], str], result: dict[str, int], expected: str) -> None:
    assert line(result) == expected


def test_says_how_to_install_ffmpeg_when_it_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path))
    seeded.database(tmp_path / "state.db")
    cli.main(["status"])
    assert capsys.readouterr().out.splitlines()[-1] == "Crate needs ffmpeg. Install it with Homebrew: brew install ffmpeg"


def test_runs_as_a_python_module(tmp_path: Path) -> None:
    finished = subprocess.run(
        [sys.executable, "-m", "crate", "mixes"],
        env={**os.environ, "CRATE_HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert (finished.returncode, finished.stdout) == (0, "No mixes yet: make one with crate mix\n")


@pytest.mark.parametrize("chosen", [{}, {"CRATE_HOME": ""}], ids=["no CRATE_HOME", "empty CRATE_HOME"])
def test_refuses_to_run_while_only_the_old_crate_sort_home_is_set(tmp_path: Path, chosen: dict[str, str]) -> None:
    (tmp_path / ".crate-sort").mkdir()
    inherited = {name: value for name, value in os.environ.items() if name != "CRATE_HOME"}
    finished = subprocess.run(
        [sys.executable, "-m", "crate", "status"],
        env={**inherited, **chosen, "HOME": str(tmp_path), "CRATE_SORT_HOME": "/music/scratch"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    refusal = "CRATE_SORT_HOME is set to /music/scratch, but Crate now reads its library folder from CRATE_HOME: set CRATE_HOME instead\n"
    assert (finished.returncode, finished.stdout, finished.stderr) == (1, "", refusal)
    assert [path.name for path in tmp_path.iterdir()] == [".crate-sort"]


@pytest.mark.parametrize(
    ("old", "folders", "links", "advice"),
    [
        pytest.param("{home}/.crate-sort", (), {}, UNSET_IT, id="old default"),
        pytest.param("{home}/.crate-sort/", (), {}, UNSET_IT, id="old default with a slash"),
        pytest.param("~/.crate-sort", (), {}, UNSET_IT, id="old default with a tilde"),
        pytest.param("{home}/.crate-sort", (".crate-sort",), {}, UNSET_IT, id="old default yet to move"),
        pytest.param("{home}/.crate-sort", (".crate",), {}, UNSET_IT, id="old default already moved"),
        pytest.param("/music/scratch", (), {}, SET_CRATE_HOME, id="scratch"),
        pytest.param("{home}/backup/.crate-sort", (), {}, SET_CRATE_HOME, id="copy of the old default"),
        pytest.param("~nosuchuser/.crate-sort", (), {}, SET_CRATE_HOME, id="old default of an unknown user"),
        pytest.param("~/.crate-sort", ("elsewhere",), {".crate-sort": "elsewhere"}, SET_CRATE_HOME, id="old default linked elsewhere"),
        pytest.param("{home}/elsewhere", ("elsewhere",), {".crate-sort": "elsewhere"}, SET_CRATE_HOME, id="where the old default links to"),
        pytest.param("~/.crate-sort", (".crate-sort", ".crate"), {}, SET_CRATE_HOME, id="old default beside .crate"),
        pytest.param("~/.crate-sort", (".crate-sort",), {".crate": "nowhere"}, SET_CRATE_HOME, id="old default beside a dangling .crate"),
        pytest.param("{home}/loop", (), {"loop": "loop"}, SET_CRATE_HOME, id="symlink loop"),
        pytest.param("{home}/loop/.crate-sort", (), {"loop": "loop"}, SET_CRATE_HOME, id="through a symlink loop"),
    ],
)
def test_says_to_unset_crate_sort_home_only_when_that_is_enough(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, old: str, folders: tuple[str, ...], links: dict[str, str], advice: str
) -> None:
    for name in folders:
        (tmp_path / name).mkdir()
    for name, target in links.items():
        (tmp_path / name).symlink_to(tmp_path / target)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CRATE_HOME")
    monkeypatch.setenv("CRATE_SORT_HOME", old.format(home=tmp_path))
    with pytest.raises(SystemExit) as raised:
        cli.main(["status"])
    assert str(raised.value) == f"CRATE_SORT_HOME is set to {old.format(home=tmp_path)}, {advice}"


@pytest.mark.parametrize(
    ("chosen", "old", "home"),
    [("/music/state", "/music/scratch", "/music/state"), ("", "", "~/.crate")],
    ids=["both set", "both empty"],
)
def test_runs_with_crate_home_and_never_crate_sort_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, chosen: str, old: str, home: str
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CRATE_HOME", chosen)
    monkeypatch.setenv("CRATE_SORT_HOME", old)
    given: list[Config] = []
    monkeypatch.setitem(cli.COMMANDS, "status", cli.Command("Show status", lambda config, _: given.append(config)))
    cli.main(["status"])
    assert [config.home for config in given] == [Path(home).expanduser()]


def test_stops_when_the_pipeline_running_it_closes_its_input(tmp_path: Path) -> None:
    command = [sys.executable, "-m", "crate", "review", "--port", "0"]
    environment = {**os.environ, "CRATE_HOME": str(tmp_path), **pipeline.ENVIRONMENT}
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=environment, start_new_session=True) as step:
        try:
            assert step.stdin and step.stdout
            address = re.search(r"http://127\.0\.0\.1:(\d+)/", step.stdout.readline())
            assert address is not None
            assert urllib.request.urlopen(f"http://127.0.0.1:{address[1]}/api/pipeline", timeout=5).status == 200
            step.stdin.close()
            assert step.wait(10) == 0
        finally:
            step.kill()


@pytest.mark.parametrize(
    ("verdict", "quality"),
    [
        (None, ["Planned only: no audio was rendered."]),
        ("fair", ["QA fair: -14.0 LUFS, peak -1.1 dBTP", "  1. bass swap, 16 bars: fair · two basslines for 3 beats"]),
    ],
)
def test_sums_up_a_finished_mix(verdict: str | None, quality: list[str]) -> None:
    found = document("20261213-2100-house-journey", "House journey", "2026-12-13T21:00:00", verdict)
    assert cli.mix_summary(found, Path("/mixes/20261213-2100-house-journey")).splitlines() == [
        "House journey: 10 min, 2 tracks",
        "",
        "00:00  Artist A – Opener  (8A, 124.0 BPM)",
        "       ↳ bass swap, 16 bars · B's bass drops on the swap",
        "05:15  Artist B – Lifter  (10A → 9A, 124.6 → 124.0 BPM)",
        "",
        *quality,
        "Saved in /mixes/20261213-2100-house-journey",
    ]


def test_prints_every_progress_report(capsys: pytest.CaptureFixture[str]) -> None:
    for stage, share in [("analysing 1/3", 0.05), ("analysing 2/3", 0.1), ("levelling", 0.85), ("encoding", 0.9)]:
        cli.print_progress(stage, share)
    assert capsys.readouterr().out.splitlines() == ["   5%  analysing 1/3", "  10%  analysing 2/3", "  85%  levelling", "  90%  encoding"]


def test_tallies_what_prepare_found() -> None:
    assert cli.prepare_line({"ready": 104, "unsteady": 9, "too short": 5, "unanalysable": 2}) == (
        "120 tracks: 104 ready, 9 unsteady, 5 too short, 2 unanalysable"
    )


@pytest.mark.parametrize(
    ("argv", "target", "expected"),
    [
        (["/Volumes/TOMDJ"], Path("/Volumes/TOMDJ"), usb.Options()),
        (["/Volumes/TOMDJ", "--format", "mp3", "--workers", "2"], Path("/Volumes/TOMDJ"), usb.Options(format="mp3", workers=2)),
        (["--stage", "stick", "--dry-run"], Path("stick"), usb.Options(stage=True)),
        (["/Volumes/TOMDJ", "--prune"], Path("/Volumes/TOMDJ"), usb.Options(prune=True)),
    ],
)
def test_turns_usb_arguments_into_options(argv: list[str], target: Path, expected: usb.Options) -> None:
    args = cli.parser().parse_args(["usb", *argv])
    assert (args.stage or args.target, cli.usb_options(args)) == (target, expected)


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["/Volumes/TOMDJ", "--stage", "stick"],
        ["/Volumes/TOMDJ", "--format", "flac"],
        ["/Volumes/TOMDJ", "--workers", "0"],
        ["/Volumes/TOMDJ", "--backups", "--dry-run"],
        ["/Volumes/TOMDJ", "--restore", "--dry-run"],
        ["--restore", "/Volumes/TOMDJ"],
    ],
    ids=["no target", "two targets", "flac", "no workers", "backups and dry run", "restore and dry run", "restore before the target"],
)
def test_rejects_bad_usb_arguments(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        cli.parser().parse_args(["usb", *argv])


def test_says_to_give_the_stick_before_restore(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.parser().parse_args(["usb", "--restore", "/Volumes/TOMDJ"])
    assert "give the stick first, then the time of a backup" in capsys.readouterr().err


def test_previews_a_staged_export_without_writing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "playlists.json").write_text(json.dumps({"vibes": [], "mixes": [], "roles": []}))
    planned = "echo '▸ Tracks: 0 (no rekordbox analysis directory)'\necho '▸ Space: up to 1.0 MB to write, 2.0 GB free'\n"
    monkeypatch.setenv(baken.VARIABLE, str(fakes.tool(tmp_path, monkeypatch, "baken", planned)))
    cli.main(["usb", "--stage", str(tmp_path / "stick"), "--dry-run"])
    expected = [f"Export to {tmp_path / 'stick'} (a staging folder)", "  0 tracks: keep 0, copy 0, convert 0, remove 0"]
    assert capsys.readouterr().out.splitlines()[:3] == [*expected, "  needs 1.0 MB, 2.0 GB free"]
    assert list((tmp_path / "stick").iterdir()) == []


@pytest.mark.parametrize("argv", [["status"], ["review", "--port", "0"]], ids=["status", "review"])
def test_says_to_update_crate_when_a_newer_one_made_the_library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path))
    with closing(db.connect(tmp_path / "state.db")) as connection:
        connection.execute("PRAGMA user_version = 2")
    served: list[int] = []
    monkeypatch.setattr(review, "serve", lambda config, port, stop_with: served.append(port))
    with pytest.raises(SystemExit) as raised:
        cli.main(argv)
    assert str(raised.value) == "This library was made by a newer Crate. Update Crate to open it."
    assert served == []


def test_lists_a_staged_sticks_backups(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    fakes.diskutil(tmp_path, monkeypatch, None)
    cli.main(["usb", "--stage", str(tmp_path / "stick"), "--backups"])
    assert capsys.readouterr().out.startswith(f"There are no backups of the library on {tmp_path / 'stick'} yet")
    assert not (tmp_path / "stick").exists()


def test_says_why_it_cannot_list_a_sticks_backups(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path / "home"))
    fakes.diskutil(tmp_path, monkeypatch, None)
    fakes.pgrep(tmp_path, monkeypatch, False)
    with pytest.raises(SystemExit) as raised:
        cli.main(["usb", str(tmp_path / "TOMDJ"), "--backups"])
    assert str(raised.value).splitlines() == ["Couldn't list the backups:", f"  {tmp_path / 'TOMDJ'} is not the root of a mounted volume"]


@pytest.mark.parametrize(
    ("argv", "wanted"),
    [([], None), (["--restore"], ""), (["--restore", "20261217-1043"], "20261217-1043")],
    ids=["no restore", "the newest", "a given time"],
)
def test_reads_which_backup_to_restore(argv: list[str], wanted: str | None) -> None:
    assert cli.parser().parse_args(["usb", "/Volumes/TOMDJ", *argv]).restore == wanted


def test_restores_a_staged_stick_and_says_what_it_did(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "stick"
    taken = tmp_path / "backups" / "20261217-104300-000000"
    asked: list[tuple[Path, usb.Options, str]] = []

    def restored(config: Config, target: Path, options: usb.Options, wanted: str) -> restore.Restored:
        asked.append((target, options, wanted))
        place = usb.Destination(target, tmp_path, str(target), stick=False)
        return restore.Restored(place, backups.Backup(taken, taken.name, False), None, 7, 0, False)

    monkeypatch.setattr(restore, "restore", restored)
    cli.main(["usb", "--stage", str(root), "--restore", "20261217"])
    assert asked == [(root, usb.Options(stage=True), "20261217")]
    assert capsys.readouterr().out == f"Restored the library on {root} from the backup taken 17 Dec 2026 10:43:00\n"


def test_says_why_it_will_not_restore(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fakes.diskutil(tmp_path, monkeypatch, None)
    with pytest.raises(SystemExit) as raised:
        cli.main(["usb", "--stage", str(tmp_path / "stick"), "--restore"])
    assert str(raised.value).splitlines() == ["Couldn't restore:", f"  there are no backups of the library on {tmp_path / 'stick'} yet"]
    assert not (tmp_path / "stick").exists()


@pytest.mark.parametrize(("tool", "missing"), [("baken", []), ("absent", [f"  {baken.message()}"])], ids=["with baken", "without baken"])
def test_says_why_it_will_not_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: str, missing: list[str]) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path / "home"))
    (tmp_path / "baken").write_text("")
    monkeypatch.setenv(baken.VARIABLE, str(tmp_path / tool))
    fakes.diskutil(tmp_path, monkeypatch, None)
    fakes.pgrep(tmp_path, monkeypatch, True)
    with pytest.raises(SystemExit) as raised:
        cli.main(["usb", str(tmp_path / "nowhere")])
    nowhere = f"  {tmp_path / 'nowhere'} is not the root of a mounted volume"
    assert str(raised.value).splitlines() == ["Couldn't export:", f"  {usb.RUNNING}", nowhere, *missing]


def test_wont_export_to_a_stick_that_holds_a_music_folder_even_when_pruning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home, stick = tmp_path / "home", tmp_path / "stick"
    monkeypatch.setenv("CRATE_HOME", str(home))
    monkeypatch.setenv(baken.VARIABLE, str(fakes.tool(tmp_path, monkeypatch, "baken", "exit 1\n")))
    home.mkdir()
    (home / "playlists.json").write_text(json.dumps({"vibes": [], "mixes": [], "roles": []}))
    settings.update(Config().settings_path, {"roots": [str(stick / "Contents")]})
    (stick / "Contents").mkdir(parents=True)
    with pytest.raises(SystemExit) as raised:
        cli.main(["usb", "--stage", str(stick), "--prune"])
    held = f"{stick.resolve()} holds your music folder {stick / 'Contents'}, and Crate won't write to it because writing could remove that music"
    advice = "copy the music to your Mac or another drive and use that folder instead, or use another stick"
    assert str(raised.value).splitlines() == ["Couldn't export:", f"  {held}: {advice}"]
    assert list(stick.iterdir()) == [stick / "Contents"]


def test_says_how_to_take_the_tracks_off_anyway(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path / "home"))
    guard = "this would remove 7 of the 7 tracks on TOMDJ, with any cues set on the deck: check the music is reachable"

    def refuse(*_: object) -> usb.Summary:
        raise usb.ExportError([guard], dropping=7)

    monkeypatch.setattr(usb, "export", refuse)
    with pytest.raises(SystemExit) as raised:
        cli.main(["usb", str(tmp_path / "stick")])
    assert str(raised.value).splitlines() == ["Couldn't export:", f"  {guard}", f"  {usb.PRUNE_HINT}"]


@pytest.mark.parametrize(("argv", "stick"), [([], True), (["--stage"], False)], ids=["stick", "staged"])
def test_remembers_a_stick_it_wrote_for_the_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, argv: list[str], stick: bool) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path / "home"))
    target = tmp_path / "TOMDJ"

    def write(config: Config, root: Path, options: usb.Options, *_: object) -> usb.Summary:
        return usb.Summary(root, root.name, not options.stage, 60, 6, 0, 54, 0, 6, ())

    monkeypatch.setattr(usb, "export", write)
    cli.main(["usb", *argv, str(target), "--format", "mp3"])
    last = sticks.last_write(Config(home=tmp_path / "home", roots=()))
    expected = {"target": str(target), "name": "TOMDJ", "tracks": 60, "format": "mp3"}
    assert (last and {key: last[key] for key in expected}) == (expected if stick else None)


def test_stops_on_the_first_ctrl_c_and_gives_up_on_the_second() -> None:
    before = signal.getsignal(signal.SIGINT)
    with cli.interruptible() as stop:
        signal.raise_signal(signal.SIGINT)
        assert stop.is_set()
        with pytest.raises(KeyboardInterrupt):
            signal.raise_signal(signal.SIGINT)
    assert signal.getsignal(signal.SIGINT) is before


@pytest.mark.parametrize(
    ("tally", "expected"),
    [
        (grids.Tally(wanted=3, ready=3), "No new tracks to analyse"),
        (grids.Tally(wanted=5, left=5), "Analysed no tracks; stopped with 5 to go: run crate grids again to carry on"),
        (grids.Tally(wanted=9, analysed=6, steady=5), "Analysed 6 tracks, 5 with a steady beat grid"),
        (
            grids.Tally(wanted=9, analysed=1, steady=1, failed=2, crashed=1, missing=2, left=3),
            "Analysed 1 track, 1 with a steady beat grid; 2 couldn't be analysed; 1 track crashed the analysis and will be tried again;"
            " 2 tracks couldn't be found; stopped with 3 to go: run crate grids again to carry on",
        ),
        (
            grids.Tally(wanted=4, ready=1, analysed=1, steady=1, timedout=2),
            "Analysed 1 track, 1 with a steady beat grid; 2 tracks took longer than 10 minutes and will be tried again",
        ),
    ],
)
def test_sums_up_the_beat_grids_it_found(tally: grids.Tally, expected: str) -> None:
    assert cli.grids_line(tally) == expected


@pytest.mark.parametrize(("argv", "workers"), [([], grids.default_workers()), (["--workers", "3"], 3)])
def test_runs_grids_with_the_workers_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], argv: list[str], workers: int
) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path))
    asked: list[int] = []

    def analysed(config: Config, size: int, stop: object) -> grids.Tally:
        asked.append(size)
        return grids.Tally(wanted=2, ready=2)

    monkeypatch.setattr(grids, "analysed", analysed)
    (tmp_path / "playlists.json").write_text("{}")
    cli.main(["grids", *argv])
    assert (asked, capsys.readouterr().out) == ([workers], "No new tracks to analyse\n")


def test_says_crate_grids_stops_after_the_tracks_in_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path))

    def analysed(config: Config, size: int, stop: object) -> grids.Tally:
        signal.raise_signal(signal.SIGINT)
        return grids.Tally(wanted=2, analysed=1, steady=1, left=1)

    monkeypatch.setattr(grids, "analysed", analysed)
    (tmp_path / "playlists.json").write_text("{}")
    cli.main(["grids"])
    assert capsys.readouterr().err == "Stopping after the tracks in progress; press Ctrl-C again to stop at once\n"


def test_says_when_the_models_will_not_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path))

    def broken(*_: object) -> grids.Tally:
        raise BrokenProcessPool("All workers expired")

    monkeypatch.setattr(grids, "analysed", broken)
    (tmp_path / "playlists.json").write_text("{}")
    with pytest.raises(SystemExit) as raised:
        cli.main(["grids"])
    assert str(raised.value) == "Couldn't load the beat and voice models: see the error above"


def test_says_to_cluster_before_finding_grids(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRATE_HOME", str(tmp_path))
    with pytest.raises(SystemExit) as raised:
        cli.main(["grids"])
    assert str(raised.value) == "There are no playlists yet: run crate cluster first"


@pytest.mark.parametrize(
    ("saved", "looked_up", "said"),
    [
        ({}, [], cli.DISCOGS_OFF),
        ({"discogs": False}, [], cli.DISCOGS_OFF),
        ({"discogs": True}, ["looked up"], "No new releases to look up"),
    ],
)
def test_looks_up_discogs_in_crate_all_only_when_turned_on(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    saved: settings.Settings,
    looked_up: list[str],
    said: str,
) -> None:
    config = Config(home=tmp_path, roots=())
    settings.update(config.settings_path, saved)
    lookups: list[str] = []

    def lookup(_: Config) -> dict[str, int]:
        lookups.append("looked up")
        return {"looked up": 0, "matched": 0}

    monkeypatch.setattr(cli.scan, "scan", lambda _: {"tracks": 0, "removed": 0})
    monkeypatch.setattr(cli.discogs, "lookup", lookup)
    monkeypatch.setattr(cli.analyse, "analyse", lambda _: {"analysed": 0})
    monkeypatch.setattr(cli.propose, "propose", lambda _: {})
    monkeypatch.setattr(cli.rekordbox, "export", lambda _: {})
    monkeypatch.setattr(cli, "analysis_line", lambda _: "analysed")
    monkeypatch.setattr(cli, "cluster_line", lambda _: "clustered")
    monkeypatch.setattr(cli, "export_line", lambda _: "exported")
    cli.run_all(config, argparse.Namespace())
    assert lookups == looked_up
    assert capsys.readouterr().out.splitlines()[:4] == ["== scan", "Found 0 tracks", "== discogs", said]
