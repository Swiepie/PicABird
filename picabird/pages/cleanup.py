"""Clean up: choosing which photos you keep. The rest is set aside or goes to the bin."""
from flask import Blueprint, flash, g, jsonify, render_template, request, url_for

from .. import history, similar, trash
from ..language import tr, trn
from ..web import checked_numbers, checked_photos, data_folder, go_back, one, plural, save_and_tidy, will_change
from .photos import measured

bp = Blueprint("cleanup", __name__)

PER_PAGE = 8


@bp.get("/cleanup")
def index():
    """Nearly identical photos, or with ?many=1 all photos of a bird on one day."""
    many = "many" in request.args
    groups = similar.many(g.db) if many else similar.doubles(g.db)
    pages = max(1, -(-len(groups) // PER_PAGE))
    page = min(max(request.args.get("p", 1, type=int), 1), pages)
    return render_template("cleanup.html", groups=groups[(page - 1) * PER_PAGE:page * PER_PAGE], many=many, page=page,
                           pages=pages, total=len(groups), kind=similar.MANY if many else similar.DOUBLE,
                           aside=_aside_count())


def _aside_count() -> int:
    return g.db.execute("SELECT COUNT(*) FROM photos WHERE status = 'aside' AND trashed IS NULL").fetchone()[0]


@bp.post("/cleanup")
def keep():
    """`photo`: what you keep, `all`: all photos of the group. The others are set aside."""
    back = go_back(url_for("cleanup.index"))
    group = [one("photos", number) for number in checked_numbers("all")]
    # Already put away elsewhere in the meantime? Then it stays that way.
    group = [photo for photo in group if photo["trashed"] is None and photo["status"] != "aside"]
    kept = set(checked_numbers("photo"))
    if "everything" in request.form:
        kept = {photo["id"] for photo in group}
    if not kept & {photo["id"] for photo in group}:
        flash(tr("Choose at least one photo to keep."), "error")
        return back
    aside = [photo["id"] for photo in group if photo["id"] not in kept]
    ids = [photo["id"] for photo in group]
    will_change(ids, tr("{photos} kept, {count} set aside.", photos=plural(len(ids) - len(aside)), count=len(aside)) if aside
                else tr("All {photos} kept.", photos=plural(len(ids))))
    # Whoever chose from many photos also saw the duplicates.
    seen = similar.DOUBLE | similar.MANY if request.form.get("kind") == str(similar.MANY) else similar.DOUBLE
    g.db.executemany("UPDATE photos SET settled = settled | ? WHERE id = ?", [[seen, i] for i in ids])
    g.db.executemany("UPDATE photos SET status = 'aside' WHERE id = ?", [[i] for i in aside])
    save_and_tidy(aside)
    return back


@bp.post("/cleanup/sharpest")
def sharpest():
    """Which photo of a group is the sharpest? Measuring takes a moment, so only once the page is there."""
    scores = {photo["id"]: measured(photo) for photo in checked_photos()}
    g.db.commit()
    best = max(scores, key=lambda number: scores[number], default=None)
    return jsonify(photo=best if best and scores[best] > 0 else None)


@bp.get("/aside")
def aside():
    photos = g.db.execute("SELECT p.*, s.name FROM photos p LEFT JOIN species s ON s.id = p.species_id "
                          "WHERE p.status = 'aside' AND p.trashed IS NULL ORDER BY p.taken DESC, p.id DESC").fetchall()
    return render_template("aside.html", photos=photos)


@bp.post("/aside")
def bring_back():
    photos = [photo for photo in checked_photos() if photo["status"] == "aside" and photo["trashed"] is None]
    ids = [photo["id"] for photo in photos]
    if ids:
        will_change(ids, tr("{photos} brought back.", photos=plural(len(ids))))
        for photo in photos:
            g.db.execute("UPDATE photos SET status = ? WHERE id = ?",
                         ["confirmed" if photo["species_id"] else "new", photo["id"]])
        save_and_tidy(ids)
    else:
        flash(tr("Tick at least one photo."), "error")
    return go_back(url_for("cleanup.aside"))


@bp.post("/photos/delete")
def delete():
    """To the computer's bin. The page has already asked for confirmation."""
    result = trash.remove(g.db, data_folder(), checked_numbers("photo"), checked_numbers("online"))
    if result.done:
        text = tr("{photos} moved to the {bin}.", photos=plural(result.done), bin=tr(trash.NAME))
        if result.along:
            text += " " + trn(result.along, "{count} RAW file went along.", "{count} RAW files went along.")
        # Without photos: undo then says where you can find them.
        history.remember(g.db, [], text)
        g.db.commit()
        flash(text)
    if result.left:
        names = ", ".join(path.name for path in result.left[:3]) + (" …" if len(result.left) > 3 else "")
        flash(trn(len(result.left), "{count} RAW file stays where it is, because it may belong to another photo: {names}.",
                  "{count} RAW files stay where they are, because they may belong to another photo: {names}.", names=names))
    if result.problems:
        flash(tr("{photos} not deleted: {problems}", photos=plural(len(result.problems)), problems="; ".join(result.problems[:3]))
              + (" " + tr("and others.") if len(result.problems) > 3 else "."), "error")
    if not result.done and not result.problems:
        flash(tr("Tick at least one photo."), "error")
    return go_back(url_for("species.index"))
