"""Trips: sorting the photos of a chosen folder. Separate from your bird database."""
import os
import re
import sqlite3
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from .. import desktop, formats, history, similar, spot, trips
from ..images import for_screen, resized
from ..language import tr, trn
from ..web import checked_numbers, data_folder, go_back, one, plural, show_file

bp = Blueprint("trip", __name__, url_prefix="/trips")

PER_PAGE = 8
NAMES = {"open": "To choose", "keep": "Keep", "drop": "Reject"}


def _reader() -> trips.Reader:
    return current_app.config["TRIPS"]


def _natural(name: str) -> list:
    """Photo 10 comes after photo 9."""
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name.lower())]


@bp.get("")
def index():
    rows = g.db.execute("SELECT t.*, (SELECT COUNT(*) FROM trip_photos p WHERE p.trip_id = t.id AND p.place = 'open') "
                        "AS left FROM trips t WHERE NOT t.finished ORDER BY t.id DESC").fetchall()
    return render_template("trips.html", trips=[{**row, "name": trips.title(row),
                                                 "here": os.path.isdir(row["path"])} for row in rows],
                           picker=desktop.has_window())


@bp.post("")
def add():
    path = request.form.get("path", "").strip().strip('"')
    if "pick" in request.form:
        try:
            path = desktop.choose_folder()
        except Exception:
            flash(tr("The dialog did not open. Paste the path of your folder in the field."), "error")
    if not path:
        return redirect(url_for("trip.index"))
    folder = Path(path).expanduser()
    problem = _refuse(folder)
    if problem:
        flash(problem, "error")
        return redirect(url_for("trip.index"))
    folder = folder.resolve()
    g.db.execute("INSERT OR IGNORE INTO trips (path) VALUES (?)", [str(folder)])
    g.db.commit()
    trip = g.db.execute("SELECT id FROM trips WHERE path = ?", [str(folder)]).fetchone()
    return redirect(url_for("trip.detail", trip_id=trip["id"]))


def _refuse(folder: Path) -> str:
    if not folder.is_absolute() or not folder.is_dir():
        return tr("The folder “{folder}” does not exist.", folder=folder)
    folder = folder.resolve()
    library = [Path(row["path"]).resolve() for row in g.db.execute("SELECT path FROM folders")]
    data = data_folder().resolve()
    if any(root.is_relative_to(folder) for root in library):
        return tr("This folder already contains your birds. Choose the folder of one trip.")
    if folder.is_relative_to(data) or data.is_relative_to(folder):
        return tr("The app keeps its data in this folder. Choose the folder of one trip.")
    if folder.name.lower() in trips.NAMES:
        return tr("Choose the folder that contains “{folder}”.", folder=folder.name)
    return ""


@bp.post("/<int:trip_id>/remove")
def forget(trip_id):
    """Off the list. The photos stay where they are."""
    one("trips", trip_id)
    numbers = [row["id"] for row in g.db.execute("SELECT id FROM trip_photos WHERE trip_id = ?", [trip_id])]
    g.db.execute("DELETE FROM trips WHERE id = ?", [trip_id])
    g.db.commit()
    for number in numbers:
        trips.thumb(data_folder(), number).unlink(missing_ok=True)
    return redirect(url_for("trip.index"))


@bp.post("/<int:trip_id>/finish")
def finish(trip_id):
    """From now on it is an album. No file moves, so you can always open the trip again."""
    trip = one("trips", trip_id)
    if os.path.isdir(trip["path"]):  # without the folder, a refresh would forget every photo
        trips.refresh(g.db, data_folder(), trip)
    counts = dict(g.db.execute("SELECT place, COUNT(*) FROM trip_photos WHERE trip_id = ? GROUP BY place", [trip_id]).fetchall())
    if not counts.get("keep"):
        flash(tr("Keep at least one photo first."), "error")
        return redirect(url_for("trip.detail", trip_id=trip_id))
    g.db.execute("UPDATE trips SET finished = 1 WHERE id = ?", [trip_id])
    g.db.commit()
    left = counts.get("open", 0)
    flash(tr("Trip finished.") + (" " + trn(left, "{count} photo you did not choose is not in the album.",
                                            "{count} photos you did not choose are not in the album.") if left else ""))
    return redirect(url_for("album.detail", trip_id=trip_id))


