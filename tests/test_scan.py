import shutil
import sqlite3
import subprocess
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import mutagen
import pytest
from mutagen.flac import FLAC
from mutagen.id3 import ID3, TALB, TXXX, WOAS, WXXX
from mutagen.mp4 import MP4, MP4FreeForm

from crate import db, scan
from crate.config import Config


@pytest.fixture
def library(tmp_path: Path) -> Config:
    tunes = tmp_path / "Tunes"
    records = tmp_path / "Records"
    for path in [
        tunes / "Ben Buitendijk - Colourblind.mp3",
        records / "Ruth Mallory - Quiet Rooms" / "01 Opener.flac",
        records / "Ruth Mallory - Quiet Rooms" / "cover.jpg",
        records / "Ruth Mallory - Quiet Rooms" / "._01 Opener.flac",
    ]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
    return Config(home=tmp_path / "home", roots=(tunes, records))


def tracks(config: Config) -> dict[str, sqlite3.Row]:
    connection = db.connect(config.database_path)
    return {Path(row["path"]).name: row for row in connection.execute("SELECT * FROM tracks")}


def test_skips_files_that_are_not_audio(library: Config) -> None:
    scan.scan(library)
    assert sorted(tracks(library)) == ["01 Opener.flac", "Ben Buitendijk - Colourblind.mp3"]


@pytest.mark.parametrize(
    ("name", "release_key"),
    [
        ("01 Opener.flac", "tags:ruth mallory|quiet rooms"),
        ("Ben Buitendijk - Colourblind.mp3", "tags:ben buitendijk|colourblind"),
    ],
)
def test_links_each_track_to_a_release(library: Config, name: str, release_key: str) -> None:
    scan.scan(library)
    assert tracks(library)[name]["release_key"] == release_key


def give_release(config: Config, name: str, key: str, source: str) -> None:
    connection = db.connect(config.database_path)
    connection.execute("INSERT INTO releases (key, artist, title, source) VALUES (?, 'Ruth Mallory', 'Quiet Rooms', ?)", (key, source))
    connection.execute("UPDATE tracks SET release_key = ? WHERE path LIKE ?", (key, f"%/{name}"))
    connection.commit()
    connection.close()


def test_keeps_the_release_a_track_already_has(library: Config) -> None:
    scan.scan(library)
    give_release(library, "01 Opener.flac", "folder:ruth mallory - quiet rooms", "folder")
    scan.scan(library)
    release = db.connect(library.database_path).execute("SELECT * FROM releases WHERE key = 'folder:ruth mallory - quiet rooms'").fetchone()
    assert (tracks(library)["01 Opener.flac"]["release_key"], release["title"]) == ("folder:ruth mallory - quiet rooms", "Quiet Rooms")


def test_works_out_a_release_from_the_tags_again(library: Config) -> None:
    scan.scan(library)
    give_release(library, "Ben Buitendijk - Colourblind.mp3", "tags:old|name", "tags")
    scan.scan(library)
    assert tracks(library)["Ben Buitendijk - Colourblind.mp3"]["release_key"] == "tags:ben buitendijk|colourblind"


type Lock = Callable[[Path, int], None]


@pytest.fixture
def lock() -> Iterator[Lock]:
    locked: list[Path] = []

    def locking(folder: Path, mode: int) -> None:
        folder.chmod(mode)
        locked.append(folder)

    yield locking
    for folder in locked:
        folder.chmod(0o755)


def leave_alone(records: Path, lock: Lock) -> None:
    return None


def lock_records(records: Path, lock: Lock) -> None:
    lock(records, 0)


def lock_release(records: Path, lock: Lock) -> None:
    lock(records / "Ruth Mallory - Quiet Rooms", 0)


def half_lock_release(records: Path, lock: Lock) -> None:
    lock(records / "Ruth Mallory - Quiet Rooms", 0o444)


def empty_records(records: Path, lock: Lock) -> None:
    shutil.rmtree(records)
    records.mkdir()


def analysed(config: Config) -> int:
    return db.connect(config.database_path).execute("SELECT count(*) FROM analysis").fetchone()[0]


@pytest.mark.parametrize("damage", [leave_alone, lock_release], ids=["readable folder", "beside a folder it can't read"])
def test_removes_tracks_that_have_gone(library: Config, lock: Lock, damage: Callable[[Path, Lock], None]) -> None:
    records = library.roots[1]
    for name in ("Loose.mp3", "Gone.mp3"):
        (records / name).write_bytes(b"")
    scan.scan(library)
    damage(records, lock)
    (records / "Gone.mp3").unlink()
    assert scan.scan(library)["removed"] == 1
    assert "Gone.mp3" not in tracks(library)


