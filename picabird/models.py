"""Opens the models of the bird recognition, and closes them again once nobody needed them for a while.

Together they take a few hundred MB, and you only need them for new photos and when you point out a bird.
"""
import ctypes
import gc
import sys
import threading
import time
from pathlib import Path

REST = 60  # seconds; opening them again takes less than one


class Models:
    def __init__(self):
        self.lock = threading.Lock()
        self.open: dict[Path, object] = {}
        self.used = 0.0
        self.waiting = False

    def session(self, path: Path):
        """The model in this file. Whoever is still busy with it can finish, also if it is closed meanwhile."""
        import onnxruntime  # only now, because loading it takes long; see spot.libraries()
        with self.lock:
            if path not in self.open:
                self.open[path] = onnxruntime.InferenceSession(path, providers=["CPUExecutionProvider"])
            self.used = time.monotonic()
            if not self.waiting:
                threading.Thread(target=self._close_after_rest, daemon=True).start()
                self.waiting = True
            return self.open[path]

    def _close_after_rest(self) -> None:
        while True:
            with self.lock:
                left = self.used + REST - time.monotonic()
                if left <= 0:
                    self.open.clear()
                    self.waiting = False
                    break
            time.sleep(left)
        give_back()


def give_back() -> None:
    """Without this, the memory of the models partly stays with the app instead of going back to the computer."""
    gc.collect()
    try:
        if sys.platform == "win32":
            ctypes.CDLL("ucrtbase")._heapmin()
        elif sys.platform == "darwin":
            ctypes.CDLL(None).malloc_zone_pressure_relief(None, ctypes.c_size_t(0))
        else:
            ctypes.CDLL(None).malloc_trim(ctypes.c_size_t(0))
    except (OSError, AttributeError):  # another kind of Linux: then a little more stays in use
        pass


session = Models().session
