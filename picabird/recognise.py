"""Recognises birds in a photo with Birder, on your own computer and without internet.

The model gives a number for each of its 700 European species: the higher, the more the photo looks like it.
We keep those numbers per photo, so a new species in your database counts right away.

Model: https://huggingface.co/birder-project/rope_vit_reg4_b14_capi-intermediate-eu-common (Apache 2.0).
"""
import json
import sqlite3
from functools import cache
from pathlib import Path

from PIL import Image, ImageOps

from .images import to_srgb
from .names import dutch, spellings

try:
    import numpy as np
    import onnxruntime
except ImportError:  # for example on an older Mac: then without recognition
    np = onnxruntime = None

FOLDER = Path(__file__).parent / "model"
SIZE = 336
MEAN = (0.5191, 0.5306, 0.4877)
STD = (0.2316, 0.2304, 0.2588)


def available() -> bool:
    return onnxruntime is not None and (FOLDER / "birder.data").is_file()


@cache
def _session():
    return onnxruntime.InferenceSession(FOLDER / "birder.onnx", providers=["CPUExecutionProvider"])


@cache
def _species() -> list[tuple[str, str]]:
    """(English name, scientific name), in the order of the model. Empty is "unknown"."""
    return [tuple(row) for row in json.loads((FOLDER / "species.json").read_text("utf-8"))]


def _embed(image: Image.Image):
    pixels = np.asarray(image.resize((SIZE, SIZE), Image.Resampling.BICUBIC), "float32") / 255
    pixels = ((pixels - np.float32(MEAN)) / np.float32(STD)).transpose(2, 0, 1)[None]
    session = _session()
    return session.run(None, {session.get_inputs()[0].name: pixels})[0].reshape(-1)


def _square(image: Image.Image, part: float) -> Image.Image:
    side = min(image.size) * part
    left, top = (image.width - side) / 2, (image.height - side) / 2
    return image.crop(tuple(round(v) for v in (left, top, left + side, top + side)))


def embed(source) -> bytes:
    """Look twice: at almost the whole photo, and at the middle, because the bird is often small."""
    with Image.open(source, formats=["JPEG"]) as image:
        image.draft(None, (1200, 1200))
        image = to_srgb(ImageOps.exif_transpose(image))
    return _pack(_square(image, part) for part in (0.9, 0.5))


def embed_area(source, area: tuple[float, float, float, float]) -> bytes:
    """Only looks at the part pointed out: left, top, width and height as a fraction of the photo."""
    with Image.open(source, formats=["JPEG"]) as image:
        image = ImageOps.exif_transpose(image)
        return _pack([to_srgb(image.crop(square_around(image.size, area)))])


def square_around(size: tuple[int, int], area: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    """A square around the part with a small margin, and as much as possible inside the photo."""
    width, height = size
    left, top, part_x, part_y = area
    side = max(part_x * width, part_y * height, 16) * 1.1
    side = min(side, max(size))
    x = left * width + (part_x * width - side) / 2
    y = top * height + (part_y * height - side) / 2
    # If the square fits, slide it inside the edge; otherwise a black strip is left.
    x = min(max(x, 0), width - side) if side <= width else (width - side) / 2
    y = min(max(y, 0), height - side) if side <= height else (height - side) / 2
    return round(x), round(y), round(x + side), round(y + side)


def _pack(views) -> bytes:
    return np.stack([_embed(view) for view in views]).astype("float16").tobytes()


def probabilities(embeddings: list[bytes]):
    """Chance per species of the model, averaged over the photos."""
    species = _species()
    # The crops of one photo count together as one look.
    logits = np.stack([np.frombuffer(e, "float16").reshape(-1, len(species)).astype("float32").mean(axis=0)
                       for e in embeddings])
    chances = np.exp(logits - logits.max(axis=1, keepdims=True))
    chances = (chances / chances.sum(axis=1, keepdims=True)).mean(axis=0)
    # "Unknown" is not a suggestion, and the rock dove and the feral pigeon are the same species.
    names = _index()[0]
    result = np.zeros_like(chances)
    for (_, scientific), chance in zip(species, chances):
        if scientific:
            result[names[scientific]] += chance
    return result


@cache
def _index() -> tuple[dict, dict]:
    names, epithets = {}, {}
    for number, (_, scientific) in enumerate(_species()):
        if scientific and scientific not in names:
            names[scientific] = number
            epithets.setdefault(scientific.split()[-1], []).append(number)
    return names, epithets


def find(scientific: str) -> int | None:
    """The place of a species in the model, also if the genus has another name there."""
    names, epithets = _index()
    for name in spellings(scientific):
        if name in names:
            return names[name]
    epithet = scientific.partition(" ")[2]
    alone = epithets.get(epithet, [])
    return alone[0] if len(alone) == 1 else None


def label(number: int, in_dutch: bool) -> tuple[str, str]:
    """(name, scientific name). The name is English, or Dutch if your own list is."""
    english_name, scientific = _species()[number]
    return in_dutch and dutch(scientific) or english_name, scientific


def english(scientific: str) -> list[str]:
    """The English name of a species, if the model knows it."""
    return [name for name, key in _species() if key == scientific]


def scientific(name: str) -> str | None:
    """The scientific name for an English or scientific name, if the model knows it."""
    if not available():
        return None
    wanted = name.casefold()
    return next((key for each, key in _species() if key and wanted in (each.casefold(), key.casefold())), None)


def pending(db: sqlite3.Connection) -> list[sqlite3.Row]:
    return db.execute("SELECT id, path, area FROM photos WHERE status = 'new' AND missing = 0 AND embedding IS NULL "
                      "ORDER BY taken DESC").fetchall()


def run(db: sqlite3.Connection, progress) -> int:
    """Looks at every photo without a bird once. Returns how many were looked at."""
    if not available():
        return 0
    done = 0
    work = pending(db)
    for index, photo in enumerate(work, 1):
        progress(index, len(work))
        try:
            # If you ever drew a box, that still holds.
            area = json.loads(photo["area"]).values() if photo["area"] else None
            seen = embed_area(photo["path"], area) if area else embed(photo["path"])
            db.execute("UPDATE photos SET embedding = ? WHERE id = ?", [seen, photo["id"]])
        except OSError:  # gone or unreadable by now: try again next time
            continue
        db.commit()
        done += 1
    return done
