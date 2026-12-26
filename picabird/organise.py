"""Puts linked photos in the folder "birds", with the name of the bird. Skipped photos go to
"skipped", and what you do not keep in Clean up goes to "set aside".

An existing file is never overwritten, and the old place is remembered. To another
disk, a file is first copied and checked, and only then deleted.
"""
import errno
import os
import re
import shutil
import sqlite3
import threading
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import legacy
from .db import setting
from .formats import suffix_for
from .language import tr, trn
from .scan import file_sha

FOLDER = "birds"
OTHER = {"skipped": "skipped", "aside": "set aside"}  # there the photos keep their own name
SORTED = ("auto", "confirmed", *OTHER)
RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)$", re.IGNORECASE)

lock = threading.Lock()  # whoever moves or throws away files does so alone


@dataclass
class Result:
    moved: int = 0
    problems: list[str] = field(default_factory=list)

    def text(self) -> str:
        parts = []
        if self.moved:
            parts.append(trn(self.moved, "{count} photo moved.", "{count} photos moved."))
        if self.problems:
            parts.append(tr("{count} not moved: {problems}.", count=len(self.problems),
                            problems="; ".join(self.problems[:3])))
        return " ".join(parts)


def enabled(db: sqlite3.Connection) -> bool:
    return setting(db, "organise", "1") == "1"


def file_name(species: str, day: str | None) -> str:
    """For example "Merel 2025-03-02", usable on Windows and Mac."""
    name = unicodedata.normalize("NFC", species)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", name).strip(". ")[:100] or "Bird"
    if RESERVED.match(name):
        name += "_"
    return f"{name} {day}" if day else name


def target_folder(path: Path, data: Path, roots: list[Path], name: str) -> Path | None:
    """The folder with this name in the photo folder this photo is in."""
    own = legacy.inside(data, "own-photos")
    if path.is_relative_to(own):
        # Added by you: to the first photo folder, if it is there now.
        first = next((root for root in roots if root.is_dir()), None)
        return _inside(first, name) if first else own
    inside = [root for root in roots if path.is_relative_to(root)]
    if not inside:
        return None
    return _inside(min(inside, key=lambda r: len(r.parts)), name)


def _inside(root: Path, name: str) -> Path:
    return root if root.name.lower() in (name, legacy.OLD[name]) else legacy.inside(root, name)


def names(db: sqlite3.Connection) -> dict[str, str]:
    """What the folders are called in your first photo folder: whoever had them before keeps the old names."""
    root = next((root for root in _roots(db) if root.is_dir()), None)
    return {name: _inside(root, name).name if root else name for name in (FOLDER, *OTHER.values())}


def claim(folder: Path, stem: str, suffix: str) -> Path:
    """Creates an empty file with a free name. This way nothing can be overwritten."""
    number = 1
    while True:
        path = folder / f"{stem}{'' if number == 1 else f' ({number})'}{suffix}"
        try:
            path.open("x").close()
            return path
        except FileExistsError:
            number += 1


def _rename(db: sqlite3.Connection, photo: sqlite3.Row, folder: Path, stem: str, suffix: str) -> Path:
    source = Path(photo["path"])
    stat = source.stat()
    if (stat.st_mtime, stat.st_size) != (photo["mtime"], photo["size"]):
        raise OSError(tr("changed in the meantime, read your photos in again first"))
    folder.mkdir(parents=True, exist_ok=True)
    target = claim(folder, stem, suffix)
    try:
        _move(source, target, photo["sha"])
    except OSError:
        target.unlink(missing_ok=True)  # our own file; the photo is still in the old place
        raise
    stat = target.stat()
    db.execute("UPDATE photos SET path = ?, mtime = ?, size = ? WHERE id = ?",
               [str(target), stat.st_mtime, stat.st_size, photo["id"]])
    db.commit()
    return target


def _move(source: Path, target: Path, sha: str) -> None:
    try:
        os.replace(source, target)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        shutil.copy2(source, target)
        if file_sha(target) != sha:
            raise OSError(tr("the copy is not right")) from error
        source.unlink()


def _wanted(photo: sqlite3.Row, data: Path, roots: list[Path]) -> tuple[Path, str, str] | None:
    """Where the photo should be, or None if it is already there or belongs nowhere."""
    path = Path(photo["path"])
    own_name = photo["status"] in OTHER
    folder = target_folder(path, data, roots, OTHER.get(photo["status"], FOLDER))
    if folder is None:
        return None
    original = Path(photo["orig_path"] or path)
    stem = unicodedata.normalize("NFC", original.stem) if own_name else file_name(photo["name"], photo["day"])
    current = unicodedata.normalize("NFC", path.stem)
    if path.parent == folder and re.fullmatch(re.escape(stem) + r"( \(\d+\))?", current):
        return None
    return folder, stem, original.suffix if own_name else suffix_for(path.name)


def _rows(db: sqlite3.Connection, ids: list[int] | None) -> list[sqlite3.Row]:
    query = ("SELECT p.*, s.name FROM photos p LEFT JOIN species s ON s.id = p.species_id "
             "WHERE p.missing = 0 AND p.path != ''")
    if ids is None:
        return db.execute(query + " ORDER BY p.taken, p.id").fetchall()
    rows = (db.execute(query + " AND p.id = ?", [photo_id]).fetchone() for photo_id in ids)
    return [row for row in rows if row]


def _roots(db: sqlite3.Connection) -> list[Path]:
    return [Path(row["path"]) for row in db.execute("SELECT path FROM folders ORDER BY rowid")]


def _put_back(db: sqlite3.Connection, photo: sqlite3.Row) -> None:
    original = Path(photo["orig_path"])
    _rename(db, photo, original.parent, original.stem, original.suffix)
    db.execute("UPDATE photos SET orig_path = NULL WHERE id = ?", [photo["id"]])
    db.commit()


def waiting(db: sqlite3.Connection, data: Path) -> int:
    """Photos that are not in their folder yet."""
    roots = _roots(db)
    return sum(1 for row in _rows(db, None) if row["status"] in SORTED and _wanted(row, data, roots))


def tidy(db: sqlite3.Connection, data: Path, ids: list[int] | None = None, progress=None) -> Result:
    """Moves linked, skipped and set aside photos, and puts the others back where they were."""
    result = Result()
    if not enabled(db):
        return result
    with lock:
        roots = _roots(db)
        rows = _rows(db, ids)
        for index, photo in enumerate(rows, 1):
            if progress:
                progress(index, len(rows))
            try:
                if photo["status"] in SORTED:
                    wanted = _wanted(photo, data, roots)
                    if not wanted:
                        continue
                    if not photo["orig_path"]:
                        # Remember first, only then move.
                        db.execute("UPDATE photos SET orig_path = path WHERE id = ?", [photo["id"]])
                        db.commit()
                    _rename(db, photo, *wanted)
                elif photo["orig_path"] and photo["orig_path"] != photo["path"]:
                    _put_back(db, photo)
                else:
                    continue
                result.moved += 1
            except OSError as error:
                result.problems.append(f"{Path(photo['path']).name} ({error.strerror or error})")
    return result


def undo(db: sqlite3.Connection, progress=None) -> Result:
    """Puts every moved photo back under its old name."""
    result = Result()
    with lock:
        rows = [r for r in _rows(db, None) if r["orig_path"] and r["orig_path"] != r["path"]]
        for index, photo in enumerate(rows, 1):
            if progress:
                progress(index, len(rows))
            try:
                _put_back(db, photo)
                result.moved += 1
            except OSError as error:
                result.problems.append(f"{Path(photo['path']).name} ({error.strerror or error})")
    return result
