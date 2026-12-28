"""Links photos to birds: first the same photo, then recognition, colour and time."""
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from itertools import groupby
from math import exp

from . import expected, recognise, weights
from .db import setting
from .images import distance, similarity
from .language import tr
from .names import in_dutch
from .weights import Weights

SAME_PHOTO = 40          # of the 256 bits; different photos are around 100
SAME_PHOTO_UNDATED = 24
BURST_GAP = 60           # seconds between photos in one series

COLOUR = 0.6             # how heavily the colours count, the rest is time
SAME_DAY = 0.375         # time score for a sighting without a time
HOUR = 3600
COMPARE_PER_SPECIES = 12  # per bird, only compare with the photos closest in time
STRONG, POSSIBLE = 0.6, 0.3
SAME_LOOK = 0.8          # beside another photo of the same bird: how heavily the bird itself counts, the rest is colour

# With recognition: a bird's share of the total.
SURE, LIKELY = 0.75, 0.25
NOT_SEEN = 0.03          # how heavily a bird counts that you did not enter that day
NOT_IN_DATABASE = 0.003  # often a distant cousin that does not occur here
NOT_IN_DATABASE_HERE = 0.01  # when we know what occurs here, such a cousin is already lower
UNKNOWN_CHANCE = 0.05    # for a species or hybrid the model does not know


def link_online(db: sqlite3.Connection) -> int:
    """Looks for the original on the computer for every downloaded online photo.

    Only the best match gets the link: the next one from the same series
    often looks almost as good, but is not the photo you chose.
    """
    linked = 0
    pairs = []
    photos = db.execute("SELECT * FROM photos WHERE status = 'new' AND missing = 0").fetchall()
    by_day: dict[str | None, list] = {}
    for photo in photos:
        by_day.setdefault(photo["day"], []).append(photo)
    online = db.execute(
        "SELECT o.*, s.day, s.species_id FROM only_online o JOIN sightings s ON s.id = o.sighting_id "
        "WHERE o.hash IS NOT NULL")
    for picture in online:
        for day, limit in ((picture["day"], SAME_PHOTO), (None, SAME_PHOTO_UNDATED)):
            for photo in by_day.get(day, []):
                bits = distance(photo["hash"], picture["hash"])
                if bits <= limit and similarity(photo["look"], picture["look"]) >= 0.6:
                    pairs.append((bits, photo["id"], picture["id"], picture["species_id"], picture["sighting_id"]))
    used: set = set()
    for _, photo_id, online_id, species_id, sighting_id in sorted(pairs):
        if ("p", photo_id) in used or ("o", online_id) in used:
            continue
        used |= {("p", photo_id), ("o", online_id)}
        db.execute("UPDATE photos SET species_id=?1, sighting_id=?2, online_id=?3, status='auto', good=1, "
                   "heart = heart OR (SELECT heart FROM online_photos WHERE id = ?3) WHERE id=?4",
                   [species_id, sighting_id, online_id, photo_id])
        linked += 1
    return linked


def seconds(a: str, b: str) -> float:
    return abs((datetime.fromisoformat(a) - datetime.fromisoformat(b)).total_seconds())


def clock_offset(db: sqlite3.Connection) -> float:
    """How many minutes the camera is ahead of the real time."""
    try:
        return float(setting(db, "clock_offset", "0"))
    except ValueError:
        return 0.0


def sighting_gap(photo: sqlite3.Row, sighting: sqlite3.Row, offset: float) -> float | None:
    """Seconds between photo and sighting, or None if either has no time."""
    if not photo["taken"] or not sighting["time"]:
        return None
    try:
        real = datetime.fromisoformat(photo["taken"]).timestamp() - offset * 60
        return abs(real - datetime.fromisoformat(f"{sighting['day']}T{sighting['time']}").timestamp())
    except ValueError:
        return None


def gap_text(value: float) -> str:
    if value < 90:
        return tr("{number} sec", number=round(value))
    if value < 5400:
        return tr("{number} min", number=round(value / 60))
    hours, tenths = divmod(round(value / 360), 10)
    return tr("{hours}.{tenths} hours", hours=hours, tenths=tenths)


def near_photo(gap: float) -> float:
    """Time score between two photos: after an hour a third is left."""
    return exp(-gap / HOUR)


def near_sighting(gap: float) -> float:
    """Time score for a sighting. The entered time is often not exact:

    within the hour the score stays high, with a slight preference for what is closer.
    """
    return 0.8 + 0.2 * exp(-gap / 900) if gap <= HOUR else 0.8 * exp(-(gap - HOUR) / HOUR)


