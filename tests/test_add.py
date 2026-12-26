"""Adding a photo and pointing out where the bird is."""
import io

import pytest
from helpers import load, read, save, scene

from picabird import recognise
from picabird.recognise import square_around


def upload(client, seed=5, name="IMG_1.jpg"):
    buffer = io.BytesIO()
    save(scene(seed), buffer, "2025-03-02T09:20:00")
    return client.post("/add", data={"photo": (io.BytesIO(buffer.getvalue()), name)})


def test_from_upload_to_the_right_folder(env):
    client, db, photos, data = env
    load(client)
    read(db, data, photos)
    url = upload(client).json["url"]
    assert upload(client).json["url"] == url  # the same photo is not added twice
    assert "Where is the bird" in client.get(url).text
    assert "Merel" in client.post(url + "/recognise").text
    page = client.post(url, data={"species": "Merel", "good": "on"}, follow_redirects=True).text
    assert "Photo added to Merel" in page and "Saved as Merel 2025-03-02.jpg" in page
    assert 'id="drop"' in page and "View this species" in page  # ready for the next photo
    assert [p.name for p in (photos / "birds").iterdir()] == ["Merel 2025-03-02.jpg"]
    row = db.execute("SELECT * FROM photos").fetchone()
    assert (row["good"], row["width"], row["height"]) == (1, 1800, 1200)  # the whole photo
    assert row["sighting_id"]


def test_wrong_uploads(env):
    client, *_ = env
    assert client.post("/add", data={}).status_code == 400
    assert "not a photo that the app can read" in client.post("/add", data={"photo": (io.BytesIO(b"x"), "a.jpg")}).json["error"]


def test_box_at_review_counts_for_the_whole_series(env, monkeypatch):
    client, db, photos, data = env
    load(client)
    for i in range(2):
        save(scene(i), photos / f"{i}.jpg", f"2025-03-02T09:16:0{i}")
    read(db, data, photos)
    db.execute("UPDATE photos SET embedding = ?", [b"heel"])
    db.commit()
    asked = []
    monkeypatch.setattr(recognise, "available", lambda: True)
    monkeypatch.setattr(recognise, "pending", lambda _: [])
    monkeypatch.setattr(recognise, "embed", lambda path: (b"heel", ""))
    monkeypatch.setattr(recognise, "embed_area", lambda path, area: b"broken")
    monkeypatch.setattr("picabird.match._with_recognition", lambda *_: [])
    monkeypatch.setattr(recognise, "probabilities", asked.append)
    first, second = [row[0] for row in db.execute("SELECT id FROM photos ORDER BY id")]
    box = {"x": ".1", "y": ".2", "w": ".3", "h": ".4", "photo": [first, second]}
    assert client.post(f"/add/{first}/recognise", data=box).status_code == 200
    assert asked == [[b"broken"]]
    page = client.get("/review").text
    assert page.count("data-draw=") == 2 and "&#34;x&#34;: 0.1" in page  # the box comes back
    assert asked[1:] == [[b"broken"]]
    client.post(f"/add/{first}/recognise", data={"photo": [first, second]})  # whole photo
    assert asked[2:] == [[b"heel", b"heel"]]


def test_only_the_area_is_recognised(env, monkeypatch):
    client, db, *_ = env
    load(client)
    url = upload(client).json["url"]
    seen = []
    monkeypatch.setattr(recognise, "available", lambda: True)
    monkeypatch.setattr(recognise, "embed_area", lambda path, area: seen.append(area) or b"broken")
    monkeypatch.setattr("picabird.match.suggest", lambda *_, **__: [])
    assert client.post(url + "/recognise", data={"x": ".1", "y": ".2", "w": ".3", "h": ".4"}).status_code == 200
    assert seen == [(0.1, 0.2, 0.3, 0.4)]
    assert db.execute("SELECT embedding FROM photos").fetchone()[0] == b"broken"
    for wrong in ({"x": "0", "y": "0", "w": "0", "h": "0"}, {"x": "nan", "y": "0", "w": "1", "h": "1"}, {"w": "1"}):
        assert client.post(url + "/recognise", data=wrong).status_code == 400


@pytest.mark.parametrize("area", [(0, 0, 0.1, 0.1), (0.9, 0.9, 0.1, 0.1), (0.4, 0.1, 0.05, 0.6), (0, 0, 1, 1)])
def test_square_holds_the_area(area):
    left, top, right, bottom = square_around((1800, 1200), area)
    assert abs((right - left) - (bottom - top)) <= 1
    assert left <= area[0] * 1800 + 1 and right >= (area[0] + area[2]) * 1800 - 1
    assert top <= area[1] * 1200 + 1 and bottom >= (area[1] + area[3]) * 1200 - 1
    if right - left <= 1200:
        assert left >= 0 and top >= 0 and right <= 1800 and bottom <= 1200


def test_more_photos_join_the_ones_you_have(env, monkeypatch):
    client, db, *_ = env
    load(client)
    looked, asked = [], []
    monkeypatch.setattr(recognise, "available", lambda: True)
    monkeypatch.setattr(recognise, "embed", lambda path: looked.append(path) or (b"%d" % len(looked), '{"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}'))
    monkeypatch.setattr(recognise, "embed_area", lambda path, area: b"box")
    monkeypatch.setattr(recognise, "probabilities", asked.append)
    monkeypatch.setattr("picabird.match._with_recognition", lambda *_: [])
    first = upload(client).json
    page = client.get(first["url"]).text
    assert "More photos of this bird" in page and f'data-photo="{first["id"]}"' in page
    second = client.post("/add", data={"photo": (io.BytesIO(_jpeg(6)), "IMG_2.jpg"), "together": "1"}).json
    # The first photo had not been looked at yet.
    page = client.get(f"/add/together?photo={first['id']}&photo={second['id']}").text
    assert len(looked) == 2 and asked.pop() == [b"2", b"1"]
    assert page.count("data-found=") == 2 and "&#34;x&#34;: 0.1" in page and "2 of 2 selected" in page
    # What you unticked stays that way, and does not count.
    page = client.get(f"/add/together?photo={first['id']}&photo={second['id']}&off={first['id']}").text
    assert asked.pop() == [b"1"] and "1 of 2 selected" in page and page.count(" checked autocomplete") == 1
    client.post("/add/suggestions", data={"photo": [first["id"]]})
    assert asked.pop() == [b"2"]
    # A box on one photo does not make you lose the others.
    box = {"x": ".1", "y": ".2", "w": ".3", "h": ".4", "photo": [first["id"], second["id"]]}
    assert client.post(f"/add/{first['id']}/recognise?together=1", data=box).headers["X-Bird"] == "null"
    assert asked.pop() == [b"box", b"1"]
    answer = client.post(f"/add/{first['id']}/recognise?together=1", data={"photo": [second["id"]]})
    assert '"x": 0.1' in answer.headers["X-Bird"] and len(asked.pop()) == 2


def _jpeg(seed):
    buffer = io.BytesIO()
    save(scene(seed), buffer, "2025-03-02T09:21:00")
    return buffer.getvalue()
