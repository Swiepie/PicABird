"""Data: loading an export, reading in photos, organising and taking them along."""
import io
import shutil
from contextlib import closing
from datetime import date
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.utils import secure_filename

from .. import backup, desktop, exports, language, match, online, organise, places, recognise, scan, transfer
from .. import export_photos as exporter
from ..db import connect, set_setting, setting
from ..jobs import Stopped
from ..language import tr, trn
from ..web import data_folder, downloader, go_back, job, plural

LONGEST_WAIT = 20  # seconds, for the first page when the app opens; in a browser nobody says when that is there

bp = Blueprint("data", __name__, url_prefix="/data")


def _back():
    return redirect(url_for("data.index"))


def _start(title: str, work):
    if not job().start(title, work):
        flash(tr("A task is already running."), "error")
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
        backups=[(path.name, *backup.moment(path)) for path in backup.files(data_folder())],
        backup_problem=current_app.config["BACKUP"].problem,
        unsorted=organise.waiting(g.db, data_folder()), names=organise.names(g.db),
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
        for field, read, label in (
                ("csv", exports.import_csv, lambda count: trn(count, "{count} bird sighting", "{count} bird sightings")),
                ("kml", exports.import_kml, lambda count: trn(count, "{count} photo link", "{count} photo links"))):
            upload = request.files.get(field)
            if upload and upload.filename:
                raw = upload.read()
                parts.append(label(read(g.db, raw)))
                stem = secure_filename(upload.filename).rsplit(".", 1)[0] or "export"
                files.append((f"{stem}.{field}", raw))
        if not parts:
            raise exports.ImportFailed(tr("Choose a file first."))
    except exports.ImportFailed as error:
        g.db.rollback()
        flash(str(error), "error")
        return _back()
    g.db.commit()
    for name, raw in files:  # kept for the download
        (data_folder() / "export" / name).write_bytes(raw)
    downloader().start(g.db)
    flash(tr("{what} loaded.", what=tr(" and ").join(parts)))
    return _back()


@bp.post("/folder")
def add_folder():
    path = request.form.get("path", "").strip().strip('"')
    if "pick" in request.form:
        try:
            path = desktop.choose_folder()
        except Exception:
            flash(tr("The dialog did not open. Paste the path of your folder in the field."), "error")
            return _back()
    if path:
        folder = Path(path).expanduser()
        if folder.is_absolute() and folder.is_dir():
            g.db.execute("INSERT OR IGNORE INTO folders VALUES (?)", [str(folder)])
            g.db.commit()
        else:
            flash(tr("The folder “{folder}” does not exist.", folder=path), "error")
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
        flash(tr("Saved."))
    except ValueError:
        flash(tr("Enter a whole number of minutes."), "error")
    return _back()


def _reader(data: Path, folders: list[str], found=None, after=None):
    """The work of reading in photos. `found(db, count)` hears about new photos before recognition starts."""
    def work(db, progress):
        if after:
            after.wait(LONGEST_WAIT)
        result = scan.scan(db, data, folders, progress)
        linked = match.link_online(db)
        db.commit()
        if found:
            found(db, result["new"])
        text = trn(result["total"], "{count} photo checked, {new} new.", "{count} photos checked, {new} new.", new=result["new"])
        if linked:
            text += " " + tr("{count} recognised as your online photo.", count=linked)
        if result["failed"]:
            text += " " + tr("{count} not readable: {problems}.", count=len(result["failed"]),
                             problems="; ".join(result["failed"][:3]))
        if result["offline"]:
            text += " " + tr("Not found: {folders}.", folders=", ".join(result["offline"]))
        places.run(db, progress)
        text += _recognise(db, progress)
        text += " " + organise.tidy(db, data, progress=progress).text()
        recognise.catch_up(db, progress)
        return text.strip()
    return work


def read_new_photos(app, after=None) -> None:
    """When the app opens: check whether photos were added, and carry on recognising where we stopped last time.

    That keeps the whole computer busy, so it waits for `after`: the first page goes first."""
    work_on, folder = app.config["JOB"], app.config["DATA"]
    with closing(connect(folder)) as db:
        folders = [row["path"] for row in db.execute("SELECT path FROM folders ORDER BY path")]
        unread = places.waiting(db)  # also photos you added without a folder
    if not folders and not unread:
        return

    def found(db, count):
        if not count:
            work_on.news = None
            return
        waiting = db.execute("SELECT COUNT(*) FROM photos WHERE status = 'new' AND missing = 0").fetchone()[0]
        work_on.news = trn(count, "{count} new photo found.", "{count} new photos found.")
        if waiting:
            work_on.news += " " + trn(count, "You will find it in Review.", "You will find them in Review.")
    work_on.news = ""
    work_on.start(tr("Scanning photos"), _reader(folder, folders, found, after))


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
        flash(tr("Add a folder first."), "error")
        return _back()
    return _start(tr("Scanning photos"), _reader(data, folders))


