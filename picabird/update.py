"""Gets a new version from GitHub and puts it in the place of this one.

An app cannot replace itself while it is running. So the new version is unpacked in the data folder,
starts there with `--replace`, waits until the old one has closed, puts itself in its place and opens there.
If that fails, the old one comes back.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import language, single
from .jobs import Stopped
from .language import tr

LATEST = os.environ.get("PICABIRD_UPDATE") or "https://api.github.com/repos/Swiepie/PicABird/releases/latest"
BUILT = Path(__file__).parent / "version.json"  # made by tests.yml when building
NEWS = Path(__file__).parent / "news.json"  # also for the release on GitHub, see tests.yml
FILES = {"win32": "PicABird-Windows.zip", "darwin": "PicABird-Mac.zip"}
REPLACE = "--replace"
FOLDER = "update"
RESULT = "update-done.json"
ASIDE = ".old"
PATIENCE = 60  # seconds


def current() -> dict:
    """Number 0 if the app was not built by GitHub."""
    try:
        return json.loads(BUILT.read_text("utf-8"))
    except FileNotFoundError:
        return {"number": 0, "day": ""}


def news() -> list[dict]:
    """What is new in each version, the newest first. The first one is this version, which has no number there."""
    return [{"name": label(block["number"]) if "number" in block else "", "day": block.get("day"),
             "lines": [line[language.current] for line in block["lines"]]} for block in json.loads(NEWS.read_text("utf-8"))]


def label(number: int) -> str:
    """What a version is called. On GitHub the tag stays v66, because that is what versions compare."""
    return f"0.{number}"


def possible() -> bool:
    return hasattr(sys, "_MEIPASS") and sys.platform in FILES


# Checking and downloading

def _open(url: str, kind: str):
    from .online import explain, trusted  # large, and not needed when the app opens
    request = urllib.request.Request(url, headers={"User-Agent": "picabird/1.0", "Accept": kind})
    try:
        return urllib.request.urlopen(request, timeout=30, context=trusted())
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise Stopped(tr("There is no version available yet.")) from error
        raise Stopped(explain(error)) from error
    except OSError as error:
        raise Stopped(explain(error)) from error


def newest() -> dict | None:
    """The latest version, or nothing if you already have it."""
    with _open(LATEST, "application/vnd.github+json") as answer:
        release = json.load(answer)
    number = int(release["tag_name"].removeprefix("v"))
    if number <= current()["number"]:
        return None
    file = next((file for file in release["assets"] if file["name"] == FILES.get(sys.platform)), None)
    if not file:
        raise Stopped(tr("The latest version has no file for this computer."))
    return {"number": number, "news": release.get("body") or "", "url": file["url"], "size": file["size"],
            "digest": file.get("digest") or ""}


def fetch(data: Path, version: dict, progress) -> Path:
    """Downloads, checks and unpacks. Returns the new app."""
    folder = data / FOLDER
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    packed, done, digest = folder / "app.zip", 0, hashlib.sha256()
    try:
        with _open(version["url"], "application/octet-stream") as answer, open(packed, "wb") as file:
            while block := answer.read(1 << 20):
                file.write(block)
                digest.update(block)
                done += len(block)
                progress(done, version["size"])
    except OSError as error:
        raise Stopped(tr("The download was interrupted ({error}). Try again.", error=error)) from error
    if version["digest"] != f"sha256:{digest.hexdigest()}":
        raise Stopped(tr("The download is damaged. Try again."))
    if sys.platform == "darwin":  # zipfile does not keep links, and every Mac app contains those
        subprocess.run(["ditto", "-x", "-k", str(packed), str(folder)], check=True)
        app = folder / "PicABird.app"
    else:
        with zipfile.ZipFile(packed) as archive:
            archive.extractall(folder)
        app = folder / "PicABird" / "PicABird.exe"
    packed.unlink()
    if not app.exists():
        raise Stopped(tr("There is no app in the download."))
    return app


# Replacing

def here() -> Path:
    """The app that is running now: the program on Windows, the whole .app on a Mac."""
    if sys.platform != "darwin":
        return Path(sys.executable)
    app = Path(sys.executable).parents[2]
    return _original(app) if "/AppTranslocation/" in str(app) else app


def _original(app: Path) -> Path:
    """A freshly downloaded app runs from a temporary copy on a Mac. This is where it really is."""
    import ctypes

    import objc
    from Foundation import NSURL
    find = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security").SecTranslocateCreateOriginalPathForURL
    find.restype, find.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_void_p]
    found = find(objc.pyobjc_id(NSURL.fileURLWithPath_(str(app))), None)
    if not found:
        raise Stopped(tr("Drag the app to your Applications folder first, open it there and try again."))
    return Path(objc.objc_object(c_void_p=found).path())


def check_place(app: Path) -> None:
    if not os.access(app.parent, os.W_OK):
        raise Stopped(tr("The app may not change anything in {folder}. Put it in another folder and try again.",
                         folder=app.parent))


def hand_over(new: Path, old: Path) -> None:
    """Starts the new version, which waits until this one has closed."""
    program = new / "Contents" / "MacOS" / "PicABird" if sys.platform == "darwin" else new
    _launch([str(program), REPLACE, str(old)])


def _launch(command: list[str]) -> None:
    # Not from the folder of the app, because that must be able to go.
    subprocess.Popen(command, cwd=Path.home(), start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


def take_over(old: Path, data: Path) -> None:
    """Runs in the new version, from the data folder."""
    problem = ""
    try:
        _wait_for(lambda: single.claim(data), "the old version does not close")
        replace(parts(here(), old))
    except Exception as error:
        traceback.print_exc()
        problem = str(error) or type(error).__name__
    (data / RESULT).write_text(json.dumps({"problem": problem}), "utf-8")
    _launch(["open", "-n", str(old)] if sys.platform == "darwin" else [str(old)])


def parts(new: Path, old: Path) -> list[tuple[Path, Path]]:
    """What gets replaced. Everything else in the folder of the app is yours and stays."""
    pairs = [(new, old)]
    if sys.platform != "darwin":
        pairs.append((new.parent / "_internal", old.parent / "_internal"))
    return pairs


def replace(pairs: list[tuple[Path, Path]]) -> None:
    """All or nothing: if something goes wrong, the old version is back."""
    moved: list[Path] = []
    try:
        for _, old in pairs:
            _remove(_aside(old))
            # Windows sometimes holds the files a little longer after the app has closed.
            _wait_for(lambda: _rename(old, _aside(old)), "the app is still in use")
            moved.append(old)
        for new, old in pairs:
            _copy(new, old)
    except Exception:
        for old in moved:
            _remove(old)
            os.rename(_aside(old), old)
        raise


def _aside(path: Path) -> Path:
    return path.with_name(path.name + ASIDE)


def _rename(old: Path, new: Path) -> bool:
    try:
        os.rename(old, new)
        return True
    except PermissionError:
        return False


def _copy(new: Path, old: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["ditto", str(new), str(old)], check=True)
    elif new.is_dir():
        shutil.copytree(new, old)
    else:
        shutil.copy2(new, old)


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _wait_for(test, problem: str) -> None:
    end = time.monotonic() + PATIENCE
    while not test():
        if time.monotonic() > end:
            raise RuntimeError(problem)
        time.sleep(0.5)


# After replacing

def result(data: Path) -> str | None:
    """How the last update ended, once: nothing, "" if it succeeded, or what went wrong."""
    try:
        problem = json.loads((data / RESULT).read_text("utf-8"))["problem"]
        (data / RESULT).unlink()
        return problem
    except FileNotFoundError:
        return None


def clean_up(data: Path) -> None:
    """Cleans up the previous version and the download, now that this version is running."""
    old = [_aside(path) for _, path in parts(here(), here())]
    for _ in range(PATIENCE):  # the helper may still be closing
        for path in [*old, data / FOLDER]:
            try:
                _remove(path)
            except OSError:
                pass
        if not any(path.exists() for path in [*old, data / FOLDER]):
            return
        time.sleep(1)
