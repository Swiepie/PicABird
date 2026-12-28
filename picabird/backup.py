"""A backup every day of everything you chose: birds, hearts, notes, albums and settings. Your photos themselves are not in it.

It is the file of "Download everything" without photos, so another computer can load it as well.
"""
import re
import sqlite3
import threading
import time
import traceback
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from . import transfer
from .db import connect

FOLDER = "backup"
NAME = re.compile(r"picabird-(\d{4}-\d\d-\d\d)-(\d\d)(\d\d)\d\d\.zip")
DAYS, MONTHS = 7, 12       # of this many days and months the last backup stays, counting only those that have one
PAUSE = 60 * 60            # seconds; the app can stay open for days
LONGEST_WAIT = 20          # seconds, for the first page when the app opens


def files(data: Path) -> list[Path]:
    """The newest first."""
    return sorted((path for path in (data / FOLDER).glob("*.zip") if NAME.fullmatch(path.name)), reverse=True)


def moment(path: Path) -> tuple[str, str]:
    """The day and the time of a backup."""
    day, hour, minute = NAME.fullmatch(path.name).groups()
    return day, f"{hour}:{minute}"


def _clean_up(data: Path, today: str) -> None:
    days, months = {}, {}
    for path in files(data):
        day = moment(path)[0]
        days.setdefault(day, path)
        months.setdefault(day[:7], path)
    keep = {*list(days.values())[:DAYS], *list(months.values())[:MONTHS]}
    for path in files(data):
        if path not in keep and moment(path)[0] != today:
            path.unlink(missing_ok=True)


class Keeper:
    """Makes the backups, alongside everything else."""

    def __init__(self, data: Path):
        self.data = data
        self.lock = threading.Lock()
        self.checked: date | None = None   # the last day we looked whether something changed
        self.problem = ""

    def make(self) -> bool:
        """False if there is nothing to keep, or if nothing changed since the last backup. May raise an OSError."""
        with self.lock, closing(connect(self.data)) as db:
            if _is_empty(db):
                return False  # after a fresh start the backups from before must not make room for this
            text = transfer.to_text(db, same_computer=True)
            made = files(self.data)
            if made and transfer.read_text(made[0]) == text:
                return False
            now = datetime.now()
            while (target := self.data / FOLDER / f"picabird-{now:%Y-%m-%d-%H%M%S}.zip").exists():
                now += timedelta(seconds=1)
            target.parent.mkdir(exist_ok=True)
            # The real name only at the end, so there is never half a backup.
            half = target.with_suffix(".part")
            try:
                transfer.write_text(half, text)
                half.replace(target)
            finally:
                half.unlink(missing_ok=True)
            _clean_up(self.data, f"{now:%Y-%m-%d}")
            return True

    def daily(self) -> None:
        """Once a day; for the rest of the day this costs nothing."""
        today, made = date.today(), files(self.data)
        if self.checked == today or made and moment(made[0])[0] == today.isoformat():
            return
        try:
            self.make()
            self.checked, self.problem = today, ""
        except (OSError, sqlite3.Error) as error:  # for example a full disk; we try again in an hour
            traceback.print_exc()
            self.problem = str(getattr(error, "strerror", None) or error)

    def start(self, after: threading.Event | None = None) -> None:
        """Waits for `after`: the first page goes first."""
        def work():
            if after:
                after.wait(LONGEST_WAIT)
            while True:
                self.daily()
                time.sleep(PAUSE)
        threading.Thread(target=work, daemon=True).start()


def _is_empty(db: sqlite3.Connection) -> bool:
    return not db.execute("SELECT EXISTS (SELECT 1 FROM species) OR EXISTS (SELECT 1 FROM photos) "
                          "OR EXISTS (SELECT 1 FROM trips)").fetchone()[0]
