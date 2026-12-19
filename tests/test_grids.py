import json
import threading
from concurrent.futures.process import BrokenProcessPool
from contextlib import closing
from pathlib import Path

import fake_grids
import pytest

from crate import db, grids
from crate.config import Config
from crate.mix import analysis


def nothing(models_dir: Path) -> None:
    return None


def library(tmp_path: Path, names: list[str], extra: list[str] = ()) -> tuple[Config, list[str]]:
    config = Config(home=tmp_path / "home", roots=())
    music = tmp_path / "music"
    music.mkdir()
    paths = [str(music / f"{name}.flac") for name in names]
    for path in paths:
        Path(path).write_bytes(b"audio")
    config.playlists_path.parent.mkdir(parents=True, exist_ok=True)
    vibes = [{"name": "Deep", "folder": "House", "tracks": [*paths, *extra]}]
    mixes = [{"name": "Mix", "folder": "Mix", "tracks": paths[:1]}]
    config.playlists_path.write_text(json.dumps({"vibes": vibes, "mixes": mixes}))
    return config, paths


def stored(config: Config) -> dict[str, tuple[int, bool, str | None]]:
    with closing(db.connect(config.database_path)) as connection:
        rows = connection.execute("SELECT path, version, data IS NOT NULL, error FROM mix_analysis").fetchall()
    return {path: (version, bool(data), error) for path, version, data, error in rows}


def run(config: Config, workers: int = 2, stop: threading.Event | None = None, make: grids.Make = fake_grids.made) -> grids.Tally:
    return grids.analysed(config, workers, stop, make=make, fetch=nothing)


def test_analyses_every_playlisted_track_in_worker_processes(tmp_path: Path) -> None:
    config, paths = library(tmp_path, ["a", "unsteady-b", "broken-c"], ["/gone/d.flac"])
    tally = run(config)
    assert tally == grids.Tally(wanted=4, missing=1, analysed=2, steady=1, failed=1)
    assert stored(config) == {
        paths[0]: (analysis.ANALYSIS_VERSION, True, None),
        paths[1]: (analysis.ANALYSIS_VERSION, True, None),
        paths[2]: (analysis.ANALYSIS_VERSION, False, "ValueError: no beat grid found"),
    }
    assert set(analysis.grids(config, paths)) == set(paths[:2])


def test_counts_a_track_in_a_folder_it_cannot_read_as_missing(tmp_path: Path) -> None:
    private = tmp_path / "private"
    private.mkdir()
    (private / "locked.flac").write_bytes(b"audio")
    config, _ = library(tmp_path, ["a"], [str(private / "locked.flac")])
    private.chmod(0)
    try:
        assert run(config) == grids.Tally(wanted=2, missing=1, analysed=1, steady=1)
    finally:
        private.chmod(0o755)


def test_skips_what_is_already_analysed_and_carries_on_with_the_rest(tmp_path: Path) -> None:
    config, paths = library(tmp_path, ["a", "b", "c"])
    with closing(db.connect(config.database_path)) as connection:
        analysis.store(connection, paths[0], analysis.file_mtime(paths[0]), fake_grids.steady(paths[0]))
        analysis.store(connection, paths[1], analysis.file_mtime(paths[1]), "ValueError: no beat grid found")
    assert run(config) == grids.Tally(wanted=3, ready=2, analysed=1, steady=1)
    assert run(config) == grids.Tally(wanted=3, ready=3)


def test_reanalyses_a_grid_from_an_older_version(tmp_path: Path) -> None:
    config, paths = library(tmp_path, ["a"])
    with closing(db.connect(config.database_path)) as connection:
        analysis.store(connection, paths[0], analysis.file_mtime(paths[0]), fake_grids.unsteady(paths[0]))
        connection.execute("UPDATE mix_analysis SET version = ?", (analysis.GRID_VERSION - 1,))
        connection.commit()
    assert run(config) == grids.Tally(wanted=1, analysed=1, steady=1)


def test_leaves_a_track_that_crashed_its_worker_for_next_time(tmp_path: Path) -> None:
    config, paths = library(tmp_path, ["a", "crash-b"])
    assert run(config, workers=1) == grids.Tally(wanted=2, analysed=1, steady=1, crashed=1)
    assert list(stored(config)) == paths[:1]


