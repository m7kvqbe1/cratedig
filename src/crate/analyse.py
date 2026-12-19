import json
import math
import multiprocessing
import os
import sqlite3
import subprocess
import time
from concurrent.futures import Future, TimeoutError, as_completed
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from pebble import ProcessExpired, ProcessPool

from crate import db, downloads, models, progress
from crate.config import Config

ANALYSIS_RATE = 44100
MODEL_RATE = 16000
PATCH_FRAMES = 128
PATCH_HOP = 62
MAX_PATCHES = 48
MAX_SECONDS = 20 * 60
TIMEOUT_SECONDS = 600
STAGES = {False: "analysing", True: "retrying with ffmpeg"}


@dataclass(frozen=True)
class Result:
    path: str
    mtime: float
    duration: float | None = None
    bpm: float | None = None
    key: str | None = None
    scale: str | None = None
    key_strength: float | None = None
    rms_db: float | None = None
    danceability: float | None = None
    onset_rate: float | None = None
    activations: bytes | None = None
    embedding: bytes | None = None
    error: str | None = None


def download(models_dir: Path, name: str) -> Path:
    url = models.SOURCES[name]
    for suffix in models.SUFFIXES:
        target = models_dir / f"{name}{suffix}"
        if not target.exists():
            downloads.fetch(f"{url}/{target.name}", target, models.CHECKSUMS[target.name])
    return models_dir / f"{name}.onnx"


def ensure_model(models_dir: Path) -> Path:
    return download(models_dir, models.EXTRACTOR)


def style_classes(models_dir: Path) -> list[str]:
    return json.loads((models_dir / f"{models.EXTRACTOR}.json").read_text())["classes"]


def init_worker(model_path: str) -> None:
    import essentia
    import onnxruntime

    essentia.log.warningActive = False
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    globals()["SESSION"] = onnxruntime.InferenceSession(model_path, options)


def mel_patches(audio16: np.ndarray) -> np.ndarray:
    import essentia.standard as es

    mel = es.TensorflowInputMusiCNN()
    frames = np.array([mel(frame) for frame in es.FrameGenerator(audio16, frameSize=512, hopSize=256, startFromZero=True)])
    starts = range(0, len(frames) - PATCH_FRAMES + 1, PATCH_HOP)
    spread = np.unique(np.linspace(0, len(starts) - 1, min(len(starts), MAX_PATCHES)).astype(int))
    return np.array([frames[starts[i] : starts[i] + PATCH_FRAMES] for i in spread], dtype=np.float32)


def ffmpeg_decode(path: str) -> np.ndarray:
    output = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(ANALYSIS_RATE), "-t", str(MAX_SECONDS), "-f", "f32le", "-"],
        check=True,
        capture_output=True,
        timeout=300,
    ).stdout
    return np.frombuffer(output, dtype=np.float32).copy()


def load_audio(path: str, force_ffmpeg: bool = False) -> np.ndarray:
    import essentia.standard as es

    if force_ffmpeg:
        return ffmpeg_decode(path)
    try:
        return es.MonoLoader(filename=path, sampleRate=ANALYSIS_RATE)()
    except RuntimeError:
        return ffmpeg_decode(path)


def analyse_file(path: str, mtime: float, force_ffmpeg: bool = False) -> Result:
    import essentia.standard as es

    try:
        audio = load_audio(path, force_ffmpeg)[: ANALYSIS_RATE * MAX_SECONDS]
        if len(audio) < ANALYSIS_RATE * 10:
            return Result(path, mtime, error="shorter than 10 seconds")
        bpm = es.RhythmExtractor2013(method="degara")(audio)[0]
        key, scale, strength = es.KeyExtractor(profileType="edma")(audio)
        rms = float(np.sqrt(np.mean(np.square(audio))))
        danceability = es.Danceability()(audio)[0]
        onset_rate = es.OnsetRate()(audio)[1]
        audio16 = es.Resample(inputSampleRate=ANALYSIS_RATE, outputSampleRate=MODEL_RATE, quality=4)(audio)
        activations, embeddings = globals()["SESSION"].run(None, {"melspectrogram": mel_patches(audio16)})
        return Result(
            path,
            mtime,
            duration=len(audio) / ANALYSIS_RATE,
            bpm=float(bpm),
            key=key,
            scale=scale,
            key_strength=float(strength),
            rms_db=20 * math.log10(max(rms, 1e-9)),
            danceability=float(danceability),
            onset_rate=float(onset_rate),
            activations=activations.mean(axis=0).astype(np.float16).tobytes(),
            embedding=embeddings.mean(axis=0).astype(np.float16).tobytes(),
        )
    except Exception as error:
        return Result(path, mtime, error=f"{type(error).__name__}: {error}")


