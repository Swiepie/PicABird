"""Writes the place you chose in the photo file itself, so other programs see it too.

These are your originals, so nothing in them is rewritten. The place goes after everything that is there, and only the
four bytes that say where the list of properties starts are changed. What they were is remembered behind the place, so
restore() gives back exactly the file it was, byte for byte, and original_sha() recognises the photo with or without it.

A JPG has that list in a part of its own near the start. We make a new file next to it, check it, and only then let it
take the place of the old one. Most RAW files are built like a TIFF, and there the place goes at the end of the file.
Other kinds would have to be rebuilt completely, so we leave those alone.
"""
import ctypes
import hashlib
import os
import shutil
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import exif, formats
from .language import tr

# RAW files that are built like a TIFF. Not CR3, RAF, X3F, IIQ and a few old ones.
RAW = (".arw", ".cr2", ".dng", ".nef", ".nrw", ".orf", ".ori", ".pef", ".rw2")
STARTS = (b"II*\0", b"MM\0*", b"IIRO", b"IIRS", b"MMOR", b"IIU\0")  # the last ones are Olympus and Panasonic
MAGIC = b"PicABird place 1"
NOTE = len(MAGIC) + 12       # what comes at the very end: the four bytes, how long it was, and MAGIC
SMALLEST = 8                 # of a TIFF
EXIF = b"Exif\0\0"
SECONDS = 10_000             # a second of a degree in so many parts, about 3 mm
lock = threading.Lock()      # one file at a time


class NotPossible(Exception):
    """This file cannot hold a place in a safe way. Nothing was changed."""


def supported(path: str | Path) -> bool:
    return str(path).lower().endswith(formats.JPG + RAW)


# The list of properties, as in a TIFF

def _order(start: bytes) -> str:
    if start[:4] not in STARTS:
        raise NotPossible
    return "<" if start[:2] == b"II" else ">"


def _entry(order: str, tag: int, kind: int, count: int, value: bytes) -> bytes:
    return struct.pack(order + "HHI", tag, kind, count) + value.ljust(4, b"\0")


def _degrees(order: str, value: float) -> bytes:
    seconds = round(abs(value) * 3600 * SECONDS)
    return struct.pack(order + "6I", seconds // (3600 * SECONDS), 1, seconds // (60 * SECONDS) % 60, 1,
                       seconds % (60 * SECONDS), SECONDS)


def _tail(order: str, size: int, first: bytes, entries: list[bytes], following: bytes, lat: float, lng: float) -> tuple[int, bytes]:
    """What comes after a TIFF of this size, and where the new list in it starts. `first`: where the list was."""
    start = size + size % 2
    entries = sorted((e for e in entries if struct.unpack(order + "H", e[:2])[0] != exif.GPS),
                     key=lambda e: struct.unpack(order + "H", e[:2])[0])
    place_at = start + 2 + 12 * (len(entries) + 1) + 4
    numbers_at = place_at + 2 + 12 * 5 + 4
    if numbers_at + 48 + NOTE > 0xFFFFFFFF:
        raise NotPossible
    entries.append(_entry(order, exif.GPS, 4, 1, struct.pack(order + "I", place_at)))
    entries.sort(key=lambda e: struct.unpack(order + "H", e[:2])[0])
    place = [_entry(order, 0, 1, 4, bytes((2, 3, 0, 0))), _entry(order, 1, 2, 2, b"S\0" if lat < 0 else b"N\0"),
             _entry(order, 2, 5, 3, struct.pack(order + "I", numbers_at)), _entry(order, 3, 2, 2, b"W\0" if lng < 0 else b"E\0"),
             _entry(order, 4, 5, 3, struct.pack(order + "I", numbers_at + 24))]
    return start, (b"\0" * (size % 2) + struct.pack(order + "H", len(entries)) + b"".join(entries) + following
                   + struct.pack(order + "H", len(place)) + b"".join(place) + b"\0\0\0\0"
                   + _degrees(order, lat) + _degrees(order, lng) + first + struct.pack("<Q", size) + MAGIC)


def _entries(order: str, read, size: int, at: int) -> tuple[list[bytes], bytes]:
    """The properties in the first list and where the next list is. `read(place, count)` gives a part of the file."""
    if not SMALLEST <= at <= size - 6:
        raise NotPossible
    count = struct.unpack(order + "H", read(at, 2))[0]
    data = read(at + 2, 12 * count + 4)
    if not count or len(data) != 12 * count + 4:
        raise NotPossible
    return [data[i:i + 12] for i in range(0, 12 * count, 12)], data[-4:]


