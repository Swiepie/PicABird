"""Add: drop in a photo, point out where the bird is, and have it recognised."""
import json
from pathlib import Path

from flask import Blueprint, flash, g, jsonify, make_response, redirect, render_template, request, url_for

from .. import match, recognise
from ..language import tr
from ..web import assign, checked_photos, chosen_species, link_to, one, save_and_tidy, store_upload, will_change

bp = Blueprint("add", __name__, url_prefix="/add")


@bp.get("")
def index():
    return render_template("add.html")


@bp.post("")
def upload():
    """Answers with the address of the next step, or with an error."""
    file = request.files.get("photo")
    if not file or not file.filename:
        return jsonify(error=tr("Choose a photo first.")), 400
    try:
        photo_id = store_upload(file.filename, file.read())
    except Exception:
        return jsonify(error=tr("{name} is not a photo that the app can read.", name=file.filename)), 400
    if "together" in request.form:
        _look_once(photo_id)
    g.db.commit()
    return jsonify(url=url_for("add.point", photo_id=photo_id), id=photo_id)


def _look_once(photo_id: int) -> None:
    photo = one("photos", photo_id)
    if recognise.available() and not photo["embedding"]:
        recognise.look_at(g.db, photo, photo["area"])


@bp.get("/together")
def together():
    """Several photos of one bird, judged together. `off` are the ones you unticked before you added more."""
    photos = [one("photos", i) for i in dict.fromkeys(request.args.getlist("photo", type=int))]
    group = match.Group([photo for photo in photos if photo["status"] in ("new", "skipped")])
    if not group.photos:
        flash(tr("These photos already have a bird."))
        return redirect(url_for("add.index"))
    # A skipped photo that you add again takes part again.
    g.db.executemany("UPDATE photos SET status = 'new' WHERE id = ?", [[photo["id"]] for photo in group.photos])
    for photo in group.photos:
        try:
            _look_once(photo["id"])  # the first one, if you added more before the app was done with it
        except OSError:  # the file is gone: the others still count
            pass
    g.db.commit()
    group.photos = [one("photos", photo["id"]) for photo in group.photos]
    off = {photo["id"] for photo in group.photos} & set(request.args.getlist("off", type=int))
    group.suggestions = _suggest([photo for photo in group.photos if photo["id"] not in off])
    return render_template("together.html", group=group, off=off, known=len(photos) - len(group.photos),
                           recognising=recognise.available())


def _suggest(photos: list) -> list[match.Suggestion]:
    return match.suggest(g.db, photos, limit=8, new=3, one_bird=True) if photos else []


@bp.post("/suggestions")
def suggestions():
    """The suggestions again, for only the photos that are ticked."""
    return render_template("_suggestions.html", suggestions=_suggest(checked_photos()))


@bp.get("/<int:photo_id>")
def point(photo_id):
    photo = one("photos", photo_id)
    return render_template("point.html", photo=photo, recognising=recognise.available(),
                           species=one("species", photo["species_id"]) if photo["species_id"] else None)


@bp.post("/<int:photo_id>/recognise")
def look(photo_id):
    """Looks for the bird in the part you pointed out, or in the whole photo. Returns the list of suggestions.

    The header says where the app found the bird itself. With `together` all photos are of the same bird.
    """
    photo = one("photos", photo_id)
    if recognise.available():
        try:
            area = _area()
            # Saved, so that every page looks at this part from now on.
            recognise.look_at(g.db, photo, json.dumps(dict(zip("xywh", area))) if area else None)
        except ValueError:
            return tr("Choose a larger part of the photo."), 400
        except OSError:
            return tr("The file of this photo was not found."), 404
        g.db.commit()
    # In Review the suggestions are about the whole series.
    ids = {photo_id, *(int(i) for i in request.form.getlist("photo") if i.isdigit())}
    photos = [one("photos", i) for i in sorted(ids)]
    found = _suggest(photos) if "together" in request.args else match.suggest(g.db, photos, limit=8, new=3)
    answer = make_response(render_template("_suggestions.html", suggestions=found))
    answer.headers["X-Bird"] = one("photos", photo_id)["bird"] or "null"
    return answer


def _area() -> tuple[float, float, float, float] | None:
    if "w" not in request.form:
        return None
    x, y, w, h = (float(request.form.get(name, "")) for name in "xywh")
    if not (0 <= x <= 1 and 0 <= y <= 1 and 0.005 <= w <= 1 and 0.005 <= h <= 1):
        raise ValueError("outside the photo")
    return x, y, w, h


@bp.post("/<int:photo_id>")
def save(photo_id):
    photo = one("photos", photo_id)
    species = chosen_species()
    if not species:
        return redirect(url_for("add.point", photo_id=photo_id))
    will_change([photo_id], tr("Photo added to {bird}.", bird=species["name"]))
    assign(photo, species["id"])
    g.db.execute("UPDATE photos SET good = ? WHERE id = ?", [int("good" in request.form), photo_id])
    save_and_tidy([photo_id])
    path = Path(one("photos", photo_id)["path"])
    flash(tr("Saved as {name} in the folder {folder}.", name=path.name, folder=path.parent))
    link_to(species)
    return redirect(url_for("add.index"))
