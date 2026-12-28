"""Finds photos where recognition clearly sees another bird than the one you chose, for example after a wrong click."""
import sqlite3
from dataclasses import dataclass
from itertools import islice

from . import match, recognise
from .language import tr
from .names import in_dutch

# Measured on 705 photos of 89 species: finds about three in four wrong clicks, also between birds that look alike,
# and shows 25 photos (4%) that had the right bird. Lower limits find a little more, but show more of those too.
SEEN = 0.7               # the other bird is at least this likely
CHOSEN = 0.02            # and yours at most this
AT_ONCE = 1000           # photos in memory at the same time


@dataclass
class Mistake(match.Group):
    """A whole series, because a wrong click is often for all of it."""
    seen: int = 0        # the other bird: its place in the list of the model
    off: tuple = ()      # the photos of the series where that bird is not clear


def _clear(db: sqlite3.Connection, only: set[int] | None) -> list[tuple[int, int]]:
    """(photo, the bird that recognition sees), the newest photo first."""
    numbers = {row["id"]: recognise.find(row["key"]) for row in db.execute("SELECT id, key FROM species")}
    rows = db.execute("SELECT p.id, p.species_id, p.embedding FROM photos p JOIN species s ON s.id = p.species_id "
                      "WHERE p.status IN ('auto', 'confirmed') AND p.missing = 0 AND p.embedding IS NOT NULL "
                      "AND p.approved IS NOT s.key ORDER BY p.day IS NULL, p.day DESC, p.taken, p.id")
    # The model says nothing about a hybrid or another bird it does not know.
    judged = (row for row in rows if numbers[row["species_id"]] is not None and (only is None or row["id"] in only))
    found = []
    while some := list(islice(judged, AT_ONCE)):
        for row, chances in zip(some, recognise.each([row["embedding"] for row in some])):
            best = int(chances.argmax())
            if chances[best] >= SEEN and chances[numbers[row["species_id"]]] <= CHOSEN:
                found.append((row["id"], best))
    return found


def find(db: sqlite3.Connection, only: set[int] | None = None) -> list[Mistake]:
    """`only`: just look at these photos."""
    clear = _clear(db, only)
    known = {recognise.find(row["key"]): row for row in db.execute("SELECT id, key, name FROM species")}
    result, together, done = [], set(clear), set()
    for photo_id, seen in clear:
        if (photo_id, seen) in done:
            continue
        photo = db.execute("SELECT * FROM photos WHERE id = ?", [photo_id]).fetchone()
        photos = match.whole_series(db, photo)
        same = {(row["id"], seen) for row in photos} & together
        done |= same
        species = db.execute("SELECT id, name FROM species WHERE id = ?", [photo["species_id"]]).fetchone()
        other = known.get(seen)
        name = other["name"] if other else recognise.label(seen, in_dutch(db))[0]
        yours = tr("your choice") if photo["status"] == "confirmed" else tr("from your online photo")
        result.append(Mistake(photos, [
            match.Suggestion(other and other["id"], name, 1, tr("recognised"), "strong", seen),
            match.Suggestion(species["id"], species["name"], 0, f"{yours}, {tr('does not look like it')}"),
        ], seen, tuple(row["id"] for row in photos if (row["id"], seen) not in same)))
    return result