@pytest.mark.parametrize(
    ("damage", "reason", "kept"),
    [(lock_records, "unread", 2), (lock_release, "unread", 1), (half_lock_release, "unread", 1), (empty_records, "empty", 2)],
    ids=["folder it can't read", "subfolder it can't read", "subfolder it can list but not open", "folder now empty"],
)
def test_keeps_the_tracks_of_a_music_folder_it_cannot_read(
    library: Config, lock: Lock, damage: Callable[[Path, Lock], None], reason: str, kept: int
) -> None:
    records = library.roots[1]
    (records / "Loose.mp3").write_bytes(b"")
    scan.scan(library)
    with closing(db.connect(library.database_path)) as connection:
        connection.execute("INSERT INTO analysis (path, mtime) SELECT path, mtime FROM tracks")
        connection.commit()
    damage(records, lock)
    found = scan.scan(library)
    assert sorted(tracks(library)) == ["01 Opener.flac", "Ben Buitendijk - Colourblind.mp3", "Loose.mp3"]
    assert analysed(library) == 3
    assert (found["removed"], found[reason]) == (0, kept)


def test_keeps_the_tracks_of_a_music_folder_inside_a_folder_it_cannot_read(library: Config, lock: Lock, tmp_path: Path) -> None:
    music = tmp_path / "Private" / "Music"
    music.mkdir(parents=True)
    (music / "Hidden.mp3").write_bytes(b"")
    config = replace(library, roots=(*library.roots, music))
    scan.scan(config)
    lock(tmp_path / "Private", 0)
    found = scan.scan(config)
    assert "Hidden.mp3" in tracks(config)
    assert (found["removed"], found["unread"]) == (0, 1)


def test_keeps_the_tracks_of_a_music_folder_that_is_not_plugged_in(library: Config, tmp_path: Path) -> None:
    scan.scan(library)
    (tmp_path / "Records").rename(tmp_path / "Unplugged")
    assert scan.scan(library) == {"tracks": 1, "removed": 0, "missing": 1, "unread": 0, "empty": 0, "linked": 0, "tags": 2}
    assert sorted(tracks(library)) == ["01 Opener.flac", "Ben Buitendijk - Colourblind.mp3"]


