"""What we make of a photo: small image, a version for the screen, and a fingerprint for comparing."""
import io
from pathlib import Path

from PIL import Image, ImageCms, ImageFilter, ImageStat

from . import formats

THUMB = 640


def to_srgb(image: Image.Image) -> Image.Image:
    profile = image.info.get("icc_profile")
    if profile:
        try:
            return ImageCms.profileToProfile(
                image, ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                ImageCms.createProfile("sRGB"), outputMode="RGB")
        except (ImageCms.PyCMSError, OSError, ValueError):
            pass
    return image.convert("RGB")


def analyse(source, thumb: Path) -> dict:
    """Writes the small image and returns the data of the photo."""
    photo = formats.read(source, THUMB * 2)
    small = photo.image
    small.thumbnail((THUMB, THUMB))
    small = to_srgb(small)
    small.save(thumb, "JPEG", quality=84)
    return {"taken": photo.taken, "day": photo.taken[:10] if photo.taken else None,
            "width": photo.size[0], "height": photo.size[1], "hash": fingerprint(small), "look": look(small)}


def resized(source, longest: int | None) -> io.BytesIO:
    """Sharp enough for the screen, much lighter than the original. Without `longest` as large as it is."""
    image = to_srgb(formats.read(source, longest).image)
    if longest:
        image.thumbnail((longest, longest))
    output = io.BytesIO()
    image.save(output, "JPEG", quality=85 if longest else 92)
    output.seek(0)
    return output


def for_screen(path) -> tuple[io.BytesIO, str]:
    """The whole photo in a kind the window can show, and which kind that is.

    Read in one go, so the file is free if you move it right away.
    """
    with open(path, "rb") as file:
        found = formats.web_type(file.read(12))
        if found and not formats.is_raw(path):
            file.seek(0)
            return io.BytesIO(file.read()), found
    return resized(path, None), "image/jpeg"


def sharpness(source, area: dict | None) -> float:
    """How many fine lines there are around the bird. Only comparable within one series."""
    grey = formats.read(source, 2000, "L").image.convert("L")
    # Without a box we look at the middle, because that is where the bird usually is. See also spot.py.
    area = area or {"x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5}
    left, top = area["x"] * grey.width, area["y"] * grey.height
    part = grey.crop((round(left), round(top), round(left + max(16, area["w"] * grey.width)),
                      round(top + max(16, area["h"] * grey.height))))
    # Soften a little first, otherwise grain counts as sharpness.
    lines = part.filter(ImageFilter.GaussianBlur(1)).filter(
        ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), scale=1, offset=128))
    return ImageStat.Stat(lines).var[0]


def fingerprint(image: Image.Image) -> str:
    """256 bits: is every cell lighter than its neighbour? Stays the same after shrinking."""
    pixels = image.convert("L").resize((17, 16), Image.Resampling.BOX).tobytes()
    bits = 0
    for y in range(16):
        for x in range(16):
            bits = bits << 1 | (pixels[y * 17 + x] > pixels[y * 17 + x + 1])
    return f"{bits:064x}"


def distance(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()


def look(image: Image.Image) -> bytes:
    """The colours: where they are (4 by 4 cells), in the whole photo and in the middle.

    The middle is separate because that is usually where the bird is, and sky and leaves are not.
    """
    small = image.resize((64, 64), Image.Resampling.BOX)
    return (image.resize((4, 4), Image.Resampling.BOX).tobytes()
            + _colours(small) + _colours(small.crop((16, 16, 48, 48))))


def _colours(image: Image.Image) -> bytes:
    """Division over 30 bins: 12 hues light and dark, and 6 greys."""
    bins = [0] * 30
    pixels = image.convert("HSV").tobytes()
    for hue, saturation, value in zip(pixels[::3], pixels[1::3], pixels[2::3]):
        if saturation < 40 or value < 30:
            bins[24 + value * 6 // 256] += 1
        else:
            bins[hue * 12 // 256 + (12 if value >= 128 else 0)] += 1
    total = image.width * image.height
    return bytes(min(255, round(count * 255 / total)) for count in bins)


def similarity(a: bytes, b: bytes) -> float:
    """0 is very different, 1 is equal. The middle of the photo counts most."""
    grid = 1 - sum(abs(x - y) for x, y in zip(a[:48], b[:48])) / (48 * 128)
    whole = sum(map(min, a[48:78], b[48:78])) / 255
    centre = sum(map(min, a[78:], b[78:])) / 255
    # Even very different photos easily reach 0.3: that counts as nothing.
    return min(1.0, max(0.0, (0.25 * grid + 0.25 * whole + 0.5 * centre - 0.3) / 0.7))
