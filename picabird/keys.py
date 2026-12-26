"""Which key does what? "Mod" is Ctrl on Windows and Cmd on a Mac."""
import json
import re
import sqlite3

from .db import set_setting, setting

ACTIONS = {
    "choose1": ("Choose the first suggestion", "1"),
    "choose2": ("Choose the second suggestion", "2"),
    "choose3": ("Choose the third suggestion", "3"),
    "choose4": ("Choose the fourth suggestion", "4"),
    "other": ("Type another bird", "a"),
    "species": ("Another bird for one photo", "s"),
    "skip": ("No bird", "o"),
    "next": ("Next series", "ArrowRight"),
    "previous": ("Previous series", "ArrowLeft"),
    "box": ("Draw a box", "k"),
    "all": ("Select all or none in the series", "n"),
    "best": ("Choose the best photo of the series", "b"),
    "heart": ("Add or remove a heart", "h"),
    "good": ("Good photo, in the large view", "g"),
    "keep": ("Good, in a trip", "ArrowUp"),
    "drop": ("Bad, in a trip", "ArrowDown"),
    "info": ("Details of the large photo", "i"),
    "full": ("Large photo in full screen", "f"),
    "undo": ("Undo", "Mod+z"),
    "back": ("Back", "Escape"),
}
COMBINATION = re.compile(r"(Mod\+)?(Shift\+)?(\S|[A-Z][A-Za-z0-9]{1,14})")


def defaults() -> dict[str, str]:
    return {name: row[1] for name, row in ACTIONS.items()}


def clean(data) -> dict[str, str]:
    """A key does only one thing: with duplicates or nonsense the usual keys apply."""
    data = data if isinstance(data, dict) else {}
    chosen = {name: data.get(name, usual) for name, usual in defaults().items()}
    for name in ("heart", "good", "info", "full", "keep", "drop", "all", "species"):  # added later; that letter may already have been taken
        if name not in data and chosen[name] in data.values():
            chosen[name] = f"Shift+{chosen[name]}"
    valid = all(isinstance(key, str) and COMBINATION.fullmatch(key) for key in chosen.values())
    return chosen if valid and len(set(chosen.values())) == len(chosen) else defaults()


def load(db: sqlite3.Connection) -> dict[str, str]:
    return clean(json.loads(setting(db, "keys", "{}")))


def save(db: sqlite3.Connection, data) -> dict[str, str]:
    keys = clean(data)
    set_setting(db, "keys", json.dumps(keys))
    db.commit()
    return keys
