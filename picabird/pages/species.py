"""Species: the overview and the page per bird."""
from collections import Counter
from datetime import date

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from .. import exports, history
from ..db import COVER
from ..images import frame_box
from ..language import tr
from ..web import assign, find_species, one, plural, save_and_tidy, split_place, store_upload

bp = Blueprint("species", __name__)


def _back(species_id: int):
    return redirect(url_for("species.detail", species_id=species_id))


def _shown(species, cover: str | None) -> dict:
    """The photo on the card of a species, and which part of it if you chose that yourself."""
    if not cover:
        return {}
    kind, number = cover[0], int(cover[1:])
    frame = species["main_frame"]
    if frame and number != species["main_photo" if kind == "p" else "main_online"]:
        # Framed when it was only online, and found on the computer since.
        same = kind == "p" and species["main_online"] and g.db.execute(
            "SELECT 1 FROM photos WHERE id = ? AND online_id = ?", [number, species["main_online"]]).fetchone()
        frame = frame if same else None
    where = {"frame": frame} if frame else {}
    source = (url_for("photos.image", photo_id=number, **where) if kind == "p"
              else url_for("photos.online_image", online_id=number, **where))
    return {"key": cover, "frame": frame or "", "src": source}


@bp.get("/")
def index():
    online = ("FROM only_online o JOIN sightings g ON g.id = o.sighting_id WHERE g.species_id = s.id")
    rows = g.db.execute(
        "SELECT s.*, "
        "(SELECT COUNT(*) FROM kept p WHERE p.species_id = s.id) AS photos, "
        "(SELECT COUNT(*) FROM sightings g WHERE g.species_id = s.id) AS sightings, "
        "(SELECT MAX(g.day) FROM sightings g WHERE g.species_id = s.id) AS last_seen, "
        "EXISTS (SELECT 1 FROM kept p WHERE p.species_id = s.id AND p.good) AS good, "
        "EXISTS (SELECT 1 FROM kept p WHERE p.species_id = s.id AND p.heart) "
        f"OR EXISTS (SELECT 1 {online} AND o.heart) AS heart, "
        f"{COVER} AS cover, (SELECT COUNT(*) {online}) AS online "
        "FROM species s ORDER BY photos + online = 0, s.name COLLATE NOCASE").fetchall()
    return render_template("species.html", species=rows, shown={row["id"]: _shown(row, row["cover"]) for row in rows})


@bp.post("/species/<int:species_id>/frame")
def frame(species_id):
    """Which part of the main photo you see in Species. Without a part: the middle again."""
    cover = g.db.execute(f"SELECT {COVER} FROM species s WHERE s.id = ?", [species_id]).fetchone()
    part = request.form.get("frame")
    if not cover or not cover[0] or cover[0] != request.form.get("photo") or (part and not frame_box(part)):
        abort(400)
    if part:
        # From now on this is the main photo you chose, so a newer photo does not take its place.
        kind, number = cover[0][0], int(cover[0][1:])
        g.db.execute("UPDATE species SET main_photo = ?, main_online = ?, main_frame = ? WHERE id = ?",
                     [number if kind == "p" else None, number if kind == "o" else None, part, species_id])
    else:
        g.db.execute("UPDATE species SET main_frame = NULL WHERE id = ?", [species_id])
    g.db.commit()
    return jsonify(_shown(one("species", species_id), cover[0]))


@bp.post("/species")
def add():
    name = request.form.get("name", "").strip()
    key = request.form.get("key", "").strip() or name
    if not name:
        flash(tr("Give the bird a name."), "error")
        return redirect(url_for("species.index"))
    existing = find_species(name) or find_species(key)
    if existing:
        flash(tr("{bird} is already in your database.", bird=existing["name"]))
        return _back(existing["id"])
    new = g.db.execute("INSERT INTO species (key, name, family, source) VALUES (?, ?, ?, 'hand')",
                       [key, name, request.form.get("family", "").strip()]).lastrowid
    g.db.commit()
    return _back(new)


