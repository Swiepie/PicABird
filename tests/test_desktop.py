"""When the app's own window does not start."""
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