def combine(weight: Weights, time_score: float, alike: float) -> float:
    """Colour and time together, between 0 and 1."""
    colour, time = COLOUR * weight.colour, (1 - COLOUR) * weight.time
    if not colour + time:
        return 0.5  # both off: every bird of that day counts equally
    return (colour * alike + time * time_score) / (colour + time)


def colour_text(alike: float) -> str:
    if alike >= 0.7:
        return tr("colours match good")
    return tr("colours match a little") if alike >= 0.4 else tr("colours match little")


@dataclass
class Suggestion:
    species_id: int | None   # None: not in the database yet, see `number`
    name: str
    score: float
    reason: str
    strength: str = "weak"
    number: int | None = None  # place in the list of the model


@dataclass
class Group:
    photos: list
    suggestions: list[Suggestion] = field(default_factory=list)


def _candidates(db: sqlite3.Connection, day: str | None):
    """Known photos and sightings to compare a photo of that day with."""
    known = ("SELECT p.*, s.name FROM photos p JOIN species s ON s.id = p.species_id "
             "WHERE p.status IN ('auto', 'confirmed', 'aside')")
    seen = ("SELECT o.look, g.id, g.species_id, g.day, g.time, s.name FROM sightings g "
            "JOIN species s ON s.id = g.species_id {} JOIN online_photos o ON o.sighting_id = g.id")
    if day:
        return (db.execute(known + " AND p.day = ?", [day]).fetchall(),
                db.execute(seen.format("LEFT") + " WHERE g.day = ?", [day]).fetchall())
    # Without a date only the appearance is left.
    return (db.execute(known + " AND p.good = 1").fetchall(),
            db.execute(seen.format("") + " WHERE o.look IS NOT NULL").fetchall())


def _score(photo: sqlite3.Row, known: list, seen: list, offset: float, weight: Weights) -> dict[int, tuple]:
    """Per bird the best (score, reason, name) for this photo."""
    best: dict[int, tuple] = {}
    # What you saw that day stays an option, even with score zero. Without a date something has to match.
    least = -1 if photo["taken"] else 0

    def offer(row, time_score, alike, reason):
        score = combine(weight, time_score, alike)
        if score > best.get(row["species_id"], (least,))[0]:
            best[row["species_id"]] = (score, reason, row["name"])

    if photo["taken"]:
        compared: Counter = Counter()
        timed = [(seconds(photo["taken"], other["taken"]), other) for other in known if other["taken"]]
        for gap, other in sorted(timed, key=lambda pair: pair[0]):
            compared[other["species_id"]] += 1
            if compared[other["species_id"]] <= COMPARE_PER_SPECIES:
                alike = similarity(photo["look"], other["look"])
                offer(other, near_photo(gap), alike, f"{tr('{time} from a photo', time=gap_text(gap))}, {colour_text(alike)}")
    else:
        for other in known:
            alike = similarity(photo["look"], other["look"])
            offer(other, 0, alike, f"{tr('no date')}, {colour_text(alike)}")

    for sighting in seen:
        alike = similarity(photo["look"], sighting["look"]) if sighting["look"] else 0
        colours = f", {colour_text(alike)}" if sighting["look"] else ""
        gap = sighting_gap(photo, sighting, offset)
        if not photo["taken"]:
            offer(sighting, 0, alike, tr("no date") + colours)
        elif gap is None:
            offer(sighting, SAME_DAY, alike, tr("seen on the same day") + colours)
        else:
            offer(sighting, near_sighting(gap), alike, tr("{time} from your sighting", time=gap_text(gap)) + colours)
    return best


def suggest(db: sqlite3.Connection, photos: list, limit: int = 6, new: int = 1,
            one_bird: bool = False) -> list[Suggestion]:
    """Suggestions for photos of one bird, the best first.

    `new` is how many species from outside your database may be added at most.
    `one_bird`: you said yourself that all photos show the same bird, so they all count. In a series from Review
    another bird can be in between: there only the photos with a box count, if you drew one.
    """
    weight = weights.load(db)
    boxed = [photo for photo in photos if photo["area"] and not one_bird]
    embeddings = [photo["embedding"] for photo in boxed or photos if photo["embedding"]]
    if embeddings and weight.recognition and recognise.available():
        # Without a date there is no sighting to go by, and equal colours say little about the bird: then only look at it.
        evidence = _evidence(db, [photo for photo in photos if photo["taken"]], weight)
        return _with_recognition(db, evidence, recognise.probabilities(embeddings), new, weight,
                                 _here(db, photos, weight))[:limit]

    evidence = _evidence(db, photos, weight)
    result = [Suggestion(species_id, name, score, reason) for species_id, (score, reason, name) in evidence.items()]
    result.sort(key=lambda s: -s.score)
    for index, item in enumerate(result):
        item.strength = "strong" if item.score >= STRONG else "possible" if item.score >= POSSIBLE else "weak"
        if not photos[0]["day"]:
            item.strength = "weak"
        # Two birds almost equally likely: then neither is sure.
        rival = result[1 if index == 0 else 0] if len(result) > 1 else None
        if item.strength == "strong" and rival and item.score - rival.score < 0.1:
            item.strength = "possible"
    return result[:limit]


