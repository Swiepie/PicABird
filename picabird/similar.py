"""Finds photos to choose from: nearly identical ones, and many of the same bird on one day."""
import sqlite3
from itertools import groupby

from .images import distance, similarity
from .match import seconds

DOUBLE, MANY = 1, 2      # what you already chose, in the column `settled`
SAME = 40                # of the 256 bits; different photos are around 100
ENOUGH = 5               # from this many photos of a bird on one day


def alike(a: sqlite3.Row, b: sqlite3.Row) -> bool:
    bits = distance(a["hash"], b["hash"])
    if bits <= SAME:
        return True
    if not a["taken"] or not b["taken"]:
        return False
    # Shortly after each other the picture often shifts a little, and then the colours say more.
    gap = seconds(a["taken"], b["taken"])
    return gap <= 60 and similarity(a["look"], b["look"]) >= 0.85 or (
        gap <= 600 and bits <= 70 and similarity(a["look"], b["look"]) >= 0.8)


def doubles(db: sqlite3.Connection) -> list[list[sqlite3.Row]]:
    """Groups of nearly identical photos, the newest first."""
    rows = db.execute("SELECT p.*, s.name FROM kept p LEFT JOIN species s ON s.id = p.species_id WHERE p.missing = 0 "
                      "AND p.status != 'skipped' ORDER BY p.species_id, p.day, p.taken, p.id").fetchall()
    found = [group for _, same_bird in groupby(rows, key=lambda row: row["species_id"]) for group in cluster(same_bird)]
    return sorted(_open(found, 2, DOUBLE), key=lambda group: group[0]["taken"] or "", reverse=True)


def cluster(rows) -> list[list[sqlite3.Row]]:
    """Puts nearly identical photos together. `rows` are sorted by day and time, without a date first."""
    found: list[list] = []
    undated: list[list] = []  # photos without a date can be duplicates too
    for day, photos in groupby(rows, key=lambda row: row["day"]):
        groups: list[list] = [] if day else undated
        for photo in photos:
            # Compare with the first of every group, so a long series does not grow together.
            near = next((group for group in reversed(groups) if alike(group[0], photo)), None)
            if near is None and day:
                near = next((group for group in undated if alike(group[0], photo)), None)
            near.append(photo) if near else groups.append([photo])
        if day:
            found += groups
    return found + undated


def many(db: sqlite3.Connection) -> list[list[sqlite3.Row]]:
    """All photos of a bird on one day, the largest groups first."""
    rows = db.execute("SELECT p.*, s.name FROM kept p JOIN species s ON s.id = p.species_id WHERE p.missing = 0 "
                      "AND p.day IS NOT NULL ORDER BY p.species_id, p.day, p.taken, p.id").fetchall()
    groups = [list(photos) for _, photos in groupby(rows, key=lambda row: (row["species_id"], row["day"]))]
    return sorted(_open(groups, ENOUGH, MANY), key=len, reverse=True)


def _open(groups: list[list[sqlite3.Row]], least: int, kind: int) -> list[list[sqlite3.Row]]:
    """Without the groups you already chose from, unless a photo was added."""
    return [group for group in groups if len(group) >= least and any(not photo["settled"] & kind for photo in group)]
