"""One task at a time in the background, with progress for the Data page."""
import threading
import traceback
from pathlib import Path

from .db import connect
from .language import tr


class Stopped(Exception):
    """A task that decides to stop by itself, with an explanation for the user."""


class Job:
    def __init__(self, folder: Path):
        self.folder = folder
        self.lock = threading.Lock()
        # For anyone not on the Data page: nothing, "" while we are still looking, or a notice.
        self.news: str | None = None
        self.state = {"running": False, "title": "", "done": 0, "total": 0, "message": "", "error": False}

    @property
    def running(self) -> bool:
        return self.state["running"]

    def start(self, title: str, work) -> bool:
        """`work(db, progress)` returns the notice. False if something is already running."""
        with self.lock:
            if self.running:
                return False
            self.state = {"running": True, "title": title, "done": 0, "total": 0, "message": "", "error": False}
        threading.Thread(target=self._run, args=[work], daemon=True).start()
        return True

    def _progress(self, done: int, total: int) -> None:
        self.state.update(done=done, total=total)

    def _run(self, work) -> None:
        db = connect(self.folder)
        try:
            message, error = work(db, self._progress), False
            db.commit()
        except Stopped as stop:
            message, error = str(stop), True
        except Exception as problem:
            traceback.print_exc()
            message, error = tr("Something went wrong: {problem}", problem=f"{type(problem).__name__}: {problem}"), True
        finally:
            db.close()
        self.state.update(running=False, message=message, error=error)
