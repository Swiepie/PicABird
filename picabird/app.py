"""Puts the app together. It only listens on this computer."""
import os
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, g, request
from markupsafe import Markup

from . import backup, desktop, formats, keys, language, looks, trash, web
from .db import connect, data_dir, prepare
from .jobs import Job
from .language import tr, trn
from .online import Downloader
from .pages import add, album, cleanup, data, location, photos, review, settings, species, trip, tutorial, website
from .trips import Reader


YEAR = 365 * 24 * 60 * 60


def _keep_files(app: Flask) -> None:
    """The window keeps styles and scripts, instead of asking for all of them again on every page.

    The address holds when the file was changed, so a new version of the app is seen at once.
    """
    def path_of(endpoint: str, values: dict) -> Path | None:
        if endpoint == "static":
            return Path(app.static_folder, values["filename"])
        return language.TEXTS if endpoint == "settings.texts" else None

    @app.url_defaults
    def add_version(endpoint, values):
        path = path_of(endpoint, values)
        if path and path.is_file():
            found = path.stat()
            values["v"] = f"{found.st_mtime_ns:x}-{found.st_size:x}"

    @app.after_request
    def keep(response):
        # The texts are empty in English; never keep those for Dutch.
        if "v" in request.args and response.status_code < 400 and (
                request.endpoint == "static" or language.current == language.DUTCH and request.endpoint == "settings.texts"):
            response.cache_control.no_cache = None
            response.cache_control.max_age = YEAR
            response.cache_control.immutable = True
        return response


def create_app(folder: Path | None = None, download: bool = False) -> Flask:
    """`download`: may the app fetch your online photos?"""
    folder = (folder or data_dir()).resolve()
    prepare(folder)
    with closing(connect(folder)) as db:
        language.load(db)
    app = Flask(__name__)
    # Only for the short notices; there is no sign-in.
    app.secret_key = os.urandom(24)
    job = Job(folder)
    app.config.update(DATA=folder, MAX_CONTENT_LENGTH=8 * 1024 ** 3, JOB=job,
                      DOWNLOADER=Downloader(folder, job, allowed=download), TRIPS=Reader(folder), DATASET=website.Kept(folder),
                      BACKUP=backup.Keeper(folder))
    app.add_template_filter(web.short_date, "day")
    app.jinja_env.globals.update(tr=tr, trn=trn, photo_kinds=",".join(formats.READABLE))
    for page in (species, website, review, add, cleanup, photos, data, settings, trip, album, location, tutorial):
        app.register_blueprint(page.bp)
    _keep_files(app)

    @app.before_request
    def open_database():
        # Another website may not do anything in this app through your browser.
        if urlsplit(f"//{request.host}").hostname not in ("127.0.0.1", "localhost"):
            abort(403)
        origin = request.headers.get("Origin")
        if request.method == "POST" and origin and urlsplit(origin).netloc != request.host:
            abort(403)
        g.db = connect(folder)

    @app.teardown_request
    def close_database(_):
        if "db" in g:
            g.pop("db").close()

    @app.context_processor
    def for_every_page():
        if "db" not in g:
            return {}
        chosen = looks.load(g.db)
        waiting = g.db.execute("SELECT COUNT(*) FROM photos WHERE status='new' AND missing=0").fetchone()[0]
        return {"waiting": waiting, "all_species": web.all_species, "keys": keys.load(g.db),
                "window": desktop.style(), "window_problem": desktop.problem, "news": job.news is not None,
                "trash": tr(trash.NAME), "file_manager": tr(desktop.FILE_MANAGER), "style": chosen["style"],
                "language": language.current, "languages": language.LANGUAGES, "tutorial": tutorial.wanted(g.db),
                "own_looks": Markup(looks.css(chosen))}

    return app
