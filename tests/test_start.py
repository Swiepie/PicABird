"""When opening, the app reads new photos in by itself. And the "Good photo" button in the large view."""
import time

from helpers import load, photo, save, scene

from pickabird import keys
from pickabird.pages import data as data_page


def wait(app):
    for _ in range(200):
        if not app.config["JOB"].running:
            return
        time.sleep(0.05)
    raise AssertionError("stays busy")


def test_new_photos_at_start(env):
    client, db, photos, _ = env
    app = client.application
    data_page.read_new_photos(app)
    assert app.config["JOB"].news is None and "data-news-url=\"\"" in client.get("/").text  # no folder chosen yet
    db.execute("INSERT INTO folders VALUES (?)", [str(photos)])
    db.commit()
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    data_page.read_new_photos(app)
    assert 'data-news-url="/data/news"' in client.get("/").text or not app.config["JOB"].news
    wait(app)
    assert client.post("/data/news").json == {
        "text": "1 new photo read in. You will find it in Review.", "wait": False, "waiting": 1}
    assert client.post("/data/news").json["text"] == ""
    data_page.read_new_photos(app)
    wait(app)
    assert client.post("/data/news").json == {"text": "", "wait": False, "waiting": 1}


def test_good_photo_from_the_large_view(env):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    db.execute("INSERT INTO folders VALUES (?)", [str(photos)])
    db.commit()
    data_page.read_new_photos(client.application)
    wait(client.application)
    number = photo(db, "a.jpg")["id"]
    assert client.post(f"/good/{number}", data={"on": "1"}).status_code == 400  # a bird first
    client.post("/review", data={"photo": number, "species": "Merel"})
    assert 'data-good="0"' in client.get("/species/1").text
    assert client.post(f"/good/{number}", data={"on": "1"}).json["on"]
    assert 'data-good="1"' in client.get("/species/1").text
    client.post("/undo")
    assert not photo(db, "Merel 2025-03-02.jpg")["good"]
    assert keys.clean({"skip": "g"})["good"] == "Shift+g"
