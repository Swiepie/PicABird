"""Albums: the photos you kept of every finished trip. They stay in the folder of the trip."""
import os
import sqlite3
from pathlib import Path

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .. import formats, trips
from ..language import tr
from ..web import checked_numbers, data_folder, go_back, one, plural
from .trip import _move, _natural, _reader

bp = Blueprint("album", __name__, url_prefix="/albums")


def _album(trip_id: int) -> sqlite3.Row:
    trip = one("trips", trip_id)
    return trip if trip["finished"] else abort(404)


def _summary(trip: sqlite3.Row, photos: list[sqlite3.Row]) -> dict:
    """`photos`: from trips.in_albums()."""
    days = [photo["day"] for photo in photos if photo["day"]]
    cover = next((photo for photo in photos if photo["heart"]), photos[0] if photos else None)
    return {"id": trip["id"], "title": trips.title(trip), "count": len(photos), "cover": cover and cover["id"],
            "first": min(days, default=None), "last": max(days, default=None), "here": os.path.isdir(trip["path"])}


@bp.get("")
def index():
    photos: dict[int, list] = {}
    for photo in trips.in_albums(g.db):
        photos.setdefault(photo["trip_id"], []).append(photo)
    albums = [_summary(trip, photos.get(trip["id"], []))
              for trip in g.db.execute("SELECT * FROM trips WHERE finished ORDER BY id DESC").fetchall()]
    albums.sort(key=lambda album: album["last"] or "", reverse=True)
    return render_template("albums.html", albums=albums)


@bp.get("/<int:trip_id>")
def detail(trip_id):
    trip, raws = _album(trip_id), {}
    if os.path.isdir(trip["path"]):  # without the folder you still see the small photos
        raws = trips.refresh(g.db, data_folder(), trip).raws
        _reader().start(trip)
    photos = trips.in_albums(g.db, f"t.id = {trip_id}")
    photos.sort(key=lambda photo: (photo["taken"] or "9999", _natural(photo["name"])))
    # The kinds of files of each photo; on a right-click you see the first one.
    kinds = {photo["id"]: [formats.kind(name) for _, name in raws.get((photo["place"], photo["name"]), [])]
             + [formats.kind(photo["name"])] for photo in photos}
    return render_template("album.html", album=_summary(trip, photos), trip=trip, photos=photos, kinds=kinds)


@bp.post("/<int:trip_id>")
def rename(trip_id):
    trip = _album(trip_id)
    name = request.form.get("name", "").strip()
    # The name of the folder itself needs no name of its own.
    g.db.execute("UPDATE trips SET name = ? WHERE id = ?", ["" if name == Path(trip["path"]).name else name, trip_id])
    g.db.commit()
    flash(tr("Saved."))
    return redirect(url_for("album.detail", trip_id=trip_id))


@bp.post("/<int:trip_id>/take-out")
def take_out(trip_id):
    """Out of the album: as if you had rejected these photos in the trip."""
    trip, numbers = _album(trip_id), checked_numbers("trip")
    if numbers:
        _move(trip, dict.fromkeys(numbers, "drop"), lambda count: tr("{photos} taken out of the album.", photos=plural(count)))
    else:
        flash(tr("Tick at least one photo."), "error")
    return go_back(url_for("album.detail", trip_id=trip_id))


@bp.post("/<int:trip_id>/reopen")
def reopen(trip_id):
    _album(trip_id)
    g.db.execute("UPDATE trips SET finished = 0 WHERE id = ?", [trip_id])
    g.db.commit()
    return redirect(url_for("trip.detail", trip_id=trip_id))
