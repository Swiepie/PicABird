"""Taking everything to another computer: one zip with the data, without your photo folder.

Photos are recognised on the other computer by their contents, so the folder may have
another name or be somewhere else there.
"""
import base64
import csv
import io
import json
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from . import legacy, looks, online
from .db import connect
from .exports import PHOTO, ImportFailed, is_day
from .formats import PICTURES, RAW
from .images import frame_box
from .language import tr
from .organise import claim
from .scan import add_file

DATA_FILE = "picabird.json"
OLD_DATA_FILE = "vogelfotos.json"
LINKS_FILE = "photos-and-birds.csv"
VERSION = 1


def _encode(row: sqlite3.Row) -> dict:
    return {key: base64.b64encode(row[key]).decode() if isinstance(row[key], bytes) else row[key]
            for key in row.keys()}


def _blob(value: str | None) -> bytes | None:
    return base64.b64decode(value) if value else None


def build(db: sqlite3.Connection, data: Path):
    """Returns a temporary file with the zip."""
    def rows(query):
        return [_encode(row) for row in db.execute(query)]

    content = {
        "version": VERSION,
        "species": rows("SELECT s.key, s.name, s.family, s.notes, s.source, p.sha AS main_photo, s.main_online, s.main_frame "
                        "FROM species s LEFT JOIN photos p ON p.id = s.main_photo AND p.trashed IS NULL"),
        "sightings": rows("SELECT g.id, g.ext_id, s.key AS species, g.day, g.time, g.count, g.place, g.lat, g.lng, "
                          "g.notes, g.link FROM sightings g JOIN species s ON s.id = g.species_id"),
        "online": rows("SELECT id, sighting_id, link, hash, look, heart, removed FROM online_photos"),
        "photos": rows("SELECT p.sha, p.size, p.taken, p.day, p.width, p.height, p.hash, p.look, s.key AS species, "
                       "p.sighting_id, p.online_id, p.status, p.good, p.heart, p.notes, p.approved FROM photos p "
                       "LEFT JOIN species s ON s.id = p.species_id "
                       "WHERE p.trashed IS NULL AND (p.status != 'new' OR p.good OR p.heart OR p.notes != '')"),
        "colours": list(looks.load(db)["saved"].values()),
    }
    output = tempfile.TemporaryFile()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(DATA_FILE, json.dumps(content, ensure_ascii=False))
        archive.writestr(LINKS_FILE, _links(db))
        for path in sorted((data / "export").iterdir()):
            archive.write(path, f"export/{path.name}")
        for path in sorted(legacy.inside(data, "own-photos").iterdir()):
            if path.name.lower().endswith(PICTURES + RAW):
                archive.write(path, f"own-photos/{path.name}", zipfile.ZIP_STORED)
        for path in sorted(online.folder(data).glob("*.jpg")):
            archive.write(path, f"{online.FOLDER}/{path.name}", zipfile.ZIP_STORED)
    output.seek(0)
    return output


def _links(db: sqlite3.Connection) -> str:
    """Readable list for Excel: which photo belongs to which bird."""
    text = io.StringIO()
    writer = csv.writer(text, delimiter=";", lineterminator="\r\n")
    writer.writerow([tr("file"), tr("bird"), tr("scientific name"), tr("date"), tr("time"), tr("place"),
                     tr("good photo"), tr("notes")])
    for row in db.execute(
            "SELECT p.path, s.name, s.key, p.taken, g.place, p.good, p.notes FROM kept p "
            "JOIN species s ON s.id = p.species_id LEFT JOIN sightings g ON g.id = p.sighting_id "
            "ORDER BY s.name COLLATE NOCASE, p.taken"):
        taken = row["taken"] or ""
        writer.writerow([Path(row["path"]).name, row["name"], row["key"], taken[:10], taken[11:19],
                         row["place"] or "", tr("yes") if row["good"] else tr("no"), row["notes"]])
    return "\ufeff" + text.getvalue()


