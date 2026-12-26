"""The kinds of photo files the app knows, and reading them all the same way.

A RAW file has a ready-made JPG inside, from the camera itself. We use that one if it is large enough, because it is fast
and has the colours you know from the camera. Otherwise we develop the RAW file, at half its size.
"""
import io
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError, features

try:
    import pi_heif
    pi_heif.register_heif_opener()
except ImportError:  # for example with a very new Python version: then without this kind
    pi_heif = None
try:
    import rawpy
except ImportError:
    rawpy = None

JPG = (".jpg", ".jpeg")
PHONE = ((".heic", ".heif", ".hif") if pi_heif else ()) + ((".avif",) if features.check("avif") else ())
# Usually screenshots and pictures from websites, so not read in from your photo folders by themselves.
BY_HAND = (".png", ".webp")
PICTURES = (*JPG, *PHONE, ".tif", ".tiff", *BY_HAND)
RAW = (".3fr", ".arw", ".cr2", ".cr3", ".crw", ".dcr", ".dng", ".erf", ".fff", ".gpr", ".iiq", ".kdc", ".mef", ".mos",
       ".mrw", ".nef", ".nrw", ".orf", ".ori", ".pef", ".raf", ".rw2", ".rwl", ".sr2", ".srf", ".srw", ".x3f")
READABLE = PICTURES + (RAW if rawpy else ())

# Folders of other programs. They look like one file on a Mac, and moving something in them breaks them.
PACKAGES = (".photoslibrary", ".photolibrary", ".aplibrary", ".lrdata", ".lrlibrary", ".cocatalog")

JPEGS = ("JPEG", "MPO")  # MPO is a JPG with more than one photo in it
CONTENTS = ("JPEG", "PNG", "WEBP", "TIFF", "HEIF", "AVIF")
TURNS = {3: Image.Transpose.ROTATE_180, 5: Image.Transpose.ROTATE_90, 6: Image.Transpose.ROTATE_270}  # as LibRaw says it


@dataclass
class Photo:
    image: Image.Image         # upright, and possibly smaller than the photo itself
    size: tuple[int, int]      # width and height of the whole photo, upright
    taken: str | None


def is_raw(path) -> bool:
    return str(path).lower().endswith(RAW)


def kind(path) -> str:
    """What we call this file on the page, for example JPG or ORF."""
    suffix = Path(path).suffix.lower()
    return "JPG" if suffix in JPG else suffix[1:].upper()


def suffix_for(name: str) -> str:
    """The extension for the file under a new name. What the file is stays recognisable."""
    suffix = Path(name).suffix.lower()
    return suffix if suffix in PICTURES + RAW and suffix not in JPG else ".jpg"


def web_type(start: bytes) -> str | None:
    """What a browser can show as it is, by the first bytes of the file: a name is sometimes wrong."""
    if start.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if start.startswith(b"\x89PNG"):
        return "image/png"
    return "image/webp" if start[:4] == b"RIFF" and start[8:12] == b"WEBP" else None


def taken_at(exif: Image.Exif) -> str | None:
    """Time according to the camera. The file date does not count: it changes when copying."""
    try:
        details = exif.get_ifd(0x8769)
    except Exception:  # damaged EXIF must not stop the reading
        return None
    for tag in (0x9003, 0x9004):
        try:
            return datetime.strptime(str(details[tag]).strip("\0 "), "%Y:%m:%d %H:%M:%S").isoformat()
        except (KeyError, ValueError):
            continue
    return None


def read(source, need: int | None = None, mode: str | None = None) -> Photo:
    """`need`: this many pixels are enough, which is much faster for a large photo. Raises an OSError if it fails."""
    try:
        if isinstance(source, (str, Path)) and is_raw(source):
            return _read_raw(source, need)
        return _read_picture(source, need, mode)
    except (OSError, MemoryError):
        raise
    except Exception as error:  # every library has its own errors
        raise UnidentifiedImageError(f"cannot read this photo ({error})") from error


