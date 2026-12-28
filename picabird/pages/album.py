"""Albums: the photos you kept of every finished trip. They stay in the folder of the trip."""
import os
import sqlite3
from pathlib import Path

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .. import formats, trips
from ..language import tr, trn
from ..web import checked_numbers, data_folder, go_back, job, one, plural
from .data import reader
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
    return render_template("album.html", album=_summary(trip, photos), trip=trip, photos=photos, kinds=kinds,
                           new=len(trips.without_review(g.db, trip)), busy=job().state["running"] and job().state["title"] == tr("Photos to Review"))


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


@bp.post("/<int:trip_id>/review")
def to_review(trip_id):
    """The photos of the album to Review. They also stay in the album: no file moves."""
    trip, work_on, data = _album(trip_id), job(), data_folder()
    back = redirect(url_for("album.detail", trip_id=trip_id))
    if not os.path.isdir(trip["path"]):
        flash(tr("The folder of this trip is not available now."), "error")
        return back
    trips.refresh(g.db, data, trip)
    count = len(trips.without_review(g.db, trip))
    if not count:
        flash(tr("All photos of this album went to Review already."))
        return back
    result = {}

    def read(db, progress):
        result.update(trips.to_review(db, data, trip, progress))
        return result

    def found(db, _):
        waiting = sum(db.execute("SELECT status = 'new' FROM photos WHERE id = ?", [number]).fetchone()[0] for number in result["ids"])
        known, failed = len(result["ids"]) - waiting, result["failed"]
        work_on.news = " ".join(filter(None, [
            waiting and trn(waiting, "{count} photo is now in Review.", "{count} photos are now in Review."),
            known and trn(known, "{count} photo already has a bird or was skipped.", "{count} photos already have a bird or were skipped."),
            failed and tr("{count} not readable: {problems}.", count=len(failed), problems="; ".join(failed[:3]))]))
    if work_on.start(tr("Photos to Review"), reader(data, [], found, read=read)):
        work_on.news = work_on.news or ""  # every page now waits for the notice
        flash(trn(count, "{count} photo is going to Review.", "{count} photos are going to Review."))
    else:
        flash(tr("A task is already running."), "error")
    return back


@bp.post("/<int:trip_id>/reopen")
def reopen(trip_id):
    _album(trip_id)
    g.db.execute("UPDATE trips SET finished = 0 WHERE id = ?", [trip_id])
    g.db.commit()
    return redirect(url_for("trip.detail", trip_id=trip_id))
