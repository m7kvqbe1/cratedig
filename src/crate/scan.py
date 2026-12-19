import os
import re
import sqlite3
import stat
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from itertools import groupby
from operator import attrgetter, itemgetter
from pathlib import Path

import mutagen
from mutagen.id3 import ID3, TCON, TextFrame
from mutagen.mp4 import MP4Tags

from crate import db, progress
from crate.config import AUDIO_EXTENSIONS, Config


@dataclass(frozen=True)
class Release:
    key: str
    artist: str | None
    title: str | None
    label: str | None
    catno: str | None
    year: int | None
    source: str


@dataclass(frozen=True)
class Tags:
    artist: str | None = None
    title: str | None = None
    album: str | None = None
    genre: str | None = None
    label: str | None = None
    catno: str | None = None
    year: int | None = None
    discogs_id: int | None = None


def first(tags: dict[str, list[str]], name: str) -> str | None:
    values = tags.get(name) or []
    return (values[0].strip() or None) if values else None


ID3_FRAMES = {
    "artist": "TPE1",
    "albumartist": "TPE2",
    "title": "TIT2",
    "album": "TALB",
    "genre": "TCON",
    "organization": "TPUB",
    "date": "TDRC",
}

MP4_ATOMS = {
    "artist": "\xa9ART",
    "albumartist": "aART",
    "title": "\xa9nam",
    "album": "\xa9alb",
    "genre": "\xa9gen",
    "date": "\xa9day",
}

MP4_FREEFORM = "----:com.apple.iTunes:"

CATALOGUE_NAMES = (
    "catalognumber",
    "catalogue_number",
    "catalog number",
    "catalog #",
    "catalogid",
    "catalog",
    "discogs_catalog",
    "discogs_catalog_number",
    "labelno",
)

DISCOGS_ID_NAMES = ("discogs_release_id", "discogs-id", "discogsid")
DISCOGS_URL_NAMES = (
    "woas",
    "wwwaudiosource",
    "www",
    "wwwaudiofile",
    "url",
    "location",
    "url_discogs_release_site",
    "discogs_release_url",
    "discogs_release",
    "musicbrainz_relationship_url__discogs",
    "",
)
DISCOGS_NAMES = (*DISCOGS_ID_NAMES[:1], *DISCOGS_URL_NAMES[:2], *DISCOGS_ID_NAMES[1:], *DISCOGS_URL_NAMES[2:])
RELEASE_URL = re.compile(r"discogs\.com/(?:\S*?/)?release/(\d+)", re.IGNORECASE)

BRACKETED = re.compile(r"\[([^\]]*)\]")
BRACKET_PARTS = re.compile(r"\s*\|\s*|\s+-\s+")
CATALOGUE_NUMBER = re.compile(
    r"(?=.*[a-z])(?=.*\d)(?!.*(?:flac|mp3|wav|aiff|vinyl|web|bit|kbps|khz))[a-z0-9][a-z0-9.\-]*(?: [a-z0-9.\-]+)?",
    re.IGNORECASE,
)
BRACKET_PREFIX = re.compile(r"\[[^\]]*\]\s*")
TRACK_INDEX = re.compile(r"(?:\d{1,2}|0\d{2}|\d-\d{2}|[A-Ha-h]\d{1,2})\.?")
LEADING_INDEX = re.compile(
    r"^(?:"
    r"(?:\d{1,2}[.-])?\d{1,3}\.\s+"
    r"|(?:\d-)?0\d{1,2}\s+"
    r"|\d-\d{2}\s+"
    r"|(?:[A-Ha-h]\d{1,2}\.?,\s*)*[A-Ha-h]\d{1,2}(?:\.\s*|\s+)"
    r")(?=\S)"
)


def id3_text(frame: TextFrame) -> list[str]:
    return [str(text) for text in (frame.genres if isinstance(frame, TCON) else frame.text)]


def id3_values(tags: ID3) -> dict[str, list[str]]:
    custom = {name: id3_text(frame) for frame in reversed(tags.getall("TXXX")) if (name := frame.desc.lower()) in CATALOGUE_NAMES}
    return {**custom, **{name: id3_text(tags[frame]) for name, frame in ID3_FRAMES.items() if frame in tags}}


