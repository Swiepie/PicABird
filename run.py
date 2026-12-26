"""Starts the app in its own window, or in the browser if that is not possible."""
import os
import sys
import threading
import webbrowser
from contextlib import closing
from pathlib import Path

from waitress import create_server

from picabird import desktop, single, update
from picabird.app import create_app
from picabird.db import connect, data_dir
from picabird.pages import data, website

# Not 5000: macOS itself uses that port, and so does the Observation visualiser.
PORT = int(os.environ.get("PICABIRD_PORT", "5050"))
URL = f"http://127.0.0.1:{PORT}/"


def show(url: str) -> bool:
    """True if there was a window and it has been closed."""
    if desktop.available() and "PICABIRD_BROWSER" not in os.environ:
        if desktop.show_window(url, data_dir()):
            return True
    desktop.mode = "browser"
    webbrowser.open(url)
    return False


def main() -> None:
    if sys.argv[1:2] == [update.REPLACE]:
        update.take_over(Path(sys.argv[2]), data_dir())
        return
    if not single.make_room(URL, data_dir()):
        return
    app = create_app(download=True)
    with closing(connect(data_dir())) as db:
        app.config["DOWNLOADER"].start(db)  # carry on where we stopped last time
    data.read_new_photos(app)
    server = create_server(app, host="127.0.0.1", port=PORT, threads=8)
    running = threading.Thread(target=server.run, daemon=True)
    running.start()
    website.prepare(app)
    updated = update.possible() and (data_dir() / update.RESULT).exists()
    if update.possible():
        threading.Thread(target=update.clean_up, args=[data_dir()], daemon=True).start()
    if not show(f"{URL}settings#version" if updated else URL):
        print(f"PicABird is running at {URL}\nLeave this window open. Close it to stop.")
        running.join()


if __name__ == "__main__":
    main()