def _before(start: bytes, end: bytes, size: int) -> tuple[bytes, int] | None:
    """If we put a place in this TIFF: the four bytes from before, and how long it was."""
    if len(end) < NOTE or not end.endswith(MAGIC) or start[:4] not in STARTS:
        return None
    note = end[-NOTE:]
    was = struct.unpack("<Q", note[4:12])[0]
    here = struct.unpack(_order(start) + "I", start[4:8])[0]
    # Changed by another program since? Then what is there now is the original.
    return (note[:4], was) if was + NOTE < size and here == was + was % 2 else None


# A JPG

def _parts(data: bytes) -> tuple[int, int] | None:
    """Where the part with the properties of a JPG starts and ends, with its marker. None if there is none."""
    at = 2
    while at + 4 <= len(data) and data[at] == 0xFF:
        kind = data[at + 1]
        if kind == 0xFF:  # filling
            at += 1
            continue
        if kind in (0xDA, 0xD9):
            return None
        end = at + 2 + struct.unpack(">H", data[at + 2:at + 4])[0]
        if end > len(data) or end < at + 4:
            break
        if kind == 0xE1 and data[at + 4:at + 10] == EXIF:
            return at, end
        at = end
    raise NotPossible


def _jpg_before(data: bytes) -> bytes:
    """Without the place we put in."""
    try:
        found = _parts(data)
    except NotPossible:
        return data
    if not found:
        return data
    start, end = found
    tiff = data[start + 10:end]
    before = _before(tiff[:8], tiff[-NOTE:], len(tiff))
    if not before:
        return data
    first, was = before
    return data[:start] + (_part(tiff[:4] + first + tiff[8:was]) if was > SMALLEST else b"") + data[end:]


def _part(tiff: bytes) -> bytes:
    if len(tiff) + 8 > 0xFFFF:
        raise NotPossible  # no room left in this part
    return b"\xff\xe1" + struct.pack(">H", len(tiff) + 8) + EXIF + tiff


def _jpg_with(data: bytes, lat: float, lng: float) -> bytes:
    found = _parts(data)
    if not found:
        # After the first part, if that is the usual one of a JPG.
        at = 4 + struct.unpack(">H", data[4:6])[0] if data[2:4] == b"\xff\xe0" else 2
        # As if there was an empty one, so all of it goes away again.
        start = b"II*\0" + struct.pack("<I", SMALLEST)
        tail = _tail("<", SMALLEST, b"\0\0\0\0", [], b"\0\0\0\0", lat, lng)[1]
        return data[:at] + _part(start + tail) + data[at:]
    start, end = found
    tiff = data[start + 10:end]
    order = _order(tiff)
    at = struct.unpack(order + "I", tiff[4:8])[0]
    entries, following = _entries(order, lambda place, count: tiff[place:place + count], len(tiff), at)
    where, tail = _tail(order, len(tiff), tiff[4:8], entries, following, lat, lng)
    return data[:start] + _part(tiff[:4] + struct.pack(order + "I", where) + tiff[8:] + tail) + data[end:]


def _keep_marks(source: Path, target: Path) -> None:
    """The rights, and on a Mac also the tags and comments of Finder."""
    shutil.copystat(source, target)
    if sys.platform == "darwin":
        libc = ctypes.CDLL(None)
        libc.copyfile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32]
        libc.copyfile(os.fsencode(source), os.fsencode(target), None, 0b101)  # the rights and the marks, not the content


def _replace(source: str, target: Path) -> None:
    """Windows does not replace a file that is being read, for example to show it. Waiting a moment helps."""
    for wait in (0.05, 0.1, 0.2, 0.4, 0.8):
        try:
            return os.replace(source, target)
        except PermissionError:
            if os.name != "nt":
                raise
            time.sleep(wait)
    os.replace(source, target)


