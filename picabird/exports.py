"""Reads the CSV and KML export of waarnemingen.be, waarneming.nl or observation.org.

They share the same numbers. The columns have the same names everywhere, but their contents follow the site's language.
"""
import csv
import io
import re
import sqlite3
import xml.etree.ElementTree as ET
from datetime import date

from .language import tr
from .names import dutch, in_dutch

REQUIRED = {"id", "date", "time", "species name", "scientific name", "family", "species type",
            "species group", "number", "location", "lat", "lng", "notes", "link"}
PHOTO = re.compile(r"https://(?:waarnemingen\.be|waarneming\.nl|observation\.org)/photos/(\d+)")
# "Birds" in the languages of the site.
BIRDS = {"vogels", "birds", "vögel", "oiseaux", "aves", "uccelli"}
OBSERVATION = re.compile(r"/observation/(\d+)")


class ImportFailed(Exception):
    pass


def species_key(scientific: str, kind: str) -> str:
    """Subspecies count with their species; a hybrid is separate."""
    # "hybride", "hybrid", "híbrido", "ibrido"
    hybrid = " x " in scientific or re.search("[iíy]br[iy]d", kind.lower())
    return scientific if hybrid else " ".join(scientific.split()[:2])


def is_day(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def import_csv(db: sqlite3.Connection, raw: bytes) -> int:
    """Adds and updates. What you entered yourself and older rows stay."""
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ImportFailed(tr("This does not look like a CSV export of sightings. Missing columns: {columns}.",
                                  columns=", ".join(sorted(missing)[:3])))
        rows = [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]
    except (UnicodeDecodeError, csv.Error) as error:
        raise ImportFailed(tr("This CSV file cannot be read.")) from error

    birds = [r for r in rows if r["species group"].lower() in BIRDS and r["scientific name"]
             and r["id"].isdigit() and is_day(r["date"])]
    if not birds:
        groups = sorted({r["species group"] for r in rows if r["species group"]})[:5]
        raise ImportFailed(tr("There are no bird sightings in this file.")
                           + (" " + tr("Found instead: {groups}.", groups=", ".join(groups)) if groups else ""))

    # The real species first, so that their name wins over that of a subspecies.
    ids: dict[str, int] = {}
    translate = in_dutch(db)
    for row in sorted(birds, key=lambda r: len(r["scientific name"].split()) > 2):
        key = species_key(row["scientific name"], row["species type"])
        if key in ids:
            continue
        name = re.sub(r" ssp\.? .*$", "", row["species name"]) or key
        if translate and row["species group"].lower() != "vogels":
            name = dutch(key) or name  # the export is in another language than your list
        db.execute("INSERT INTO species (key, name, family, source) VALUES (?, ?, ?, 'export') "
                   "ON CONFLICT(key) DO NOTHING", [key, name, row["family"]])
        ids[key] = db.execute("SELECT id FROM species WHERE key = ?", [key]).fetchone()["id"]

    for row in birds:
        def number(column):
            try:
                return float(row[column])
            except ValueError:
                return None
        link = row["link"] if row["link"].startswith("https://") else ""
        db.execute(
            "INSERT INTO sightings (ext_id, species_id, day, time, count, place, lat, lng, notes, link) "
            "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(ext_id) DO UPDATE SET species_id=excluded.species_id, "
            "day=excluded.day, time=excluded.time, count=excluded.count, place=excluded.place, "
            "lat=excluded.lat, lng=excluded.lng, notes=excluded.notes, link=excluded.link",
            [int(row["id"]), ids[species_key(row["scientific name"], row["species type"])], row["date"],
             row["time"][:5], int(row["number"]) if row["number"].isdigit() else 0, row["location"],
             number("lat"), number("lng"), row["notes"], link])
    return len(birds)


def import_kml(db: sqlite3.Connection, raw: bytes) -> int:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as error:
        raise ImportFailed(tr("This is not a valid KML file.")) from error
    if root.tag.rsplit("}")[-1] != "kml":
        raise ImportFailed(tr("This is not a valid KML file."))
    known = {r["ext_id"]: r["id"] for r in db.execute("SELECT id, ext_id FROM sightings WHERE ext_id IS NOT NULL")}
    total = 0
    for mark in root.iter():
        if mark.tag.rsplit("}")[-1] != "Placemark":
            continue
        text = next((e.text or "" for e in mark.iter() if e.tag.rsplit("}")[-1] == "description"), "")
        found = OBSERVATION.search(text)
        sighting = known.get(int(found[1])) if found else None
        if sighting is None:
            continue
        for match in PHOTO.finditer(text):
            db.execute("INSERT INTO online_photos (id, sighting_id, link) VALUES (?, ?, ?) "
                       "ON CONFLICT(id) DO UPDATE SET sighting_id=excluded.sighting_id",
                       [int(match[1]), sighting, match[0] + "/"])
            total += 1
    return total
