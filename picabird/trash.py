"""Photos to the computer's bin. If that fails, the file stays where it is.

This app itself never deletes a photo. The RAW file of a photo goes along if we are sure that it belongs to it.
"""
import os
import shutil
import sqlite3
import sys
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from . import companions, organise, trips
from .language import tr
from .online import FOLDER
from .scan import file_sha

NAME = {"win32": "Recycle Bin"}.get(sys.platform, "bin")
WAIT = 10  # seconds, if the app is just moving files


@dataclass
class Result:
    done: int = 0
    problems: list[str] = field(default_factory=list)
    along: int = 0                                          # RAW files that went to the bin too
    left: list[Path] = field(default_factory=list)          # RAW files that may belong to another photo


def _to_trash(path: Path) -> None:
    """Raises an OSError if it is not possible, for example on a disk without a bin."""
    if sys.platform == "darwin":
        from Foundation import NSURL, NSFileManager
        done, _, error = NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(
            NSURL.fileURLWithPath_(str(path)), None, None)
        if not done:
            raise OSError(error.localizedDescription())
    elif sys.platform == "win32":
        _to_recycle_bin(path)
    else:
        from send2trash.plat_other import send2trash
        send2trash(str(path))


def _to_recycle_bin(path: Path) -> None:
    """Without a recycle bin, for example on a network drive, Windows sometimes really deletes a file.

    So we hold on to it until we see that it is in the recycle bin, and otherwise it comes back.
    """
    spare = path.with_name(f"{path.name}.kept-aside")
    try:
        os.link(path, spare)  # the same file under a second name, so done at once
    except OSError:
        with open(path, "rb") as source, open(spare, "xb") as target:
            shutil.copyfileobj(source, target)
        shutil.copystat(path, spare)
    try:
        size, landed = path.stat().st_size, _recycle(path)
        if not landed or not os.path.exists(landed) or os.path.getsize(landed) != size:
            raise OSError(tr("no recycle bin on this disk"))
    finally:
        if os.path.lexists(path):
            spare.unlink()
        elif sys.exc_info()[0]:
            os.rename(spare, path)
        else:
            spare.unlink()


def _recycle(path: Path) -> str | None:
    """Where the file is in the recycle bin, or nothing if it did not get there."""
    import pythoncom
    from send2trash.win.IFileOperationProgressSink import FileOperationProgressSink
    from win32com.shell import shell, shellcon
    pythoncom.CoInitialize()
    try:
        action = pythoncom.CoCreateInstance(shell.CLSID_FileOperation, None, pythoncom.CLSCTX_ALL,
                                            shell.IID_IFileOperation)
        # Without asking, and with the recycle bin: FOFX_ADDUNDORECORD and FOFX_RECYCLEONDELETE.
        action.SetOperationFlags(shellcon.FOF_NOCONFIRMATION | shellcon.FOF_NOERRORUI | shellcon.FOF_SILENT
                                 | shellcon.FOFX_EARLYFAILURE | 0x20000000 | 0x00080000)
        watch = FileOperationProgressSink()  # stops if Windows itself says it would really delete
        item = shell.SHCreateItemFromParsingName(str(path), None, shell.IID_IShellItem)
        action.DeleteItem(item, pythoncom.WrapObject(watch, shell.IID_IFileOperationProgressSink))
        action.PerformOperations()
        return None if action.GetAnyOperationsAborted() else watch.newItem
    except pythoncom.com_error as error:
        raise OSError(error.strerror) from error
    finally:
        pythoncom.CoUninitialize()


def throw_away(path: Path) -> None:
    try:
        _to_trash(path)
    except Exception as error:
        raise OSError(tr("cannot be moved to the {bin}", bin=tr(NAME))) from error
    if os.path.lexists(path):
        raise OSError(tr("is still at {path}", path=path))


def _check(photo: sqlite3.Row) -> Path:
    """Only the file we know goes away, not something else that got that name in the meantime."""
    path = Path(photo["path"])
    if not photo["path"] or not path.is_file():
        raise OSError(tr("file not found"))
    stat = path.stat()
    if (stat.st_mtime, stat.st_size) != (photo["mtime"], photo["size"]) and file_sha(path) != photo["sha"]:
        raise OSError(tr("changed in the meantime, read your photos in again first"))
    return path


def _own(db: sqlite3.Connection, data: Path, photo_id: int, going: set[int], result: Result) -> None:
    """`going`: all photos you delete together with this one."""
    photo = db.execute("SELECT * FROM photos WHERE id = ? AND trashed IS NULL", [photo_id]).fetchone()
    if not photo:
        return
    path = _check(photo)
    folders = companions.Folders()
    raws = companions.raws(db, photo, folders)
    sure, doubt = raws.sure, raws.likely + raws.doubt
    if sure and companions.needed(db, photo, folders, going):
        sure, doubt = [], sure + doubt
    sidecars = [entry[0] for entry in companions.sidecars([path, *sure], folders)]
    result.left += doubt
    # Remember first, only then remove: if the app stops halfway, the photo does not come back as new.
    db.execute("UPDATE photos SET trashed = path, path = '', missing = 1 WHERE id = ?", [photo_id])
    # The photo on the site must not replace it.
    db.execute("UPDATE online_photos SET removed = 1 WHERE id = ?", [photo["online_id"]])
    db.commit()
    try:
        throw_away(path)
    except OSError:
        if path.is_file():
            db.execute("UPDATE photos SET trashed = NULL, path = ?, missing = 0 WHERE id = ?", [str(path), photo_id])
            db.execute("UPDATE online_photos SET removed = 0 WHERE id = ?", [photo["online_id"]])
            db.commit()
        raise
    for small in (data / "thumbs").glob(f"{photo['sha']}*.jpg"):  # also the part you see in Species
        small.unlink(missing_ok=True)
    for extra in sure + sidecars:
        try:
            if extra in sure:
                known = db.execute("SELECT orig_path FROM raw_files WHERE path = ?", [str(extra)]).fetchone()
                companions.remember(db, extra, extra.stat(), photo_id, known["orig_path"] if known else None)
                db.commit()
            throw_away(extra)
            result.along += extra in sure
        except OSError as error:
            result.problems.append(f"{extra.name} ({error.strerror or error})")