@bp.get("/species/<int:species_id>")
def detail(species_id):
    species = one("species", species_id)
    photos = g.db.execute("SELECT * FROM kept WHERE species_id = ? ORDER BY taken DESC, id DESC",
                          [species_id]).fetchall()
    sightings = g.db.execute(
        "SELECT s.*, (SELECT COUNT(*) FROM kept p WHERE p.sighting_id = s.id) AS photos "
        "FROM sightings s WHERE species_id = ? ORDER BY day DESC, time DESC", [species_id]).fetchall()
    only_online = g.db.execute(
        "SELECT o.id, o.link, o.hash, o.heart, s.day FROM only_online o JOIN sightings s ON s.id = o.sighting_id "
        "WHERE s.species_id = ? ORDER BY s.day DESC", [species_id]).fetchall()
    main = g.db.execute(f"SELECT {COVER} FROM species s WHERE s.id = ?", [species_id]).fetchone()[0]
    return render_template("one_species.html", species=species, main=main, good=[p for p in photos if p["good"]],
                           other=[p for p in photos if not p["good"]], sightings=sightings,
                           only_online=only_online, areas=_top_areas(sightings), today=date.today().isoformat())


def _top_areas(sightings) -> tuple[list[str], int]:
    """The areas with the most sightings; more than one if tied."""
    counts = Counter(split_place(s["place"])[0] for s in sightings if s["place"])
    most = max(counts.values(), default=0)
    return sorted(area for area, count in counts.items() if count == most), most


@bp.post("/species/<int:species_id>")
def edit(species_id):
    species = one("species", species_id)
    name = request.form.get("name", "").strip() or species["name"]
    g.db.execute("UPDATE species SET name=?, family=?, notes=? WHERE id=?",
                 [name, request.form.get("family", "").strip(), request.form.get("notes", "").strip(), species_id])
    # A new name also applies to the files.
    save_and_tidy([r["id"] for r in g.db.execute("SELECT id FROM photos WHERE species_id = ?", [species_id])])
    flash(tr("Saved."))
    return _back(species_id)


@bp.post("/species/<int:species_id>/delete")
def delete(species_id):
    species = one("species", species_id)
    used = g.db.execute("SELECT (SELECT COUNT(*) FROM photos WHERE species_id=?1 AND trashed IS NULL) + "
                        "(SELECT COUNT(*) FROM sightings WHERE species_id=?1)", [species_id]).fetchone()[0]
    if used:
        flash(tr("This species still has photos or sightings."), "error")
        return _back(species_id)
    g.db.execute("UPDATE photos SET species_id = NULL WHERE species_id = ?", [species_id])  # in the bin
    g.db.execute("DELETE FROM species WHERE id = ?", [species_id])
    history.forget(g.db, "species_id", species_id)
    g.db.commit()
    flash(tr("{name} has been deleted.", name=species["name"]))
    return redirect(url_for("species.index"))


@bp.post("/species/<int:species_id>/photos")
def add_photos(species_id):
    one("species", species_id)
    added = []
    for upload in request.files.getlist("photos"):
        if not upload.filename:
            continue
        try:
            photo_id = store_upload(upload.filename, upload.read())
        except Exception:
            flash(tr("{name} is not a photo that the app can read.", name=upload.filename), "error")
            continue
        history.remember(g.db, [photo_id], tr("{what} added.", what=upload.filename))
        assign(one("photos", photo_id), species_id)
        g.db.execute("UPDATE photos SET good = 1 WHERE id = ?", [photo_id])
        added.append(photo_id)
    save_and_tidy(added)
    if added:
        flash(tr("{what} added.", what=plural(len(added))))
    return _back(species_id)


@bp.post("/species/<int:species_id>/sightings")
def add_sighting(species_id):
    one("species", species_id)
    form = request.form
    if not exports.is_day(form.get("day", "")):
        flash(tr("Enter a valid date."), "error")
        return _back(species_id)
    count = form.get("count", "1")
    g.db.execute("INSERT INTO sightings (species_id, day, time, count, place, notes) VALUES (?,?,?,?,?,?)",
                 [species_id, form["day"], form.get("time", "")[:5], int(count) if count.isdigit() else 1,
                  form.get("place", "").strip(), form.get("notes", "").strip()])
    g.db.commit()
    flash(tr("Sighting added."))
    return _back(species_id)


@bp.post("/sighting/<int:sighting_id>/delete")
def delete_sighting(sighting_id):
    sighting = one("sightings", sighting_id)
    if sighting["ext_id"] is not None:
        abort(400)  # from the export: you manage that on waarnemingen.be
    g.db.execute("DELETE FROM sightings WHERE id = ?", [sighting_id])
    history.forget(g.db, "sighting_id", sighting_id)
    g.db.commit()
    flash(tr("Sighting deleted."))
    return _back(sighting["species_id"])
