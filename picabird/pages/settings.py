"""Settings: styling, colours, text size, what weighs heavily in the suggestions, and a new version."""
import time
from pathlib import Path

from flask import Blueprint, Response, abort, flash, g, json, jsonify, redirect, render_template, request, url_for

from .. import desktop, keys, language, looks, match, places, single, update, weights
from ..jobs import Stopped
from ..language import tr, trn
from ..web import data_folder, job
from .review import waiting_groups

bp = Blueprint("settings", __name__, url_prefix="/settings")

# Suggestions for buttons in the standard styling, easy to read in light and in dark.
ACCENTS = [("Green", "#1b6e4a", "#56c98d"), ("Blue", "#0062c4", "#5eb0ff"), ("Purple", "#7a3fb0", "#c593f2"),
           ("Pink", "#b8246a", "#ff85b5"), ("Red", "#b8261c", "#ff8a80"), ("Orange", "#a34700", "#ffab4a"),
           ("Grey", "#55555b", "#b4b4bb")]


@bp.get("")
def index():
    current = looks.load(g.db)
    scheme = looks.scheme(current)
    return render_template("settings.html", looks=current, scheme=scheme, own=current["own"][scheme],
                           shown=looks.shown(current), colours=looks.COLOURS, styles=looks.STYLES,
                           sets=looks.choices(current), saved=current["saved"].get(scheme), longest=looks.LONGEST,
                           sizes=looks.SIZES, limits=(looks.SMALLEST, looks.LARGEST), accents=ACCENTS,
                           weights=weights.load(g.db), parts=weights.LABELS, heaviest=weights.LARGEST,
                           group=_example(), actions=keys.ACTIONS, chosen_keys=keys.load(g.db),
                           warnings=looks.warnings(current), photo_places=places.enabled(g.db),
                           version=update.current(), version_name=update.label(update.current()["number"]), updatable=update.possible(),
                           updated=update.result(data_folder()), news=update.news())


@bp.post("")
def save():
    """Saves at once, and returns the CSS so that you see the result directly."""
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    current = looks.load(g.db)
    # Only the colours of the set on the page; those of the other sets stay saved.
    if data.get("scheme") in list(current["own"]):
        current["own"][data["scheme"]] = data.get("own")
    current = looks.save(g.db, {**current, "sizes": data.get("sizes")})
    answer = {"css": looks.css(current), "warnings": looks.warnings(current), "shown": looks.shown(current)}
    chosen = weights.clean(data.get("weights"))
    if chosen != weights.load(g.db):
        weights.save(g.db, chosen)
        answer["example"] = render_template("_example.html", group=_example())
    return jsonify(answer)


@bp.post("/language")
def choose_language():
    language.choose(g.db, request.form.get("language", ""))
    return redirect(url_for("settings.index"))


@bp.post("/photo-places")
def choose_photo_places():
    """Whether the map uses the place that is stored in your photos."""
    turn_on = request.form.get("photo_places") != "off"
    places.switch(g.db, turn_on)
    g.db.commit()
    if turn_on and places.waiting(g.db):
        # If something else is running, it happens the next time you scan or open the app.
        def work(db, progress):
            return trn(places.run(db, progress), "{count} photo with a place found.", "{count} photos with a place found.")
        job().start(tr("Reading places from your photos"), work)
    return redirect(url_for("settings.index", _anchor="map-settings"))


@bp.get("/texts.js")
def texts():
    """The translations for the scripts on every page."""
    return Response(f"window.TEXTS = {json.dumps(language.texts())};", mimetype="text/javascript")


@bp.post("/style")
def choose_style():
    """Another style, or another colour set. Your own colours are kept with every set."""
    current = looks.load(g.db)
    if "style" in request.form:
        current["style"] = request.form["style"]
    elif "set" in request.form:
        current[looks.FIELDS[current["style"]]] = request.form["set"]
    looks.save(g.db, current)
    return redirect(url_for("settings.index"))


