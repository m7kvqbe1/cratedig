import errno
import wave
from collections.abc import Callable, Iterator
from concurrent.futures import Future
from pathlib import Path

import numpy as np
import pytest
from pebble import ProcessExpired

from crate import analyse, db, models
from crate.config import Config

MODELS = Config().models_dir
JOBS = [(f"/music/{name}.flac", 0.0) for name in ("a", "b", "c", "d")]


def click_track(path: Path, bpm: float, seconds: int = 30) -> None:
    rate = analyse.ANALYSIS_RATE
    samples = np.zeros(rate * seconds, dtype=np.float32)
    click = np.sin(2 * np.pi * 1000 * np.arange(int(rate * 0.02)) / rate) * np.hanning(int(rate * 0.02))
    for start in np.arange(0, seconds, 60 / bpm) * rate:
        samples[int(start) : int(start) + len(click)] += click[: len(samples) - int(start)]
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes((samples * 30000).astype(np.int16).tobytes())


@pytest.mark.skipif(not (MODELS / f"{models.EXTRACTOR}.onnx").exists(), reason="model not downloaded")
def test_measures_tempo_and_produces_style_vectors(tmp_path: Path) -> None:
    click_track(tmp_path / "click.wav", bpm=120)
    analyse.init_worker(str(MODELS / f"{models.EXTRACTOR}.onnx"))
    result = analyse.analyse_file(str(tmp_path / "click.wav"), 0.0)
    assert result.error is None
    assert result.bpm == pytest.approx(120, abs=3)
    assert len(np.frombuffer(result.activations or b"", dtype=np.float16)) == 400
    assert len(np.frombuffer(result.embedding or b"", dtype=np.float16)) == 1280


def test_reports_short_files_as_errors(tmp_path: Path) -> None:
    click_track(tmp_path / "short.wav", bpm=120, seconds=5)
    result = analyse.analyse_file(str(tmp_path / "short.wav"), 0.0)
    assert result.error == "shorter than 10 seconds"


def test_falls_back_to_ffmpeg_for_surround_files(tmp_path: Path) -> None:
    rate = analyse.ANALYSIS_RATE
    with wave.open(str(tmp_path / "surround.wav"), "wb") as file:
        file.setnchannels(6)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(np.zeros(rate * 12 * 6, dtype=np.int16).tobytes())
    assert len(analyse.load_audio(str(tmp_path / "surround.wav"))) == rate * 12


class InstantPool:
    def __init__(self, crashing: frozenset[str] = frozenset()) -> None:
        self.crashing = crashing
        self.stopped = False

    def schedule(self, function: Callable[..., analyse.Result], args: tuple[str, float, bool], timeout: float) -> Future[analyse.Result]:
        path, mtime, force_ffmpeg = args
        finished: Future[analyse.Result] = Future()
        if path in self.crashing and not force_ffmpeg:
            finished.set_exception(ProcessExpired("Abnormal termination", code=-11))
            return finished
        finished.set_result(analyse.Result(path, mtime, error="not really audio"))
        return finished

    def stop(self) -> None:
        self.stopped = True


@pytest.mark.parametrize(("force_ffmpeg", "stage"), [(False, "analysing"), (True, "retrying with ffmpeg")])
def test_reports_progress_as_each_track_finishes(tmp_path: Path, force_ffmpeg: bool, stage: str) -> None:
    reports: list[tuple[float, str]] = []
    connection = db.connect(tmp_path / "state.db")
    analyse.run_round(InstantPool(), connection, JOBS, force_ffmpeg, lambda share, message: reports.append((share, message)), len(JOBS))
    assert reports == [(index / 4, f"{stage} {index}/4, ~0 min left") for index in range(1, 5)]


def test_keeps_progress_moving_forwards_through_the_ffmpeg_retries(tmp_path: Path) -> None:
    reports: list[tuple[float, str]] = []
    pool = InstantPool(crashing=frozenset({"/music/b.flac", "/music/d.flac"}))
    analyse.run_rounds(pool, db.connect(tmp_path / "state.db"), JOBS, lambda share, message: reports.append((share, message)))
    shares = [share for share, _ in reports]
    assert (shares == sorted(shares), shares[3:]) == (True, [0.5, 0.75, 1.0])
    assert [message for _, message in reports] == [
        *(f"analysing {index}/4, ~0 min left" for index in range(1, 5)),
        *(f"retrying with ffmpeg {index}/2, ~0 min left" for index in range(1, 3)),
    ]


@pytest.mark.parametrize("error", [BrokenPipeError(errno.EPIPE, "Broken pipe"), KeyboardInterrupt()], ids=["broken pipe", "ctrl-c"])
def test_stops_the_pool_rather_than_analysing_every_queued_track_when_interrupted(tmp_path: Path, error: BaseException) -> None:
    def interrupted(share: float, message: str) -> None:
        raise error

    pool = InstantPool()
    with pytest.raises(type(error)):
        analyse.run_rounds(pool, db.connect(tmp_path / "state.db"), JOBS, interrupted)
    assert pool.stopped


@pytest.fixture
def private(tmp_path: Path) -> Iterator[Path]:
    folder = tmp_path / "private"
    folder.mkdir()
    (folder / "locked.flac").write_bytes(b"")
    folder.chmod(0)
    yield folder / "locked.flac"
    folder.chmod(0o755)


def test_leaves_tracks_whose_files_are_not_there_or_cannot_be_read_for_later(tmp_path: Path, private: Path) -> None:
    connection = db.connect(tmp_path / "state.db")
    here = tmp_path / "here.flac"
    here.write_bytes(b"")
    connection.executemany(
        "INSERT INTO tracks (path, root, size, mtime, release_key) VALUES (?, ?, 0, 1, 'r')",
        [
            (str(here), str(tmp_path)),
            (str(tmp_path / "unplugged" / "gone.flac"), str(tmp_path / "unplugged")),
            (str(private), str(private.parent)),
        ],
    )
    assert analyse.pending_jobs(connection, retry_errors=False) == [(str(here), 1.0)]
