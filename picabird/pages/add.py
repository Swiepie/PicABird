"""Add: drop in a photo, point out where the bird is, and have it recognised."""
import json
from pathlib import Path

from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, url_for

from .. import match, recognise
from ..language import tr
from ..web import assign, chosen_species, one, save_and_tidy, store_upload, will_change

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
    if "together" in request.form and recognise.available():
        photo = one("photos", photo_id)
        if not photo["embedding"]:
            g.db.execute("UPDATE photos SET embedding = ? WHERE id = ?", [recognise.embed(photo["path"]), photo_id])
    g.db.commit()
    return jsonify(url=url_for("add.point", photo_id=photo_id), id=photo_id)


@bp.get("/together")
def together():
    """Several photos of one bird, judged together."""
    photos = [one("photos", i) for i in dict.fromkeys(request.args.getlist("photo", type=int))]
    group = match.Group([photo for photo in photos if photo["status"] in ("new", "skipped")])
    if not group.photos:
        flash(tr("These photos already have a bird."))
        return redirect(url_for("add.index"))
    # A skipped photo that you add again takes part again.
    g.db.executemany("UPDATE photos SET status = 'new' WHERE id = ?", [[photo["id"]] for photo in group.photos])
    g.db.commit()
    group.photos = [one("photos", photo["id"]) for photo in group.photos]
    group.suggestions = match.suggest(g.db, group.photos, new=3)
    return render_template("together.html", group=group, known=len(photos) - len(group.photos),
                           recognising=recognise.available())


@bp.get("/<int:photo_id>")
def point(photo_id):
    photo = one("photos", photo_id)
    return render_template("point.html", photo=photo, recognising=recognise.available(),
                           species=one("species", photo["species_id"]) if photo["species_id"] else None)


@bp.post("/<int:photo_id>/recognise")
def look(photo_id):
    """Looks for the bird in the part you pointed out, or in the whole photo. Returns the list of suggestions."""
    photo = one("photos", photo_id)
    if recognise.available():
        try:
            area = _area()
            embedding = recognise.embed_area(photo["path"], area) if area else recognise.embed(photo["path"])
        except ValueError:
            return tr("Choose a larger part of the photo."), 400
        except OSError:
            return tr("The file of this photo was not found."), 404
        # Saved, so that every page looks at this part from now on.
        box = json.dumps(dict(zip("xywh", area))) if area else None
        g.db.execute("UPDATE photos SET embedding = ?, area = ?, sharp = NULL WHERE id = ?", [embedding, box, photo_id])
        g.db.commit()
    # In Review the suggestions are about the whole series.
    ids = {photo_id, *(int(i) for i in request.form.getlist("photo") if i.isdigit())}
    photos = [one("photos", i) for i in sorted(ids)]
    return render_template("_suggestions.html", suggestions=match.suggest(g.db, photos, limit=8, new=3))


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
    return redirect(url_for("species.detail", species_id=species["id"]))
