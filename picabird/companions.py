"""The files that go along with a photo: its RAW file, and the small files in which other programs keep your editing.

These are your originals, so the same name is not enough. A camera starts counting again, and in "birds" two photos can have
the same name. We only take a RAW file along if nothing contradicts it, and only throw it away if we are sure. When in
doubt it stays where it is.
"""
import os
import sqlite3
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import formats, images
from .scan import SAME_PICTURE, file_sha, in_own_folder

# Lightroom and darktable, iPhone, DxO, RawTherapee. Named "P1.xmp" or "P1.ORF.xmp".
SIDECARS = (".xmp", ".aae", ".dop", ".pp3")
START = 4 << 20      # bytes; every camera writes the time before the picture itself


def same_name(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


class Folders:
    """What is in the folders, read once per task: a folder can hold thousands of photos."""

    def __init__(self):
        self._known: dict[Path, dict[str, list[Path]]] = {}

    def _in(self, folder: Path) -> dict[str, list[Path]]:
        if folder not in self._known:
            found = self._known[folder] = defaultdict(list)
            try:
                names = sorted(os.listdir(folder))
            except OSError:
                names = []
            for name in names:
                if not name.startswith("."):
                    found[same_name(os.path.splitext(name)[0])].append(folder / name)
        return self._known[folder]

    def files(self, folder: Path, stem: str) -> list[Path]:
        """Everything with this name, whatever kind it is."""
        return list(self._in(folder).get(same_name(stem), []))

    def moved(self, source: Path, target: Path | None) -> None:
        there = self._in(source.parent).get(same_name(source.stem), [])
        if source in there:
            there.remove(source)
        if target and target not in self.files(target.parent, target.stem):
            self._in(target.parent)[same_name(target.stem)].append(target)


@dataclass
class Raws:
    sure: list[Path] = field(default_factory=list)
    likely: list[Path] = field(default_factory=list)  # the right name, but we cannot read the file
    doubt: list[Path] = field(default_factory=list)   # the right name, but maybe of another photo


def _is_photo(path: Path) -> bool:
    return path.name.lower().endswith(formats.PICTURES + formats.RAW)


def _homes(photo: sqlite3.Row) -> list[Path]:
    """Where the photo is, and where it was: before, the app left the RAW file there."""
    return list(dict.fromkeys(Path(path) for path in (photo["path"], photo["orig_path"]) if path))


def _same_file(one: Path, other: Path) -> bool:
    """Some disks of a Mac write an accent in another way than we do."""
    return one == other or one.is_file() and other.is_file() and os.path.samefile(one, other)


def _own_photo(db: sqlite3.Connection, path: Path) -> bool:
    if db.execute("SELECT 1 FROM photos WHERE path = ?", [str(path)]).fetchone():
        return True
    size = path.stat().st_size
    return bool(db.execute("SELECT 1 FROM photos WHERE size = ?", [size]).fetchone()
                and db.execute("SELECT 1 FROM photos WHERE sha = ?", [file_sha(path)]).fetchone())


def _same_shot(photo: sqlite3.Row, raw: Path, strict: bool) -> bool | None:
    """Did the camera make both at once? None if the file does not say. `strict`: the picture must match too."""
    taken = datetime.fromisoformat(photo["taken"]) if photo["taken"] else None
    try:
        if taken and not strict:
            # Works for every brand, and also for a camera that LibRaw does not know yet.
            with open(raw, "rb") as file:
                if taken.strftime("%Y:%m:%d %H:%M:%S").encode() in file.read(START):
                    return True
        seen = formats.read(raw, images.THUMB * 2)
    except (OSError, MemoryError):
        return None
    alike = images.distance(images.fingerprint(images.to_srgb(seen.image)), photo["hash"]) <= SAME_PICTURE
    if not taken or not seen.taken:
        return alike and not strict
    apart = abs((datetime.fromisoformat(seen.taken) - taken).total_seconds())
    if strict:
        return alike and apart == 0
    # Another time zone is possible, but then the picture has to match.
    return apart <= 2 or alike and apart <= 14 * 3600 and min(apart % 900, -apart % 900) <= 2


def raws(db: sqlite3.Connection, photo: sqlite3.Row, folders: Folders) -> Raws:
    result, homes = Raws(), _homes(photo)
    if formats.is_raw(homes[0]):
        return result
    stems = {same_name(home.stem) for home in homes}
    records = {Path(row["path"]): row["photo_id"] for row in db.execute(
        "SELECT path, photo_id FROM raw_files WHERE photo_id = ?", [photo["id"]])}
    beside = [path for home in homes for path in folders.files(home.parent, home.stem) if formats.is_raw(path)]
    # A RAW file in a folder of its own, which we recognised while scanning.
    apart = [path for path in records if same_name(path.stem) in stems and path not in beside]
    found: dict[str, list[tuple[Path, bool | None]]] = defaultdict(list)
    for path in dict.fromkeys(beside + apart):
        if not path.is_file() or _own_photo(db, path):
            continue
        other = db.execute("SELECT 1 FROM raw_files r JOIN photos p ON p.id = r.photo_id WHERE r.path = ? AND p.id != ? "
                           "AND p.trashed IS NULL AND p.missing = 0", [str(path), photo["id"]]).fetchone()
        shared = any(file.name.lower().endswith(formats.PICTURES) and not _same_file(file, homes[0])
                     for file in folders.files(path.parent, path.stem))
        answer = False if other or shared else _same_shot(photo, path, in_own_folder(path) and path not in records)
        if answer is False:
            result.doubt.append(path)
        else:
            found[path.suffix.lower()].append((path, answer))
    for same_kind in found.values():
        # Right next to the photo wins; what is elsewhere is then a copy. Two copies elsewhere: we cannot choose.
        if same_kind[0][0] in beside or len(same_kind) == 1:
            path, answer = same_kind[0]
            (result.sure if answer else result.likely).append(path)
    return result


def needed(db: sqlite3.Connection, photo: sqlite3.Row, folders: Folders, going: set[int]) -> bool:
    """Do you keep an edited version of this photo? Then the RAW file is the original of that one as well.

    The next photo of a series looks the same, but has a RAW file of its own.
    """
    for row in db.execute("SELECT * FROM kept WHERE missing = 0 AND id != ? AND (taken = ? OR taken IS NULL)",
                          [photo["id"], photo["taken"]]).fetchall():
        if (row["id"] in going or formats.is_raw(row["path"])
                or images.distance(row["hash"], photo["hash"]) > SAME_PICTURE):
            continue
        own = any(formats.is_raw(path) for home in _homes(row) for path in folders.files(home.parent, home.stem))
        if not own and not db.execute("SELECT 1 FROM raw_files WHERE photo_id = ?", [row["id"]]).fetchone():
            return True
    return False


def sidecars(hosts: list[Path], folders: Folders) -> list[tuple[Path, Path, str]]:
    """The files with your editing, as (file, the photo it belongs to, what comes after the name of that photo)."""
    found = {}
    for host in hosts:
        for path in folders.files(host.parent, host.name):
            if path.suffix.lower() in SIDECARS:
                found.setdefault(path, (path, host, host.suffix + path.suffix))
        near = folders.files(host.parent, host.stem)
        # "P1.xmp" stays as long as another photo with that name does.
        if all(path in hosts for path in near if _is_photo(path)):
            for path in near:
                if path.suffix.lower() in SIDECARS:
                    found.setdefault(path, (path, host, path.suffix))
    return [entry for entry in found.values() if entry[0].is_file()]


def remember(db: sqlite3.Connection, path: Path, stat: os.stat_result, photo_id: int, original: str | None) -> None:
    """So scanning does not take this RAW file for a new photo, and we can put it back."""
    db.execute("INSERT OR REPLACE INTO raw_files (path, mtime, size, photo_id, orig_path) VALUES (?, ?, ?, ?, ?)",
               [str(path), stat.st_mtime, stat.st_size, photo_id, original])