def _evidence(db: sqlite3.Connection, photos: list, weight: Weights) -> dict[int, tuple]:
    """Colour and time: per bird (score, reason, name), averaged over the series."""
    offset = clock_offset(db)
    totals: dict[int, list] = {}
    days = {day: _candidates(db, day) for day in {photo["day"] for photo in photos}}
    for photo in photos:
        known, seen = days[photo["day"]]
        others = [k for k in known if k["id"] != photo["id"]]
        for species_id, found in _score(photo, others, seen, offset, weight).items():
            totals.setdefault(species_id, []).append(found)
    return {species_id: (sum(f[0] for f in found) / len(photos), *max(found)[1:])
            for species_id, found in totals.items()}


@dataclass
class Here:
    """What you can expect at the place and in the week of these photos. Empty if we do not know where they are from."""
    scores: dict[str, float]
    weight: int
    dated: bool

    def fits(self, number: int | None) -> float:
        """1 for a common bird or one we know nothing about, and lower the more seldom it is here. Never 0."""
        score = self._score(number)
        return ((score + expected.LEAST) / (1 + expected.LEAST)) ** (self.weight / 100)

    def seldom(self, number: int | None) -> bool:
        return self.weight > 0 and self._score(number) < expected.SELDOM

    def text(self, number: int | None) -> str:
        if not self.seldom(number):
            return ""
        return tr("seldom here at this time of year") if self.dated else tr("seldom here")

    def _score(self, number: int | None) -> float:
        return 1 if number is None else self.scores.get(recognise.label(number, False)[1], 1)


def _here(db: sqlite3.Connection, photos: list, weight: Weights) -> Here:
    place = expected.place_of(db, photos) if weight.place and expected.available() else None
    day = next((photo["day"] for photo in photos if photo["day"]), None)
    return Here(expected.scores(place, day) if place else {}, weight.place, bool(day))


def _with_recognition(db: sqlite3.Connection, evidence: dict[int, tuple], chances, new: int,
                      weight: Weights, here: Here) -> list[Suggestion]:
    """What the model sees, weighted by how well colour and time fit that bird, and by whether you can expect it there."""
    def score(chance, fits):
        return float(chance) ** (weight.recognition / 100) * fits ** (weight.seen / 100)

    result, numbers = [], set()
    for species in db.execute("SELECT id, key, name FROM species"):
        number = recognise.find(species["key"])
        numbers.add(number)
        chance = float(chances[number]) if number is not None else UNKNOWN_CHANCE
        fits, reason, _ = evidence.get(species["id"], (0, "", ""))
        seen = tr("cannot be recognised itself") if number is None else chance_text(chance)
        # You were there: a bird of that day is not lowered, however seldom it is.
        there = species["id"] in evidence
        result.append(Suggestion(species["id"], species["name"],
                                 score(chance, NOT_SEEN + fits) * (1 if there else here.fits(number)),
                                 ", ".join(filter(None, [seen, reason, "" if there else here.text(number)])), number=number))
    outside = NOT_IN_DATABASE_HERE if here.scores else NOT_IN_DATABASE
    others = [int(n) for n in (-chances).argsort() if n not in numbers]
    others.sort(key=lambda n: -score(chances[n], outside) * here.fits(n))
    for number in others[:new]:
        reason = [chance_text(chances[number]), tr("new in your database"), here.text(number)]
        result.append(Suggestion(None, recognise.label(number, in_dutch(db))[0],
                                 score(chances[number], outside) * here.fits(number),
                                 ", ".join(filter(None, reason)), number=number))

    total = sum(item.score for item in result) or 1
    for item in result:
        item.score /= total
        item.strength = "strong" if item.score >= SURE else "possible" if item.score >= LIKELY else "weak"
        # A surprise can come first, but look at it yourself: it is not one of the sure suggestions.
        if item.strength == "strong" and item.species_id not in evidence and here.seldom(item.number):
            item.strength = "possible"
    # What you saw that day stays an option, even if the model sees something else.
    result = [s for s in result if s.score >= 0.02 or s.species_id in evidence]
    return sorted(result, key=lambda s: -s.score)


