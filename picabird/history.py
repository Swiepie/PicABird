"""Undo: how the photos were just before every choice."""
import json
import sqlite3

KEEP = 100
FIELDS = ("species_id", "sighting_id", "online_id", "status", "good", "settled", "approved")
PLACE = ("location", "lat", "lng")


def remember(db: sqlite3.Connection, ids: list[int], text: str, added: int | None = None,
             moves: dict | None = None, in_trips: list[int] = (), places: bool = False) -> None:
    """Call this before the change. `added`: a species that was added especially for this.

    `moves`: the moved files of a trip. `places`: where the photos were taken changes, also of photos `in_trips`.
    """
    fields = (*FIELDS, *PLACE, "place_sha") if places else FIELDS
    before = [dict(db.execute(f"SELECT id, {', '.join(fields)} FROM photos WHERE id = ?", [i]).fetchone()) for i in ids]
    before += [dict(db.execute(f"SELECT id AS trip_photo, {', '.join(PLACE)} FROM trip_photos WHERE id = ?", [i]).fetchone())
               for i in in_trips]
    db.execute("INSERT INTO history (text, photos, species_id, moves) VALUES (?, ?, ?, ?)",
               [text, json.dumps(before), added, json.dumps(moves) if moves else None])
    db.execute("DELETE FROM history WHERE id <= (SELECT MAX(id) FROM history) - ?", [KEEP])


def forget(db: sqlite3.Connection, field: str, number: int) -> None:
    """A deleted species or sighting: a new one can get the same number."""
    for row in db.execute("SELECT id, photos FROM history").fetchall():
        photos = json.loads(row["photos"])
        for photo in photos:
            if photo.get(field) == number:
                photo[field] = None
        db.execute("UPDATE history SET photos = ? WHERE id = ?", [json.dumps(photos), row["id"]])
    if field == "species_id":
        db.execute("UPDATE history SET species_id = NULL WHERE species_id = ?", [number])


def last_trip(db: sqlite3.Connection, trip: int | None = None) -> tuple[str, dict] | None:
    """Was the last choice for a trip? Then this takes it off the list and returns the moved files.

    `trip`: only if it was this trip.
    """
    last = db.execute("SELECT * FROM history ORDER BY id DESC LIMIT 1").fetchone()
    if not last or not last["moves"]:
        return None
    moves = json.loads(last["moves"])
    if trip not in (None, moves["trip"]):
        return None
    db.execute("DELETE FROM history WHERE id = ?", [last["id"]])
    return last["text"], moves


def undo(db: sqlite3.Connection) -> tuple[str, list[int], tuple[list[int], list[int]] | None] | None:
    """Reverses the last choice. Returns the text and the photos, or None if there is nothing.

    If it was about their place, the photos and those in trips where that changed come third, for place_files.update().
    """
    last = db.execute("SELECT * FROM history ORDER BY id DESC LIMIT 1").fetchone()
    if not last:
        return None
    # What is in the bin by now stays there.
    gone = {row["id"] for row in db.execute("SELECT id FROM photos WHERE trashed IS NOT NULL")}
    rows = json.loads(last["photos"])
    in_trips = [row for row in rows if "trip_photo" in row]
    db.executemany(f"UPDATE trip_photos SET {', '.join(f'{f} = :{f}' for f in PLACE)} WHERE id = :trip_photo", in_trips)
    photos = [{"settled": 0, "approved": None, **row} for row in rows if "id" in row and row["id"] not in gone]
    for photo in photos:
        # What has been deleted by now cannot come back.
        for field, table in (("species_id", "species"), ("sighting_id", "sightings"), ("online_id", "online_photos")):
            if not db.execute(f"SELECT 1 FROM {table} WHERE id = ?", [photo[field]]).fetchone():
                photo[field] = None
        if photo["species_id"] is None and photo["status"] not in ("skipped", "aside"):
            photo["status"] = "new"
        db.execute(f"UPDATE photos SET {', '.join(f'{f} = :{f}' for f in photo if f != 'id')} WHERE id = :id", photo)
    if last["species_id"]:
        db.execute("DELETE FROM species WHERE id = ?1 AND notes = '' "
                   "AND NOT EXISTS (SELECT 1 FROM photos WHERE species_id = ?1) "
                   "AND NOT EXISTS (SELECT 1 FROM sightings WHERE species_id = ?1)", [last["species_id"]])
    db.execute("DELETE FROM history WHERE id = ?", [last["id"]])
    ids = [photo["id"] for photo in photos]
    return last["text"], ids, (ids, [row["trip_photo"] for row in in_trips]) if any("location" in row for row in rows) else None