def _change_jpg(path: Path, place: tuple[float, float] | None) -> None:
    stat = path.stat()
    now = path.read_bytes()
    if not now.startswith(b"\xff\xd8"):
        if place:
            raise NotPossible  # another kind of file with the name of a JPG
        return
    wanted = _jpg_before(now)
    if place:
        wanted = _jpg_with(wanted, *place)
    if wanted == now:
        return
    if not os.access(path, os.W_OK):
        raise PermissionError(13, os.strerror(13))
    handle, half = tempfile.mkstemp(prefix=".picabird-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(wanted)
            file.flush()
            os.fsync(file.fileno())
        if Path(half).read_bytes() != wanted:
            raise OSError(tr("the copy is not right"))
        if place:
            _check(half, place)
        _keep_marks(path, Path(half))
        os.utime(half)
        again = path.stat()
        if (again.st_mtime_ns, again.st_size) != (stat.st_mtime_ns, stat.st_size):
            raise OSError(tr("changed in the meantime, read your photos in again first"))
        _replace(half, path)
    finally:
        Path(half).unlink(missing_ok=True)


# A RAW file

def _read_at(file, place: int, count: int) -> bytes:
    file.seek(place)
    return file.read(count)


def _save(file) -> None:
    file.flush()
    os.fsync(file.fileno())


def _seen(path: Path):
    """What LibRaw makes of a RAW file, without developing it. None if it does not know the file."""
    if not formats.rawpy:
        return None
    try:
        with open(path, "rb") as file, formats.rawpy.imread(file) as raw:
            return (tuple(raw.sizes), raw.raw_type, tuple(raw.camera_whitebalance), raw.color_desc,
                    tuple(raw.black_level_per_channel), raw.white_level, raw.num_colors)
    except Exception:  # every kind of file has its own errors
        return None


def _change_raw(path: Path, place: tuple[float, float] | None) -> None:
    with open(path, "rb") as file:
        size = file.seek(0, os.SEEK_END)
        start, end = _read_at(file, 0, 8), _read_at(file, max(0, size - NOTE), NOTE)
        before = _before(start, end, size)
        if not place and not before:
            return
        order = _order(start)
        first, was = before or (start[4:8], size)
        if place:
            entries, following = _entries(order, lambda at, count: _read_at(file, at, count), was, struct.unpack(order + "I", first)[0])
            where, tail = _tail(order, was, first, entries, following, *place)
            if before and _read_at(file, was, size - was) == tail:
                return
        old = (start[4:8], _read_at(file, was, size - was)) if before else None
    # Written in the file itself: at every moment the four bytes at the start point to a list that is complete.
    seen = _seen(path) if place else None
    with open(path, "r+b") as file:
        def point(to: bytes) -> None:
            file.seek(4)
            file.write(to)
            _save(file)

        def back() -> None:
            point(first)
            file.truncate(was)
            _save(file)

        def put(to: bytes, end: bytes) -> None:
            back()
            file.seek(was)
            file.write(end)
            _save(file)
            if _read_at(file, was, len(end) + 1) != end:
                raise OSError(tr("the copy is not right"))
            point(to)
        if not place:
            return back()
        try:
            put(struct.pack(order + "I", where), tail)
            _check(path, place)
            if seen and _seen(path) != seen:
                raise NotPossible
        except BaseException:
            if old:
                put(*old)
            else:
                back()
            raise


# For the rest of the app

def _check(path, place: tuple[float, float]) -> None:
    """Can everyone find the place again, as our own reading does?"""
    try:
        with open(path, "rb") as file:
            jpg = file.read(2) == b"\xff\xd8"
        if jpg:
            [tags] = exif.read(path, exif.GPS)
        else:
            with open(path, "rb") as file:
                tags = exif.of_tiff(file, exif.GPS)
        found = [sum(float(part) / 60 ** power for power, part in enumerate(tags[number])) for number in (2, 4)]
    except Exception as error:
        raise NotPossible from error
    if any(abs(there - abs(wanted)) > 1e-6 for there, wanted in zip(found, place)):
        raise NotPossible


def write(path: Path, lat: float, lng: float) -> None:
    """Raises NotPossible or an OSError if it does not work; then the file is as it was."""
    if not supported(path):
        raise NotPossible
    with lock:
        (_change_raw if formats.is_raw(path) else _change_jpg)(path, (lat, lng))


def restore(path: Path) -> None:
    """The file as it was before write(). Does nothing if we did not write in it."""
    if supported(path):
        with lock:
            (_change_raw if formats.is_raw(path) else _change_jpg)(path, None)


def original_sha(file) -> str:
    """The sha of an open file as it was before write(), so a photo with another place stays the same photo."""
    size = file.seek(0, os.SEEK_END)
    start, end = _read_at(file, 0, 8), _read_at(file, max(0, size - NOTE), NOTE)
    file.seek(0)
    if start.startswith(b"\xff\xd8"):
        return hashlib.sha1(_jpg_before(file.read())).hexdigest()
    before = _before(start, end, size)
    if not before:
        return hashlib.file_digest(file, "sha1").hexdigest()
    first, left = before
    sha = hashlib.sha1(start[:4] + first)
    file.seek(8)
    left -= 8
    while left > 0 and (part := file.read(min(left, 1 << 20))):
        sha.update(part)
        left -= len(part)
    return sha.hexdigest()
