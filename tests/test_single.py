"""Opening the app again while it is already running, with real processes."""
import os
import signal
import socket
import subprocess
import sys
import time

import pytest

from pickabird import single

RUNNING = """
import sys, threading
from pathlib import Path
from pickabird import desktop, single
from pickabird.app import create_app
from waitress import serve
mode, version, port, data = sys.argv[1:]
if version != "old":
    assert single.claim(Path(data))
if version == "other":
    single.VERSION = "other"
desktop.mode = mode
desktop.bring_to_front = lambda: Path(data, "front").touch()
app = create_app(Path(data))
if version == "old":
    app.view_functions["settings.window_state"] = lambda: ("", 404)
serve(app, host="127.0.0.1", port=int(port))
"""


@pytest.fixture
def start(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    url, running = f"http://127.0.0.1:{port}/", []

    def run(mode, version):
        running.append(subprocess.Popen([sys.executable, "-c", RUNNING, mode, version, str(port), str(tmp_path)]))
        for _ in range(100):
            if single._ask(url):
                return url, running[0]
            time.sleep(0.1)
        raise AssertionError("does not start")
    yield run
    for process in running:
        process.kill()
        process.wait()
    if single._lock:
        single._lock.close()
        single._lock = None


def test_same_app_comes_to_front(start, tmp_path):
    url, process = start("window", "same")
    assert not single.make_room(url, tmp_path)
    assert (tmp_path / "front").exists()
    assert process.poll() is None


@pytest.mark.parametrize("mode, version", [("window", "other"), ("browser", "same"), ("window", "old")])
def test_leftover_makes_room(start, tmp_path, mode, version):
    url, process = start(mode, version)
    assert single.make_room(url, tmp_path)
    assert process.wait(5) in (-signal.SIGTERM, signal.SIGTERM)
    assert not (tmp_path / "front").exists()


def test_two_at_once(tmp_path):
    code = "import sys; from pathlib import Path; from pickabird.single import claim; " \
           "print(claim(Path(sys.argv[1])), flush=True); sys.stdin.read()"
    processes = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], text=True, env=os.environ,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE) for _ in range(4)]
    assert sorted(process.stdout.readline().strip() for process in processes) == ["False"] * 3 + ["True"]
    for process in processes:
        process.communicate()
