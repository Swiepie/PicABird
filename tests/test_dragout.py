"""Dragging photos out of the window. tests/drag_check.py does it for real, with the mouse."""
import pytest
from helpers import load, photo, read, save, scene

from picabird import online


@pytest.fixture
def dragged(monkeypatch):
    out = []
    monkeypatch.setattr("picabird.desktop.has_window", lambda: True)
    monkeypatch.setattr("picabird.dragout.drag", lambda files: out.append([path for path, _ in files]))
    return out


def test_the_original_file_goes_along(env, dragged):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    read(db, data, photos)
    key = f"p{photo(db, 'a.jpg')['id']}"
    assert client.post("/drag-out", data={"photo": key}).json == {"problem": ""}
    assert dragged == [[photos / "a.jpg"]]

    # An online photo only once the app has downloaded it; the others go along without it.
    assert "only online" in client.post("/drag-out", data={"photo": "o501"}).json["problem"]
    assert len(dragged) == 1
    assert client.post("/drag-out", data={"photo": [key, "o501"]}).json["problem"].startswith("1 photo is not")
    assert dragged[1:] == [[photos / "a.jpg"]]
    copy = online.folder(data) / "501.jpg"
    copy.parent.mkdir(parents=True, exist_ok=True)
    save(scene(2), copy)
    assert client.post("/drag-out", data={"photo": [key, "o501", key]}).json == {"problem": ""}
    assert dragged[2:] == [[photos / "a.jpg", copy]]

    (photos / "a.jpg").unlink()
    assert "no longer there" in client.post("/drag-out", data={"photo": key}).json["problem"]
    assert len(dragged) == 3


def test_a_photo_of_a_trip(env, dragged, tmp_path):
    client, db, *_ = env
    trip = tmp_path / "trip"
    trip.mkdir()
    save(scene(1), trip / "a.jpg", "2025-06-01T10:00:00")
    client.post("/trips", data={"path": str(trip)})
    client.get("/trips/1")  # reads the folder
    number = db.execute("SELECT id FROM trip_photos").fetchone()["id"]
    assert client.post("/drag-out", data={"photo": f"t{number}"}).json == {"problem": ""}
    assert dragged == [[trip / "a.jpg"]]


@pytest.mark.parametrize("key, status", [("", 400), ("x1", 400), ("p", 400), ("p1/..", 400), ("p999", 404)])
def test_not_a_photo(env, dragged, key, status):
    assert env[0].post("/drag-out", data={"photo": key}).status_code == status
    assert dragged == []


def test_not_in_a_browser(env):
    assert env[0].post("/drag-out", data={"photo": "p1"}).status_code == 400
