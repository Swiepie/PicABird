"""Exporting photos: ordinary copies, in one folder per bird or album. The originals stay where they are.

A photo is called "p12" here (on your computer), "o501" (only found online) or "t7" (in an album).
"""
import errno
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .jobs import Stopped
from .language import tr, trn
from .online import FOLDER
from .organise import claim, file_name
from . import trips


@dataclass
class Item:
    path: Path
    species: str  # or the name of the album
    day: str | None


def choose(db: sqlite3.Connection, data: Path, what: str, species_id: int | None = None,
           keys: set[str] | None = None) -> tuple[list[Item], int]:
    """`what`: all, good, hearts or chosen. Also returns how many have no file (yet)."""
    rows = db.execute(
        "SELECT 'p' || p.id AS key, p.path, s.name, s.id AS species_id, p.day, p.good, p.heart "
        "FROM kept p LEFT JOIN species s ON s.id = p.species_id WHERE p.status != 'skipped' OR p.heart "
        # For an online photo that is also on your computer, we take the original.
        "UNION ALL SELECT 'o' || o.id, o.id, s.name, s.id, g.day, 1, o.heart FROM online_photos o "
        "JOIN sightings g ON g.id = o.sighting_id JOIN species s ON s.id = g.species_id "
        "WHERE o.removed = 0 AND o.id NOT IN (SELECT online_id FROM photos WHERE online_id IS NOT NULL "
        "AND trashed IS NULL AND (missing = 0 OR status = 'aside'))").fetchall()
    wanted = {"all": lambda row: row["name"], "good": lambda row: row["good"] and row["name"],
              "hearts": lambda row: row["heart"], "chosen": lambda row: row["key"] in (keys or set())}[what]
    found, without = [], 0
    for row in rows:
        if not wanted(row) or (species_id and row["species_id"] != species_id):
            continue
        path = Path(row["path"]) if row["key"][0] == "p" else data / FOLDER / f"{row['path']}.jpg"
        if row["path"] and path.is_file():
            found.append(Item(path, row["name"] or tr("No bird"), row["day"]))
        else:
            without += 1
    for photo in trips.in_albums(db) if what in ("hearts", "chosen") else []:
        if not (photo["heart"] if what == "hearts" else f"t{photo['id']}" in (keys or set())):
            continue
        path = trips.full(Path(photo["trip_path"]), photo["place"], photo["name"])
        if path.is_file():
            found.append(Item(path, trips.album_of(photo), photo["day"]))
        else:
            without += 1
    return found, without


def folder_name() -> str:
    return f"PicABird {date.today().isoformat()}"


def to_folder(items: list[Item], target: Path, progress) -> str:
    """Copies to a new folder in `target`; nothing is overwritten."""
    number = 1
    while True:
        root = target / (folder_name() + ("" if number == 1 else f" ({number})"))
        try:
            root.mkdir()
            break
        except FileExistsError:
            number += 1
    failed = 0
    for done, item in enumerate(items):
        progress(done, len(items))
        folder = root / file_name(item.species, None)
        folder.mkdir(exist_ok=True)
        copy = claim(folder, file_name(item.species, item.day), item.path.suffix)
        try:
            shutil.copy2(item.path, copy)
        except OSError as error:
            copy.unlink(missing_ok=True)
            if error.errno == errno.ENOSPC:
                raise Stopped(tr("There is no space left. {done} of {total} photos are in {folder}.",
                                 done=done, total=len(items), folder=root)) from error
            failed += 1
    copied = len(items) - failed
    return (trn(copied, "{count} photo exported to {folder}.", "{count} photos exported to {folder}.", folder=root)
            + (" " + tr("{count} failed.", count=failed) if failed else ""))


def to_zip(items: list[Item]):
    """For anyone using the app in the browser. Returns a temporary file."""
    output = tempfile.TemporaryFile()
    used: set[str] = set()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_STORED) as archive:
        for item in items:
            stem, number = f"{file_name(item.species, None)}/{file_name(item.species, item.day)}", 1
            while (name := f"{stem}{'' if number == 1 else f' ({number})'}{item.path.suffix}").lower() in used:
                number += 1
            used.add(name.lower())
            archive.write(item.path, name)
    output.seek(0)
    return output
