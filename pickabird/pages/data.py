"""Data: loading an export, reading in photos, organising and taking them along."""
import shutil
from contextlib import closing
from datetime import date
from pathlib import Path

from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.utils import secure_filename

from .. import desktop, exports, match, online, organise, recognise, scan, transfer
from .. import export_photos as exporter
from ..db import connect, set_setting, setting
from ..web import data_folder, downloader, go_back, job, plural

bp = Blueprint("data", __name__, url_prefix="/data")


def _back():
    return redirect(url_for("data.index"))


def _start(title: str, work):
    if not job().start(title, work):
        flash("A task is already running.", "error")
    return _back()


def _folders() -> list[str]:
    return [row["path"] for row in g.db.execute("SELECT path FROM folders ORDER BY path")]


@bp.get("")
def index():
    counts = g.db.execute(
        "SELECT (SELECT COUNT(*) FROM sightings) AS sightings, (SELECT COUNT(*) FROM species) AS species, "
        "(SELECT COUNT(*) FROM kept) AS photos, (SELECT COUNT(*) FROM kept WHERE species_id IS NOT NULL) AS named, "
        "(SELECT COUNT(*) FROM online_photos) AS online").fetchone()
    return render_template(
        "data.html", counts=counts, folders=_folders(), download=_download_state(), job=job().state,
        picker=desktop.has_window(), data=data_folder(), offset=setting(g.db, "clock_offset", "0"),
        recognising=recognise.available(), organising=organise.enabled(g.db),
        unsorted=organise.waiting(g.db, data_folder()),
        originals=sorted(path.name for path in (data_folder() / "export").iterdir()))


@bp.get("/task")
def job_state():
    return jsonify(job().state)


def _download_state() -> dict:
    total = g.db.execute("SELECT COUNT(*) FROM online_photos WHERE removed = 0").fetchone()[0]
    left = len(online.pending(g.db, data_folder()))
    removed = g.db.execute("SELECT COUNT(*) FROM online_photos WHERE removed = 1").fetchone()[0]
    return {"removed": removed, "done": total - left, "total": total, "running": downloader().running,
            "problem": downloader().problem}


@bp.get("/online")
def download_state():
    return jsonify(_download_state())


@bp.post("/online")
def switch_download():
    downloader().switch(g.db, on=request.form.get("action") != "off")
    return _back()


@bp.post("/online/back")
def restore_online():
    """Shows and downloads again what you deleted among your online photos."""
    g.db.execute("UPDATE online_photos SET removed = 0")
    g.db.commit()
    downloader().start(g.db)
    return _back()


@bp.post("/export")
def import_export():
    parts, files = [], []
    try:
        for field, read, label in (("csv", exports.import_csv, "bird sighting"),
                                   ("kml", exports.import_kml, "photo link")):
            upload = request.files.get(field)
            if upload and upload.filename:
                raw = upload.read()
                count = read(g.db, raw)
                parts.append(f"{count} {label}{'' if count == 1 else 's'}")
                stem = secure_filename(upload.filename).rsplit(".", 1)[0] or "export"
                files.append((f"{stem}.{field}", raw))
        if not parts:
            raise exports.ImportFailed("Choose a file first.")
    except exports.ImportFailed as error:
        g.db.rollback()
        flash(str(error), "error")
        return _back()
    g.db.commit()
    for name, raw in files:  # kept for the download
        (data_folder() / "export" / name).write_bytes(raw)
    downloader().start(g.db)
    flash(" and ".join(parts) + " loaded.")
    return _back()


@bp.post("/folder")
def add_folder():
    path = request.form.get("path", "").strip().strip('"')
    if "pick" in request.form:
        try:
            path = desktop.choose_folder()
        except Exception:
            flash("The dialog did not open. Paste the path of your folder in the field.", "error")
            return _back()
    if path:
        folder = Path(path).expanduser()
        if folder.is_absolute() and folder.is_dir():
            g.db.execute("INSERT OR IGNORE INTO folders VALUES (?)", [str(folder)])
            g.db.commit()
        else:
            flash(f"The folder “{path}” does not exist.", "error")
    return _back()


@bp.post("/folder/remove")
def remove_folder():
    g.db.execute("DELETE FROM folders WHERE path = ?", [request.form.get("path", "")])
    g.db.commit()
    return _back()


@bp.post("/clock")
def clock():
    try:
        set_setting(g.db, "clock_offset", str(int(request.form.get("offset") or 0)))
        g.db.commit()
        flash("Saved.")
    except ValueError:
        flash("Enter a whole number of minutes.", "error")
    return _back()


def _reader(data: Path, folders: list[str], found=None):
    """The work of reading in photos. `found(db, count)` hears about new photos before recognition starts."""
    def work(db, progress):
        result = scan.scan(db, data, folders, progress)
        linked = match.link_online(db)
        db.commit()
        if found:
            found(db, result["new"])
        text = f"{result['total']} photo{'' if result['total'] == 1 else 's'} checked, {result['new']} new."
        if linked:
            text += f" {linked} recognised as your online photo."
        if result["failed"]:
            text += f" {len(result['failed'])} not readable: " + "; ".join(result["failed"][:3]) + "."
        if result["offline"]:
            text += " Not found: " + ", ".join(result["offline"]) + "."
        text += _recognise(db, progress)
        return f"{text} {organise.tidy(db, data, progress=progress).text()}".strip()
    return work