def chance_text(chance: float) -> str:
    if chance >= 0.6:
        return tr("recognised")
    return tr("looks like it") if chance >= 0.1 else tr("does not look like it")


def bursts(photos: list) -> list[Group]:
    """Divides photos (sorted by time) into series taken shortly after each other."""
    groups: list[Group] = []
    for day, items in groupby(photos, key=lambda p: p["day"]):
        previous = None
        for photo in items:
            if day is None or previous is None or seconds(previous["taken"], photo["taken"]) > BURST_GAP \
                    or len(groups[-1].photos) >= 24:
                groups.append(Group([]))
            groups[-1].photos.append(photo)
            previous = photo
    return groups


def nearest_sighting(db: sqlite3.Connection, photo: sqlite3.Row, species_id: int) -> int | None:
    rows = db.execute("SELECT * FROM sightings WHERE species_id = ? AND day = ?", [species_id, photo["day"]]).fetchall()
    offset = clock_offset(db)

    def order(row):
        gap = sighting_gap(photo, row, offset)
        return gap if gap is not None else 86400
    return min(rows, key=order)["id"] if rows else None


def _looks(photo: sqlite3.Row, others: list) -> list[float]:
    """How much photos of the same bird look alike: mostly the bird itself, and for a small part the colours.

    Measured on 800 photos of males and females of 16 species, each time without the photos of the same person: the
    closest photo shows the same sex in 82% of cases, and with only the colours in 53%, which is no better than chance.
    """
    colours = [similarity(photo["look"], other["look"]) for other in others]
    birds = recognise.alike(photo["embedding"], [other["embedding"] for other in others])
    known = [bird for bird in birds if bird is not None]
    if not known:
        return colours
    usual = sum(known) / len(known)  # not looked at yet: neither better nor worse than the rest
    return [SAME_LOOK * max(0.0, usual if bird is None else bird) + (1 - SAME_LOOK) * colour
            for bird, colour in zip(birds, colours)]


def closest(db: sqlite3.Connection, photo: sqlite3.Row, species_id: int, limit: int = 12) -> list[dict]:
    """The photos of one bird that come closest, in look and time.

    For a good photo those are the lesser ones, for a lesser one the good ones; if there are none, all of them.
    """
    rows = db.execute("SELECT * FROM kept WHERE id != ? AND species_id = ?", [photo["id"], species_id]).fetchall()
    result = []
    weight = weights.load(db)
    rows = [row for row in rows if row["good"] != photo["good"]] or rows
    for row, alike in zip(rows, _looks(photo, rows)):
        same_day = photo["day"] and photo["day"] == row["day"]
        gap = seconds(photo["taken"], row["taken"]) if same_day else None
        score = combine(weight, near_photo(gap) if same_day else 0, alike)
        result.append({"photo": row, "score": score, "gap": gap_text(gap) if same_day else ""})
    return sorted(result, key=lambda item: -item["score"])[:limit]


def closest_online(db: sqlite3.Connection, photo: sqlite3.Row, species_id: int, limit: int = 6) -> list[sqlite3.Row]:
    """Your downloaded online photos of that bird that were not found on the computer."""
    rows = db.execute("SELECT o.*, s.day FROM only_online o JOIN sightings s ON s.id = o.sighting_id "
                      "WHERE s.species_id = ? AND o.look IS NOT NULL", [species_id]).fetchall()
    return sorted(rows, key=lambda row: -similarity(photo["look"], row["look"]))[:limit]


def whole_series(db: sqlite3.Connection, photo: sqlite3.Row) -> list[sqlite3.Row]:
    """The series this photo is in, with the photo itself: all without a bird, or all of the same one."""
    if not photo["taken"]:
        return [photo]
    # `IS` also compares empty fields: a photo without a bird belongs with others without a bird.
    rows = db.execute("SELECT * FROM kept WHERE missing = 0 AND day = ? AND species_id IS ? "
                      "AND (status = 'new') = ? ORDER BY taken, id",
                      [photo["day"], photo["species_id"], photo["status"] == "new"]).fetchall()
    return next((group.photos for group in bursts(rows) if any(row["id"] == photo["id"] for row in group.photos)),
                [photo])


def series(db: sqlite3.Connection, photo: sqlite3.Row) -> list[sqlite3.Row]:
    """The other photos without a bird from the same series."""
    return [row for row in whole_series(db, photo) if row["id"] != photo["id"]] if photo["status"] == "new" else []
