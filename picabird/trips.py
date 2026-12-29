"""Sorting a trip: moving photos of a chosen folder to "keep" or "reject".

The folders themselves are the truth: we read again each time what is where. The RAW file with the same
name always goes along with its photo, and a RAW file alone is a photo itself. Nothing is overwritten and nothing is
deleted.
"""
import json
import os
import sqlite3
import threading
import time
import traceback
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from . import history, legacy, spot
from .db import connect
from .formats import PACKAGES, PICTURES, RAW, READABLE
from .images import analyse

PLACES = {"keep": "keep", "drop": "reject"}
NAMES = {name for folder in PLACES.values() for name in (folder, legacy.OLD[folder])}

Move = tuple[str, str]         # from, to
lock = threading.Lock()        # one move at a time


@dataclass
class Contents:
    photos: list[tuple[str, str]]      # (place, name)
    raws: dict[tuple[str, str], list[tuple[str, str]]]   # which RAW files belong to which photo
    unclear: int                       # RAW files that could belong to more than one photo

    def raws_with(self, place: str, name: str) -> list[tuple[str, str]]:
        """The RAW files of this photo, without those that you removed from it: they are in "reject"."""
        return [raw for raw in self.raws.get((place, name), []) if place == "drop" or raw[0] != "drop"]


def full(root: Path, place: str, name: str) -> Path:
    return folder(root, place) / name


def folder(root: Path, place: str) -> Path:
    return legacy.inside(root, PLACES[place]) if place in PLACES else root


def title(trip: sqlite3.Row) -> str:
    return trip["name"] or Path(trip["path"]).name or trip["path"]


def _where(root: Path, path: str) -> tuple[str, str]:
    """The reverse of full()."""
    parts = Path(path).relative_to(root).parts
    place = next((place for place in PLACES if folder(root, place).name == parts[0]), "open")
    return place, str(Path(*parts[place != "open":]))


def contents(root: Path) -> Contents:
    photos, raws = [], []
    folders = {folder(root, place).name.lower(): place for place in PLACES}
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "$")) and not d.lower().endswith(PACKAGES))
        parts = Path(current).relative_to(root).parts
        place = folders.get(parts[0].lower(), "open") if parts else "open"
        inside = Path(*parts[1:]) if place != "open" else Path(*parts)
        for name in sorted(files):
            # A Mac sometimes puts a "._" file next to every file on a card.
            if name.startswith("."):
                continue
            if name.lower().endswith(PICTURES):
                photos.append((place, str(inside / name)))
            elif name.lower().endswith(RAW):
                raws.append((place, str(inside / name)))
    owners, alone, unclear = _pair(photos, raws)
    # Without the library for RAW files we cannot show them, so they stay where they are.
    shown = [raw for raw in alone if raw[1].lower().endswith(READABLE)]
    return Contents(photos + shown, owners, len(unclear))


def _pair(photos: list, raws: list) -> tuple[dict, list, list]:
    """First in the same folder; if the RAW files are separate, with the only photo of that name."""
    def beside(item):
        return item[0], str(Path(item[1]).with_suffix("")).lower()

    def stem(item):
        return Path(item[1]).stem.lower()
    near, by_stem, count = {}, defaultdict(list), defaultdict(int)
    for photo in photos:
        near.setdefault(beside(photo), photo)
        by_stem[stem(photo)].append(photo)
    for raw in raws:
        count[stem(raw)] += 1
    owners, alone, unclear = defaultdict(list), [], []
    for raw in raws:
        same = by_stem[stem(raw)]
        photo = near.get(beside(raw)) or (same[0] if len(same) == 1 and count[stem(raw)] == 1 else None)
        if photo:
            owners[photo].append(raw)
        else:
            (unclear if same else alone).append(raw)
    return dict(owners), alone, unclear


