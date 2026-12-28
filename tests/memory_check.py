"""Recognises photos with the real models and checks that the memory goes back afterwards. Runs on GitHub."""
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from picabird import models, recognise, scan
from picabird.app import create_app
from picabird.db import connect
from tests.helpers import save, scene

PHOTOS = 8


def memory() -> float:
    """In MB, as Task Manager and Activity Monitor count it: only what this app itself uses."""
    if sys.platform == "win32":
        command = f"(Get-CimInstance Win32_PerfFormattedData_PerfProc_Process -Filter 'IDProcess={os.getpid()}').WorkingSetPrivate"
        return int(subprocess.check_output(["powershell", "-NoProfile", "-Command", command], text=True)) / 2 ** 20
    if sys.platform == "darwin":
        text = subprocess.check_output(["vmmap", "--summary", str(os.getpid())], text=True)
        number, unit = re.search(r"Physical footprint:\s+([\d.]+)([KMG])", text).groups()
        return float(number) * {"K": 1 / 1024, "M": 1, "G": 1024}[unit]
    return int(re.search(r"Private_Dirty:\s+(\d+)", Path("/proc/self/smaps_rollup").read_text())[1]) / 1024


def main() -> None:
    models.REST = 5
    folder, photos = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    for number in range(PHOTOS):
        save(scene(number, (4000, 3000)), photos / f"{number}.jpg", f"2025-03-02T09:16:0{number}")
    create_app(folder).test_client().get("/")
    db = connect(folder)
    scan.scan(db, folder, [str(photos)], lambda *_: None)
    assert recognise.available()
    seen = {"photos read": memory()}
    give_back = models.give_back

    def measured():
        seen["models closed"] = memory()
        give_back()
    models.give_back = measured
    for turn in ("recognised", "recognised again"):
        db.execute("UPDATE photos SET embedding = NULL, bird = NULL")
        begin = time.monotonic()
        assert recognise.run(db, lambda *_: None) == PHOTOS
        took = time.monotonic() - begin
        seen[turn] = memory()
        time.sleep(models.REST + 5)
        seen[f"{turn}, after a rest"] = memory()
        print(turn, f"{took:.1f} s", {what: round(size) for what, size in seen.items()}, flush=True)
        extra, left = (seen[key] - seen["photos read"] for key in (turn, f"{turn}, after a rest"))
        assert extra > 100, "the measuring itself is wrong"
        assert left < extra / 3, "the memory did not go back"


if __name__ == "__main__":
    main()
