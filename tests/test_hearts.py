"""Hearts and exporting photos."""
import io
import time
import zipfile

from helpers import load, photo, read, save, scene

from pickabird import desktop, export_photos, keys, match, online


def setup_photos(env):
    """Two Merels on the computer, a photo without a bird, and one downloaded online photo."""
    client, db, photos, data = env
    load(client)
    for i, when in enumerate(("2025-03-02T09:16:00", "2025-03-02T09:16:01", "2024-01-01T10:00:00")):
        save(scene(i), photos / f"{i}.jpg", when)
    read(db, data, photos)
    ids = [photo(db, f"{i}.jpg")["id"] for i in range(3)]
    client.post("/review", data={"photo": ids[:2], "species": "Merel"})
    raw = io.BytesIO()
    save(scene(50, (750, 500)), raw)
    online.store(db, data, 501, raw.getvalue())
    return ids


def test_heart_on_and_off(env):
    client, db, *_ = env
    first, second, loose = setup_photos(env)
    assert "No hearts yet" in client.get("/hearts").text
    for key in (f"p{first}", f"p{loose}", "o501"):
        assert client.post(f"/heart/{key}", data={"on": "1"}).json["on"]
    page = client.get("/hearts").text
    assert page.count('aria-pressed="true"') == 3 and f'data-heart="p{second}"' not in page
    assert [f["heart"] for f in client.get("/website/data").json["photos"] if f["key"] == "o501"] == [True]
    client.post("/heart/o501", data={"on": "0"})
    assert "o501" not in client.get("/hearts").text
    assert client.post("/heart/p999", data={"on": "1"}).status_code == 404


def test_panel_with_information(env):
    client, *_ = env
    first, _, loose = setup_photos(env)
    text = client.get(f"/photo/p{first}/details").text
    assert "Merel" in text and "Turdus merula" in text and "09:16" in text
    assert "No bird yet" in client.get(f"/photo/p{loose}/details").text
    text = client.get("/photo/o501/details").text
    assert "View online" in text and "Compare" not in text
    assert client.get("/photo/o999/details").status_code == 404


def test_heart_of_an_online_photo_moves_to_the_original(env):
    client, db, photos, data = env
    load(client)
    save(scene(7), photos / "a.jpg", "2025-03-02T09:16:00")
    read(db, data, photos)
    raw = io.BytesIO()
    save(scene(7, (750, 500)), raw)
    online.store(db, data, 501, raw.getvalue())
    client.post("/heart/o501", data={"on": "1"})
    assert match.link_online(db) == 1
    db.commit()
    assert photo(db, "a.jpg")["heart"] == 1
    client.post(f"/heart/p{photo(db, 'a.jpg')['id']}", data={"on": "0"})
    assert db.execute("SELECT heart FROM online_photos").fetchone()[0] == 0


def names(response):
    return sorted(zipfile.ZipFile(io.BytesIO(response.data)).namelist())


def test_export_as_zip(env):
    client, db, *_ = env
    first, second, loose = setup_photos(env)
    merels = ["Merel/Merel 2025-03-02 (2).jpg", "Merel/Merel 2025-03-02 (3).jpg", "Merel/Merel 2025-03-02.jpg"]
    assert names(client.post("/data/photos", data={"what": "all"})) == merels
    assert len(names(client.post("/data/photos", data={"what": "good"}))) == 1       # only the online photo
    assert len(names(client.post("/data/photos", data={"photo": [first, second]}))) == 2
    assert len(names(client.post("/data/photos", data={"keys": f"p{first},o501"}))) == 2
    client.post(f"/heart/p{loose}", data={"on": "1"})
    assert names(client.post("/data/photos", data={"what": "hearts"})) == ["No bird/No bird 2024-01-01.jpg"]
    empty = client.post("/data/photos", data={"keys": ""}, follow_redirects=True)
    assert "no photos to export" in empty.text


def test_export_to_a_folder_overwrites_nothing(env, tmp_path, monkeypatch):
    client, db, photos, _ = env
    setup_photos(env)
    target = tmp_path / "stick"
    target.mkdir()
    monkeypatch.setattr(desktop, "has_window", lambda: True)
    monkeypatch.setattr(desktop, "choose_folder", lambda: str(target))
    for _ in range(2):
        client.post("/data/photos", data={"what": "all"})
        for _ in range(100):
            state = client.get("/data/task").json
            if not state["running"]:
                break
            time.sleep(0.05)
        assert "3 photos exported" in state["message"]
    assert len(list(target.iterdir())) == 2 and len(list(target.rglob("*.jpg"))) == 6
    assert (target / export_photos.folder_name() / "Merel" / "Merel 2025-03-02.jpg").stat().st_size
    assert len([p for p in db.execute("SELECT path FROM photos") if p["path"]]) == 3    # originals stay


def test_new_shortcut_does_not_reset_your_own(env):
    assert keys.clean({"skip": "h"})["skip"] == "h" and keys.clean({"skip": "h"})["heart"] == "Shift+h"
    assert keys.clean({"skip": "i", "other": "f"})["info"] == "Shift+i"