@bp.get("/<int:trip_id>")
def detail(trip_id):
    trip = one("trips", trip_id)
    if trip["finished"]:
        return redirect(url_for("album.detail", trip_id=trip_id))
    if not os.path.isdir(trip["path"]):
        flash(tr("The folder {folder} is not available now. Is the card or disk in your computer?", folder=trip["path"]), "error")
        return redirect(url_for("trip.index"))
    now = trips.refresh(g.db, data_folder(), trip)
    _reader().start(trip)
    view = request.args.get("folder", "open")
    if view not in NAMES and view not in ("doubles", "all"):
        abort(404)
    rows = g.db.execute("SELECT * FROM trip_photos WHERE trip_id = ?", [trip_id]).fetchall()
    counts = {place: sum(row["place"] == place for row in rows) for place in NAMES}
    shown = sorted((row for row in rows if view in (row["place"], "all")), key=lambda row: _natural(row["name"]))
    groups, pages, page = [], 1, 1
    if view == "doubles":
        dated = [row for row in rows if row["place"] == "open" and row["hash"]]
        dated.sort(key=lambda row: (row["day"] or "", row["taken"] or "", _natural(row["name"])))
        groups = [group for group in similar.cluster(dated) if len(group) > 1]
        groups.sort(key=lambda group: group[0]["taken"] or "")
        pages = max(1, -(-len(groups) // PER_PAGE))
        page = min(max(request.args.get("p", 1, type=int), 1), pages)
    raws = {row["id"]: [formats.kind(name) for _, name in now.raws.get((row["place"], row["name"]), [])] for row in rows}
    return render_template("trip.html", trip=trip, name=trips.title(trip), view=view, names=NAMES, counts=counts,
                           photos=shown, groups=groups[(page - 1) * PER_PAGE:page * PER_PAGE], total=len(groups),
                           pages=pages, page=page, raws=raws, unclear=now.unclear, kind=formats.kind, reading=_reading(trip_id),
                           sharpest=spot.known_sharpest)


def _reading(trip_id: int) -> dict:
    row = g.db.execute("SELECT COUNT(*) AS total, COUNT(hash) AS done FROM trip_photos WHERE trip_id = ?",
                       [trip_id]).fetchone()
    return {**row, "running": _reader().running(trip_id)}


@bp.get("/<int:trip_id>/state")
def reading(trip_id):
    one("trips", trip_id)
    return jsonify(_reading(trip_id))


def _move(trip: sqlite3.Row, wanted: dict[int, str], text) -> None:
    if not os.path.isdir(trip["path"]):
        flash(tr("The folder of this trip is not available now."), "error")
        return
    count, problems = trips.move(g.db, data_folder(), trip, wanted, text)
    if count:
        flash(text(count), "undo")
    if problems:
        flash(tr("{photos} not moved: {problems}.", photos=plural(len(problems)), problems="; ".join(problems[:3])), "error")


@bp.post("/<int:trip_id>")
def choose(trip_id):
    """The chosen photos to one of the folders, or back (`to`: keep, drop or open)."""
    trip, to = one("trips", trip_id), request.form.get("to")
    if to not in NAMES:
        abort(400)
    numbers = checked_numbers("photo")
    if numbers:
        def text(count):
            if to == "open":
                return tr("{photos} put back.", photos=plural(count))
            return tr("{photos} moved to “{folder}”.", photos=plural(count), folder=trips.folder(Path(trip["path"]), to).name)
        if request.accept_mimetypes.best == "application/json":
            return _move_one(trip, numbers[0], to, text)
        _move(trip, dict.fromkeys(numbers, to), text)
    else:
        flash(tr("Choose at least one photo."), "error")
    return go_back(url_for("trip.detail", trip_id=trip_id))


@bp.post("/<int:trip_id>/reset")
def reset(trip_id):
    """Every photo you kept or rejected back to where you still have to choose."""
    trip, wanted = one("trips", trip_id), {}
    if os.path.isdir(trip["path"]):  # without the folder, a refresh would forget every photo
        trips.refresh(g.db, data_folder(), trip)
        wanted = {row["id"]: "open" for row in g.db.execute(
            "SELECT id FROM trip_photos WHERE trip_id = ? AND place != 'open' ORDER BY id", [trip_id])}
    _move(trip, wanted, lambda count: tr("{photos} put back.", photos=plural(count)))
    return redirect(url_for("trip.detail", trip_id=trip_id))


def _move_one(trip: sqlite3.Row, number: int, to: str, text):
    """One photo, from the large view. That shows by itself what went wrong."""
    if not os.path.isdir(trip["path"]):
        return jsonify(problem=tr("The folder of this trip is not available now."))
    _, problems = trips.move(g.db, data_folder(), trip, {number: to}, text)
    row = g.db.execute("SELECT place FROM trip_photos WHERE id = ? AND trip_id = ?", [number, trip["id"]]).fetchone()
    if problems:
        return jsonify(problem=tr("Not moved: {problem}.", problem=problems[0]))
    return jsonify(problem="" if row else tr("This photo is no longer there."))


@bp.post("/<int:trip_id>/back")
def step_back(trip_id):
    """Undoes the last choice in the large view."""
    one("trips", trip_id)
    last = history.last_trip(g.db, trip_id)
    if not last:
        return jsonify(problem=tr("There is nothing to undo."))
    problems = trips.undo(g.db, last[1])
    return jsonify(problem=tr("Not put back: {problem}.", problem=problems[0]) if problems else "")


@bp.post("/<int:trip_id>/from-group")
def choose_from(trip_id):
    """From nearly identical photos: you keep `photo`, and not the rest of `all`."""
    trip = one("trips", trip_id)
    group, kept = checked_numbers("all"), set(checked_numbers("photo"))
    if "everything" in request.form:
        kept = set(group)
    if kept & set(group):
        _move(trip, {number: "keep" if number in kept else "drop" for number in group},
              lambda count: tr("{kept} kept, {rest} rejected.", kept=len(kept), rest=len(group) - len(kept)))
    else:
        flash(tr("Choose at least one photo to keep."), "error")
    return go_back(url_for("trip.detail", trip_id=trip_id, map="doubles"))


def _photo(number: int) -> tuple[sqlite3.Row, Path]:
    photo = one("trip_photos", number)
    return photo, trips.full(Path(one("trips", photo["trip_id"])["path"]), photo["place"], photo["name"])


@bp.post("/sharpest")
def sharpest():
    scores = {}
    for number in checked_numbers("photo"):
        photo = one("trip_photos", number)
        scores[number] = trips.measured(g.db, Path(one("trips", photo["trip_id"])["path"]), photo)
    g.db.commit()
    return jsonify(photo=spot.sharpest(scores))


@bp.get("/image/<int:number>")
def image(number):
    photo, path = _photo(number)
    try:
        if "large" in request.args:
            content, mimetype = for_screen(path)
            return send_file(content, mimetype=mimetype, max_age=600)
        if "medium" in request.args:
            return send_file(resized(path, 1400), mimetype="image/jpeg", max_age=3600)
        small = trips.thumb(data_folder(), number)
        if not small.is_file():
            trips.look_at(g.db, data_folder(), photo, path)
        return send_file(small, max_age=3600)
    except (OSError, SyntaxError):  # just moved, or not a real photo
        abort(404)


@bp.post("/image/<int:number>/show")
def reveal(number):
    """In Finder or Explorer: the RAW file, or the photo itself if there is none."""
    photo, path = _photo(number)
    root = Path(one("trips", photo["trip_id"])["path"])
    raw = trips.contents(root).raws.get((photo["place"], photo["name"]))
    return show_file(trips.full(root, *raw[0]) if raw else path)