def test_stops_after_the_tracks_in_progress(tmp_path: Path) -> None:
    config, _ = library(tmp_path, ["a", "b", "c", "d", "e"])
    stop = threading.Event()
    calls = iter(range(100))

    def clock() -> float:
        if next(calls):
            stop.set()
        return 0.0

    tally = grids.analysed(config, 2, stop, make=fake_grids.made, fetch=nothing, clock=clock)
    assert tally == grids.Tally(wanted=5, analysed=2, steady=2, left=3)
    assert run(config, workers=2) == grids.Tally(wanted=5, ready=2, analysed=3, steady=3)


def test_starts_nothing_when_stopped_before_the_first_track(tmp_path: Path) -> None:
    config, _ = library(tmp_path, ["a", "b", "c", "d", "e"])
    stop = threading.Event()
    stop.set()
    assert run(config, workers=2, stop=stop, make=fake_grids.unloadable) == grids.Tally(wanted=5, left=5)
    assert stored(config) == {}
    assert run(config, workers=2) == grids.Tally(wanted=5, analysed=5, steady=5)


def test_needs_no_models_when_there_is_nothing_to_do(tmp_path: Path) -> None:
    config, _ = library(tmp_path, [])
    assert grids.analysed(config, 1, make=fake_grids.unloadable, fetch=pytest.fail) == grids.Tally(wanted=0)


@pytest.mark.parametrize("names", [["a"], ["a", "b", "c"]])
def test_gives_up_when_the_models_will_not_load(tmp_path: Path, names: list[str]) -> None:
    config, _ = library(tmp_path, names)
    with pytest.raises(BrokenProcessPool):
        run(config, workers=1, make=fake_grids.unloadable)


@pytest.mark.parametrize(
    ("name", "first", "second"),
    [
        ("slow-a", grids.Tally(wanted=1, timedout=1), grids.Tally(wanted=1, analysed=1, steady=1)),
        ("vanish-a", grids.Tally(wanted=1, missing=1), grids.Tally(wanted=1, missing=1)),
    ],
)
def test_stores_nothing_for_a_track_that_may_work_next_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, first: grids.Tally, second: grids.Tally
) -> None:
    config, _ = library(tmp_path, [name])
    with monkeypatch.context() as patched:
        patched.setattr(grids, "TIMEOUT_SECONDS", 1)
        assert run(config, workers=1) == first
    assert stored(config) == {}
    assert run(config, workers=1) == second


def test_prints_its_pace_every_few_tracks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config, _ = library(tmp_path, [f"t{number:02}" for number in range(12)])
    ticks = iter(range(100))
    grids.analysed(config, 2, make=fake_grids.made, fetch=nothing, clock=lambda: float(next(ticks)) * 2)
    assert capsys.readouterr().out.splitlines() == [
        "10/12 tracks, 0.50 a second, under a minute left",
        "12/12 tracks, 0.50 a second",
    ]


@pytest.mark.parametrize(
    ("done", "total", "elapsed", "expected"),
    [
        (10, 5700, 40.0, "10/5,700 tracks, 0.25 a second, about 6 h 19 min left"),
        (100, 400, 100.0, "100/400 tracks, 1.00 a second, about 5 min left"),
        (5, 6, 5.0, "5/6 tracks, 1.00 a second, under a minute left"),
        (6, 6, 5.0, "6/6 tracks, 1.20 a second"),
    ],
)
def test_says_how_fast_it_goes_and_how_long_is_left(done: int, total: int, elapsed: float, expected: str) -> None:
    assert grids.pace(done, total, elapsed) == expected


def test_defaults_to_a_third_of_the_cores(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(grids.os, "cpu_count", lambda: 14)
    assert grids.default_workers() == 4
    monkeypatch.setattr(grids.os, "cpu_count", lambda: 2)
    assert grids.default_workers() == 1


def test_counts_what_each_outcome_adds() -> None:
    path = "/music/a.flac"
    outcomes: list[grids.Outcome] = [fake_grids.steady(path), fake_grids.unsteady(path), "ValueError: no grid", *grids.Retry]
    assert [grids.tallied(grids.Tally(wanted=6, left=6), outcome) for outcome in outcomes] == [
        grids.Tally(wanted=6, analysed=1, steady=1, left=5),
        grids.Tally(wanted=6, analysed=1, left=5),
        grids.Tally(wanted=6, failed=1, left=5),
        grids.Tally(wanted=6, crashed=1, left=5),
        grids.Tally(wanted=6, timedout=1, left=5),
        grids.Tally(wanted=6, missing=1, left=5),
    ]
