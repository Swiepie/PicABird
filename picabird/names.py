"""Dutch bird names for scientific names, for anyone whose own list is in Dutch.

The list dutch.json comes from the labels of BirdNET-Analyzer v2.4.0
(https://github.com/birdnet-team/BirdNET-Analyzer). About sixty rare European
species had no translation there; we added those ourselves.
"""
import json
import sqlite3
from functools import cache
from pathlib import Path

# Genera that one list splits and the other does not.
SAME_GENUS = [{"Corvus", "Coloeus"}, {"Accipiter", "Astur"}, {"Charadrius", "Thinornis", "Anarhynchus"},
              {"Ixobrychus", "Botaurus"}, {"Bubulcus", "Ardea"}, {"Larus", "Chroicocephalus", "Ichthyaetus"},
              {"Sylvia", "Curruca"}, {"Carduelis", "Chloris", "Spinus", "Linaria", "Acanthis"}]


def spellings(scientific: str) -> list[str]:
    """The name itself, and the same species in a genus where another list puts it."""
    genus, _, epithet = scientific.partition(" ")
    others = sorted({other for group in SAME_GENUS if genus in group for other in group} - {genus})
    return [scientific, *(f"{other} {epithet}" for other in others)]


@cache
def _dutch() -> dict[str, str]:
    return json.loads((Path(__file__).parent / "dutch.json").read_text("utf-8"))


def dutch(scientific: str) -> str | None:
    return next((_dutch()[name] for name in spellings(scientific) if name in _dutch()), None)


def scientific_name(dutch_name: str) -> str | None:
    wanted = dutch_name.casefold()
    return next((scientific for scientific, name in _dutch().items() if name.casefold() == wanted), None)


def in_dutch(db: sqlite3.Connection) -> bool:
    """Is your own list in Dutch? Then new birds get a Dutch name too."""
    same = [row["name"] == dutch(row["key"]) for row in db.execute("SELECT key, name FROM species") if dutch(row["key"])]
    return sum(same) * 2 > len(same)
