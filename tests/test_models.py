"""Closing the models after a while, with made-up ones. How much memory that gives back is in memory_check.py."""
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from picabird import models


@pytest.fixture
def opened(monkeypatch):
    """Models of its own, with a rest of a moment instead of a minute. `files` are the ones that were opened."""
    files = []

    def start(path, providers):
        files.append(path.name)
        return SimpleNamespace(path=path)
    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(InferenceSession=start))
    monkeypatch.setattr(models, "REST", 0.5)
    fresh = models.Models()
    yield SimpleNamespace(files=files, models=fresh)
    until(lambda: not fresh.waiting)


def until(true, seconds=10):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end
        time.sleep(0.01)


def test_models_close_after_a_rest_and_open_again(opened):
    one, two = Path("one.onnx"), Path("two.onnx")
    first = opened.models.session(one)
    assert opened.models.session(one) is first and opened.models.session(two) is not first
    assert opened.files == ["one.onnx", "two.onnx"]
    until(lambda: not opened.models.open)
    assert first.path == one  # whoever still has it can finish
    assert opened.models.session(one) is not first and opened.files == ["one.onnx", "two.onnx", "one.onnx"]
    until(lambda: not opened.models.open)  # and the second time too


def test_models_stay_open_while_they_are_used(opened):
    end = time.monotonic() + 1.5
    while time.monotonic() < end:
        opened.models.session(Path("one.onnx"))
        time.sleep(0.02)
    assert opened.files == ["one.onnx"]


def test_opened_once_for_two_at_the_same_time(opened):
    threads = [threading.Thread(target=opened.models.session, args=[Path("one.onnx")]) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert opened.files == ["one.onnx"]
