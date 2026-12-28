"""Recognises birds in a photo with Birder, on your own computer and without internet.

The model gives a number for each of its 700 European species: the higher, the more the photo looks like it.
We keep those numbers per photo, so a new species in your database counts right away.

Model: https://huggingface.co/birder-project/rope_vit_reg4_b14_capi-intermediate-eu-common (Apache 2.0).
"""
import json
import math
import sqlite3
import time
from functools import cache
from pathlib import Path

from PIL import Image

from . import formats, models, spot
from .spot import libraries
from .images import to_srgb
from .names import dutch, spellings

FOLDER = Path(__file__).parent / "model"
SIZE = 336
MEAN = (0.5191, 0.5306, 0.4877)
STD = (0.2316, 0.2304, 0.2588)
AROUND = 1.6              # how much we look at around the bird: 1 is only the bird itself
CATCH_UP = 120            # seconds, see catch_up()


def available() -> bool:
    return libraries() is not None and (FOLDER / "birder.data").is_file()


@cache
def _species() -> list[tuple[str, str]]:
    """(English name, scientific name), in the order of the model. Empty is "unknown"."""
    return [tuple(row) for row in json.loads((FOLDER / "species.json").read_text("utf-8"))]


def _embed(image: Image.Image):
    np = libraries().numpy
    pixels = np.asarray(image.resize((SIZE, SIZE), Image.Resampling.BICUBIC), "float32") / 255
    pixels = ((pixels - np.float32(MEAN)) / np.float32(STD)).transpose(2, 0, 1)[None]
    session = models.session(FOLDER / "birder.onnx")
    return session.run(None, {session.get_inputs()[0].name: pixels})[0].reshape(-1)


def _square(image: Image.Image, part: float) -> Image.Image:
    side = min(image.size) * part
    left, top = (image.width - side) / 2, (image.height - side) / 2
    return image.crop(tuple(round(v) for v in (left, top, left + side, top + side)))


def embed(source) -> tuple[bytes, str]:
    """Looks at almost the whole photo, at the middle, and closely at the bird if we can find it.

    The first two always count too, because in a mixed group the bird we find can be another one.
    Also returns where the bird is, as spot.as_text() writes it.
    """
    image = to_srgb(formats.read(source, spot.ENOUGH).image)
    views = [_square(image, part) for part in (0.9, 0.5)]
    bird = spot.find(image)
    if bird:
        views.append(_closely(source, image, tuple(bird.values())))
    return _pack(views), spot.as_text(bird)


def _closely(source, image: Image.Image, bird: tuple[float, float, float, float]) -> Image.Image:
    """The part around the bird. If it is small, from a larger version of the photo."""
    left, _, right, _ = square_around(image.size, bird, AROUND)
    if right - left < SIZE:
        image = to_srgb(formats.read(source, math.ceil(max(image.size) * SIZE / (right - left))).image)
    return image.crop(square_around(image.size, bird, AROUND))


def embed_area(source, area: tuple[float, float, float, float]) -> bytes:
    """Only looks at the part pointed out: left, top, width and height as a fraction of the photo."""
    image = formats.read(source).image
    return _pack([to_srgb(image.crop(square_around(image.size, area)))])


def square_around(size: tuple[int, int], area: tuple[float, float, float, float],
                  margin: float = 1.1) -> tuple[int, int, int, int]:
    """A square around the part with a margin, and as much as possible inside the photo."""
    width, height = size
    left, top, part_x, part_y = area
    side = max(part_x * width, part_y * height, 16) * margin
    side = min(side, max(size))
    x = left * width + (part_x * width - side) / 2
    y = top * height + (part_y * height - side) / 2
    # If the square fits, slide it inside the edge; otherwise a black strip is left.
    x = min(max(x, 0), width - side) if side <= width else (width - side) / 2
    y = min(max(y, 0), height - side) if side <= height else (height - side) / 2
    return round(x), round(y), round(x + side), round(y + side)


def _pack(views) -> bytes:
    np = libraries().numpy
    return np.stack([_embed(view) for view in views]).astype("float16").tobytes()