def mp4_values(tags: MP4Tags) -> dict[str, list[str]]:
    custom = {
        name: [bytes(value).decode("utf-8", "replace") for value in values]
        for key, values in tags.items()
        if key.startswith(MP4_FREEFORM) and (name := key.removeprefix(MP4_FREEFORM).lower()) in CATALOGUE_NAMES
    }
    return {**custom, **{name: [str(value) for value in tags[atom]] for name, atom in MP4_ATOMS.items() if atom in tags}}


def plain_values(tags: Mapping[str, object]) -> dict[str, list[str]]:
    return {
        name: [value for value in values if isinstance(value, str)]
        for name in (*ID3_FRAMES, *CATALOGUE_NAMES)
        if isinstance(values := tags.get(name), list)
    }


def tag_values(tags: ID3 | MP4Tags | Mapping[str, object]) -> dict[str, list[str]]:
    if isinstance(tags, ID3):
        return id3_values(tags)
    if isinstance(tags, MP4Tags):
        return mp4_values(tags)
    return plain_values(tags)


def id3_links(tags: ID3) -> list[tuple[str, str]]:
    return [
        (getattr(frame, "desc", frame.FrameID), str(value))
        for frame in (*tags.getall("TXXX"), *tags.getall("WXXX"), *tags.getall("WOAS"))
        for value in ([frame.url] if hasattr(frame, "url") else frame.text)
    ]


def mp4_links(tags: MP4Tags) -> list[tuple[str, str]]:
    return [
        (key.removeprefix(MP4_FREEFORM), bytes(value).decode("utf-8", "replace"))
        for key, values in tags.items()
        if key.startswith(MP4_FREEFORM)
        for value in values
    ]


def plain_links(tags: Mapping[str, object]) -> list[tuple[str, str]]:
    return [
        (name, value)
        for name in DISCOGS_NAMES
        if name and isinstance(values := tags.get(name), list)
        for value in values
        if isinstance(value, str)
    ]


def release_number(name: str, value: str) -> int | None:
    if name in DISCOGS_ID_NAMES:
        return int(value.strip()) if value.strip().isdigit() else None
    found = RELEASE_URL.search(value) if name in DISCOGS_URL_NAMES else None
    return int(found[1]) if found else None


def discogs_release(tags: ID3 | MP4Tags | Mapping[str, object]) -> int | None:
    links = id3_links(tags) if isinstance(tags, ID3) else mp4_links(tags) if isinstance(tags, MP4Tags) else plain_links(tags)
    ranked = sorted(
        (DISCOGS_NAMES.index(name.lower()), name != name.upper(), number)
        for name, value in links
        if name.lower() in DISCOGS_NAMES and (number := release_number(name.lower(), value)) is not None
    )
    return ranked[0][2] if ranked else None


def bracketed_catno(text: str | None) -> str | None:
    candidates = (BRACKET_PARTS.split(inside.strip())[0].strip() for inside in BRACKETED.findall(text or ""))
    return next((candidate for candidate in candidates if CATALOGUE_NUMBER.fullmatch(candidate)), None)


def parse_year(value: str | None) -> int | None:
    digits = (value or "")[:4]
    return int(digits) if digits.isdigit() else None


def read_tags(path: Path) -> Tags:
    try:
        audio = mutagen.File(path)
    except Exception:
        return Tags()
    if audio is None or audio.tags is None:
        return Tags()
    tags = tag_values(audio.tags)
    return Tags(
        artist=first(tags, "artist") or first(tags, "albumartist"),
        title=first(tags, "title"),
        album=first(tags, "album"),
        genre=first(tags, "genre"),
        label=first(tags, "organization"),
        catno=next(filter(None, (first(tags, name) for name in CATALOGUE_NAMES)), None),
        year=parse_year(first(tags, "date")),
        discogs_id=discogs_release(audio.tags),
    )


def strip_index(text: str) -> str:
    return LEADING_INDEX.sub("", text.strip(), count=1)


def split_catno(stem: str) -> tuple[str | None, str]:
    prefix = BRACKET_PREFIX.match(stem)
    catno = bracketed_catno(prefix.group()) if prefix else None
    return (catno, stem[prefix.end() :]) if catno and prefix else (None, stem)


