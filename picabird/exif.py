"""What the camera wrote in a photo file, from every kind of file. Only reads that data, not the photo itself."""
import io
import os
import warnings
from pathlib import Path

from PIL import Image
from PIL.TiffImagePlugin import ImageFileDirectory_v2

from . import formats

MAIN, DETAILS, GPS = 0, 0x8769, 0x8825
CANON = {MAIN: b"CMT1", DETAILS: b"CMT2", GPS: b"CMT4"}  # a CR3 has a small TIFF for each list


def read(path: str | Path, *lists: int) -> list[dict]:
    """These lists of properties, each empty if the file does not have it. Raises an error if the file is damaged."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # damaged data is simply a photo without it
        if formats.is_raw(path):
            return _raw(path, lists)
        with Image.open(path, formats=formats.CONTENTS) as image:
            return _from_picture(image, lists)


def _from_picture(image: Image.Image, lists) -> list[dict]:
    exif = image.getexif()
    return [exif.get_ifd(number) if number else dict(exif) for number in lists]


def _raw(path, lists) -> list[dict]:
    with open(path, "rb") as file:
        start = file.read(12)
        # Most RAW files are built like a TIFF. Olympus and Panasonic only have their own first letters.
        if start[:2] in (b"II", b"MM") and start[6:10] != b"HEAP":
            main = _tags(file, 0)
            return [main if number == MAIN else _tags(file, 0, main[number]) if number in main else {} for number in lists]
        if start[4:12] == b"ftypcrx ":  # Canon CR3
            file.seek(0)
            head = file.read(1 << 20)
            found = [head.find(CANON[number]) for number in lists]
            return [_tags(file, at + 4) if at >= 0 else {} for at in found]
    # Otherwise, for example with Fujifilm, it is in the photo inside.
    with open(path, "rb") as file, formats.rawpy.imread(file) as raw:
        with Image.open(io.BytesIO(raw.extract_thumb().data), formats=["JPEG"]) as image:
            return _from_picture(image, lists)


def of_tiff(file, number: int) -> dict:
    """One of the lists of an open file that is built like a TIFF."""
    main = _tags(file, 0)
    return _tags(file, 0, main[number]) if number in main else {}


def _tags(file, base: int, at: int | None = None) -> ImageFileDirectory_v2:
    """One list of properties from a TIFF that starts at `base`; without `at` the first."""
    file.seek(base)
    head = file.read(8)
    tags = ImageFileDirectory_v2((b"II*\0" if head[:2] == b"II" else b"MM\0*") + head[4:])
    block = _From(file, base)
    block.seek(tags.next if at is None else at)
    tags.load(block)
    return tags


class _From:
    """A file as if it starts further on."""
    def __init__(self, file, base: int):
        self.file, self.base = file, base

    def seek(self, place: int, whence: int = os.SEEK_SET) -> int:
        return self.file.seek(place + (self.base if whence == os.SEEK_SET else 0), whence) - self.base

    def tell(self) -> int:
        return self.file.tell() - self.base

    def read(self, count: int = -1) -> bytes:
        return self.file.read(count)