def refresh(db: sqlite3.Connection, data: Path, trip: sqlite3.Row) -> Contents:
    """Updates the list with what is in the folders now."""
    root = Path(trip["path"])
    with lock:
        finish(db, trip["id"])
        now = contents(root)
        known = defaultdict(list)
        for row in db.execute("SELECT * FROM trip_photos WHERE trip_id = ?", [trip["id"]]):
            known[Path(row["name"]).name, row["mtime"], row["size"]].append(row)
        for place, name in now.photos:
            try:
                stat = full(root, place, name).stat()
            except OSError:
                continue
            same = known[Path(name).name, stat.st_mtime, stat.st_size]
            # Preferably the same place, because two folders can hold a photo with the same name.
            row = next((row for row in same if (row["place"], row["name"]) == (place, name)), same[0] if same else None)
            if row is None:
                db.execute("INSERT INTO trip_photos (trip_id, name, place, mtime, size) VALUES (?, ?, ?, ?, ?)",
                           [trip["id"], name, place, stat.st_mtime, stat.st_size])
                continue
            same.remove(row)
            if (row["place"], row["name"]) != (place, name):
                db.execute("UPDATE trip_photos SET place = ?, name = ? WHERE id = ?", [place, name, row["id"]])
        gone = [row["id"] for rows in known.values() for row in rows]
        db.executemany("DELETE FROM trip_photos WHERE id = ?", [[number] for number in gone])
        db.commit()
    for number in gone:
        thumb(data, number).unlink(missing_ok=True)
    return now


def thumb(data: Path, number: int) -> Path:
    return data / "trips" / f"{number}.jpg"


def look_at(db: sqlite3.Connection, data: Path, photo: sqlite3.Row, path: Path) -> None:
    """The small image and the fingerprint, once per photo."""
    half = thumb(data, photo["id"]).with_suffix(f".{threading.get_ident()}")
    try:
        info = analyse(path, half)
        os.replace(half, thumb(data, photo["id"]))
    finally:
        half.unlink(missing_ok=True)
    changed = db.execute("UPDATE trip_photos SET taken = :taken, day = :day, width = :width, height = :height, "
                         "hash = :hash, look = :look WHERE id = :id", {**info, "id": photo["id"]}).rowcount
    if not changed:  # the trip was just taken off the list
        thumb(data, photo["id"]).unlink(missing_ok=True)
    db.commit()


def measured(db: sqlite3.Connection, root: Path, photo: sqlite3.Row) -> tuple[bool, float]:
    """For spot.sharpest(). It is measured once and then kept."""
    if photo["sharp"] is not None:
        return bool(photo["bird"]), photo["sharp"]
    try:
        value, bird = spot.measure(full(root, photo["place"], photo["name"]), None, photo["bird"])
    except OSError:
        return False, 0.0
    db.execute("UPDATE trip_photos SET sharp = ?, bird = ? WHERE id = ?", [value, bird, photo["id"]])
    return bool(bird), value


# Moving

def _is_empty(path: str) -> bool:
    return os.path.isfile(path) and os.path.getsize(path) == 0


def _replace(source: str, target: str) -> None:
    """Windows does not move a file that is being read, for example to show it. Waiting a moment helps."""
    for wait in (0.05, 0.1, 0.2, 0.4, 0.8):
        try:
            return os.replace(source, target)
        except PermissionError:
            if os.name != "nt":
                raise
            time.sleep(wait)
    os.replace(source, target)


def _carry(group: list[Move]) -> None:
    """The JPG and its RAW file: both or neither."""
    done: list[Move] = []
    try:
        for source, target in group:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            open(target, "x").close()  # takes the name, so nothing can be overwritten
            try:
                _replace(source, target)
            except OSError:
                os.unlink(target)
                raise
            done.append((source, target))
    except OSError:
        for source, target in reversed(done):
            if not os.path.lexists(source):
                _replace(target, source)
        raise


