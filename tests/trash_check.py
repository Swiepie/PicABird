"""Puts a drawn photo in the real bin. Runs on GitHub, on Windows and Mac."""
import os
import sys
import tempfile
import time
from pathlib import Path

from picabird import desktop, trash

problems = []


def check(what, good):
    print("ok:" if good else "ERROR:", what, flush=True)
    if not good:
        problems.append(what)


def refused(what, path):
    """Without a bin the file must not be gone."""
    try:
        trash.throw_away(path)
        check(f"{what}: should have refused", False)
    except OSError as error:
        check(f"{what}: {error}, because {error.__cause__}", True)
    check(f"{what}: nothing extra is left behind", len(list(path.parent.glob(path.name + "*"))) == 1)
    check(f"{what}: the file is still there", path.read_bytes() == b"photo " + path.stem.encode())


def make(name):
    path = folder / f"{name}.jpg"
    path.write_bytes(b"photo " + name.encode())
    return path


def in_the_bin(content):
    root = Path(f"{os.environ['SystemDrive']}\\$Recycle.Bin") if sys.platform == "win32" else Path.home() / ".Trash"
    # Windows puts a "$I" file with the old name next to each file, and can still be writing it.
    return any(path.read_bytes() == content for path in root.rglob("*.jpg") if not path.name.startswith("$I"))


folder = Path(tempfile.mkdtemp(dir=Path.home())).resolve()
photo = make("merel é 'één'")
trash.throw_away(photo)
check("gone from the folder", not photo.exists())
check("in the bin", in_the_bin("photo merel é 'één'".encode()))

if sys.platform == "win32":
    import winreg
    share = make("network")
    refused("network folder", Path(f"\\\\localhost\\{share.drive[0]}$" + str(share)[2:]))
    # "Delete files immediately", an option in the properties of the recycle bin.
    BASE = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket"
    drives = os.popen(f"mountvol {share.drive}\\ /L").read().strip()
    volume = drives[drives.index("{"):drives.index("}") + 1]
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{BASE}\Volume\{volume}") as key:
        winreg.SetValueEx(key, "NukeOnDelete", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "MaxCapacity", 0, winreg.REG_DWORD, 1000)
    refused("recycle bin switched off", make("switched off"))
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{BASE}\Volume\{volume}", 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "NukeOnDelete", 0, winreg.REG_DWORD, 0)
else:
    # A disk without a bin: read-only, like a locked card.
    path = make("fixed")
    folder.chmod(0o555)
    refused("locked folder", path)
    folder.chmod(0o755)
# Right-clicking in a trip: the folder opens with the file selected.
path = make("show é, with a space")
desktop.reveal(path)
if sys.platform == "win32":
    import win32com.client
    found = []
    for _ in range(20):
        time.sleep(1)
        for window in win32com.client.Dispatch("Shell.Application").Windows():
            found = [item.Path for item in window.Document.SelectedItems()]
            print("window:", window.LocationURL, found, flush=True)
            if str(path) in found:
                break
        if str(path) in found:
            break
    check(f"Explorer selects: {found}", str(path) in found)
print("problems:", problems)
sys.exit(bool(problems))
