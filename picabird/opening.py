"""The opening screen: the window opens at once, and the rest of the app loads behind it.

The same address first gives screen/page.html and afterwards the real page. Any other question simply waits a little longer.
"""
import json
import threading
import traceback
from pathlib import Path

from . import single
from .language import tr

PAGE = Path(__file__).parent / "screen" / "page.html"


class Opening:
    """What the server runs. `load(shown)` makes the real app, in the background. `shown` is set once its first page is
    there: large tasks wait for that, because they make everything else slow."""

    def __init__(self, load, bird=None):
        self.app = None
        self.problem = ""
        self.done = threading.Event()
        self.shown = threading.Event()
        self.asked = False  # for a page of the real app
        self.bird = bird  # on Windows, see bird.py
        threading.Thread(target=self._load, args=[load], daemon=True).start()

    def _load(self, load) -> None:
        try:
            self.app = load(self.shown)
        except Exception as error:
            traceback.print_exc()
            self.problem = f"{type(error).__name__}: {error}"
        self.done.set()

    def page_loaded(self) -> None:
        """The window has a page, with all its photos. Was that one of the app itself?"""
        if self.asked:
            self.finish()

    def finish(self) -> None:
        self.shown.set()
        self._send_away()

    def _send_away(self) -> None:
        flying, self.bird = self.bird, None
        if flying:
            flying.kill()

    def __call__(self, environ, start_response):
        path = environ["PATH_INFO"]
        page = environ["REQUEST_METHOD"] == "GET" and "text/html" in environ.get("HTTP_ACCEPT", "")
        if not self.done.is_set():
            if path == "/settings/window":  # someone opens the app again, see single.py
                return _answer(start_response, "200 OK", "application/json",
                               json.dumps({"mode": "starting", "version": single.VERSION}))
            if page:
                text = PAGE.read_text("utf-8")
                return _answer(start_response, "200 OK", "text/html",
                               text.replace("<html>", "<html data-bird>", 1) if self.bird else text)
            self.done.wait()
        if not self.app:
            self.finish()
            return _answer(start_response, "500 Internal Server Error", "text/plain",
                           tr("PicABird could not start: {problem}", problem=self.problem))
        if path == "/opening":  # the opening screen asks this, to know when it is done
            return _answer(start_response, "200 OK", "text/plain", "")
        if self.asked and path == "/settings/window":  # theme.js, when the page is about to appear
            self._send_away()
        self.asked = self.asked or page
        return self.app(environ, start_response)


def _answer(start_response, status: str, kind: str, text: str) -> list[bytes]:
    body = text.encode()
    start_response(status, [("Content-Type", f"{kind}; charset=utf-8"), ("Content-Length", str(len(body))),
                            ("Cache-Control", "no-store")])
    return [body]