def finish(db: sqlite3.Connection, trip_id: int) -> None:
    """If the app stopped between a JPG and its RAW file, the second one follows now."""
    busy = db.execute("SELECT busy FROM trips WHERE id = ?", [trip_id]).fetchone()["busy"]
    if not busy:
        return
    for group in json.loads(busy):
        waiting = [(source, target) for source, target in group if os.path.lexists(source)]
        for source, target in waiting:
            if _is_empty(target) and not _is_empty(source):
                os.unlink(target)  # the empty place we were holding ourselves
        if 0 < len(waiting) < len(group):
            try:
                _carry(waiting)
            except OSError:
                traceback.print_exc()
        _follow(db, [group[0]] if not os.path.lexists(group[0][0]) else [])
    db.execute("UPDATE trips SET busy = NULL WHERE id = ?", [trip_id])
    db.commit()


def _follow(db: sqlite3.Connection, moves: list[Move]) -> None:
    """If the trip is in a folder the app also reads in, your bird database knows where the photo went."""
    for source, target in moves:
        if os.path.isfile(target):
            db.execute("UPDATE photos SET path = ? WHERE path = ?", [target, source])


def _carry_all(db: sqlite3.Connection, trip_id: int, groups: list[list[Move]]) -> tuple[list, list[str]]:
    moved, problems = [], []
    # First write down what we are going to do, see finish().
    db.execute("UPDATE trips SET busy = ? WHERE id = ?", [json.dumps(groups), trip_id])
    db.commit()
    for group in groups:
        try:
            _carry(group)
            moved.append(group)
        except OSError as error:
            problems.append(f"{Path(group[0][0]).name} ({error.strerror or error})")
    _follow(db, [group[0] for group in moved])
    root = Path(db.execute("SELECT path FROM trips WHERE id = ?", [trip_id]).fetchone()["path"])
    for group in moved:
        (source, target) = (_where(root, path) for path in group[0])
        db.execute("UPDATE trip_photos SET place = ?, name = ? WHERE trip_id = ? AND place = ? AND name = ?",
                   [*target, trip_id, *source])
    db.execute("UPDATE trips SET busy = NULL WHERE id = ?", [trip_id])
    db.commit()
    return moved, problems


def _free(root: Path, place: str, names: list[str], taken: set[str]) -> list[str]:
    """New names for a photo and its RAW file, with the same number if the name is already taken."""
    number = 1
    while True:
        extra = "" if number == 1 else f" ({number})"
        targets = [str(full(root, place, str(Path(name).with_name(Path(name).stem + extra + Path(name).suffix))))
                   for name in names]
        if not any(os.path.lexists(target) or target.lower() in taken for target in targets):
            taken.update(target.lower() for target in targets)
            return targets
        number += 1


def move(db: sqlite3.Connection, data: Path, trip: sqlite3.Row, wanted: dict[int, str], text) -> tuple[int, list[str]]:
    """`wanted`: keep, drop or open per photo. `text(count)` is the notice, also for undo."""
    root = Path(trip["path"])
    now = refresh(db, data, trip)
    with lock:
        groups, taken = [], set()
        for number, place in wanted.items():
            photo = db.execute("SELECT * FROM trip_photos WHERE id = ? AND trip_id = ?", [number, trip["id"]]).fetchone()
            if not photo or photo["place"] == place:
                continue
            files = [(photo["place"], photo["name"])]
            # A RAW file that you removed before can be there already.
            files += [raw for raw in now.raws.get(files[0], []) if raw[0] != place]
            targets = _free(root, place, [name for _, name in files], taken)
            groups.append([(str(full(root, *file)), target) for file, target in zip(files, targets)])
        return _move_groups(db, trip["id"], groups, text)


def _move_groups(db: sqlite3.Connection, trip_id: int, groups: list[list[Move]], text) -> tuple[int, list[str]]:
    moved, problems = _carry_all(db, trip_id, groups)
    if moved:
        history.remember(db, [], text(len(moved)), moves={"trip": trip_id, "groups": moved})
        db.commit()
    return len(moved), problems