def _online(db: sqlite3.Connection, data: Path, online_id: int, going: set[int], result: Result) -> None:
    """Only the copy on this computer. Nothing changes on the site itself."""
    if not db.execute("SELECT 1 FROM online_photos WHERE id = ?", [online_id]).fetchone():
        return
    path = data / FOLDER / f"{online_id}.jpg"
    if path.is_file():
        throw_away(path)
    db.execute("UPDATE online_photos SET removed = 1 WHERE id = ?", [online_id])
    db.commit()


def _trip(db: sqlite3.Connection, data: Path, number: int, going: set[int], result: Result, folders: dict) -> None:
    """A photo from an album. `folders`: what was in each trip before we started."""
    photo = db.execute("SELECT p.*, t.path FROM trip_photos p JOIN trips t ON t.id = p.trip_id WHERE p.id = ?", [number]).fetchone()
    if not photo:
        return
    root = Path(photo["path"])
    path = trips.full(root, photo["place"], photo["name"])
    known = db.execute("SELECT id FROM photos WHERE path = ? AND trashed IS NULL", [str(path)]).fetchone()
    if known:  # the trip is in a folder with your birds, so there it has to go too
        _own(db, data, known["id"], {known["id"]}, result)
        db.execute("DELETE FROM trip_photos WHERE id = ?", [number])
        db.commit()
        trips.thumb(data, number).unlink(missing_ok=True)
        return
    if photo["trip_id"] not in folders:
        folders[photo["trip_id"]] = trips.contents(root)
    raws = [trips.full(root, *raw) for raw in folders[photo["trip_id"]].raws.get((photo["place"], photo["name"]), [])]
    if raws and _same_name(db, photo, going):
        result.left += raws
        raws = []
    with trips.lock:
        if not path.is_file():
            raise OSError(tr("file not found"))
        stat = path.stat()
        if (stat.st_mtime, stat.st_size) != (photo["mtime"], photo["size"]):
            raise OSError(tr("changed in the meantime"))
        throw_away(path)
        db.execute("DELETE FROM trip_photos WHERE id = ?", [number])
        db.commit()
        trips.thumb(data, number).unlink(missing_ok=True)
        for raw in raws:
            try:
                throw_away(raw)
                result.along += 1
            except OSError as error:
                result.problems.append(f"{raw.name} ({error.strerror or error})")


def _same_name(db: sqlite3.Connection, photo: sqlite3.Row, going: set[int]) -> bool:
    """Do you keep another photo of the same name, for example a HEIC next to the JPG? Then the RAW file belongs to that one as well."""
    def stem(row):
        return str(Path(row["name"]).with_suffix("")).lower()
    return any(stem(row) == stem(photo) and row["id"] not in going for row in db.execute(
        "SELECT id, name FROM trip_photos WHERE trip_id = ? AND place = ? AND id != ?",
        [photo["trip_id"], photo["place"], photo["id"]]))


def remove(db: sqlite3.Connection, data: Path, photos: list[int], online: list[int], albums: list[int] = ()) -> Result:
    """`albums`: the numbers of photos of a trip."""
    result = Result()
    album = partial(_trip, folders={})
    if not organise.lock.acquire(timeout=WAIT):
        result.problems.append(tr("the app is moving photos now, try again later"))
        return result
    try:
        for action, numbers in ((_own, photos), (_online, online), (album, albums)):
            for number in numbers:
                try:
                    action(db, data, number, set(numbers), result)
                    result.done += 1
                except OSError as error:
                    path = (_path(db, number) if action is _own else _name(db, number) if action is album
                            else tr("online photo {number}", number=number))
                    name = Path(path).name
                    result.problems.append(f"{name} ({error.strerror or error})")
    finally:
        organise.lock.release()
    # If two photos share a RAW file, it went along with the last one.
    result.left = [path for path in dict.fromkeys(result.left) if path.is_file()]
    return result


def _name(db: sqlite3.Connection, number: int) -> str:
    row = db.execute("SELECT name FROM trip_photos WHERE id = ?", [number]).fetchone()
    return row["name"] if row else tr("photo {number}", number=number)


def _path(db: sqlite3.Connection, photo_id: int) -> str:
    row = db.execute("SELECT path, trashed FROM photos WHERE id = ?", [photo_id]).fetchone()
    return row["path"] or row["trashed"] or tr("photo {number}", number=photo_id)
