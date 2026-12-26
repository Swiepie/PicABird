"""Finds where the bird is in a photo, on your own computer and without internet.

Recognition looks more closely there, and the sharpness is measured on the bird. You only see this box when you add photos.

Model: RF-DETR Nano by Roboflow (Apache 2.0), https://huggingface.co/onnx-community/rfdetr_nano-ONNX.
"""
import json
from functools import cache
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from . import formats
from .images import sharpness, to_srgb

MODEL = Path(__file__).parent / "model" / "spot.onnx"
SIZE = 384
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
BIRD = 16                 # the place of "bird" in the list of the model
SURE = 0.3                # below this it is too often a leaf or a branch
ENOUGH = 1200             # this many pixels are plenty for finding the bird


@cache
def libraries() -> SimpleNamespace | None:
    """Only once they are needed: loading them takes long, and the app must not wait for that when it opens."""
    try:
        import numpy
        import onnxruntime
    except ImportError:  # for example on an older Mac: then without recognition, and we look at the middle of the photo
        return None
    return SimpleNamespace(numpy=numpy, onnxruntime=onnxruntime)


def available() -> bool:
    return libraries() is not None and MODEL.is_file()


@cache
def _session():
    return libraries().onnxruntime.InferenceSession(MODEL, providers=["CPUExecutionProvider"])


def find(image: Image.Image) -> dict | None:
    """The clearest bird as {x, y, w, h}, in fractions of the photo. The image must be sRGB."""
    if not available():
        return None
    np = libraries().numpy
    pixels = np.asarray(image.resize((SIZE, SIZE), Image.Resampling.BILINEAR), "float32") / 255
    pixels = ((pixels - np.float32(MEAN)) / np.float32(STD)).transpose(2, 0, 1)[None]
    boxes, scores = _session().run(["pred_boxes", "logits"], {"pixel_values": pixels})
    best = scores[0][:, BIRD].argmax()
    if 1 / (1 + np.exp(-scores[0][best, BIRD])) < SURE:
        return None
    x, y, width, height = map(float, boxes[0][best])
    left, right = max(x - width / 2, 0), min(x + width / 2, 1)
    top, bottom = max(y - height / 2, 0), min(y + height / 2, 1)
    return {"x": left, "y": top, "w": right - left, "h": bottom - top}


def as_text(box: dict | None) -> str:
    """For the database. Empty means: looked, but no bird found."""
    return json.dumps(box) if box else ""


def measure(source, area: str | None, bird: str | None) -> tuple[float, str | None]:
    """(sharpness, bird): measured in your own box, else on the bird, else in the middle.

    `bird` is what as_text() gave, or None if nobody looked for the bird yet. Then that happens now.
    """
    if not area and bird is None and available():
        bird = as_text(find(to_srgb(formats.read(source, ENOUGH).image)))
    box = area or bird
    return sharpness(source, json.loads(box) if box else None), bird


def sharpest(scores: dict[int, tuple[bool, float]]) -> int | None:
    """The number of the best photo. A score is (whether we know where the bird is, sharpness).

    A photo with a bird goes before one without: sharp branches in the middle are not a sharp bird.
    """
    best = max(scores, key=lambda number: scores[number], default=None)
    return best if best is not None and scores[best][1] > 0 else None


def known_sharpest(photos) -> int | None:
    """The best photo of a group, if all its photos were measured before. Then the page can show it at once."""
    if any(photo["sharp"] is None for photo in photos):
        return None
    # A photo of a trip has no box of your own.
    return sharpest({photo["id"]: (bool(photo["bird"] or "area" in photo.keys() and photo["area"]), photo["sharp"])
                     for photo in photos})