def load(db: sqlite3.Connection, data: Path, stream) -> int:
    """Adds the zip to this database. If they differ the zip wins; nothing is deleted."""
    try:
        with zipfile.ZipFile(stream) as archive:
            content = json.loads(archive.read(DATA_FILE if DATA_FILE in archive.namelist() else OLD_DATA_FILE))
            if content["version"] != VERSION:
                raise ImportFailed(tr("This file is from another version. "
                                      "Use the same version on both computers."))
            _backup(db, data)
            db.execute("DELETE FROM history")  # the zip now determines how everything is
            species = _load_species(db, content["species"])
            sightings = _load_sightings(db, content["sightings"], species)
            _load_online(db, content["online"], sightings)
            _load_photos(db, content["photos"], species, sightings)
            _load_main(db, content["species"])
            _load_colours(db, content.get("colours", []))
            db.commit()
            _load_files(db, data, archive)
            return sum(1 for photo in content["photos"] if photo["species"])
    except (zipfile.BadZipFile, KeyError, TypeError, ValueError, AttributeError,
            sqlite3.IntegrityError, sqlite3.ProgrammingError, sqlite3.InterfaceError) as error:
        raise ImportFailed(tr("This is not a usable download from PicABird.")) from error


def _backup(db: sqlite3.Connection, data: Path) -> None:
    folder = data / "backup"
    folder.mkdir(exist_ok=True)
    target = sqlite3.connect(folder / "before-loading.sqlite")
    # A connection of its own: this way only what is already saved counts.
    source = connect(data)
    source.backup(target)
    source.close()
    target.close()


def _load_species(db, rows) -> dict[str, int]:
    for row in rows:
        db.execute("INSERT INTO species (key, name, family, notes, source) "
                   "VALUES (:key, :name, :family, :notes, :source) "
                   "ON CONFLICT(key) DO UPDATE SET name=excluded.name, family=excluded.family, "
                   "notes=CASE excluded.notes WHEN '' THEN notes ELSE excluded.notes END", row)
    return {row["key"]: row["id"] for row in db.execute("SELECT id, key FROM species")}


def _load_sightings(db, rows, species) -> dict[int, int]:
    """From the number in the zip to the number here."""
    numbers = {}
    for row in rows:
        if not is_day(row["day"]):
            continue
        row = {**row, "species_id": species[row["species"]],
               "link": row["link"] if row["link"].startswith("https://") else ""}
        if row["ext_id"] is not None:
            found = db.execute("SELECT id FROM sightings WHERE ext_id = :ext_id", row).fetchone()
        else:
            found = db.execute("SELECT id FROM sightings WHERE ext_id IS NULL AND species_id = :species_id "
                               "AND day = :day AND time = :time AND place = :place AND count = :count", row).fetchone()
        if found:
            db.execute("UPDATE sightings SET species_id=:species_id, day=:day, time=:time, count=:count, place=:place, "
                       "lat=:lat, lng=:lng, notes=:notes, link=:link WHERE id=:here", {**row, "here": found["id"]})
            numbers[row["id"]] = found["id"]
        else:
            numbers[row["id"]] = db.execute(
                "INSERT INTO sightings (ext_id, species_id, day, time, count, place, lat, lng, notes, link) VALUES "
                "(:ext_id, :species_id, :day, :time, :count, :place, :lat, :lng, :notes, :link)", row).lastrowid
    return numbers


def _load_online(db, rows, sightings) -> None:
    for row in rows:
        if row["sighting_id"] in sightings and PHOTO.fullmatch(row["link"].rstrip("/")):
            db.execute("INSERT INTO online_photos (id, sighting_id, link, hash, look, heart, removed) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?) "
                       "ON CONFLICT(id) DO UPDATE SET sighting_id=excluded.sighting_id, "
                       "hash=COALESCE(hash, excluded.hash), look=COALESCE(look, excluded.look), heart=excluded.heart, "
                       "removed=MAX(removed, excluded.removed)",
                       [row["id"], sightings[row["sighting_id"]], row["link"], row["hash"], _blob(row["look"]),
                        row.get("heart", 0), row.get("removed", 0)])


