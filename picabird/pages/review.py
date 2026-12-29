"""Review: photos without a bird, per series, with suggestions."""
from flask import Blueprint, flash, g, get_flashed_messages, jsonify, redirect, render_template, request, url_for

from .. import history, match, mistakes, recognise, trash, trips
from ..language import tr
from ..web import assign, checked_numbers, checked_photos, chosen_species, go_back, job, link_to, one, plural, save_and_tidy, update_place_files, will_change

bp = Blueprint("review", __name__)

GROUPS_PER_PAGE = 10
SURE_PER_PAGE = 24


def waiting_groups(certain: bool = False) -> list[match.Group]:
    """`certain`: without the photos you unticked before in the sure suggestions."""
    return match.bursts(g.db.execute("SELECT * FROM photos WHERE status='new' AND missing=0 "
                                     f"{'AND doubt=0 ' if certain else ''}"
                                     "ORDER BY day IS NULL, day DESC, taken, id").fetchall())


def _waiting() -> int:
    return g.db.execute("SELECT COUNT(*) FROM photos WHERE status='new' AND missing=0").fetchone()[0]


def _wants_json() -> bool:
    return request.accept_mimetypes.best == "application/json"


def _place(groups: list[match.Group], photo_id: int) -> tuple[int, int | None]:
    """The series with this photo, and the photo to show there.

    Does the photo have a bird by now? Then the rest of its series, or else the series that came after it.
    """
    for i, group in enumerate(groups):
        if any(p["id"] == photo_id for p in group.photos):
            return i, photo_id
    photo = g.db.execute("SELECT * FROM photos WHERE id = ?", [photo_id]).fetchone()
    if not photo or not groups:
        return 0, None
    if photo["day"]:
        near = [(match.seconds(p["taken"], photo["taken"]), i, p["id"])
                for i, group in enumerate(groups) for p in group.photos if p["day"] == photo["day"]]
        if near and min(near)[0] <= match.BURST_GAP:
            return min(near)[1:]

    def after(first) -> bool:
        if first["day"] != photo["day"]:
            return first["day"] is None or (photo["day"] is not None and first["day"] < photo["day"])
        return (first["taken"] or "", first["id"]) > (photo["taken"] or "", photo_id)
    place = next((i for i, group in enumerate(groups) if after(group.photos[0])), len(groups) - 1)
    return place, groups[place].photos[0]["id"]


