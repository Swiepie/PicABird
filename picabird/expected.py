"""Which birds you can expect at a place in a week of the year, on your own computer and without internet.

The model was made from millions of sightings. Its score follows how often people see a species there: near 1 for a
blackbird in Belgium, 0.1 for a bird on one in 300 lists, and almost 0 for one that does not occur.

Model: BirdNET Geomodel by the BirdNET team (Apache 2.0), https://github.com/birdnet-team/geomodel.
"""
import json
import sqlite3
from datetime import date
from functools import cache, lru_cache
from pathlib import Path
from statistics import median

from . import models
from .spot import libraries

FOLDER = Path(__file__).parent / "model"
MODEL = FOLDER / "expected.onnx"
WEEKS = 48               # four in every month
SELDOM = 0.1             # below this the bird is a surprise
# Added to every score, so a rare bird that is recognised well can still win. Measured on 652 photos of common species
# and 292 of rarer ones: with less, more of the rare ones end up below a common bird.
LEAST = 0.05
NEAR_IN_TIME = 3         # days: a sighting this close says where you were


def available() -> bool:
    return libraries() is not None and MODEL.is_file()


@cache
def _numbers() -> dict[str, int]:
    """The place of a scientific name, as in species.json, in the answer of the model."""
    return json.loads((FOLDER / "expected.json").read_text("utf-8"))


def week(day: str) -> int:
    when = date.fromisoformat(day)
    return (when.month - 1) * 4 + min((when.day - 1) // 7, 3) + 1


@lru_cache(maxsize=500)
def _scores(lat: float, lng: float, when: int | None):
    np = libraries().numpy
    weeks = [when] if when else range(1, WEEKS + 1)
    session = models.session(MODEL)
    question = np.array([(lat, lng, each) for each in weeks], "float32")
    return session.run(None, {session.get_inputs()[0].name: question})[0].max(axis=0)


def scores(place: tuple[float, float], day: str | None) -> dict[str, float]:
    """Per scientific name how much you can expect it, from 0 to 1. Without a day: in its best week."""
    # A tenth of a degree is about 10 km. The model knows no smaller differences, and this way it answers only once.
    found = _scores(round(place[0], 1), round(place[1], 1), week(day) if day else None)
    return {name: float(found[number]) for name, number in _numbers().items()}


def place_of(db: sqlite3.Connection, photos: list) -> tuple[float, float] | None:
    """Where these photos were taken: as stored in a photo, else where you were around that day, else where you usually are."""
    for photo in photos:
        if photo["lat"] is not None and photo["lng"] is not None:
            return photo["lat"], photo["lng"]
    day = next((photo["day"] for photo in photos if photo["day"]), None)
    if day:
        near = db.execute(
            "SELECT lat, lng, ABS(julianday(day) - julianday(?1)) AS away FROM sightings "
            "WHERE lat IS NOT NULL AND lng IS NOT NULL AND day BETWEEN date(?1, ?2) AND date(?1, ?3) ORDER BY away",
            [day, f"-{NEAR_IN_TIME} days", f"+{NEAR_IN_TIME} days"]).fetchall()
        near = [row for row in near if row["away"] == near[0]["away"]]
        if near:
            return _middle(near)
    return _middle(db.execute("SELECT lat, lng FROM sightings WHERE lat IS NOT NULL AND lng IS NOT NULL").fetchall())


def _middle(rows: list) -> tuple[float, float] | None:
    """The middle one and not the average, so one far trip does not move it."""
    return (median(row["lat"] for row in rows), median(row["lng"] for row in rows)) if rows else None