def artist_and_title(stem: str) -> tuple[str | None, str]:
    parts = [part.strip() for part in stem.split(" - ")]
    index = next((position for position, part in enumerate(parts) if TRACK_INDEX.fullmatch(part)), None)
    if index is None:
        return (strip_index(parts[0]), strip_index(" - ".join(parts[1:]))) if len(parts) > 1 else (None, strip_index(stem))
    before, after = parts[:index], parts[index + 1 :]
    if len(after) > 1:
        return after[0], " - ".join(after[1:])
    return " - ".join(before) or None, " - ".join(after)


def filename_tags(stem: str) -> Tags:
    catno, rest = split_catno(stem)
    artist, title = artist_and_title(rest)
    return Tags(artist=artist or None, title=title or None, catno=catno)


def from_filename(path: Path, tags: Tags) -> Tags:
    found = filename_tags(path.stem)
    return replace(
        tags,
        artist=tags.artist or found.artist,
        title=tags.title or found.title or path.stem,
        catno=tags.catno or found.catno,
    )


def folder_release(path: Path, root: Path) -> tuple[str, str] | None:
    artist, _, title = path.parent.name.partition(" - ")
    return (artist.strip(), title.strip()) if path.parent != root and artist.strip() and title.strip() else None


def tags_release(path: Path, root: Path, tags: Tags) -> Release:
    folder = None if tags.album else folder_release(path, root)
    artist, title = folder or (tags.artist or "", tags.album or tags.title or path.stem)
    return Release(
        key=f"tags:{artist.lower()}|{title.lower()}",
        artist=artist,
        title=title,
        label=tags.label,
        catno=tags.catno or bracketed_catno(tags.album) or (bracketed_catno(path.parent.name) if folder else None),
        year=tags.year,
        source="tags",
    )


@dataclass(frozen=True)
class Listing:
    files: tuple[Path, ...]
    unread: frozenset[Path]


def regular_file(path: Path) -> bool | None:
    try:
        return stat.S_ISREG(path.stat().st_mode)
    except FileNotFoundError:
        return False
    except OSError:
        return None


