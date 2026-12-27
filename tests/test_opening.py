"""The opening screen: there at once, and the real page once the app has loaded."""
import subprocess
import sys
import threading
from pathlib import Path

from werkzeug.test import Client

from picabird.app import create_app
from picabird.opening import Opening

PAGE = {"Accept": "text/html,*/*"}  # as a browser asks for a page


def test_first_the_opening_screen_then_the_app(tmp_path):
    ready = threading.Event()

    def load(shown):
        ready.wait()
        return create_app(tmp_path)
    opening = Opening(load)
    client, answers = Client(opening), []
    assert 'fetch("/opening"' in client.get("/", headers=PAGE).text
    assert client.get("/settings/window").json["mode"] == "starting"
    # Anything else waits for the app, and so does the question whether it is ready.
    waiting = [threading.Thread(target=lambda path=path: answers.append(Client(opening).get(path).status_code))
               for path in ("/opening", "/data/task")]
    for thread in waiting:
        thread.start()
    waiting[0].join(0.2)
    assert answers == []
    ready.set()
    for thread in waiting:
        thread.join(30)
    assert answers == [200, 200]
    opening.page_loaded()
    assert not opening.shown.is_set()  # that was the opening screen
    assert "<title>Species" in client.get("/", headers=PAGE).text
    opening.page_loaded()
    assert opening.shown.is_set()


def test_opening_screen_also_when_the_app_was_faster(tmp_path):
    opening = Opening(lambda shown: create_app(tmp_path))
    opening.done.wait()
    client = Client(opening)
    assert 'fetch("/opening"' in client.get("/", headers=PAGE).text
    opening.page_loaded()
    assert not opening.shown.is_set()
    assert client.get("/opening").status_code == 200
    assert "<title>Species" in client.get("/", headers=PAGE).text


def test_says_why_the_app_does_not_start():
    def load(shown):
        raise RuntimeError("disk full")
    opening = Opening(load)
    opening.done.wait()
    answer = Client(opening).get("/opening")
    assert answer.status_code == 500 and "RuntimeError: disk full" in answer.text


def test_window_does_not_wait_for_the_large_parts():
    """Loading these takes seconds on Windows, so only the app behind the opening screen may do that."""
    code = "import sys, run; print([name for name in ('flask', 'PIL', 'numpy', 'onnxruntime', 'rawpy') if name in sys.modules])"
    found = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parent.parent, capture_output=True, text=True)
    assert found.stdout.strip() == "[]", found.stderr


def test_app_opens_without_recognition():
    code = "import sys; from picabird import app; print('onnxruntime' in sys.modules)"
    found = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parent.parent, capture_output=True, text=True)
    assert found.stdout.strip() == "False", found.stderr
