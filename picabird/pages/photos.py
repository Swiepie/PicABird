"""Photos: comparing, changing the bird, choosing the best, and the images themselves."""
import io
import json
import os
import threading
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    g,
    get_flashed_messages,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from .. import camera, desktop, dragout, history, match, places, recognise, spot, trips
from ..images import for_screen, frame_box, framed, resized
from ..language import tr, trn
from ..online import folder, image_url
from ..web import (
    assign,
    checked_numbers,
    checked_photos,
    chosen_species,
    data_folder,
    go_back,
    short_date,
    one,
    plural,
    save_and_tidy,
    show_file,
    will_change,
)

bp = Blueprint("photos", __name__)

# On your computer, online, and in an album.
TABLES = {"p": "photos", "o": "online_photos", "t": "trip_photos"}

# With the text in it.
NOT_FOUND = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 200">'
             '<rect width="300" height="200" fill="#8a938e"/>'
             '<text x="150" y="105" text-anchor="middle" font-family="sans-serif" font-size="16" fill="#fff">'
             '{}</text></svg>')


def _item(row, caption: str, short: str) -> dict:
    """A photo that can be put next to the large one."""
    return {"small": url_for("photos.image", photo_id=row["id"]), "page": url_for("photos.detail", photo_id=row["id"]),
            "large": url_for("photos.image", photo_id=row["id"], large=1), "caption": caption, "short": short}


def _compare_with(photo, species) -> list[dict]:
    """Only photos of this one bird: first those on your computer, then your online photos."""
    items = []
    for near in match.closest(g.db, photo, species["id"]):
        row = near["photo"]
        when = tr("{time} apart", time=near["gap"]) if near["gap"] else short_date(row["taken"])
        items.append(_item(row, ", ".join([species["name"], *([tr("good photo")] if row["good"] else []), when]), when))
    for row in match.closest_online(g.db, photo, species["id"]):
        when = short_date(row["day"])
        items.append({"small": url_for("photos.online_image", online_id=row["id"]), "page": row["link"],
                      "large": url_for("photos.online_image", online_id=row["id"], large=1),
                      "caption": f"{species['name']}, {tr('online photo')}, {when}", "short": f"online, {when}"})
    return items


@bp.get("/photo/<int:photo_id>")
def detail(photo_id):
    photo = one("photos", photo_id)
    species = one("species", photo["species_id"]) if photo["species_id"] else None
    suggestions = [] if species else match.suggest(g.db, [photo, *match.series(g.db, photo)])
    # Without a bird you compare with one suggestion at a time, never with a mix.
    # From Review you only compare within the series.
    options = [s.species_id for s in suggestions if s.species_id and photo["status"] != "new"]
    chosen = request.args.get("bird", type=int)
    other = species or (one("species", chosen if chosen in options else options[0]) if options else None)
    return render_template(
        "photo.html", photo=photo, camera=camera.of(photo["path"]), place=places.label(photo),
        species=species, other=other, suggestions=suggestions,
        recognising=recognise.available(),
        items=_compare_with(photo, other) if other else [],
        series=[_item(row, tr("From the same series"), row["taken"][11:19]) for row in match.series(g.db, photo)],
        sighting=one("sightings", photo["sighting_id"]) if photo["sighting_id"] else None)


@bp.post("/photo/<int:photo_id>")
def edit(photo_id):
    photo = one("photos", photo_id)
    action = request.form.get("action")
    if action == "good":
        will_change([photo_id], tr("No longer a good photo.") if photo["good"] else tr("Added to the good photos."))
        g.db.execute("UPDATE photos SET good = 1 - good WHERE id = ?", [photo_id])
    elif action == "notes":
        # Saved while you type, so you stay on the page.
        g.db.execute("UPDATE photos SET notes = ? WHERE id = ?", [request.form.get("notes", "").strip(), photo_id])
        g.db.commit()
        return "", 204
    elif action == "reset":
        will_change([photo_id], tr("The photo is back in Review."))
        _reset(photo_id)
    else:
        species = chosen_species()
        if species:
            will_change([photo_id], tr("Photo added to {bird}.", bird=species["name"]))
            assign(photo, species["id"])
            if "review" in request.form:  # you came from Review, so you carry on there
                save_and_tidy([photo_id])
                if request.form["review"] == "sure":
                    return redirect(url_for("review.sure"))
                return redirect(url_for("review.index", photo=request.form.get("review", photo_id, type=int)))
    save_and_tidy([photo_id])
    return redirect(url_for("photos.detail", photo_id=photo_id))