def reachable(root: Path) -> bool | None:
    try:
        return stat.S_ISDIR(root.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return None


def audio_files(root: Path) -> Listing:
    errors: list[OSError] = []
    candidates = [
        Path(folder, name)
        for folder, _, names in os.walk(root, onerror=errors.append)
        for name in names
        if Path(name).suffix.lower() in AUDIO_EXTENSIONS and not name.startswith("._")
    ]
    kinds = {path: regular_file(path) for path in candidates}
    unlisted = {Path(error.filename or root) for error in errors}
    return Listing(
        files=tuple(sorted(path for path, kind in kinds.items() if kind)),
        unread=frozenset(unlisted.union(path for path, kind in kinds.items() if kind is None)),
    )


@dataclass(frozen=True)
class Gaps:
    unplugged: frozenset[str]
    unread: frozenset[Path]
    empty: frozenset[str]


def kept_because(path: str, root: str, gaps: Gaps) -> str | None:
    reasons = {
        "missing": root in gaps.unplugged,
        "unread": not gaps.unread.isdisjoint((Path(path), *Path(path).parents)),
        "empty": root in gaps.empty,
    }
    return next((reason for reason, applies in reasons.items() if applies), None)


def settled_releases(connection: sqlite3.Connection) -> dict[str, str]:
    rows = connection.execute(
        "SELECT t.path, t.release_key FROM tracks t JOIN releases r ON r.key = t.release_key WHERE r.source != 'tags'"
    )
    return {row["path"]: row["release_key"] for row in rows}


def known[T](values: Iterable[T | None]) -> T | None:
    return next((value for value in values if value), None)


def combine(group: list[Release]) -> Release:
    return replace(
        group[0],
        label=known(release.label for release in group),
        catno=known(release.catno for release in group),
        year=known(release.year for release in group),
    )


def merge(releases: Iterable[Release]) -> list[Release]:
    by_key = attrgetter("key")
    return [combine(list(group)) for _, group in groupby(sorted(releases, key=by_key), key=by_key)]


def save_releases(connection: sqlite3.Connection, releases: Iterable[Release]) -> None:
    connection.executemany(
        """
        INSERT INTO releases (key, artist, title, label, catno, year, source)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (key) DO UPDATE SET
            artist = excluded.artist, title = excluded.title, label = excluded.label,
            catno = excluded.catno, year = excluded.year, source = excluded.source
        """,
        [
            (release.key, release.artist, release.title, release.label, release.catno, release.year, release.source)
            for release in releases
        ],
    )


def agreed(numbers: list[int | None], linked: int | None) -> int | None:
    found = set(numbers) - {None}
    if len(found) != 1:
        return None
    [number] = found
    return number if number != linked and (linked is None or None not in numbers) else None


def tag_links(connection: sqlite3.Connection, tagged: list[tuple[str, int | None]]) -> list[tuple[int, str]]:
    linked = {row["key"]: row["discogs_id"] for row in connection.execute("SELECT key, discogs_id FROM releases")}
    return [
        (number, key)
        for key, group in groupby(sorted(tagged, key=itemgetter(0)), key=itemgetter(0))
        if (number := agreed([found for _, found in group], linked.get(key))) is not None
    ]


def link_by_tags(connection: sqlite3.Connection, tagged: list[tuple[str, int | None]]) -> int:
    links = tag_links(connection, tagged)
    connection.executemany(
        "UPDATE releases SET discogs_id = ?, genres = NULL, styles = NULL, lookup = 'tag', looked_up_at = NULL WHERE key = ?", links
    )
    return len(links)


def read_all(seen: list[tuple[Path, Path]], report: progress.Report) -> Iterator[tuple[Path, Path, Tags]]:
    for index, (path, root) in enumerate(seen, 1):
        yield path, root, from_filename(path, read_tags(path))
        report(index / len(seen), f"scanning {index}/{len(seen)}")


def scan(config: Config) -> dict[str, int]:
    connection = db.connect(config.database_path)
    report = progress.reporter()
    report(0.0, "finding tracks")
    states = {root: reachable(root) for root in config.roots}
    mounted = [root for root, state in states.items() if state]
    listings = {root: audio_files(root) for root in mounted}
    seen = [(path, root) for root, listing in listings.items() for path in listing.files]
    settled = settled_releases(connection)
    scanned = list(read_all(seen, report))
    worked_out = {str(path): tags_release(path, root, tags) for path, root, tags in scanned if str(path) not in settled}
    save_releases(connection, merge(worked_out.values()))
    release_keys = {**{path: release.key for path, release in worked_out.items()}, **settled}
    connection.executemany(
        """
        INSERT INTO tracks (path, root, size, mtime, artist, title, album, genre, release_key)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (path) DO UPDATE SET
            root = excluded.root, size = excluded.size, mtime = excluded.mtime, artist = excluded.artist,
            title = excluded.title, album = excluded.album, genre = excluded.genre,
            release_key = excluded.release_key
        """,
        [
            (
                str(path),
                str(root),
                (stat := path.stat()).st_size,
                stat.st_mtime,
                tags.artist,
                tags.title,
                tags.album,
                tags.genre,
                release_keys[str(path)],
            )
            for path, root, tags in scanned
        ],
    )
    linked = link_by_tags(connection, [(release_keys[str(path)], tags.discogs_id) for path, _, tags in scanned])
    present = {str(path) for path, _ in seen}
    gaps = Gaps(
        unplugged=frozenset(str(root) for root, state in states.items() if state is False),
        unread=frozenset(root for root, state in states.items() if state is None).union(
            *(listing.unread for listing in listings.values())
        ),
        empty=frozenset(str(root) for root, listing in listings.items() if not listing.files),
    )
    known = connection.execute("SELECT path, root FROM tracks").fetchall()
    reasons = {row["path"]: kept_because(row["path"], row["root"], gaps) for row in known if row["path"] not in present}
    stale = [path for path, reason in reasons.items() if reason is None]
    kept = Counter(reasons.values())
    connection.executemany("DELETE FROM tracks WHERE path = ?", [(path,) for path in stale])
    connection.executemany("DELETE FROM analysis WHERE path = ?", [(path,) for path in stale])
    connection.execute(
        "DELETE FROM releases WHERE source = 'tags' AND NOT EXISTS (SELECT 1 FROM tracks t WHERE t.release_key = releases.key)"
    )
    connection.commit()
    sources = dict(
        connection.execute(
            "SELECT r.source, count(*) FROM tracks t JOIN releases r ON r.key = t.release_key GROUP BY r.source"
        ).fetchall()
    )
    return {
        "tracks": len(seen),
        "removed": len(stale),
        "missing": kept["missing"],
        "unread": kept["unread"],
        "empty": kept["empty"],
        "linked": linked,
        **sources,
    }
