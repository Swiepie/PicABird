"""Reads the large files that the window on Windows needs, before it asks for them.

Right after the computer starts nothing of those is in memory. The window then reads them in thousands of small pieces,
all over the disk and one after the other. Reading them whole, and next to the rest, is much faster.
"""
import os
import threading
from pathlib import Path

NET = ("mscorlib", "System", "System.Core", "System.Drawing", "System.Windows.Forms")
BROWSER = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"  # WebView2, as pywebview looks for it
PARTS = ("msedgewebview2.exe", "msedge_elf.dll", "icudtl.dat", "v8_context_snapshot.bin", "resources.pak",
         "resources.pri", "msedge.dll")


def start() -> None:
    for files in (_net, _browser):
        threading.Thread(target=_read, args=[files], daemon=True).start()


def _read(files) -> None:
    piece = bytearray(4 << 20)  # large, so this hardly ever stops the rest of the app
    try:
        for path in files():
            with open(path, "rb", buffering=0) as file:
                while file.readinto(piece):
                    pass
    except OSError:  # then the window reads it itself, as always
        pass


def _net():
    windows = Path(os.environ["SystemRoot"])
    yield from (windows / "Microsoft.NET" / "Framework64" / "v4.0.30319" / name for name in ("clr.dll", "clrjit.dll"))
    ready = windows / "assembly" / "NativeImages_v4.0.30319_64"
    for name in NET:
        yield from (ready / name).glob("*/*.ni.dll")


def _browser():
    import winreg
    for root, folder in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"), (winreg.HKEY_CURRENT_USER, "SOFTWARE")):
        try:
            with winreg.OpenKey(root, rf"{folder}\Microsoft\EdgeUpdate\Clients\{BROWSER}") as key:
                place = Path(winreg.QueryValueEx(key, "location")[0], winreg.QueryValueEx(key, "pv")[0])
        except OSError:
            continue
        yield from (place / name for name in PARTS if (place / name).is_file())
        return
