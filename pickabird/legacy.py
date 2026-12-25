"""Names from when this app was still called Vogelfotos.

Whoever used it keeps the same files and folders: an old name that exists is used, a new one is only for a fresh start.
"""
from pathlib import Path

OLD = {
    "PickABird-data": "Vogelfotos-gegevens",
    "pickabird.sqlite": "vogelfotos.sqlite", "online-photos": "online-fotos", "own-photos": "eigen-fotos",
    "birds": "vogels", "skipped": "overgeslagen", "set aside": "niet bewaard",
    "keep": "bijhouden", "reject": "niet bijhouden",
}
# In the saved styling.
LOOKS = {"gewoon": "standard", "lichttafel": "lighttable", "blauw": "blue", "nachtblauw": "midnight",
         "paars": "purple", "bosgroen": "forest"}


def inside(folder: Path, name: str) -> Path:
    old = folder / OLD[name]
    return old if old.exists() else folder / name


def translate_looks(value):
    """The names of styles and colour sets, wherever they are in the saved styling."""
    if isinstance(value, dict):
        return {_look(key): text if key == "name" else translate_looks(text) for key, text in value.items()}
    return _look(value) if isinstance(value, str) else value


def _look(name: str) -> str:
    return f"own-{name.removeprefix('eigen-')}" if name.startswith("eigen-") else LOOKS.get(name, name)