def probabilities(embeddings: list[bytes]):
    """Chance per species of the model, averaged over the photos.

    Multiplying the chances was measured on 391 birds with three or four photos each: no more birds right, but more
    often sure of a wrong one.
    """
    return each(embeddings).mean(axis=0)


def each(embeddings: list[bytes]):
    """Chance per species of the model, with a row for every photo."""
    np = libraries().numpy
    species = _species()
    # The crops of one photo count together as one look.
    logits = np.stack([np.frombuffer(e, "float16").reshape(-1, len(species)).astype("float32").mean(axis=0)
                       for e in embeddings])
    chances = np.exp(logits - logits.max(axis=1, keepdims=True))
    chances /= chances.sum(axis=1, keepdims=True)
    # "Unknown" is not a suggestion, and the rock dove and the feral pigeon are the same species.
    names = _index()[0]
    for number, (_, scientific) in enumerate(species):
        first = names.get(scientific)
        if first != number:
            if first is not None:
                chances[:, first] += chances[:, number]
            chances[:, number] = 0
    return chances


def alike(embedding: bytes | None, others: list[bytes | None]) -> list[float | None]:
    """How much the bird itself looks like the ones in other photos, up to 1. None: not looked at one of the two yet.

    Only the last view counts, because that is the closest one: of the bird, or else of the middle.
    """
    if not embedding or not available():
        return [None] * len(others)
    np = libraries().numpy

    def bird(numbers: bytes):
        view = np.frombuffer(numbers, "float16").reshape(-1, len(_species()))[-1].astype("float32")
        view = view - view.mean()
        return view / (np.linalg.norm(view) or 1)
    this = bird(embedding)
    return [float(this @ bird(other)) if other else None for other in others]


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


def pending(db: sqlite3.Connection, named: bool = False) -> list[sqlite3.Row]:
    """The photos to look at: those without a bird, or those that have one already (`named`)."""
    # Photos from before we looked for the bird keep their suggestions until we have looked again.
    again = "OR (bird IS NULL AND area IS NULL)" if spot.available() else ""
    status = "('auto', 'confirmed')" if named else "('new')"
    return db.execute(f"SELECT id, path, area FROM photos WHERE status IN {status} AND missing = 0 "
                      f"AND (embedding IS NULL {again}) ORDER BY taken DESC").fetchall()


def _look(path: str, area: str | None) -> tuple[bytes, str | None]:
    """Only at your own box, or at the whole photo."""
    return (embed_area(path, tuple(json.loads(area).values())), None) if area else embed(path)


def look_at(db: sqlite3.Connection, photo: sqlite3.Row, area: str | None) -> None:
    """Looks at one photo, and remembers that and the box. May raise an OSError."""
    embedding, bird = _look(photo["path"], area)
    db.execute("UPDATE photos SET embedding = ?, area = ?, bird = ?, sharp = NULL WHERE id = ?",
               [embedding, area, bird, photo["id"]])


def catch_up(db: sqlite3.Connection, progress) -> int:
    """Looks at photos that got their bird before we looked at them, for alike(). Not for long: next time it carries on."""
    return run(db, progress, named=True, until=time.monotonic() + CATCH_UP)


def run(db: sqlite3.Connection, progress, named: bool = False, until: float = math.inf) -> int:
    """Looks once at every photo that pending() gives. Returns how many were looked at."""
    if not available():
        return 0
    done = 0
    work = pending(db, named)
    for index, photo in enumerate(work, 1):
        if time.monotonic() >= until:
            break
        progress(index, len(work))
        try:
            embedding, bird = _look(photo["path"], photo["area"])  # if you ever drew a box, that still holds
            # Unless you drew another one in the meantime: then that has been looked at already.
            # The sharpness still holds if the bird is where it was.
            db.execute("UPDATE photos SET embedding = ?1, bird = ?2, sharp = CASE WHEN bird IS ?2 THEN sharp END "
                       "WHERE id = ?3 AND area IS ?4", [embedding, bird, photo["id"], photo["area"]])
        except OSError:  # gone or unreadable by now: try again next time
            continue
        db.commit()
        done += 1
    return done