def store(connection: sqlite3.Connection, result: Result) -> None:
    connection.execute(
        """
        INSERT OR REPLACE INTO analysis
            (path, mtime, duration, bpm, key, scale, key_strength, rms_db, danceability, onset_rate,
             activations, embedding, error)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            result.path,
            result.mtime,
            result.duration,
            result.bpm,
            result.key,
            result.scale,
            result.key_strength,
            result.rms_db,
            result.danceability,
            result.onset_rate,
            result.activations,
            result.embedding,
            result.error,
        ),
    )


Job = tuple[str, float]


def pending_jobs(connection: sqlite3.Connection, retry_errors: bool) -> list[Job]:
    return [
        (row["path"], row["mtime"])
        for row in connection.execute(
            """
            SELECT t.path, t.mtime FROM tracks t
            LEFT JOIN analysis a ON a.path = t.path
            WHERE a.path IS NULL OR a.mtime != t.mtime OR (? AND a.error IS NOT NULL)
            ORDER BY t.path
            """,
            (retry_errors,),
        )
        if os.path.exists(row["path"])
    ]


def collect(future: Future, job: Job) -> Result | None:
    try:
        return future.result()
    except ProcessExpired:
        return None
    except TimeoutError:
        return Result(*job, error=f"took longer than {TIMEOUT_SECONDS} seconds")


def run_round(
    pool: ProcessPool, connection: sqlite3.Connection, jobs: list[Job], force_ffmpeg: bool, report: progress.Report, total: int
) -> list[Job]:
    started = time.time()
    futures = {
        pool.schedule(analyse_file, args=(path, mtime, force_ffmpeg), timeout=TIMEOUT_SECONDS): (path, mtime)
        for path, mtime in jobs
    }
    crashed = []
    for index, future in enumerate(as_completed(futures), 1):
        result = collect(future, futures[future])
        if result is None:
            crashed.append(futures[future])
        else:
            store(connection, result)
            connection.commit()
        elapsed = time.time() - started
        remaining = elapsed / index * (len(jobs) - index)
        retrying = 0 if force_ffmpeg else len(crashed)
        done = total - len(jobs) + index - retrying
        report(done / total, f"{STAGES[force_ffmpeg]} {index}/{len(jobs)}, ~{remaining / 60:.0f} min left")
        if index % 10 == 0 or index == len(jobs):
            print(f"[{index}/{len(jobs)}] {elapsed / 60:.1f} min elapsed, ~{remaining / 60:.0f} min left", flush=True)
    return crashed


def run_rounds(pool: ProcessPool, connection: sqlite3.Connection, jobs: list[Job], report: progress.Report) -> list[Job]:
    try:
        crashed = run_round(pool, connection, jobs, force_ffmpeg=False, report=report, total=len(jobs))
        if crashed:
            print(f"Retrying {len(crashed)} tracks that crashed the decoder, using ffmpeg", flush=True)
        return run_round(pool, connection, crashed, force_ffmpeg=True, report=report, total=len(jobs))
    except BaseException:
        pool.stop()
        raise


def analyse(config: Config, workers: int | None = None, limit: int | None = None, retry_errors: bool = False) -> dict[str, int]:
    connection = db.connect(config.database_path)
    model = ensure_model(config.models_dir)
    jobs = pending_jobs(connection, retry_errors)[:limit]
    pool_size = workers or max((os.cpu_count() or 4) - 2, 1)
    context = multiprocessing.get_context("spawn")
    with ProcessPool(max_workers=pool_size, initializer=init_worker, initargs=(str(model),), context=context) as pool:
        still_crashed = run_rounds(pool, connection, jobs, progress.reporter())
    for path, mtime in still_crashed:
        store(connection, Result(path, mtime, error="decoder crashed"))
    connection.commit()
    paths = [path for path, _ in jobs]
    errors = sum(
        connection.execute(
            f"SELECT count(*) FROM analysis WHERE error IS NOT NULL AND path IN ({','.join('?' * len(chunk))})", chunk
        ).fetchone()[0]
        for chunk in (paths[i : i + 500] for i in range(0, len(paths), 500))
    )
    return {"analysed": len(jobs), "errors": errors}