@bp.post("/colour-set")
def keep_colours():
    """Saves the current colours under a name, and chooses that set."""
    current = looks.load(g.db)
    name = looks.clean_name(request.form.get("name", ""))
    if name:
        old, now = looks.scheme(current), looks.shown(current)
        # The changes are now in the new set; the other gets its original colours back.
        current["own"][old] = {}
        current[looks.FIELDS[current["style"]]] = looks.keep(current, name, now)
        looks.save(g.db, current)
        flash(tr("{name} has been saved.", name=name))
    else:
        flash(tr("Give your colours a name."), "error")
    return redirect(url_for("settings.index"))


@bp.post("/colour-set/<key>")
def edit_colours(key):
    """Renaming or deleting a set of your own."""
    current = looks.load(g.db)
    if key not in current["saved"]:
        abort(404)
    old = current["saved"][key]["name"]
    name = looks.clean_name(request.form.get("name", ""))
    others = [row["name"].casefold() for other, row in current["saved"].items() if other != key]
    if request.form.get("action") == "delete":
        del current["saved"][key]
        flash(tr("{name} has been deleted.", name=old))
    elif not name:
        flash(tr("Give your colours a name."), "error")
    elif name.casefold() in others:
        flash(tr("You already have a set called {name}.", name=name), "error")
    else:
        current["saved"][key]["name"] = name
        flash(tr("{old} is now called {name}.", old=old, name=name) if name != old else tr("Saved."))
    looks.save(g.db, current)
    return redirect(url_for("settings.index"))


@bp.get("/window")
def window_state():
    """For anyone who opens the app again, see single.py."""
    return {"mode": desktop.mode, "version": single.VERSION}


@bp.post("/window/show")
def show_window():
    desktop.bring_to_front()
    return "", 204


@bp.post("/window")
def colour_window():
    """The title bar on Windows and the window behind the page get the colours of the page."""
    desktop.colour_window(request.form.get("sidebar", ""), request.form.get("background", ""),
                          bool(request.form.get("dark")), request.form.get("width", 0, int),
                          bool(request.form.get("follows")))
    return "", 204


@bp.post("/keys")
def save_keys():
    keys.save(g.db, request.get_json(silent=True))
    return jsonify(keys=keys.load(g.db))


def _example() -> match.Group | None:
    """The first series in Review, to see what a choice changes."""
    group = next(iter(waiting_groups()), None)
    if group:
        group.suggestions = match.suggest(g.db, group.photos)
    return group


@bp.post("/version/check")
def find_version():
    try:
        found = update.newest()
    except Stopped as problem:
        return {"problem": str(problem)}
    return {"version": found and update.label(found["number"]), "news": found and found["news"]}


@bp.get("/licences")
def licences():
    return render_template("licences.html", texts=[(path.stem, path.read_text("utf-8")) for path in
                                                    sorted((Path(update.__file__).parent / "licences").glob("*.txt"))])


@bp.post("/version")
def install_version():
    """Downloads the latest version and closes the app; the new one then opens by itself."""
    data = data_folder()

    def work(db, progress):
        old = update.here()
        update.check_place(old)
        version = update.newest()
        if not version:
            return tr("You already have the latest version.")
        new = update.fetch(data, version, progress)
        update.hand_over(new, old)
        desktop.close()
        # Until the app is closed, no other task may start.
        time.sleep(update.PATIENCE)
        raise Stopped(tr("The app could not close itself. Close it yourself and open it again."))
    if not update.possible():
        abort(404)
    if not job().start(tr("Downloading the new version"), work):
        return {"problem": tr("Wait until this is done: {task}.", task=job().state["title"].lower())}
    return {}


@bp.post("/reset")
def reset():
    looks.save(g.db, {"saved": looks.load(g.db)["saved"]})  # what you saved, we do not throw away
    weights.save(g.db, weights.Weights())
    keys.save(g.db, {})
    flash(tr("All settings have been reset."))
    return redirect(url_for("settings.index"))
