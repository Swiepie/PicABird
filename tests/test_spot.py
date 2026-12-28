"""Finding the bird, with a made-up model: the real one is measured with tools/measure.py."""
import json

import numpy as np
import pytest
from helpers import load, photo, read, save, scene
from PIL import ImageFilter

from picabird import models, spot
from picabird.db import connect, prepare

LEFT = {"x": 0.05, "y": 0.1, "w": 0.2, "h": 0.3}   # outside the middle


@pytest.fixture
def found(monkeypatch):
    """Finds a bird on the left, unless `found.box` says otherwise."""
    class Found:
        box, count = LEFT, 0
    state = Found()

    def find(image):
        state.count += 1
        return state.box
    monkeypatch.setattr(spot, "available", lambda: True)
    monkeypatch.setattr(spot, "find", find)
    return state


def two_photos(folder):
    """One with a sharp bird and soft surroundings, and one the other way round."""
    sharp = scene(5, (900, 600)).filter(ImageFilter.UnsharpMask(3, 400, 0))
    soft, place = sharp.filter(ImageFilter.GaussianBlur(6)), (45, 60, 225, 240)
    for name, back, bird, second in (("bird", soft, sharp, 1), ("branches", sharp, soft, 2)):
        image = back.copy()
        image.paste(bird.crop(place), place[:2])
        save(image, folder / f"{name}.jpg", f"2025-03-02T09:16:0{second}")


def test_sharpest_is_about_the_bird(env, found):
    client, db, photos, data = env
    load(client)
    two_photos(photos)
    read(db, data, photos)
    ids = {name: photo(db, f"{name}.jpg")["id"] for name in ("bird", "branches")}

    def sharpest():
        return client.post("/cleanup/sharpest", data={"photo": list(ids.values())}).json["photo"]
    assert sharpest() == ids["bird"] and found.count == 2
    assert sharpest() == ids["bird"] and found.count == 2     # measured once
    assert json.loads(photo(db, "bird.jpg")["bird"]) == LEFT
    assert photo(db, "bird.jpg")["area"] is None              # so no box appears on the page
    db.execute("UPDATE photos SET sharp = NULL, bird = ''")
    db.commit()
    assert sharpest() == ids["branches"]                      # without a bird the middle counts, as before


def test_sharpest_in_a_trip(env, found):
    client, db, photos, _ = env
    two_photos(photos)
    client.post("/trips", data={"path": str(photos)})
    client.get("/trips/1")
    client.application.config["TRIPS"].threads[1].join()
    rows = {row["name"]: row["id"] for row in db.execute("SELECT * FROM trip_photos")}
    answer = client.post("/trips/sharpest", data={"photo": list(rows.values())})
    assert answer.json["photo"] == rows["bird.jpg"]


def test_a_photo_with_a_bird_goes_first():
    assert spot.sharpest({1: (False, 90.0), 2: (True, 5.0), 3: (True, 7.0)}) == 3
    assert spot.sharpest({1: (False, 0.0)}) is None and spot.sharpest({}) is None


def test_box_of_the_model(monkeypatch):
    boxes, scores = np.zeros((1, 3, 4), "float32"), np.full((1, 3, 91), -9, "float32")
    boxes[0, 1], boxes[0, 2] = (0.95, 0.5, 0.2, 0.4), (0.5, 0.5, 0.1, 0.1)
    scores[0, 1, spot.BIRD], scores[0, 2, 1] = 2, 5        # the second is something else, and surer

    class Session:
        def run(self, names, inputs):
            assert inputs["pixel_values"].shape == (1, 3, spot.SIZE, spot.SIZE)
            return boxes, scores
    monkeypatch.setattr(spot, "available", lambda: True)
    monkeypatch.setattr(models, "session", lambda path: Session())
    assert spot.find(scene(1)) == pytest.approx({"x": 0.85, "y": 0.3, "w": 0.15, "h": 0.4})
    scores[0, 1, spot.BIRD] = -3
    assert spot.find(scene(1)) is None


def test_older_database_measures_again(env):
    client, db, photos, data = env
    load(client)
    two_photos(photos)
    read(db, data, photos)
    db.executescript("DROP VIEW kept; DROP VIEW only_online; ALTER TABLE photos DROP COLUMN bird; "
                     "ALTER TABLE trip_photos DROP COLUMN bird; UPDATE photos SET sharp = 5;")
    db.execute("UPDATE photos SET area = ? WHERE path LIKE '%branches.jpg'", [json.dumps(LEFT)])
    db.commit()
    prepare(data)
    prepare(data)
    new = connect(data)
    assert (photo(new, "bird.jpg")["sharp"], photo(new, "branches.jpg")["sharp"]) == (None, 5)
    new.close()