@bp.get("/photo/<int:photo_id>/bird")
def which_bird(photo_id):
    """For that small window: the suggestions for one photo, and the box drawn before."""
    photo = one("photos", photo_id)
    suggestions = match.suggest(g.db, [photo], limit=8, new=3)
    return jsonify(area=json.loads(photo["area"]) if photo["area"] else None, seen=bool(photo["embedding"]),
                   look=url_for("add.look", photo_id=photo_id) if recognise.available() else None,
                   html=render_template("_suggestions.html", suggestions=suggestions))


@bp.post("/photo/<int:photo_id>/bird")
def change_bird(photo_id):
    """Another bird for one photo, from the small window on every page."""
    photo = one("photos", photo_id)
    species = chosen_species()
    if not species:
        # For a bird you do not have yet, the text comes with the typed name: then the window offers to add it.
        *_, (category, said) = get_flashed_messages(with_categories=True)
        return jsonify(problem=said[0], unknown=said[1]) if category == "unknown" else jsonify(problem=said)
    # Undo always takes back the last choice, so only that one is offered.
    session["_flashes"] = [flashed for flashed in session.get("_flashes", []) if flashed[0] != "undo"]
    will_change([photo_id], tr("Photo added to {bird}.", bird=species["name"]))
    assign(photo, species["id"])
    if "good" in request.form:
        g.db.execute("UPDATE photos SET good = 1 WHERE id = ?", [photo_id])
    save_and_tidy([photo_id])
    return jsonify(name=species["name"])


def _reset(photo_id: int) -> None:
    g.db.execute("UPDATE photos SET status='new', species_id=NULL, sighting_id=NULL, online_id=NULL, good=0 "
                 "WHERE id=?", [photo_id])


@bp.get("/hearts")
def hearts():
    photos = g.db.execute("SELECT p.*, s.name FROM kept p LEFT JOIN species s ON s.id = p.species_id "
                          "WHERE p.heart ORDER BY p.taken DESC, p.id DESC").fetchall()
    online = g.db.execute(
        "SELECT o.*, g.day, s.name, s.id AS species_id FROM only_online o JOIN sightings g ON g.id = o.sighting_id "
        "JOIN species s ON s.id = g.species_id WHERE o.heart ORDER BY g.day DESC").fetchall()
    return render_template("hearts.html", photos=photos, online=online, albums=trips.in_albums(g.db, "p.heart")[::-1],
                           album_of=trips.album_of)


@bp.post("/heart/<any(p, o, t):kind><int:number>")
def heart(kind, number):
    """Gives or removes a heart, on a photo on your computer (p), an online photo (o) or one in an album (t)."""
    on = request.form.get("on") == "1"
    photo = one(TABLES[kind], number)
    if kind == "t":
        g.db.execute("UPDATE trip_photos SET heart = ? WHERE id = ?", [on, number])
        g.db.commit()
        return jsonify(on=on)
    if kind == "p":
        g.db.execute("UPDATE photos SET heart = ? WHERE id = ?", [on, number])
    # The same photo on the site follows.
    g.db.execute("UPDATE online_photos SET heart = ? WHERE id = ?", [on, photo["online_id"] if kind == "p" else number])
    g.db.commit()
    return jsonify(on=on)


@bp.post("/good/<int:photo_id>")
def good(photo_id):
    """From the large photo: add to the good photos, or take it out."""
    photo = one("photos", photo_id)
    on = request.form.get("on") == "1"
    if photo["species_id"] is None:
        abort(400)
    if on != bool(photo["good"]):
        history.remember(g.db, [photo_id], tr("Added to the good photos.") if on else tr("No longer a good photo."))
        g.db.execute("UPDATE photos SET good = ? WHERE id = ?", [on, photo_id])
        g.db.commit()
    return jsonify(on=on)


