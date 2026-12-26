"""The tutorial: a page to practise on, with drawn photos. The steps themselves are in static/tutorial.js."""
import sqlite3

from flask import Blueprint, g, render_template

from ..db import set_setting, setting
from ..language import tr
from ..match import Suggestion

bp = Blueprint("tutorial", __name__, url_prefix="/tutorial")


def wanted(db: sqlite3.Connection) -> bool:
    """Starts by itself as long as the app is empty and you have not finished or closed it."""
    return not setting(db, "tutorial") and not db.execute(
        "SELECT EXISTS (SELECT 1 FROM species) OR EXISTS (SELECT 1 FROM photos)").fetchone()[0]


@bp.get("")
def index():
    """Looks like Review, but nothing on it is in the database."""
    kingfisher, robin, bullfinch = tr("Common Kingfisher"), tr("European Robin"), tr("Eurasian Bullfinch")

    def birds(*rows):
        # Without a species_id, so a button can never point at a bird of your own.
        return [Suggestion(None, name, 0, reason, strength, number)
                for number, (name, reason, strength) in enumerate(rows, 1)]
    return render_template("tutorial.html", series=[
        {"photos": ["kingfisher-1", "kingfisher-2", "robin"], "right": 2, "time": "09:14", "suggestions": birds(
            (robin, tr("looks like it"), "possible"), (kingfisher, tr("looks like it"), "possible"),
            (bullfinch, tr("does not look like it"), "weak"))},
        {"photos": ["robin"], "right": 1, "time": "09:14", "suggestions": birds(
            (robin, tr("recognised"), "strong"), (bullfinch, tr("does not look like it"), "weak"))},
    ])


@bp.post("/done")
def done():
    set_setting(g.db, "tutorial", "done")
    g.db.commit()
    return "", 204