@bp.get("/review")
def index():
    groups = waiting_groups()
    pages = max(1, -(-len(groups) // GROUPS_PER_PAGE))
    page = request.args.get("p", 1, type=int)
    wanted = request.args.get("photo", type=int)
    if wanted:
        place, wanted = _place(groups, wanted)
        page = place // GROUPS_PER_PAGE + 1
    page = min(max(page, 1), pages)
    shown = groups[(page - 1) * GROUPS_PER_PAGE:page * GROUPS_PER_PAGE]
    for group in shown:
        group.suggestions = match.suggest(g.db, group.photos)
    return render_template("review.html", groups=shown, page=page, pages=pages, wanted=wanted,
                           recognising=recognise.available(), busy=job().running,
                           unseen=len(recognise.pending(g.db)) if recognise.available() else 0)


@bp.post("/review")
def save():
    photos = checked_photos()
    species = None
    if not photos:
        flash(tr("Tick at least one photo."), "error")
    elif "skip" in request.form:
        will_change([p["id"] for p in photos], tr("{photos} skipped.", photos=plural(len(photos))))
        _skip(photos)
    elif species := chosen_species():
        will_change([p["id"] for p in photos],
                    tr("{photos} added to {bird}.", photos=plural(len(photos)), bird=species["name"]))
        for photo in photos:
            assign(photo, species["id"])
            if "uploaded" in request.form:
                g.db.execute("UPDATE photos SET good = ? WHERE id = ?", [int("good" in request.form), photo["id"]])
        save_and_tidy([photo["id"] for photo in photos])
        if "uploaded" in request.form:
            link_to(species)
    if not _wants_json():
        return redirect(url_for("review.index", p=request.form.get("p", 1, type=int)))
    done = bool(photos) and (species is not None or "skip" in request.form)
    return jsonify(done=done, html=_rest() if done else "", messages=get_flashed_messages(with_categories=True),
                   waiting=_waiting())


def _skip(photos: list) -> None:
    for photo in photos:
        g.db.execute("UPDATE photos SET status='skipped', species_id=NULL, sighting_id=NULL WHERE id=?", [photo["id"]])
    save_and_tidy([photo["id"] for photo in photos])


def _rest() -> str:
    """What you untick stays, with new suggestions."""
    photos = [one("photos", int(i)) for i in request.form.getlist("all") if i.isdigit()]
    photos = [photo for photo in photos if photo["status"] == "new"]
    uploaded = "uploaded" in request.form
    groups = ([match.Group(photos)] if photos else []) if uploaded else match.bursts(photos)
    for group in groups:
        group.suggestions = match.suggest(g.db, group.photos, new=3 if uploaded else 1, one_bird=uploaded)
    return "".join(render_template("_series.html", group=group, uploaded=uploaded, recognising=recognise.available(),
                                   page=request.form.get("p", 1, type=int)) for group in groups)


@bp.get("/review/sure")
def sure():
    """All series with a strong suggestion, to approve together."""
    found = []
    for group in waiting_groups(certain=True):
        group.suggestions = match.suggest(g.db, group.photos, limit=1)
        if group.suggestions and group.suggestions[0].strength == "strong" and group.suggestions[0].species_id:
            found.append(group)
            if len(found) == SURE_PER_PAGE:
                break
    return render_template("sure.html", groups=found)


@bp.post("/review/sure")
def approve():
    """Every series comes as "species:photo,photo"; `all` are all shown, `ok` the ticked ones."""
    def read(name):
        rows = [value.partition(":") for value in request.form.getlist(name)]
        return {ids: one("species", int(species)) for species, _, ids in rows}

    chosen = read("ok")
    work = [(one("photos", int(i)), species) for ids, species in chosen.items() for i in ids.split(",")]
    # Chosen already in the meantime, for example in another window? Then that stays.
    work = [(photo, species) for photo, species in work if photo["status"] == "new"]
    for ids in read("all").keys() - chosen.keys():
        g.db.executemany("UPDATE photos SET doubt = 1 WHERE id = ?", [[int(i)] for i in ids.split(",")])
    if work:
        will_change([photo["id"] for photo, _ in work], tr("{photos} approved.", photos=plural(len(work))))
        for photo, species in work:
            assign(photo, species["id"])
    save_and_tidy([photo["id"] for photo, _ in work])
    return redirect(url_for("review.sure"))


@bp.get("/review/mistakes")
def mistaken():
    """Photos where recognition clearly sees another bird than they have."""
    ready = recognise.available()
    groups = mistakes.find(g.db) if ready else []
    pages = max(1, -(-len(groups) // GROUPS_PER_PAGE))
    page = min(max(request.args.get("p", 1, type=int), 1), pages)
    return render_template("mistakes.html", groups=groups[(page - 1) * GROUPS_PER_PAGE:page * GROUPS_PER_PAGE],
                           page=page, pages=pages, mistaken=True, recognising=ready,
                           busy=job().running, unseen=len(recognise.pending(g.db, named=True)) if ready else 0)


@bp.post("/review/mistakes")
def correct():
    photos = checked_photos()
    species = None
    if not photos:
        flash(tr("Tick at least one photo."), "error")
    elif "skip" in request.form:
        will_change([p["id"] for p in photos], tr("{photos} skipped.", photos=plural(len(photos))))
        _skip(photos)
    elif species := chosen_species():
        other = [photo for photo in photos if photo["species_id"] != species["id"]]
        text = (tr("{photos} added to {bird}.", photos=plural(len(other)), bird=species["name"]) if other
                else tr("{photos} stay with {bird}.", photos=plural(len(photos)), bird=species["name"]))
        will_change([p["id"] for p in photos], text)
        for photo in other:
            assign(photo, species["id"])
        # You looked at it, so this bird is right, also if recognition keeps seeing another one.
        g.db.executemany("UPDATE photos SET approved = ? WHERE id = ?", [[species["key"], p["id"]] for p in photos])
        save_and_tidy([photo["id"] for photo in photos])
    page = request.form.get("p", 1, type=int)
    if not _wants_json():
        return redirect(url_for("review.mistaken", p=page))
    done = bool(photos) and (species is not None or "skip" in request.form)
    # What you unticked stays, if it was a possible mistake too.
    left = [group for group in mistakes.find(g.db, set(checked_numbers("all")))
            if group.seen == request.form.get("seen", type=int)] if done else []
    html = "".join(render_template("_series.html", group=group, off=group.off, mistaken=True, page=page,
                                   recognising=recognise.available()) for group in left)
    return jsonify(done=done, html=html, messages=get_flashed_messages(with_categories=True), waiting=_waiting())


@bp.post("/undo")
def undo():
    if trip := history.last_trip(g.db):
        return _undo_trip(*trip)
    result = history.undo(g.db)
    if result and not result[1] and not result[2]:
        result, url, ids = None, None, []
        text = tr("Take your photos out of the {bin} yourself. The app finds them at the next scan.", bin=tr(trash.NAME))
        if not _wants_json():
            flash(text)
    elif result:
        text, ids, placed = result
        if placed:
            update_place_files(*placed)
        save_and_tidy(ids)
        flash(tr("Undone: {text}", text=text))
        # After another place you stay where you are.
        url = url_for("review.index", photo=ids[0]) if not placed and one("photos", ids[0])["status"] == "new" else None
    else:
        text, url, ids = tr("There is nothing to undo."), None, []
        if not _wants_json():
            flash(text)
    if _wants_json():
        return jsonify(done=bool(result), text=text, url=url, photos=ids)
    return redirect(url) if url else go_back(url_for("review.index"))


def _undo_trip(text: str, moves: dict):
    if not trips.is_known(g.db, moves):
        g.db.commit()
        text = tr("Your last choice was for a trip that is no longer in the app. Those photos stay where they are.")
        if _wants_json():
            return jsonify(done=False, text=text, url=None)
        flash(text)
        return go_back(url_for("trip.index"))
    problems = trips.undo(g.db, moves)
    flash(tr("Undone: {text}", text=text))
    if problems:
        flash(tr("{photos} not put back: {problems}.", photos=plural(len(problems)), problems="; ".join(problems[:3])), "error")
    if _wants_json():
        return jsonify(done=True, text=text, url=None)
    return go_back(url_for("trip.index"))


@bp.get("/skipped")
def skipped():
    photos = g.db.execute("SELECT * FROM kept WHERE status='skipped' ORDER BY taken DESC").fetchall()
    return render_template("skipped.html", photos=photos)