def _read_picture(source, need: int | None, mode: str | None) -> Photo:
    with Image.open(source, formats=CONTENTS) as image:
        exif = image.getexif()
        taken, (width, height) = taken_at(exif), image.size
        if image.format in JPEGS:
            turned = exif.get(0x0112, 1) >= 5
            if need:
                image.draft(mode, (need, need))  # reads large JPGs much faster
            return Photo(ImageOps.exif_transpose(image), (height, width) if turned else (width, height), taken)
        image.load()  # some kinds are already upright after this
        upright = ImageOps.exif_transpose(image)
        return Photo(_smaller(_plain(upright), need), upright.size, taken)


def _smaller(image: Image.Image, need: int | None) -> Image.Image:
    """Halves the photo as often as draft() does with a JPG, so photos stay comparable."""
    fits = min(image.size) // need if need else 1
    factor = next(factor for factor in (8, 4, 2, 1) if factor <= max(fits, 1))
    return image.reduce(factor) if factor > 1 else image


def _plain(image: Image.Image) -> Image.Image:
    """Without transparency, a palette or 16 bits per colour."""
    if image.mode in ("L", "RGB", "CMYK"):
        return image
    if image.mode.startswith("I"):
        return image.convert("I").point(lambda value: value * (1 / 256)).convert("L")
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        plain = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image.convert("RGBA")).convert("RGB")
    else:
        plain = image.convert("RGB")
    if image.mode in ("RGBA", "RGBX", "P", "PA"):  # the colour profile still fits
        plain.info["icc_profile"] = image.info.get("icc_profile")
    return plain


def _full_size(sizes) -> tuple[int, int]:
    """Without the edge that the camera cuts off itself."""
    if sizes.crop_width and sizes.crop_height:
        return sizes.crop_width, sizes.crop_height
    return sizes.width, sizes.height


def _preview(raw) -> Image.Image | None:
    """The photo that the camera put in the RAW file. Not every camera does."""
    try:
        found = raw.extract_thumb()
        if found.format == rawpy.ThumbFormat.BITMAP:
            return Image.fromarray(found.data)
        return Image.open(io.BytesIO(found.data), formats=["JPEG"])
    except (rawpy.LibRawError, rawpy.NotSupportedError, OSError):
        return None


def _use_preview(image: Image.Image, size: tuple[int, int], need: int | None) -> bool:
    if max(image.size) >= max(size) / 2:
        return True
    # Only if it shows the same part, otherwise a box around the bird would shift.
    return _same_shape(image.size, size) and need is not None and max(image.size) >= need


def _same_shape(one: tuple[int, int], other: tuple[int, int]) -> bool:
    return abs(one[0] * other[1] / (one[1] * other[0]) - 1) < 0.03


def _read_raw(source, need: int | None) -> Photo:
    if rawpy is None:
        raise UnidentifiedImageError("RAW files do not work with this Python version")
    # Opened by us, because LibRaw does not know every letter in a path on Windows.
    with open(source, "rb") as file, rawpy.imread(file) as raw:
        size, flip, taken = _full_size(raw.sizes), raw.sizes.flip, None
        image = _preview(raw)
        if image and image.format in JPEGS:
            taken = taken_at(image.getexif())
        if image and _use_preview(image, size, need):
            if not _same_shape(image.size, size):
                size = image.size  # for example a square photo, as you chose in the camera
            if image.format in JPEGS and need:
                image.draft(None, (need, need))
            image.load()
        else:
            image = Image.fromarray(raw.postprocess(half_size=True, use_camera_wb=True, user_flip=0))
        clock = raw.other.timestamp
        if taken is None and clock and clock.year > 1980:
            taken = clock.replace(microsecond=0, tzinfo=None).isoformat()
    if flip in TURNS:
        image = image.transpose(TURNS[flip])
    return Photo(image, size[::-1] if flip in (5, 6) else size, taken)