def _load_photos(db, rows, species, sightings) -> None:
    online = {row["id"] for row in db.execute("SELECT id FROM online_photos")}
    trashed = {row["sha"] for row in db.execute("SELECT sha FROM photos WHERE trashed IS NOT NULL")}
    for row in rows:
        if row["sha"] in trashed:
            continue  # what you deleted here does not come back
        row = {"heart": 0, "approved": None, **row, "look": _blob(row["look"]),
               "species_id": species[row["species"]] if row["species"] else None,
               "sighting_id": sightings.get(row["sighting_id"]),
               "online_id": row["online_id"] if row["online_id"] in online else None}
        db.execute("UPDATE photos SET online_id = NULL WHERE online_id = :online_id AND sha != :sha", row)
        # Unknown photos wait without a file, until you read in the folder here.
        db.execute("INSERT INTO photos (sha, path, mtime, size, missing, taken, day, width, height, hash, look, "
                   "species_id, sighting_id, online_id, status, good, heart, notes, approved) VALUES (:sha, '', 0, :size, 1, "
                   ":taken, :day, :width, :height, :hash, :look, :species_id, :sighting_id, :online_id, :status, :good, "
                   ":heart, :notes, :approved) ON CONFLICT(sha) DO UPDATE SET "
                   "species_id=excluded.species_id, sighting_id=excluded.sighting_id, "
                   "online_id=excluded.online_id, status=excluded.status, good=excluded.good, "
                   "heart=excluded.heart, approved=COALESCE(excluded.approved, approved), "
                   "notes=CASE excluded.notes WHEN '' THEN notes ELSE excluded.notes END", row)


def _load_main(db, rows) -> None:
    """The main photos you chose; where the zip has none, the one from here stays."""
    for row in rows:
        photo = db.execute("SELECT id FROM photos WHERE sha = ?", [row.get("main_photo")]).fetchone()
        online = db.execute("SELECT id FROM online_photos WHERE id = ?", [row.get("main_online")]).fetchone()
        if photo or online:
            db.execute("UPDATE species SET main_photo = ?, main_online = ?, main_frame = ? WHERE key = ?",
                       [photo and photo["id"], online and online["id"],
                        row["main_frame"] if frame_box(row.get("main_frame")) else None, row["key"]])


def _load_colours(db, rows) -> None:
    """Your own colour sets are added; what you chose here stays chosen."""
    current = looks.load(db)
    for row in looks.clean_saved({f"own-{number}": row for number, row in enumerate(rows)}).values():
        looks.keep(current, row["name"], {mode: row[mode] for mode in looks.MODES})
    looks.save(db, current)


def _load_files(db, data: Path, archive: zipfile.ZipFile) -> None:
    for entry in archive.infolist():
        folder, _, name = entry.filename.partition("/")
        # Only a bare file name, so a zip never writes outside our folder.
        if entry.is_dir() or not name or name != Path(name).name or "\\" in name or ":" in name:
            continue
        if folder == "export":
            (data / "export" / name).write_bytes(archive.read(entry))
        elif folder in (online.FOLDER, legacy.OLD[online.FOLDER]) and Path(name).stem.isdigit() and Path(name).suffix == ".jpg":
            if not (online.folder(data) / name).exists():
                try:
                    online.store(db, data, int(Path(name).stem), archive.read(entry))
                except OSError:  # not a readable photo
                    continue
        elif folder in ("own-photos", legacy.OLD["own-photos"]) and name.lower().endswith(PICTURES + RAW):
            path = claim(legacy.inside(data, "own-photos"), Path(name).stem, Path(name).suffix)
            path.write_bytes(archive.read(entry))
            try:
                photo_id, _ = add_file(db, data, path)
            except OSError:  # not a readable photo
                path.unlink()
                continue
            db.commit()
            kept = db.execute("SELECT path FROM photos WHERE id = ?", [photo_id]).fetchone()["path"]
            if kept != str(path):
                path.unlink()  # this photo was already here
