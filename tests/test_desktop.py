"""When the app's own window does not start."""
import json

import pytest

from picabird import desktop


def test_reason_in_browser(env, monkeypatch):
    client, _, _, data = env
    assert "own window" not in client.get("/").get_data(as_text=True)

    def fail(url, folder, loaded):
        raise RuntimeError("Install https://example.org/webview2 first.")
    monkeypatch.setattr(desktop, "problem", "")
    monkeypatch.setattr(desktop, "open_window", fail)
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    assert not desktop.show_window("http://127.0.0.1/", data)
    page = client.get("/").get_data(as_text=True)
    assert "The app window could not start" in page
    assert '<a href="https://example.org/webview2"' in page
    assert "RuntimeError" in (data / "window-error.txt").read_text("utf-8")


def test_pages_only_fade_where_that_is_quick(env, monkeypatch):
    client, *_ = env
    off = "@view-transition { navigation: none; }"
    for window, without in (("windows", True), ("mac", False), ("", False)):
        monkeypatch.setattr(desktop, "style", lambda: window)
        assert (off in client.get("/").get_data(as_text=True)) == without


@pytest.mark.parametrize("follows, computer_dark, expected", [
    (False, False, "#101820"),  # dark was chosen, whatever the computer has
    (True, True, "#101820"),
    (True, False, "#f5f5f7"),  # the computer went from dark to light since
])
def test_window_opens_in_the_colours_of_last_time(tmp_path, monkeypatch, follows, computer_dark, expected):
    monkeypatch.setattr(desktop, "_computer_is_dark", lambda: computer_dark)
    file = tmp_path / "window.json"
    file.write_text(json.dumps({"look": {"sidebar": "#202830", "background": "#101820", "dark": True, "width": 200,
                                         "follows": follows}}))
    assert desktop._first_look(file)["background"] == expected


@pytest.mark.parametrize("content", [None, "broken", "[]", "{}", '{"look": {"sidebar": 1, "background": "red"}}'])
def test_first_time_the_colours_of_the_computer(tmp_path, monkeypatch, content):
    monkeypatch.setattr(desktop, "_computer_is_dark", lambda: True)
    file = tmp_path / "window.json"
    if content is not None:
        file.write_text(content)
    assert desktop._first_look(file)["background"] == "#161617"
