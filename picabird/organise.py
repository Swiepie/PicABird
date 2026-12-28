"""Puts linked photos in the folder "birds", with the name of the bird. Skipped photos go to
"skipped", and what you do not keep in Clean up goes to "set aside". The RAW file of a photo goes along, see companions.py.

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

from . import companions, legacy, trips
from .companions import Folders
from .db import setting
from .formats import is_raw, suffix_for
from .language import tr, trn
from .scan import file_sha

FOLDER = "birds"
OTHER = {"skipped": "skipped", "aside": "set aside"}  # there the photos keep their own name
SORTED = ("auto", "confirmed", *OTHER)
Move = tuple[Path, Path, str, str]  # from, and the folder, name and extension it gets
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


def _claim_all(moves: list[Move], folders: Folders | None) -> list[Path]:
    """The same free number for a photo and everything that goes along, so they still belong together by name.

    `folders`: then no other photo has that name either, also not one of another kind.
    """
    number = 0
    while True:
        number += 1
        extra = "" if number == 1 else f" ({number})"
        if folders and any(folders.files(folder, stem + extra) for _, folder, stem, _ in moves):
            continue
        done = []
        try:
            for _, folder, stem, suffix in moves:
                target = folder / f"{stem}{extra}{suffix}"
                target.open("x").close()
                done.append(target)
            return done
        except OSError as error:
            for target in done:
                target.unlink(missing_ok=True)
            if not isinstance(error, FileExistsError):
                raise


def _rename(db: sqlite3.Connection, photo: sqlite3.Row, move: Move, raws: list[Move], folders: Folders,
            alone: bool = False) -> list[str]:
    """Moves the photo and what belongs to it. Returns what did not go along; the photo itself raises an OSError.

    `alone`: under a name that no other photo in that folder has.
    """
    source = move[0]
    stat = source.stat()
    if (stat.st_mtime, stat.st_size) != (photo["mtime"], photo["size"]):
        raise OSError(tr("changed in the meantime, read your photos in again first"))
    moves = {each[0]: each for each in (move, *raws)}
    for path, host, suffix in companions.sidecars(list(moves), folders):
        _, folder, stem, kind = moves[host]
        entry = (path, folder, stem, suffix if suffix == path.suffix else kind + path.suffix)
        # Two of the same kind from different folders: the second one stays.
        if (folder, stem, entry[3].lower()) not in [(*each[1:3], each[3].lower()) for each in moves.values()]:
            moves[path] = entry
    for _, folder, _, _ in moves.values():
        folder.mkdir(parents=True, exist_ok=True)
    target, *others = _claim_all(list(moves.values()), folders if alone else None)
    try:
        _move(source, target, photo["sha"])
    except OSError:
        for path in (target, *others):
            path.unlink(missing_ok=True)  # our own files; the photo is still in the old place
        raise
    folders.moved(source, target)
    stat = target.stat()
    db.execute("UPDATE photos SET path = ?, mtime = ?, size = ? WHERE id = ?",
               [str(target), stat.st_mtime, stat.st_size, photo["id"]])
    db.commit()
    problems = []
    for path, goal in zip(list(moves)[1:], others):
        try:
            _bring(db, photo["id"], path, goal)
            folders.moved(path, goal)
        except OSError as error:
            goal.unlink(missing_ok=True)
            problems.append(f"{path.name} ({error.strerror or error})")
    return problems


def _bring(db: sqlite3.Connection, photo_id: int, source: Path, target: Path) -> None:
    if not is_raw(source):
        return _move(source, target)
    known = db.execute("SELECT orig_path FROM raw_files WHERE path = ?", [str(source)]).fetchone()
    original = known["orig_path"] if known and known["orig_path"] else str(source)
    # Remember first, only then move.
    companions.remember(db, target, source.stat(), photo_id, None if original == str(target) else original)
    db.commit()
    try:
        _move(source, target)
    except OSError:
        db.execute("DELETE FROM raw_files WHERE path = ?", [str(target)])
        db.commit()
        raise
    db.execute("DELETE FROM raw_files WHERE path = ?", [str(source)])
    db.commit()


def _move(source: Path, target: Path, sha: str | None = None) -> None:
    try:
        os.replace(source, target)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        sha = sha or file_sha(source)
        shutil.copy2(source, target)
        if file_sha(target) != sha:
            raise OSError(tr("the copy is not right")) from error
        source.unlink()


def _wanted(photo: sqlite3.Row, data: Path, roots: list[Path], albums: list[Path]) -> tuple[Path, str, str] | None:
    """Where the photo should be, or None if it is already there or belongs nowhere. `albums`: what is in there stays."""
    path = Path(photo["path"])
    if any(path.is_relative_to(album) for album in albums):
        return None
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


def _to(path: Path, original: Path) -> Move:
    return path, original.parent, original.stem, original.suffix


def _put_back(db: sqlite3.Connection, photo: sqlite3.Row, folders: Folders) -> list[str]:
    came = {Path(row["path"]): Path(row["orig_path"]) for row in db.execute(
        "SELECT path, orig_path FROM raw_files WHERE photo_id = ? AND orig_path IS NOT NULL", [photo["id"]])}
    found = companions.raws(db, photo, folders)
    raws = [_to(path, came[path]) for path in found.sure + found.likely if path in came]
    problems = _rename(db, photo, _to(Path(photo["path"]), Path(photo["orig_path"])), raws, folders)
    db.execute("UPDATE photos SET orig_path = NULL WHERE id = ?", [photo["id"]])
    db.commit()
    return problems


def _sort(db: sqlite3.Connection, photo: sqlite3.Row, data: Path, roots: list[Path], wanted: tuple[Path, str, str],
          folders: Folders) -> list[str]:
    folder, stem, suffix = wanted
    raws, name = [], OTHER.get(photo["status"], FOLDER)
    if photo["status"] != "aside" or not companions.needed(db, photo, folders, set()):
        found = companions.raws(db, photo, folders)
        # A RAW file in another photo folder stays there: that can be another disk.
        raws = [(path, folder, stem, path.suffix if photo["status"] in OTHER else suffix_for(path.name))
                for path in found.sure + found.likely if target_folder(path, data, roots, name) == folder]
    return _rename(db, photo, (Path(photo["path"]), folder, stem, suffix), raws, folders,
                   alone=photo["status"] not in OTHER)


def waiting(db: sqlite3.Connection, data: Path) -> int:
    """Photos that are not in their folder yet."""
    roots, albums = _roots(db), trips.kept_folders(db)
    return sum(1 for row in _rows(db, None) if row["status"] in SORTED and _wanted(row, data, roots, albums))


def tidy(db: sqlite3.Connection, data: Path, ids: list[int] | None = None, progress=None) -> Result:
    """Moves linked, skipped and set aside photos, and puts the others back where they were."""
    result = Result()
    if not enabled(db):
        return result
    with lock:
        roots, albums, folders = _roots(db), trips.kept_folders(db), Folders()
        rows = _rows(db, ids)
        for index, photo in enumerate(rows, 1):
            if progress:
                progress(index, len(rows))
            try:
                if photo["status"] in SORTED:
                    wanted = _wanted(photo, data, roots, albums)
                    if not wanted:
                        continue
                    if not photo["orig_path"]:
                        # Remember first, only then move.
                        db.execute("UPDATE photos SET orig_path = path WHERE id = ?", [photo["id"]])
                        db.commit()
                    result.problems += _sort(db, photo, data, roots, wanted, folders)
                elif photo["orig_path"] and photo["orig_path"] != photo["path"]:
                    result.problems += _put_back(db, photo, folders)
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
        folders = Folders()
        rows = [r for r in _rows(db, None) if r["orig_path"] and r["orig_path"] != r["path"]]
        for index, photo in enumerate(rows, 1):
            if progress:
                progress(index, len(rows))
            try:
                result.problems += _put_back(db, photo, folders)
                result.moved += 1
            except OSError as error:
                result.problems.append(f"{Path(photo['path']).name} ({error.strerror or error})")
    return result
