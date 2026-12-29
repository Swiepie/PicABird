"""The pages of the Observation visualiser: map, locations, photos, overview and table.

The browser filters and counts; the code for that is in frontend/. The data from the database comes from here.
"""
import json
import threading
import time
from contextlib import closing
from pathlib import Path

from flask import Blueprint, Response, current_app, g, redirect, render_template, request, url_for
from markupsafe import Markup

from .. import language
from ..db import connect
from ..language import tr
from ..web import find_species, split_place

bp = Blueprint("website", __name__)

STAND_IN = -10**9  # the numbers from here down are not of real sightings
NEAR = 0.001  # degrees
# What _own() needs. Never p.*, because the recognition of all photos together is large.
OWN = "p.id, p.online_id, p.sighting_id, p.good, p.heart, p.day, p.taken, p.lat, p.lng, p.location"

QUICK = 0.3  # seconds; within that you do not notice that the page waits for its data
LONGEST_WAIT = 5  # seconds, for the first page when the app opens
LARGE = 4_000_000  # letters; with more, drawing the page itself takes long too


class Kept:
    """The last answers of dataset(), until something changes in the database."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.lock = threading.Lock()
        self.watch = None
        self.version = None
        self.answers: dict[tuple, str] = {}
        self.took: dict[tuple, float] = {}

    def _refresh(self) -> None:
        # This number changes with every change by another connection. So this one must stay open and never write.
        self.watch = self.watch or connect(self.folder, check_same_thread=False)
        version = self.watch.execute("PRAGMA data_version").fetchone()[0]
        if version != self.version:
            self.version, self.answers = version, {}

    def get(self, *question) -> str:
        """The answer as JSON."""
        with self.lock:
            self._refresh()
            if question not in self.answers:
                start = time.monotonic()
                self.answers[question] = json.dumps(_dataset(*question[1:]), ensure_ascii=False, separators=(",", ":"))
                self.took[question] = time.monotonic() - start
            return self.answers[question]

    def quickly(self, *question) -> str | None:
        """The answer, or None if you would notice the wait: then the page shows its outline first."""
        with self.lock:
            self._refresh()
            ready = question in self.answers or self.took.get(question, QUICK) < QUICK
        answer = self.get(*question) if ready else None
        return answer if answer and len(answer) < LARGE else None


def prepare(app, after=None) -> None:
    """Fetches the data when the app opens, so the first page with it does not have to wait either."""
    def work():
        if after:
            after.wait(LONGEST_WAIT)
        with app.test_request_context(), closing(connect(app.config["DATA"])) as g.db:
            for loose, places in ((True, False), (False, True), (False, False)):
                app.config["DATASET"].get(language.current, loose, places)
    threading.Thread(target=work, daemon=True).start()


def _page(template: str, loose: bool = False, places: bool = False) -> str:
    """With the data already in it if that is quick, so the page is complete the first time you see it."""
    data = current_app.config["DATASET"].quickly(language.current, loose, places)
    url = url_for("website.dataset", loose=1 if loose else None, places=1 if places else None)
    # In a script element only "<" can do harm.
    return render_template(template, data_url=url, data=data and Markup(data.replace("<", "\\u003c")))


@bp.get("/map")
def map_page():
    return _page("map.html", places=True)


@bp.get("/species/table")
def table():
    return _page("table.html")


@bp.get("/locations")
def places():
    return _page("locations.html")


@bp.get("/location")
def place():
    """One area (?g=) or sub-area (?l=)."""
    return _page("location.html")


@bp.get("/photos")
def photos():
    return _page("photos.html", loose=True)


@bp.get("/overview")
def overview():
    return _page("overview.html")


@bp.get("/species/find")
def species():
    """The pages know a species by its scientific name (?s=)."""
    found = find_species(request.args.get("s", ""))
    return redirect(url_for("species.detail", species_id=found["id"]) if found else url_for("species.index"))


@bp.get("/website/data")
def dataset():
    return Response(current_app.config["DATASET"].get(language.current, "loose" in request.args, "places" in request.args),
                    mimetype="application/json")


def _dataset(with_loose: bool, with_places: bool) -> dict:
    """Everything in the form of frontend/ts/models/types.ts.

    `loose`: for Photos, also the photos with a bird but without a sighting. They get a stand-in sighting without a
    place, which the other pages must not count.
    `places`: for the map, where the place stored in a photo stands in for a missing one.
    """
    on_map = with_places
    loose = g.db.execute(f"SELECT {OWN}, s.key FROM kept p JOIN species s ON s.id = p.species_id "
                         "LEFT JOIN sightings g ON g.id = p.sighting_id WHERE g.id IS NULL AND p.missing = 0 "
                         f"{'AND p.lat IS NOT NULL ' if on_map else ''}"
                         "ORDER BY p.good DESC, p.taken").fetchall() if on_map or with_loose else []
    keys = {row["key"] for row in loose}
    species = [{"id": row["key"], "name": row["name"], "family": row["family"] or tr("Unknown"),
                "hybrid": " x " in row["key"] or "×" in row["key"]}
               for row in g.db.execute("SELECT *, id IN (SELECT species_id FROM sightings) AS seen FROM species")
               if row["seen"] or row["key"] in keys]
    sightings = [{"id": row["ext_id"] or -row["id"], "speciesId": row["key"], "locationId": row["place"] or tr("No location"),
                  "date": row["day"], "time": row["time"], "count": row["count"], "lat": row["lat"], "lng": row["lng"]}
                 for row in g.db.execute("SELECT g.*, s.key FROM sightings g JOIN species s ON s.id = g.species_id")]
    if on_map:
        _fill_places(sightings)
    places = []
    for name in sorted({row["locationId"] for row in sightings}):
        area, part = split_place(name)
        places.append({"id": name, "area": area, "subarea": part})
    stand_ins: list[dict] = []
    near: dict[tuple, list[dict]] = {}
    photos = _photos()
    for row in loose:
        # On the map, photos of the same bird and day within about 100 metres share one point.
        same = near.setdefault((row["key"], row["day"]), [])
        stand_in = next((s for s in same if abs(s["lat"] - row["lat"]) < NEAR and abs(s["lng"] - row["lng"]) < NEAR),
                        None) if on_map else None
        if not stand_in:
            stand_in = {"id": STAND_IN - row["id"], "speciesId": row["key"], "locationId": "", "date": row["day"] or "",
                        "time": (row["taken"] or "")[11:16], "count": 0, "lat": row["lat"] if on_map else None,
                        "lng": row["lng"] if on_map else None, "fromPhoto": on_map, **(_chosen(row) if on_map else {})}
            same.append(stand_in)
            stand_ins.append(stand_in)
        photos.append(_own(row, stand_in["id"]))
    sightings += stand_ins
    return {"species": species, "locations": places, "sightings": sightings, "photos": photos}


def _fill_places(sightings: list[dict]) -> None:
    """A sighting without a place, for example one you entered yourself, gets that of its photo; a good one first.

    A place you chose for a photo yourself also goes before that of the sighting.
    """
    found = {row["ext_id"] or -row["sighting_id"]: row for row in g.db.execute(
        "SELECT p.sighting_id, p.lat, p.lng, p.location, g.ext_id FROM kept p JOIN sightings g ON g.id = p.sighting_id "
        "WHERE p.lat IS NOT NULL AND p.missing = 0 AND (g.lat IS NULL OR g.lng IS NULL OR p.location IS NOT NULL) "
        "ORDER BY p.location IS NOT NULL, p.good, p.taken DESC")}
    for sighting in sightings:
        if sighting["id"] in found:
            row = found[sighting["id"]]
            sighting.update(lat=row["lat"], lng=row["lng"], fromPhoto=True, **_chosen(row))


def _chosen(row) -> dict:
    """The name of a place you chose yourself; empty if you only chose a point."""
    return {} if row["location"] is None else {"chosenPlace": row["location"]}


def _own(row, sighting_id: int) -> dict:
    """A photo on your computer."""
    return {"id": row["online_id"] or -row["id"], "sightingId": sighting_id,
            "small": url_for("photos.image", photo_id=row["id"]),
            "large": url_for("photos.image", photo_id=row["id"], large=1),
            "page": url_for("photos.detail", photo_id=row["id"]), "good": bool(row["good"]),
            "heart": bool(row["heart"]), "key": f"p{row['id']}"}


def _photos() -> list[dict]:
    """If an online photo is also on your computer, we show the one on your computer."""
    result = [_own(row, row["ext_id"] or -row["sighting_id"])
              for row in g.db.execute(
                  f"SELECT {OWN}, g.ext_id FROM kept p JOIN sightings g ON g.id = p.sighting_id "
                  "WHERE p.species_id IS NOT NULL AND p.missing = 0 ORDER BY p.good DESC, p.taken")]
    here = {photo["id"] for photo in result}
    result += [{"id": row["id"], "sightingId": row["ext_id"] or -row["sighting_id"],
                "small": url_for("photos.online_image", online_id=row["id"]),
                "large": url_for("photos.online_image", online_id=row["id"], large=1),
                "page": row["link"], "good": True, "heart": bool(row["heart"]), "key": f"o{row['id']}"}
               for row in g.db.execute("SELECT o.id, o.link, o.heart, o.sighting_id, g.ext_id FROM online_photos o "
                                       "JOIN sightings g ON g.id = o.sighting_id WHERE o.removed = 0 AND o.id NOT IN "
                                       "(SELECT online_id FROM photos WHERE online_id IS NOT NULL AND status = 'aside' "
                                       "AND trashed IS NULL) ORDER BY o.id")
               if row["id"] not in here]
    return result
