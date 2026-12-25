"""The pages of the Observation visualiser: map, locations, photos, overview and table.

The browser filters and counts; the code for that is in frontend/. The data from the database comes from here.
"""
from flask import Blueprint, g, jsonify, redirect, render_template, request, url_for

from ..language import tr
from ..web import find_species, split_place

bp = Blueprint("website", __name__)


@bp.get("/map")
def map_page():
    return render_template("map.html")


@bp.get("/species/table")
def table():
    return render_template("table.html")


@bp.get("/locations")
def places():
    return render_template("locations.html")


@bp.get("/location")
def place():
    """One area (?g=) or sub-area (?l=)."""
    return render_template("location.html")


@bp.get("/photos")
def photos():
    return render_template("photos.html")


@bp.get("/overview")
def overview():
    return render_template("overview.html")


@bp.get("/species/find")
def species():
    """The pages know a species by its scientific name (?s=)."""
    found = find_species(request.args.get("s", ""))
    return redirect(url_for("species.detail", species_id=found["id"]) if found else url_for("species.index"))


@bp.get("/website/data")
def dataset():
    """Everything in the form of frontend/ts/models/types.ts."""
    species = [{"id": row["key"], "name": row["name"], "family": row["family"] or tr("Unknown"),
                "hybrid": " x " in row["key"] or "×" in row["key"]}
               for row in g.db.execute("SELECT * FROM species WHERE id IN (SELECT species_id FROM sightings)")]
    sightings = [{"id": row["ext_id"] or -row["id"], "speciesId": row["key"], "locationId": row["place"] or tr("No location"),
                  "date": row["day"], "time": row["time"], "count": row["count"], "lat": row["lat"], "lng": row["lng"]}
                 for row in g.db.execute("SELECT g.*, s.key FROM sightings g JOIN species s ON s.id = g.species_id")]
    places = []
    for name in sorted({row["locationId"] for row in sightings}):
        area, part = split_place(name)
        places.append({"id": name, "area": area, "subarea": part})
    return jsonify(species=species, locations=places, sightings=sightings, photos=_photos())


def _photos() -> list[dict]:
    """If an online photo is also on your computer, we show the one on your computer."""
    result = [{"id": row["online_id"] or -row["id"], "sightingId": row["ext_id"] or -row["sighting_id"],
               "small": url_for("photos.image", photo_id=row["id"]),
               "large": url_for("photos.image", photo_id=row["id"], large=1),
               "page": url_for("photos.detail", photo_id=row["id"]), "good": bool(row["good"]),
               "heart": bool(row["heart"]), "key": f"p{row['id']}"}
              for row in g.db.execute(
                  "SELECT p.*, g.ext_id FROM kept p JOIN sightings g ON g.id = p.sighting_id "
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