def read_new_photos(app) -> None:
    """When the app opens: check whether photos were added, and carry on recognising where we stopped last time."""
    work_on, folder = app.config["JOB"], app.config["DATA"]
    with closing(connect(folder)) as db:
        folders = [row["path"] for row in db.execute("SELECT path FROM folders ORDER BY path")]
    if not folders:
        return

    def found(db, count):
        if not count:
            work_on.news = None
            return
        waiting = db.execute("SELECT COUNT(*) FROM photos WHERE status = 'new' AND missing = 0").fetchone()[0]
        work_on.news = f"{count} new {'photo' if count == 1 else "photos"} found."
        if waiting:
            work_on.news += f" You will find {'it' if count == 1 else 'them'} in Review."
    work_on.news = ""
    work_on.start("Scanning photos", _reader(folder, folders, found))


@bp.post("/news")
def news():
    """The notice about new photos, once. Without a notice the page knows whether to keep waiting."""
    text = job().news
    if text or not job().running:
        job().news = None
    waiting = g.db.execute("SELECT COUNT(*) FROM photos WHERE status='new' AND missing=0").fetchone()[0]
    return jsonify(text=text or "", wait=job().news is not None, waiting=waiting)


@bp.post("/scan")
def start_scan():
    folders, data = _folders(), data_folder()
    if not folders:
        flash("Add a folder first.", "error")
        return _back()
    return _start("Scanning photos", _reader(data, folders))


def _recognise(db, progress) -> str:
    count = recognise.run(db, progress)
    return f" Bird recognition looked at {plural(count)}." if count else ""


@bp.post("/recognise")
def start_recognise():
    return _start("Recognising birds", lambda db, progress: _recognise(db, progress).strip() or "Everything had been looked at already.")


@bp.post("/organise")
def start_organise():
    data = data_folder()
    turn_on = request.form.get("action") != "off"

    def work(db, progress):
        set_setting(db, "organise", "1" if turn_on else "0")
        db.commit()
        result = organise.tidy(db, data, progress=progress) if turn_on else organise.undo(db, progress)
        return result.text() or "Everything was in place already."
    return _start("Moving photos", work)


@bp.post("/photos")
def export_photos():
    """All photos, the good ones, the hearts, one species, or what you ticked or filtered."""
    keys = {f"p{i}" for i in request.form.getlist("photo")} | {f"o{i}" for i in request.form.getlist("online")}
    keys |= set(request.form.get("keys", "").split(",")) - {""}
    what = request.form.get("what", "")
    what = what if what in ("all", "good", "hearts") else "chosen"
    items, without = exporter.choose(g.db, data_folder(), what, request.form.get("species_id", type=int), keys)
    back = go_back(url_for("data.index"))
    missing = f" {plural(without)} {'has' if without == 1 else 'have'} no file yet." if without else ""
    if not items:
        flash(f"There are no photos to export.{missing}", "error")
        return back
    if not desktop.has_window():
        return send_file(exporter.to_zip(items), mimetype="application/zip", as_attachment=True,
                         download_name=f"{exporter.folder_name()}.zip")
    try:
        folder = desktop.choose_folder()
    except Exception:
        flash("The dialog did not open.", "error")
        return back
    if not folder:
        return back
    return _start("Exporting photos", lambda db, progress: exporter.to_folder(items, Path(folder), progress) + missing)


def _download_name() -> str:
    return f"pickabird-{date.today().isoformat()}.zip"


@bp.get("/download")
def download():
    return send_file(transfer.build(g.db, data_folder()), mimetype="application/zip", as_attachment=True,
                     download_name=_download_name())


@bp.post("/download")
def save_download():
    """In the app window you choose where the file goes, for example on your USB stick."""
    path = desktop.choose_save_path(_download_name())
    if path:
        try:
            with transfer.build(g.db, data_folder()) as source, open(path, "wb") as target:
                shutil.copyfileobj(source, target)
            flash(f"Saved as {path}.")
        except OSError as error:
            flash(f"Saving failed: {error.strerror or error}.", "error")
    return _back()


@bp.post("/load")
def load_download():
    upload = request.files.get("zip")
    if not upload or not upload.filename:
        flash("Choose a file first.", "error")
    elif job().running:
        flash("A task is already running.", "error")
    else:
        try:
            linked = transfer.load(g.db, data_folder(), upload.stream)
            downloader().start(g.db)
            flash(f"Loaded: {plural(linked)} with a bird. "
                  "Add your photo folder below and read it in; the photos then get their bird by themselves.")
        except exports.ImportFailed as error:
            g.db.rollback()
            flash(str(error), "error")
    return _back()