def test_keeps_the_tracks_of_a_music_folder_that_comes_back_during_the_scan(
    library: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scan.scan(library)
    (tmp_path / "Records").rename(tmp_path / "Unplugged")
    reading = scan.read_tags

    def plugged_in_while_reading(path: Path) -> scan.Tags:
        if (tmp_path / "Unplugged").exists():
            (tmp_path / "Unplugged").rename(tmp_path / "Records")
        return reading(path)

    monkeypatch.setattr(scan, "read_tags", plugged_in_while_reading)
    assert scan.scan(library) == {"tracks": 1, "removed": 0, "missing": 1, "unread": 0, "empty": 0, "linked": 0, "tags": 2}
    assert sorted(tracks(library)) == ["01 Opener.flac", "Ben Buitendijk - Colourblind.mp3"]


def test_forgets_the_tracks_of_a_music_folder_no_longer_used(library: Config) -> None:
    scan.scan(library)
    assert scan.scan(replace(library, roots=library.roots[:1]))["removed"] == 1
    assert sorted(tracks(library)) == ["Ben Buitendijk - Colourblind.mp3"]


def test_falls_back_to_the_filename_for_untagged_tracks(library: Config) -> None:
    scan.scan(library)
    track = tracks(library)["Ben Buitendijk - Colourblind.mp3"]
    assert (track["artist"], track["title"]) == ("Ben Buitendijk", "Colourblind")


def test_reports_progress_when_asked(library: Config, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("CRATE_PROGRESS", "1")
    scan.scan(library)
    lines = capsys.readouterr().out.splitlines()
    assert (lines[0], lines[-1]) == ("@progress 0.000 finding tracks", "@progress 1.000 scanning 2/2")


def test_scans_quietly_otherwise(library: Config, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv("CRATE_PROGRESS", raising=False)
    scan.scan(library)
    assert capsys.readouterr().out == ""


CODECS = {
    ".mp3": ["-c:a", "libmp3lame"],
    ".flac": ["-c:a", "flac"],
    ".m4a": ["-c:a", "aac"],
    ".aiff": ["-c:a", "pcm_s16be", "-f", "aiff"],
    ".wav": ["-c:a", "pcm_s16le"],
}


def silent(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=d=0.1", *CODECS[path.suffix], str(path)]
    subprocess.run(command, check=True)
    return path


def tag_id3(path: Path, fields: dict[str, str]) -> None:
    audio = mutagen.File(path)
    if audio.tags is None:
        audio.add_tags()
    for name, value in fields.items():
        audio.tags.add(TALB(text=[value]) if name == "album" else TXXX(desc=name, text=[value]))
    audio.save()


def tag_flac(path: Path, fields: dict[str, str]) -> None:
    audio = FLAC(path)
    for name, value in fields.items():
        audio[name] = value
    audio.save()


def tag_mp4(path: Path, fields: dict[str, str]) -> None:
    audio = MP4(path)
    for name, value in fields.items():
        audio["\xa9alb" if name == "album" else f"----:com.apple.iTunes:{name}"] = (
            [value] if name == "album" else [MP4FreeForm(value.encode())]
        )
    audio.save()


TAGGERS = {".mp3": tag_id3, ".flac": tag_flac, ".m4a": tag_mp4, ".aiff": tag_id3, ".wav": tag_id3}


def tagged(path: Path, **fields: str) -> Path:
    TAGGERS[path.suffix](silent(path), fields)
    return path


@pytest.mark.parametrize("suffix", list(CODECS))
@pytest.mark.parametrize("field", ["CATALOGNUMBER", "LABELNO", "Catalog #", "DISCOGS_CATALOG", "catalogid"])
def test_reads_the_catalogue_number_from_the_tags(tmp_path: Path, suffix: str, field: str) -> None:
    path = tagged(tmp_path / f"track{suffix}", **{field: "DK001"})
    assert scan.read_tags(path).catno == "DK001"


def test_ignores_other_custom_tags(tmp_path: Path) -> None:
    path = tagged(tmp_path / "track.mp3", ORGANIZATION="Mahogani Music", LOCATION="DK001")
    assert (scan.read_tags(path).label, scan.read_tags(path).catno) == (None, None)


def test_prefers_the_catalogue_number_to_the_label_number(tmp_path: Path) -> None:
    path = tagged(tmp_path / "track.flac", LABELNO="LBL 9", CATALOGNUMBER="DK001")
    assert scan.read_tags(path).catno == "DK001"


@pytest.mark.parametrize(
    ("album", "catno"),
    [
        ("The Block EP [DK001]", "DK001"),
        ("[ANIARA 010] Trust", "ANIARA 010"),
        ("Wisdom [CMV 03-5001]", "CMV 03-5001"),
        ("[2NDRP12 013] Mountains EP - Part 1", "2NDRP12 013"),
        ("[SBR-BO-02 ] Beat Down & Out", "SBR-BO-02"),
        ("[CAC 999|1992] Mainstream E.P", "CAC 999"),
        ("[CAC 999 - 1992] Mainstream E.P", "CAC 999"),
        ("Cat Groove EP [cryn 001][flac vinyl 24bit]", "cryn 001"),
        ("Hacking The Planet [2020]", None),
        ('Obsession [12" Single]', None),
        ("Referenz 1 [FLAC]", None),
        ("Beat Down [Vinyl 320]", None),
        ("Hilo Edition", None),
    ],
)
def test_falls_back_to_a_catalogue_number_in_brackets(album: str, catno: str | None) -> None:
    assert scan.tags_release(Path("track.flac"), Path("."), scan.Tags(artist="Artist", album=album)).catno == catno


def test_prefers_the_tagged_catalogue_number_to_one_in_brackets() -> None:
    tags = scan.Tags(artist="Artist", album="The Block EP [DK001]", catno="DK 1")
    assert scan.tags_release(Path("track.flac"), Path("."), tags).catno == "DK 1"


def releases(config: Config) -> dict[str, sqlite3.Row]:
    connection = db.connect(config.database_path)
    return {row["key"]: row for row in connection.execute("SELECT * FROM releases")}


@pytest.mark.parametrize(
    ("first", "second", "catno"),
    [
        ({}, {"CATALOGNUMBER": "DK001"}, "DK001"),
        ({"CATALOGNUMBER": "DK001"}, {}, "DK001"),
        ({"CATALOGNUMBER": "DK001"}, {"CATALOGNUMBER": "DK002"}, "DK001"),
    ],
)
def test_gives_a_release_the_first_catalogue_number_its_tracks_carry(
    tmp_path: Path, first: dict[str, str], second: dict[str, str], catno: str
) -> None:
    folder = tmp_path / "Records" / "Ruth Mallory - Quiet Rooms"
    tagged(folder / "01 Opener.flac", album="Quiet Rooms", **first)
    tagged(folder / "02 Closer.flac", album="Quiet Rooms", **second)
    config = Config(home=tmp_path / "home", roots=(tmp_path / "Records",))
    scan.scan(config)
    assert releases(config)["tags:|quiet rooms"]["catno"] == catno


def test_keeps_what_discogs_found_when_a_release_gains_a_catalogue_number(tmp_path: Path) -> None:
    path = tagged(tmp_path / "Records" / "track.flac", album="Quiet Rooms")
    config = Config(home=tmp_path / "home", roots=(tmp_path / "Records",))
    scan.scan(config)
    connection = db.connect(config.database_path)
    connection.execute("UPDATE releases SET discogs_id = 7, looked_up_at = 1 WHERE key = 'tags:|quiet rooms'")
    connection.commit()
    tag_flac(path, {"CATALOGNUMBER": "DK001"})
    scan.scan(config)
    release = releases(config)["tags:|quiet rooms"]
    assert (release["catno"], release["discogs_id"]) == ("DK001", 7)


@pytest.mark.parametrize(
    ("stem", "artist", "title"),
    [
        ("01. Dario Zenker - Mood", "Dario Zenker", "Mood"),
        ("A1. Pure Science - Shades", "Pure Science", "Shades"),
        ("A1 Dj Hell - My Definition", "Dj Hell", "My Definition"),
        ("B1., B2. Pure Science - Can't Stand It", "Pure Science", "Can't Stand It"),
        ("1.01. Alan Braxe & Fred Falke - Intro", "Alan Braxe & Fred Falke", "Intro"),
        ("Ruth Mallory - 01. Opener", "Ruth Mallory", "Opener"),
        ("A1 - Driving In The Beat", None, "Driving In The Beat"),
        ("a1 - Set U Free", None, "Set U Free"),
        ("01 - Biometry", None, "Biometry"),
        ("B2 Te Quiero", None, "Te Quiero"),
        ("1-01 Untitled 1-1", None, "Untitled 1-1"),
        ("01 Opener", None, "Opener"),
        ("2 For Joy - A1 - Driving In The Beat", "2 For Joy", "Driving In The Beat"),
        ("The Sun Kiss EP - 1 - David Alvarado - Aqua", "David Alvarado", "Aqua"),
        ("01 808 State - Cubik", "808 State", "Cubik"),
        ("B2. 2 Bit Crew - Untitled", "2 Bit Crew", "Untitled"),
        ("2 Bit Crew - Untitled", "2 Bit Crew", "Untitled"),
        ("808 State - Pacific State", "808 State", "Pacific State"),
        ("33 1/3 Queen - Searching", "33 1/3 Queen", "Searching"),
        ("6th Borough Project - Iznae", "6th Borough Project", "Iznae"),
        ("A Guy Called Gerald - Voodoo Ray", "A Guy Called Gerald", "Voodoo Ray"),
        ("51 Days - Paper Moon", "51 Days", "Paper Moon"),
        ("E2-E4 - Part 1", "E2-E4", "Part 1"),
        ("Untitled 2", None, "Untitled 2"),
    ],
)
def test_strips_track_numbers_from_filenames(stem: str, artist: str | None, title: str) -> None:
    tags = scan.filename_tags(stem)
    assert (tags.artist, tags.title) == (artist, title)


@pytest.mark.parametrize(
    ("stem", "artist", "title", "catno"),
    [
        ("[CAC 999|1992] 2 For Joy - A1 - Driving In The Beat", "2 For Joy", "Driving In The Beat", "CAC 999"),
        ("[CAC 999 - 1992] 2 For Joy - A2 - Rockin Down The House", "2 For Joy", "Rockin Down The House", "CAC 999"),
        ("[YR 029 - 1998] The Sun Kiss EP - 1 - David Alvarado - Big'N'Black", "David Alvarado", "Big'N'Black", "YR 029"),
        ("[DK001] Ruth Mallory - Opener", "Ruth Mallory", "Opener", "DK001"),
        ("[2020] Ruth Mallory - Opener", "[2020] Ruth Mallory", "Opener", None),
    ],
)
def test_pulls_a_catalogue_number_from_the_front_of_a_filename(stem: str, artist: str, title: str, catno: str | None) -> None:
    tags = scan.filename_tags(stem)
    assert (tags.artist, tags.title, tags.catno) == (artist, title, catno)


def test_prefers_the_tags_to_the_filename() -> None:
    tags = scan.from_filename(Path("[DK001] 01. Someone - Something.flac"), scan.Tags(artist="Ruth Mallory", title="Opener", catno="DK 1"))
    assert (tags.artist, tags.title, tags.catno) == ("Ruth Mallory", "Opener", "DK 1")


def scanned_keys(tmp_path: Path, *names: str) -> dict[str, str]:
    root = tmp_path / "Music"
    for name in names:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"")
    config = Config(home=tmp_path / "home", roots=(root,))
    scan.scan(config)
    return {name: tracks(config)[Path(name).name]["release_key"] for name in names}


def test_gives_untagged_tracks_in_an_artist_release_folder_one_release(tmp_path: Path) -> None:
    keys = scanned_keys(tmp_path, "DJ Rum - Mountains EP (Part 1)/01 Plateau.flac", "DJ Rum - Mountains EP (Part 1)/A1 - Ridge.flac")
    assert set(keys.values()) == {"tags:dj rum|mountains ep (part 1)"}


@pytest.mark.parametrize(
    "names",
    [
        ("Downloads/Ben Buitendijk - Colourblind.mp3", "Downloads/Ruth Mallory - Opener.mp3"),
        ("Beatport October 2022/Ben Buitendijk - Colourblind.mp3", "Beatport October 2022/Ruth Mallory - Opener.mp3"),
        ("Der Zyklus -/01 - Biometry.flac", "Der Zyklus -/02 - Polar Coordinates.flac"),
        ("Ben Buitendijk - Colourblind.mp3", "Ruth Mallory - Opener.mp3"),
    ],
)
def test_keeps_singles_apart_in_folders_that_are_not_releases(tmp_path: Path, names: tuple[str, str]) -> None:
    assert len(set(scanned_keys(tmp_path, *names).values())) == 2


def test_prefers_the_album_tag_to_the_folder(tmp_path: Path) -> None:
    tagged(tmp_path / "Music" / "DJ Rum - Mountains EP (Part 1)" / "01 Plateau.flac", album="Mountains EP")
    config = Config(home=tmp_path / "home", roots=(tmp_path / "Music",))
    scan.scan(config)
    assert tracks(config)["01 Plateau.flac"]["release_key"] == "tags:|mountains ep"


def test_takes_a_catalogue_number_from_a_release_folder(tmp_path: Path) -> None:
    scanned_keys(tmp_path, "Ruth Mallory - Quiet Rooms [DK001]/01 Opener.flac")
    config = Config(home=tmp_path / "home", roots=(tmp_path / "Music",))
    assert releases(config)["tags:ruth mallory|quiet rooms [dk001]"]["catno"] == "DK001"


def test_drops_tags_releases_left_without_tracks(library: Config) -> None:
    scan.scan(library)
    give_release(library, "01 Opener.flac", "tags:|01 opener", "tags")
    scan.scan(library)
    assert "tags:|01 opener" not in releases(library)
    assert tracks(library)["01 Opener.flac"]["release_key"] == "tags:ruth mallory|quiet rooms"


def test_keeps_releases_that_did_not_come_from_the_tags(library: Config) -> None:
    scan.scan(library)
    give_release(library, "01 Opener.flac", "folder:ruth mallory - quiet rooms", "folder")
    connection = db.connect(library.database_path)
    connection.execute("UPDATE tracks SET release_key = 'tags:ruth mallory|quiet rooms'")
    connection.commit()
    scan.scan(library)
    assert "folder:ruth mallory - quiet rooms" in releases(library)


@pytest.mark.parametrize("suffix", list(CODECS))
@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"DISCOGS_RELEASE_ID": "4082147"}, 4082147),
        ({"WWWAUDIOSOURCE": "https://www.discogs.com/release/4082147"}, 4082147),
        ({"discogs-id": "4082147"}, 4082147),
        ({"URL_DISCOGS_RELEASE_SITE": "http://www.discogs.com/Vakula-Autumn/release/4082147"}, 4082147),
        ({"discogsid": "9", "DISCOGS_RELEASE_ID": "4082147"}, 4082147),
        ({"DISCOGS_RELEASE_NOTES": "samples https://www.discogs.com/release/9"}, None),
        ({"DISCOGS_ARTIST_ID": "9"}, None),
        ({"DISCOGS_RELEASE_ID": "none"}, None),
    ],
)
def test_reads_the_discogs_release_from_the_tags(tmp_path: Path, suffix: str, fields: dict[str, str], expected: int | None) -> None:
    assert scan.read_tags(tagged(tmp_path / f"track{suffix}", **fields)).discogs_id == expected


