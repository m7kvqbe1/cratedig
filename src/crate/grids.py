import multiprocessing
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, TimeoutError, wait
from contextlib import closing
from dataclasses import dataclass, replace
from enum import Enum
from functools import reduce
from itertools import islice
from pathlib import Path

from pebble import ProcessExpired, ProcessPool

from crate import analyse, db, progress, tree
from crate.config import Config
from crate.mix import analysis, grid, vocals
from crate.mix.model import Analysis

THREADS = 2
TIMEOUT_SECONDS = 600
EVERY = 10

Make = Callable[[Path], analysis.Analyser]
Fetch = Callable[[Path], None]
Clock = Callable[[], float]


class Retry(Enum):
    CRASHED = "crashed"
    TIMEDOUT = "timedout"
    MISSING = "missing"


Outcome = Analysis | str | Retry


@dataclass(frozen=True)
class Tally:
    wanted: int
    ready: int = 0
    missing: int = 0
    analysed: int = 0
    steady: int = 0
    failed: int = 0
    crashed: int = 0
    timedout: int = 0
    left: int = 0


def default_workers() -> int:
    return max(1, (os.cpu_count() or 1) // 3)


def models(models_dir: Path) -> analysis.Analyser:
    import torch

    torch.set_num_threads(THREADS)
    return analysis.analyser(models_dir, analysis.quiet)


def fetched(models_dir: Path) -> None:
    grid.ensure_checkpoint(models_dir)
    analyse.ensure_model(models_dir)
    analyse.download(models_dir, vocals.HEAD_NAME)


def load(make: Make, models_dir: Path) -> None:
    globals()["ANALYSE"] = make(models_dir)


def examined(path: str) -> Analysis | str:
    return analysis.attempt(globals()["ANALYSE"], path)


def wanted(config: Config) -> list[str]:
    return list(dict.fromkeys(tree.paths(tree.load(config))))


def pending(connection: sqlite3.Connection, paths: list[str]) -> list[str]:
    done = analysis.rows(connection, paths, analysis.GRID_VERSION)
    return [path for path in paths if path not in done]


def collected(future: Future) -> Outcome:
    try:
        return future.result()
    except ProcessExpired:
        return Retry.CRASHED
    except TimeoutError:
        return Retry.TIMEDOUT


def outcomes(pool: ProcessPool, paths: list[str], window: int, stop: threading.Event) -> Iterator[tuple[str, Outcome]]:
    queue = iter(paths)

    def scheduled(count: int) -> dict[Future, str]:
        chosen = [] if stop.is_set() else list(islice(queue, count))
        return {pool.schedule(examined, args=(path,), timeout=TIMEOUT_SECONDS): path for path in chosen}

    running = scheduled(window)
    while running:
        finished, waiting = wait(running, return_when=FIRST_COMPLETED)
        yield from [(running[future], collected(future)) for future in finished]
        running = {**{future: running[future] for future in waiting}, **scheduled(len(finished))}


def tallied(tally: Tally, outcome: Outcome) -> Tally:
    steady = isinstance(outcome, Analysis) and outcome.grid.steady
    return replace(
        tally,
        missing=tally.missing + (outcome is Retry.MISSING),
        analysed=tally.analysed + isinstance(outcome, Analysis),
        steady=tally.steady + steady,
        failed=tally.failed + isinstance(outcome, str),
        crashed=tally.crashed + (outcome is Retry.CRASHED),
        timedout=tally.timedout + (outcome is Retry.TIMEDOUT),
        left=tally.left - 1,
    )


def duration(seconds: float) -> str:
    minutes = round(seconds / 60)
    if minutes < 1:
        return "under a minute"
    hours, rest = divmod(minutes, 60)
    return f"about {hours} h {rest} min" if hours else f"about {minutes} min"


def pace(done: int, total: int, elapsed: float) -> str:
    rate = done / elapsed if elapsed > 0 else 0.0
    left = f", {duration((total - done) / rate)} left" if rate and done < total else ""
    return f"{done:,}/{total:,} tracks, {rate:.2f} a second{left}"


def settled(path: str, outcome: Outcome) -> Outcome:
    return outcome if isinstance(outcome, Analysis) or os.path.exists(path) else Retry.MISSING


def recorder(
    connection: sqlite3.Connection, mtimes: dict[str, float], clock: Clock, report: progress.Report
) -> Callable[[Tally, tuple[str, Outcome]], Tally]:
    started, total = clock(), len(mtimes)

    def record(tally: Tally, result: tuple[str, Outcome]) -> Tally:
        path, outcome = result[0], settled(*result)
        if not isinstance(outcome, Retry):
            analysis.store(connection, path, mtimes[path], outcome)
        counted = tallied(tally, outcome)
        done = total - counted.left
        line = pace(done, total, clock() - started)
        report(done / total, f"analysing {line}")
        if done % EVERY == 0 or done == total:
            print(line, flush=True)
        return counted

    return record


def analysed(
    config: Config,
    workers: int | None = None,
    stop: threading.Event | None = None,
    make: Make = models,
    fetch: Fetch = fetched,
    clock: Clock = time.monotonic,
) -> Tally:
    halt = stop or threading.Event()
    paths = wanted(config)
    there = [path for path in paths if os.path.exists(path)]
    with closing(db.connect(config.database_path)) as connection:
        todo = pending(connection, there)
        start = Tally(len(paths), ready=len(there) - len(todo), missing=len(paths) - len(there), left=len(todo))
        if not todo:
            return start
        fetch(config.models_dir)
        if halt.is_set():
            return start
        record = recorder(connection, analysis.mtimes(connection, todo), clock, progress.reporter())
        size = workers or default_workers()
        context = multiprocessing.get_context("spawn")
        with ProcessPool(max_workers=size, initializer=load, initargs=(make, config.models_dir), context=context) as pool:
            try:
                return reduce(record, outcomes(pool, todo, size, halt), start)
            except BaseException:
                pool.stop()
                raise