def _recognise(db, progress, named: bool = False) -> str:
    count = recognise.run(db, progress, named)
    return " " + tr("Bird recognition looked at {photos}.", photos=plural(count)) if count else ""


@bp.post("/recognise")
def start_recognise():
    named = "named" in request.form  # for Possible mistakes: the photos that have a bird already
    return _start(tr("Recognising birds"), lambda db, progress: _recognise(db, progress, named).strip()
                  or tr("Everything had been looked at already."))


@bp.post("/organise")
def start_organise():
    data = data_folder()
    turn_on = request.form.get("action") != "off"

    def work(db, progress):
        set_setting(db, "organise", "1" if turn_on else "0")
        db.commit()
        result = organise.tidy(db, data, progress=progress) if turn_on else organise.undo(db, progress)
        return result.text() or tr("Everything was in place already.")
    return _start(tr("Moving photos"), work)


@bp.post("/photos")
def export_photos():
    """All photos, the good ones, the hearts, one species, or what you ticked or filtered."""
    keys = {f"p{i}" for i in request.form.getlist("photo")} | {f"o{i}" for i in request.form.getlist("online")}
    keys |= {f"t{i}" for i in request.form.getlist("trip")}
    keys |= set(request.form.get("keys", "").split(",")) - {""}
    what = request.form.get("what", "")
    what = what if what in ("all", "good", "hearts") else "chosen"
    items, without = exporter.choose(g.db, data_folder(), what, request.form.get("species_id", type=int), keys)
    back = go_back(url_for("data.index"))
    missing = " " + trn(without, "{count} photo has no file yet.", "{count} photos have no file yet.") if without else ""
    if not items:
        flash(tr("There are no photos to export.") + missing, "error")
        return back
    if not desktop.has_window():
        return send_file(exporter.to_zip(items), mimetype="application/zip", as_attachment=True,
                         download_name=f"{exporter.folder_name()}.zip")
    try:
        folder = desktop.choose_folder()
    except Exception:
        flash(tr("The dialog did not open."), "error")
        return back
    if not folder:
        return back
    return _start(tr("Exporting photos"), lambda db, progress: exporter.to_folder(items, Path(folder), progress) + missing)


def _download_name() -> str:
    return f"picabird-{date.today().isoformat()}.zip"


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
            flash(tr("Saved as {path}.", path=path))
        except OSError as error:
            flash(tr("Saving failed: {error}.", error=error.strerror or error), "error")
    return _back()


@bp.post("/load")
def load_download():
    upload = request.files.get("zip")
    if not upload or not upload.filename:
        flash(tr("Choose a file first."), "error")
    elif job().running:
        flash(tr("A task is already running."), "error")
    else:
        try:
            linked = transfer.load(g.db, data_folder(), upload.stream)
            downloader().start(g.db)
            flash(tr("Loaded: {photos} with a bird. Add your photo folder below and read it in; "
                     "the photos then get their bird by themselves.", photos=plural(linked)))
        except exports.ImportFailed as error:
            g.db.rollback()
            flash(str(error), "error")
    return _back()


@bp.post("/backup")
def make_backup():
    try:
        made = current_app.config["BACKUP"].make()
        flash(tr("Backup made.") if made else tr("Nothing has changed since the last backup."))
    except OSError as error:
        flash(tr("Saving failed: {error}.", error=error.strerror or error), "error")
    return _back()


@bp.post("/backup/restore")
def restore_backup():
    """First makes a backup of how it is now, so you can always go back."""
    data, keeper, online_photos = data_folder(), current_app.config["BACKUP"], downloader()
    path = next((path for path in backup.files(data) if path.name == request.form.get("backup")), None) or abort(404)

    def work(db, progress):
        content = io.BytesIO(path.read_bytes())  # before the new one makes room for itself
        keeper.make()
        try:
            transfer.load(db, data, content, same_computer=True)
        except exports.ImportFailed as error:
            raise Stopped(tr("This backup is damaged. Choose another one.")) from error
        language.load(db)
        online_photos.start(db)
        text = tr("Backup restored.")
        folders = [row["path"] for row in db.execute("SELECT path FROM folders ORDER BY path")]
        # The files follow: a photo that has its bird again goes to the folder "birds".
        return f"{text} {_reader(data, folders)(db, progress)}" if folders else text
    return _start(tr("Restoring backup"), work)
