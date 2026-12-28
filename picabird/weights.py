"""How heavily every part counts in the suggestions, in per cent. 100 is normal, 0 does not count."""
import json
import sqlite3
from dataclasses import asdict, dataclass, fields

from .db import set_setting, setting

LARGEST = 300
LABELS = {
    "recognition": ("Recognition", "What the model sees in the photo."),
    "colour": ("Colours", "Does the photo look like your other photos of that bird?"),
    "time": ("Time", "How close is the photo to the time of your sighting?"),
    "seen": ("Seen that day", "Priority for birds you entered that day, over recognition."),
    "place": ("Place and season", "Do you often see that bird there at that time of year?"),
}


@dataclass(frozen=True)
class Weights:
    recognition: int = 100
    colour: int = 100
    time: int = 100
    seen: int = 100
    place: int = 100


def clean(data) -> Weights:
    data = data if isinstance(data, dict) else {}
    return Weights(**{field.name: data[field.name] for field in fields(Weights)
                      if type(data.get(field.name)) is int and 0 <= data[field.name] <= LARGEST})


def load(db: sqlite3.Connection) -> Weights:
    return clean(json.loads(setting(db, "weights", "{}")))


def save(db: sqlite3.Connection, weights: Weights) -> None:
    set_setting(db, "weights", json.dumps(asdict(weights)))
    db.commit()