@bp.post("/main/<any(p, o):kind><int:number>")
def main(kind, number):
    """The main photo of its species: the one you see in Species. Only a good photo or an online one."""
    if kind == "p":
        found = g.db.execute("SELECT species_id FROM kept WHERE id = ? AND good", [number]).fetchone()
    else:
        found = g.db.execute("SELECT g.species_id FROM only_online o JOIN sightings g ON g.id = o.sighting_id "
                             "WHERE o.id = ? AND o.hash IS NOT NULL", [number]).fetchone()
    if not found or found["species_id"] is None:
        abort(400)
    # What you framed belongs to the photo that was there.
    g.db.execute("UPDATE species SET main_frame = CASE WHEN main_photo IS ?1 AND main_online IS ?2 THEN main_frame END, "
                 "main_photo = ?1, main_online = ?2 WHERE id = ?3",
                 [number if kind == "p" else None, number if kind == "o" else None, found["species_id"]])
    g.db.commit()
    return "", 204


@bp.get("/photo/<any(p, o, t):kind><int:number>/details")
def info(kind, number):
    """The panel next to the large photo: what we know about the photo."""
    photo = one(TABLES[kind], number)
    if kind == "t":
        trip = one("trips", photo["trip_id"])
        path = trips.full(Path(trip["path"]), photo["place"], photo["name"])
        return render_template("_photo_details.html", photo=photo, own=True, trip=trip, album=trips.title(trip), name=path.name,
                               camera=camera.of(path), place=places.of_trip_photo(g.db, photo, path))
    sighting = one("sightings", photo["sighting_id"]) if photo["sighting_id"] else None
    species_id = photo["species_id"] if kind == "p" else sighting["species_id"]
    species = one("species", species_id) if species_id else None
    return render_template("_photo_details.html", photo=photo, own=kind == "p", sighting=sighting, species=species,
                           camera=camera.of(photo["path"]) if kind == "p" else None,
                           place=places.label(photo) if kind == "p" else "")


@bp.post("/photos/together")
def edit_together():
    """Several photos at once, from the page of a species or the skipped photos."""
    back = go_back(url_for("species.index"))
    photos = checked_photos()
    ids = [photo["id"] for photo in photos]
    action = request.form.get("action")
    if not photos:
        flash(tr("That only works with photos that are on your computer.") if checked_numbers("online")
              else tr("Tick at least one photo."), "error")
        return back
    if action in ("good", "not-good"):
        good = action == "good"
        will_change(ids, tr("{photos} added to the good photos.", photos=plural(len(ids))) if good
                    else tr("{photos} taken out of the good photos.", photos=plural(len(ids))))
        g.db.executemany("UPDATE photos SET good = ? WHERE id = ?", [[good, i] for i in ids])
    elif action == "reset":
        will_change(ids, tr("{photos} back to Review.", photos=plural(len(ids))))
        for photo_id in ids:
            _reset(photo_id)
    else:
        species = chosen_species()
        if not species:
            return back
        will_change(ids, tr("{photos} added to {bird}.", photos=plural(len(ids)), bird=species["name"]))
        for photo in photos:
            assign(photo, species["id"])
    save_and_tidy(ids)
    return back


@bp.get("/photo/<int:photo_id>/series")
def best(photo_id):
    """The whole series side by side, with the sharpest as suggestion."""
    photo = one("photos", photo_id)
    photos = match.whole_series(g.db, photo)
    scores = {row["id"]: measured(row) for row in photos}
    g.db.commit()
    return render_template("series.html", photo=photo, photos=photos,
                           sharpest=spot.sharpest(scores) if len(scores) > 1 else None,
                           species=one("species", photo["species_id"]) if photo["species_id"] else None)


def measured(photo) -> tuple[bool, float]:
    """For spot.sharpest(). It is measured once and then kept."""
    if photo["sharp"] is not None:
        return bool(photo["area"] or photo["bird"]), photo["sharp"]
    try:
        value, bird = spot.measure(photo["path"], photo["area"], photo["bird"])
    except OSError:
        return False, 0.0  # file away for a moment: try again next time
    g.db.execute("UPDATE photos SET sharp = ?, bird = ? WHERE id = ?", [value, bird, photo["id"]])
    return bool(photo["area"] or bird), value


@bp.post("/photo/<int:photo_id>/series")
def choose_best(photo_id):
    photo = one("photos", photo_id)
    ids = [row["id"] for row in match.whole_series(g.db, photo)]
    will_change(ids, tr("Best photo of the series chosen."))
    g.db.executemany("UPDATE photos SET good = ? WHERE id = ?", [[i == photo_id, i] for i in ids])
    save_and_tidy(ids)
    return redirect(url_for("photos.best", photo_id=photo_id))