@pytest.mark.parametrize(
    ("frames", "expected"),
    [
        ([WOAS(url="https://www.discogs.com/release/4082147")], 4082147),
        ([WXXX(desc="", url="http://www.discogs.com/ru/release/4082147-Vakula")], 4082147),
        ([TXXX(desc="discogs_release_id", text=["9"]), TXXX(desc="DISCOGS_RELEASE_ID", text=["4082147"])], 4082147),
        ([WXXX(desc="DISCOGS_ARTWORK_URL", url="https://www.discogs.com/viewimages?release=9")], None),
    ],
)
def test_reads_the_discogs_release_from_id3_links(tmp_path: Path, frames: list[object], expected: int | None) -> None:
    path = silent(tmp_path / "track.mp3")
    tags = ID3()
    for frame in frames:
        tags.add(frame)
    tags.save(path)
    assert scan.read_tags(path).discogs_id == expected


@pytest.mark.parametrize(
    ("linked", "ids", "expected"),
    [
        (None, ("5", "5"), (5, "tag", None, None)),
        (None, ("5", None), (5, "tag", None, None)),
        (None, ("5", "6"), (None, "none", 1.0, '["House"]')),
        (7, ("5", "5"), (5, "tag", None, None)),
        (7, ("5", None), (7, "catno+artist", 1.0, '["House"]')),
        (5, ("5", "5"), (5, "catno+artist", 1.0, '["House"]')),
        (7, (None, None), (7, "catno+artist", 1.0, '["House"]')),
    ],
    ids=["agreeing", "partly tagged", "disagreeing", "overrides the lookup", "partly tagged keeps the lookup", "already linked", "untagged"],
)
def test_links_a_release_its_tracks_agree_on(tmp_path: Path, linked: int | None, ids: tuple[str | None, str | None], expected: tuple[object, ...]) -> None:
    folder = tmp_path / "Records" / "Ruth Mallory - Quiet Rooms"
    for name, number in zip(("01 Opener.flac", "02 Closer.flac"), ids):
        tagged(folder / name, album="Quiet Rooms", **({"DISCOGS_RELEASE_ID": number} if number else {}))
    config = Config(home=tmp_path / "home", roots=(tmp_path / "Records",))
    connection = db.connect(config.database_path)
    connection.execute(
        "INSERT INTO releases (key, title, source, discogs_id, styles, lookup, looked_up_at) VALUES ('slsk:1', 'Quiet Rooms', 'slsk', ?, '[\"House\"]', ?, 1.0)",
        (linked, "none" if linked is None else "catno+artist"),
    )
    connection.executemany(
        "INSERT INTO tracks (path, root, size, mtime, release_key) VALUES (?, ?, 0, 0, 'slsk:1')",
        [(str(path), str(tmp_path / "Records")) for path in sorted(folder.iterdir())],
    )
    connection.commit()
    found = scan.scan(config)
    release = releases(config)["slsk:1"]
    assert (release["discogs_id"], release["lookup"], release["looked_up_at"], release["styles"]) == expected
    assert found["linked"] == int(expected[1] == "tag" and linked != 5)


def test_links_new_releases_by_their_tags_alone(tmp_path: Path) -> None:
    folder = tmp_path / "Records" / "Ruth Mallory - Quiet Rooms"
    tagged(folder / "01 Opener.mp3", album="Quiet Rooms", DISCOGS_RELEASE_ID="5")
    tagged(folder / "02 Closer.mp3", album="Other Rooms", DISCOGS_RELEASE_ID="6")
    config = Config(home=tmp_path / "home", roots=(tmp_path / "Records",))
    assert scan.scan(config)["linked"] == 2
    assert scan.scan(config)["linked"] == 0
    assert {key: (row["discogs_id"], row["lookup"], row["looked_up_at"]) for key, row in releases(config).items()} == {
        "tags:|quiet rooms": (5, "tag", None),
        "tags:|other rooms": (6, "tag", None),
    }
