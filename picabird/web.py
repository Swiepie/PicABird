"""Helpers that all pages use."""
import io
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

from flask import Response, abort, current_app, flash, g, jsonify, redirect, request, url_for
from werkzeug.utils import secure_filename

from . import desktop, formats, geotag, history, legacy, match, organise, place_files, places, recognise, scan
from .jobs import Job
from .language import tr, trn
from .names import in_dutch, scientific_name
from .online import Downloader


def job() -> Job:
    return current_app.config["JOB"]


def downloader() -> Downloader:
    return current_app.config["DOWNLOADER"]


def data_folder() -> Path:
    return current_app.config["DATA"]


def one(table: str, row_id: int) -> sqlite3.Row:
    row = g.db.execute(f"SELECT * FROM {table} WHERE id = ?", [row_id]).fetchone()
    return row or abort(404)


def plural(count: int) -> str:
    return trn(count, "{count} photo", "{count} photos")


def short_date(value: str | None) -> str:
    return f"{int(value[8:10])}/{int(value[5:7])}/{value[:4]}" if value else tr("without a date")


def split_place(place: str) -> tuple[str, str]:
    """"Area - Sub-area" is split at the first " - "."""
    area, _, part = place.partition(" - ")
    return area, part


def all_species() -> list[sqlite3.Row]:
    return g.db.execute("SELECT id, name, key FROM species ORDER BY name COLLATE NOCASE").fetchall()


def find_species(text: str) -> sqlite3.Row | None:
    text = text.strip().casefold()
    # Compare in Python: SQLite does not know capitals with accents.
    return next((s for s in all_species() if text in (s["name"].casefold(), s["key"].casefold())), None)


def chosen_species() -> sqlite3.Row | None:
    """The bird from a button or from the text field."""
    if request.form.get("species_id", "").isdigit():
        return one("species", int(request.form["species_id"]))
    if request.form.get("new_species", "").isdigit() and recognise.available():
        return _add_recognised(int(request.form["new_species"]))
    text = request.form.get("species", "").strip()
    if not text:
        flash(tr("Choose a bird first."), "error")
        return None
    found = find_species(text)
    if not found and "add_species" in request.form:
        return _add_species(text, recognise.scientific(text) or scientific_name(text) or text)
    if not found:
        # The notice gets a button that sends the same choice again, with add_species.
        flash([tr("“{name}” is not in your database yet.", name=text), text], "unknown")
    return found


def update_place_files(photos: list[int], in_trips: list[int]) -> None:
    """The places you chose, also in the files. Says so if that did not work everywhere."""
    problems = place_files.update(g.db, photos, in_trips)
    if problems:
        flash(trn(len(problems), "{count} file did not change, so there the location is only right in the app: {problems}.",
                  "{count} files did not change, so there the location is only right in the app: {problems}.",
                  problems="; ".join(problems[:3])), "error")


def link_to(species: sqlite3.Row) -> None:
    """A notice that takes you to the bird, for who wants to see it."""
    flash([tr("View this species"), url_for("species.detail", species_id=species["id"])], "link")


def _add_recognised(number: int) -> sqlite3.Row:
    """A bird that the model knows but you did not have yet."""
    return _add_species(*recognise.label(number, in_dutch(g.db)))


def _add_species(name: str, scientific: str) -> sqlite3.Row:
    """If you have it under another name, you get that one."""
    known = g.db.execute("SELECT id, name, key FROM species WHERE key = ?", [scientific]).fetchone()
    if known:
        return known
    g.db.execute("INSERT INTO species (key, name, source) VALUES (?, ?, 'hand')", [scientific, name])
    added = g.db.execute("SELECT id, name, key FROM species WHERE key = ?", [scientific]).fetchone()
    g.added_species = added["id"]
    return added


def store_upload(name: str, raw: bytes) -> int:
    """Keeps an added photo in our own folder, unless we already know it."""
    known = g.db.execute("SELECT id FROM photos WHERE sha = ? AND missing = 0",
                         [geotag.original_sha(io.BytesIO(raw))]).fetchone()
    if known:
        return known["id"]
    stem = secure_filename(name).rsplit(".", 1)[0] or "photo"
    path = organise.claim(legacy.inside(data_folder(), "own-photos"), stem, formats.suffix_for(name))
    try:
        path.write_bytes(raw)
        photo_id = scan.add_file(g.db, data_folder(), path, chosen=True)[0]
    except Exception:
        path.unlink()
        raise
    if places.enabled(g.db):
        places.read_one(g.db, one("photos", photo_id))
    return photo_id


def will_change(ids: list[int], text: str) -> None:
    """Remembers how the photos are now, and reports what happens with a button to undo it."""
    history.remember(g.db, ids, text, g.pop("added_species", None))
    flash(text, "undo")


def go_back(otherwise: str):
    """To the page where you pressed a button, with what came after the question mark."""
    came = urlsplit(request.referrer or "")
    return redirect(f"{came.path}?{came.query}" if came.query else came.path or otherwise)


def checked_numbers(name: str) -> list[int]:
    return [int(i) for i in dict.fromkeys(request.form.getlist(name)) if i.isdigit()]


def checked_photos() -> list[sqlite3.Row]:
    return [one("photos", i) for i in checked_numbers("photo")]


def show_file(path: Path) -> Response:
    """Shows a file in Finder or Explorer. The answer is for reveal.js."""
    if not path.is_file():
        return jsonify(problem=tr("This file is no longer there."))
    try:
        desktop.reveal(path)
    except (OSError, desktop.subprocess.SubprocessError) as error:
        return jsonify(problem=tr("The folder did not open: {error}.", error=error))
    return jsonify(problem="")


def assign(photo: sqlite3.Row, species_id: int) -> None:
    sighting = match.nearest_sighting(g.db, photo, species_id)
    g.db.execute("UPDATE photos SET species_id=?, sighting_id=?, status='confirmed' WHERE id=?",
                 [species_id, sighting, photo["id"]])


def save_and_tidy(ids: list[int]) -> None:
    """Saves, and then puts the files in their place."""
    g.db.commit()
    if job().running:
        return  # the running task tidies up itself at the end
    result = organise.tidy(g.db, data_folder(), ids)
    if result.problems:
        flash(result.text(), "error")
