"""Choosing where photos were taken: one, or several at once. The window for it is frontend/ts/pages/choose-place.ts."""
from pathlib import Path

from flask import Blueprint, abort, flash, g, get_flashed_messages, jsonify, request, session

from .. import expected, places, trips
from ..language import tr
from ..web import one, plural, update_place_files

bp = Blueprint("location", __name__, url_prefix="/choose-place")

LOOK_IN = 50  # photos of a trip: more files would take long to read


def _chosen() -> tuple[list[int], list[int]]:
    """From "p12,t7": the photos on your computer and those in a trip. Photos that are only online have no place of their own."""
    keys = dict.fromkeys(key for key in request.form.get("keys", "").split(",") if key)
    if not all(key[0] in "pot" and key[1:].isdigit() for key in keys):
        abort(400)
    photos, in_trips = ([int(key[1:]) for key in keys if key[0] == kind] for kind in "pt")
    for table, numbers in (("photos", photos), ("trip_photos", in_trips)):
        for number in numbers:
            one(table, number)
    return photos, in_trips


def _known() -> list[dict]:
    """The places you have been, the last one first."""
    return [{key: row[key] for key in ("name", "lat", "lng")} for row in g.db.execute(
        "SELECT name, lat, lng, MAX(day) AS last FROM ("  # the point is that of the last day too
        "SELECT place AS name, lat, lng, day FROM sightings UNION ALL SELECT location, lat, lng, day FROM photos "
        "UNION ALL SELECT location, lat, lng, day FROM trip_photos) "
        "WHERE name != '' AND lat IS NOT NULL AND lng IS NOT NULL GROUP BY name ORDER BY last DESC, name")]


@bp.post("/now")
def now():
    """What the window shows first: where these photos are now, and otherwise where you were around that day."""
    photos, in_trips = _chosen()
    found, rows = [], []
    for number in photos:
        row = g.db.execute("SELECT p.id, p.day, p.lat, p.lng, p.location, g.place, g.lat AS there_lat, g.lng AS there_lng FROM photos p "
                           "LEFT JOIN sightings g ON g.id = p.sighting_id WHERE p.id = ?", [number]).fetchone()
        rows.append(row)
        if row["location"] is None and row["there_lat"] is not None and row["there_lng"] is not None:
            found.append((row["place"], row["there_lat"], row["there_lng"]))
        elif row["lat"] is not None:
            found.append((row["location"] or "", row["lat"], row["lng"]))
    roots: dict[int, Path] = {}
    for index, number in enumerate(in_trips):
        row = one("trip_photos", number)
        rows.append(row)
        if row["location"] is None and index >= LOOK_IN:
            continue
        root = roots.get(row["trip_id"]) or roots.setdefault(row["trip_id"], Path(one("trips", row["trip_id"])["path"]))
        point = places.point_in_trip(g.db, row, trips.full(root, row["place"], row["name"]))
        if point:
            found.append((row["location"] or "", *point))
    near = None if found else expected.place_of(g.db, rows)
    return jsonify(count=len(rows), known=_known(), near=near, chosen=any(row["location"] is not None for row in rows),
                   # Only the same place if every photo has it.
                   same=len(found) == len(rows) and len(set(found)) == 1,
                   places=[{"name": name, "lat": lat, "lng": lng} for name, lat, lng in dict.fromkeys(found)])


@bp.post("")
def save():
    """`lat`, `lng` and possibly `name`; or `forget`: then the place in the file or of the sighting counts again."""
    photos, in_trips = _chosen()
    count = len(photos) + len(in_trips)
    if not count:
        return jsonify(problem=tr("That only works with photos that are on your computer."))
    if "forget" in request.form:
        place, text = None, tr("The location you chose for {photos} is gone.", photos=plural(count))
    else:
        lat, lng = (request.form.get(key, type=float) for key in ("lat", "lng"))
        if not places.is_point(lat, lng):
            abort(400)
        name = " ".join(request.form.get("name", "").split())
        place = name, round(lat, 6), round(lng, 6)
        text = (tr("{photos} now at {place}.", photos=plural(count), place=name) if name
                else tr("Location of {photos} changed.", photos=plural(count)))
    changed = places.choose(g.db, photos, in_trips, place, text)
    # Undo always takes back the last choice, so only that one is offered.
    session["_flashes"] = [flashed for flashed in session.get("_flashes", []) if flashed[0] != "undo"]
    flash(text, "undo")
    update_place_files(*changed)
    return jsonify(problem="", messages=get_flashed_messages(with_categories=True))
