"""The camera, the lens and the settings of a photo, if the camera stored them in the file. Read when you look at them."""
import math
from dataclasses import dataclass, field
from pathlib import Path

from . import exif, language


@dataclass
class Camera:
    names: list[str] = field(default_factory=list)     # the camera and the lens
    settings: list[str] = field(default_factory=list)  # for example ISO 200, 45 mm, -1 ev, ƒ1.8 and 1/10000 s


def of(path: str | Path) -> Camera:
    """What is not known is left out."""
    try:
        main, details = exif.read(path, exif.MAIN, exif.DETAILS)
    except Exception:  # every library has its own errors, and a disk can be unplugged
        return Camera()
    iso, focal, bias, aperture, seconds = (_number(details.get(tag)) for tag in (0x8827, 0x920A, 0x9204, 0x829D, 0x829A))
    if iso == 65535:  # the most that fits there: the real number is in a newer property
        iso = _number(details.get(0x8832)) or _number(details.get(0x8831))
    settings = [
        f"ISO {iso:.0f}" if iso else None,
        f"{_short(focal)} mm" if focal else None,
        f"{_short(bias, '+' if bias >= 0.05 else '')} ev" if bias is not None else None,
        f"ƒ{_short(aperture)}" if aperture else None,  # an old lens without contacts says 0
        f"{_shutter(seconds)} s" if seconds else None,
    ]
    return Camera([name for name in (_text(main.get(0x0110)), _text(details.get(0xA434))) if name],
                  [value for value in settings if value])


def _text(value) -> str:
    """Some cameras fill in dashes or spaces if they do not know it."""
    text = " ".join(str(value or "").replace("\0", " ").split())
    return text if any(letter.isalnum() for letter in text) else ""


def _number(value) -> float | None:
    try:
        number = float(value[0] if isinstance(value, tuple) else value)
    except (TypeError, ValueError, IndexError, ZeroDivisionError):
        return None
    return number if math.isfinite(number) else None


def _short(value: float, sign: str = "") -> str:
    """At most one decimal, with a comma in Dutch."""
    text = f"{round(value, 1) + 0:{sign}.1f}".removesuffix(".0")
    return text.replace(".", ",") if language.current == language.DUTCH else text


def _shutter(seconds: float) -> str:
    return f"1/{1 / seconds:.0f}" if 0 < seconds < 0.3 else _short(seconds)
