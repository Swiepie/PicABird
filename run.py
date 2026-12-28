"""Starts the app in its own window, or in the browser if that is not possible."""
import os
import sys
import threading
import webbrowser
from contextlib import closing
from pathlib import Path

if sys.argv[1:2] == ["--bird"]:  # before everything else, because it should be there at once
    from picabird import bird
    bird.show(int(sys.argv[2]), Path(sys.argv[3]))
    sys.exit()

from waitress import create_server

# The rest only in load(): it takes long, and the window must not wait for it.
from picabird import ahead, bird, desktop, single, update
from picabird.db import connect, data_dir
from picabird.opening import Opening

# Not 5000: macOS itself uses that port, and so does the Observation visualiser.
PORT = int(os.environ.get("PICABIRD_PORT", "5050"))
URL = f"http://127.0.0.1:{PORT}/"


def show(url: str, opening: Opening) -> bool:
    """True if there was a window and it has been closed."""
    if own_window() and desktop.show_window(url, data_dir(), opening.page_loaded):
        return True
    opening.finish()
    desktop.mode = "browser"
    webbrowser.open(url)
    return False


def own_window() -> bool:
    return desktop.available() and "PICABIRD_BROWSER" not in os.environ


def load(shown: threading.Event):
    """Everything except the window."""
    from picabird.app import create_app
    from picabird.pages import data, website
    app = create_app(download=True)
    with closing(connect(data_dir())) as db:
        app.config["DOWNLOADER"].start(db)  # carry on where we stopped last time
    app.config["BACKUP"].start(shown)
    data.read_new_photos(app, shown)
    website.prepare(app, shown)
    return app


def main() -> None:
    if sys.argv[1:2] == [update.REPLACE]:
        update.take_over(Path(sys.argv[2]), data_dir())
        return
    if not single.make_room(URL, data_dir()):
        return
    flying = None
    if sys.platform == "win32" and own_window():
        flying = bird.start(data_dir())  # before anything else
        ahead.start()
    updated = update.possible() and (data_dir() / update.RESULT).exists()
    opening = Opening(load, flying)
    server = create_server(opening, host="127.0.0.1", port=PORT, threads=8)
    running = threading.Thread(target=server.run, daemon=True)
    running.start()
    if update.possible():
        threading.Thread(target=update.clean_up, args=[data_dir()], daemon=True).start()
    if not show(f"{URL}settings#version" if updated else URL, opening):
        print(f"PicABird is running at {URL}\nLeave this window open. Close it to stop.")
        running.join()


if __name__ == "__main__":
    main()