def _part(source: Path, thumb: Path) -> Response | None:
    """The part of a main photo that the address asks for. Made once, and then kept beside the small image."""
    frame = frame_box(request.args.get("frame"))
    if not frame:
        return None
    ready = thumb.with_name(f"{thumb.stem}-{','.join(f'{value:.4f}' for value in frame)}.jpg")
    if ready.is_file():
        return send_file(ready, max_age=3600)
    try:
        content = framed(source, frame)
    except OSError:  # file gone: then from the small image, until it is back
        try:
            return send_file(io.BytesIO(framed(thumb, frame)), mimetype="image/jpeg", max_age=60)
        except OSError:
            return None
    try:
        for old in thumb.parent.glob(f"{thumb.stem}-*.jpg"):
            old.unlink(missing_ok=True)
        # The real name only at the end, so there is never half a photo.
        half = ready.with_suffix(f".{threading.get_ident()}")
        half.write_bytes(content)
        os.replace(half, ready)
    except OSError:
        pass  # then it is made again next time
    return send_file(io.BytesIO(content), mimetype="image/jpeg", max_age=3600)


@bp.get("/image/<int:photo_id>")
def image(photo_id):
    photo = one("photos", photo_id)
    thumb = data_folder() / "thumbs" / f"{photo['sha']}.jpg"
    part = _part(Path(photo["path"]), thumb)
    if part:
        return part
    if "medium" in request.args and photo["path"]:
        try:
            return send_file(resized(photo["path"], 1400), mimetype="image/jpeg", max_age=3600)
        except OSError:
            pass  # file gone: then the small image
    if "large" in request.args and photo["path"]:
        try:
            content, mimetype = for_screen(photo["path"])
            return send_file(content, mimetype=mimetype, max_age=60)
        except OSError:
            pass
    if thumb.is_file():
        return send_file(thumb, max_age=60)
    return Response(NOT_FOUND.format(tr("File not found")), mimetype="image/svg+xml")


@bp.post("/image/<int:photo_id>/show")
def reveal(photo_id):
    """In Finder or Explorer."""
    return show_file(Path(one("photos", photo_id)["path"]))


@bp.post("/online/<int:online_id>/show")
def reveal_online(online_id):
    """The copy the app downloaded, if there is one."""
    one("online_photos", online_id)
    path = folder(data_folder()) / f"{online_id}.jpg"
    if not path.is_file():
        return jsonify(problem=tr("This photo is only online, not on your computer."))
    return show_file(path)


@bp.get("/online/<int:online_id>")
def online_image(online_id):
    whole, thumb = (place / f"{online_id}.jpg" for place in (folder(data_folder()), data_folder() / "online"))
    part = _part(whole, thumb)
    if part:
        return part
    path = whole if "large" in request.args else thumb
    if path.is_file():
        return send_file(path, max_age=3600)
    # Not downloaded yet: show it directly from the site.
    return redirect(image_url(one("online_photos", online_id)["link"], online_id))


def _file(key: str) -> tuple[Path, Path]:
    """The file of a photo on your computer (p12), an online photo (o501) or one of a trip (t7), and its small image."""
    kind, number = key[:1], key[1:]
    if kind not in TABLES or not number.isdigit():
        abort(400)
    number = int(number)
    photo = one(TABLES[kind], number)
    if kind == "o":
        return folder(data_folder()) / f"{number}.jpg", data_folder() / "online" / f"{number}.jpg"
    if kind == "t":
        return (trips.full(Path(one("trips", photo["trip_id"])["path"]), photo["place"], photo["name"]),
                trips.thumb(data_folder(), number))
    return Path(photo["path"]), data_folder() / "thumbs" / f"{photo['sha']}.jpg"


@bp.post("/drag-out")
def drag_out():
    """You drag photos out of the window. Answers when you let go of them, for dragout.js."""
    keys = list(dict.fromkeys(request.form.getlist("photo")))
    if not keys or not desktop.has_window():
        abort(400)
    files = [(key, *_file(key)) for key in keys]
    here = [(path, small) for _, path, small in files if path.is_file()]
    if here:
        dragout.drag(here)
    gone = [key for key, path, _ in files if not path.is_file()]
    if not gone:
        return jsonify(problem="")
    if len(files) > 1:
        return jsonify(problem=trn(len(gone), "{count} photo is not on your computer and did not go along.",
                                   "{count} photos are not on your computer and did not go along."))
    return jsonify(problem=tr("This photo is only online, not on your computer.") if gone[0].startswith("o")
                   else tr("This file is no longer there."))
