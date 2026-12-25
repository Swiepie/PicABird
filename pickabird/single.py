"""One app at a time. Whoever opens it again gets the window that is already open, or replaces another version."""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PATIENCE = 30  # seconds

_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # never through a proxy
_lock = None  # stays open as long as the app runs; the system then releases the lock itself


def _version() -> str:
    """The same app in the same folder, and not replaced since."""
    files = [Path(sys.executable)] if hasattr(sys, "_MEIPASS") else Path(__file__).parent.rglob("*.py")
    return f"{Path(__file__).parent} {max(file.stat().st_mtime for file in files)}"


VERSION = _version()  # at the start, because after that someone can replace the files


def claim(data: Path) -> bool:
    global _lock
    file = open(data / "app.slot", "a")
    try:
        if sys.platform == "win32":
            import msvcrt
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        file.close()
        return False
    _lock = file
    return True


def make_room(url: str, data: Path) -> bool:
    """False if the same app is already open: its window is then at the front."""
    data.mkdir(parents=True, exist_ok=True)
    port = int(url.rstrip("/").rpartition(":")[2])
    claimed = False
    for _ in range(PATIENCE * 2):
        claimed = claimed or claim(data)
        if claimed and _free(port):
            return True
        other = _ask(url)
        if claimed and not other:
            return True
        if other and other["mode"] == "window" and other["version"] == VERSION and _show(url, port):
            return False
        # Another version, or one that keeps running invisibly after its browser was closed.
        if other and other["mode"] != "starting":
            for pid in _listeners(port):
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:  # just stopped by itself, or belongs to another user
                    pass
        time.sleep(0.5)
    raise RuntimeError("PickABird is already running, but does not answer. Restart your computer and try again.")


def _free(port: int) -> bool:
    """Only a quick check for Windows: there a refused connection takes two seconds."""
    if sys.platform != "win32":
        return False
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _ask(url: str) -> dict | None:
    """Nothing if no app is running."""
    try:
        with _open(f"{url}settings/window", timeout=5) as answer:
            return json.load(answer)
    except urllib.error.HTTPError:
        # Versions from before this check do not know this address.
        if _is_ours(url):
            return {"mode": "old", "version": ""}
    except OSError as error:
        # No answer is something else than nobody home.
        refused = isinstance(getattr(error, "reason", error), ConnectionRefusedError)
        return None if refused else {"mode": "starting", "version": ""}
    except ValueError:
        pass
    raise RuntimeError(f"Another program is already using {url}. Close that first.")


def _is_ours(url: str) -> bool:
    try:
        with _open(url, timeout=5) as page:
            text = page.read().decode("utf-8", "replace")
            return "PickABird</title>" in text or "Vogelfoto's</title>" in text  # its earlier name
    except OSError:
        return False


def _show(url: str, port: int) -> bool:
    if sys.platform == "win32":
        import ctypes
        # Only something you just started yourself may bring another window to the front.
        for pid in _listeners(port):
            ctypes.windll.user32.AllowSetForegroundWindow(pid)
    try:
        _open(f"{url}settings/window/show", b"", timeout=5).close()
        return True
    except OSError:  # the window was just closing
        return False


def _listeners(port: int) -> set[int]:
    """The processes listening on this port."""
    if sys.platform == "win32":
        lines = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, errors="replace",
                               creationflags=subprocess.CREATE_NO_WINDOW).stdout.splitlines()
        rows = [line.split() for line in lines]
        # The last column is the process; the fourth is translated, so look at the empty address on the other side.
        found = {int(row[-1]) for row in rows if len(row) == 5 and row[1:3] == [f"127.0.0.1:{port}", "0.0.0.0:0"]}
    else:
        found = {int(pid) for pid in subprocess.run(["lsof", "-nP", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"],
                                                    capture_output=True, text=True).stdout.split()}
    return found - {os.getpid()}