def move_raws(db: sqlite3.Connection, data: Path, trip: sqlite3.Row, numbers: list[int], place: str, text) -> tuple[int, list[str]]:
    """Only the RAW files of these photos you kept: to "reject" (`place` is drop), or back (keep). `text`: see move().

    A photo that is a RAW file itself stays.
    """
    root = Path(trip["path"])
    now = refresh(db, data, trip)
    with lock:
        groups, taken = [], set()
        for number in numbers:
            photo = db.execute("SELECT * FROM trip_photos WHERE id = ? AND trip_id = ? AND place = 'keep'",
                               [number, trip["id"]]).fetchone()
            if not photo:
                continue
            raws = now.raws_with(photo["place"], photo["name"])
            if place == "keep":  # only if you removed them before
                raws = [] if raws else now.raws.get((photo["place"], photo["name"]), [])
            names = [name for _, name in raws]
            # Not next to another photo with the same name, because then it would seem to belong to that one.
            beside = [str(Path(name).with_suffix(Path(photo["name"]).suffix)) for name in names] if place == "drop" else []
            targets = _free(root, place, names + beside, taken)
            groups += [[(str(full(root, *raw)), target)] for raw, target in zip(raws, targets)]
        return _move_groups(db, trip["id"], groups, text)


def is_known(db: sqlite3.Connection, moves: dict) -> bool:
    """Is the trip of these moves still in the app?"""
    trip = db.execute("SELECT path FROM trips WHERE id = ?", [moves["trip"]]).fetchone()
    # A number from before version 9 can now belong to another folder.
    return bool(trip) and all(Path(source).is_relative_to(trip["path"])
                              for group in moves["groups"] for source, _ in group)


def undo(db: sqlite3.Connection, moves: dict) -> list[str]:
    """Puts everything back where it was."""
    with lock:
        finish(db, moves["trip"])
        back = [[(target, source) for source, target in group] for group in moves["groups"]]
        return _carry_all(db, moves["trip"], back)[1]


def in_albums(db: sqlite3.Connection, only: str = "1") -> list[sqlite3.Row]:
    """The photos you kept of finished trips, the oldest first. `only`: a condition on p (the photo) or t (the trip)."""
    return db.execute("SELECT p.*, t.path AS trip_path, t.name AS trip_name FROM trip_photos p JOIN trips t ON t.id = p.trip_id "
                      f"WHERE t.finished AND p.place = 'keep' AND {only} ORDER BY p.taken IS NULL, p.taken, p.name").fetchall()


def album_of(photo: sqlite3.Row) -> str:
    """The name of the album, for a photo from in_albums()."""
    return title({"name": photo["trip_name"], "path": photo["trip_path"]})


class Reader:
    """Looks at the photos of a trip in the background, separate from the other tasks."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.threads: dict[int, threading.Thread] = {}

    def running(self, trip_id: int) -> bool:
        return trip_id in self.threads and self.threads[trip_id].is_alive()

    def start(self, trip: sqlite3.Row) -> None:
        if not self.running(trip["id"]):
            thread = threading.Thread(target=self._run, args=[trip["id"], Path(trip["path"])], daemon=True)
            self.threads[trip["id"]] = thread
            thread.start()

    def _run(self, trip_id: int, root: Path) -> None:
        failed: set[int] = set()
        with closing(connect(self.folder)) as db:
            while True:
                rows = [row for row in db.execute("SELECT * FROM trip_photos WHERE trip_id = ? AND hash IS NULL "
                                                  "ORDER BY name", [trip_id]) if row["id"] not in failed]
                if not rows:
                    return
                for row in rows[:20]:  # after that we look again, because something may have moved in the meantime
                    try:
                        look_at(db, self.folder, row, full(root, row["place"], row["name"]))
                    except Exception:  # not a readable photo, or just moved
                        failed.add(row["id"])
