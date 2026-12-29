"""Choosing where photos were taken yourself, for one or for several at once."""
import io
import shutil

import pytest
from helpers import load, photo, read, scene
from test_places import ANTWERP, gps, near, on_map, save

from picabird import places, transfer
from picabird.db import connect, prepare

HIDE = {"name": "Kijkhut", "lat": "51.3", "lng": "4.5"}


def trip_with(client, db, folder, *names):
    folder.mkdir()
    for number, name in enumerate(names):
        save(scene(number), folder / name, {}, f"2025:07:01 10:00:0{number}")
    url = client.post("/trips", data={"path": str(folder)}).headers["Location"]
    client.get(url)
    client.application.config["TRIPS"].threads[1].join()
    return url, [row["id"] for row in db.execute("SELECT id FROM trip_photos ORDER BY name")]


def chosen(db, table="photos"):
    return [tuple(row) for row in db.execute(f"SELECT location, lat, lng FROM {table} ORDER BY id")]


def test_several_photos_of_a_trip(env, tmp_path):
    client, db, photos, data = env
    url, (a, b, c) = trip_with(client, db, tmp_path / "trip", "a.jpg", "b.jpg", "c.jpg")
    before = [(tmp_path / "trip" / name).read_bytes() for name in ("a.jpg", "b.jpg")]
    assert "data-place-chosen" in client.get(url).text
    answer = client.post("/choose-place", data={"keys": f"t{a},t{b}", **HIDE}).json
    assert answer == {"problem": "", "messages": [["undo", "2 photos now at Kijkhut."]]}
    assert chosen(db, "trip_photos") == [("Kijkhut", 51.3, 4.5)] * 2 + [(None, None, None)]
    assert [(tmp_path / "trip" / name).read_bytes() for name in ("a.jpg", "b.jpg")] == before

    client.post(url, data={"photo": [a, c], "to": "keep"})  # the place goes along with the photo
    client.get(url)
    assert db.execute("SELECT location FROM trip_photos WHERE id = ? AND place = 'keep'", [a]).fetchone()[0] == "Kijkhut"
    assert "Kijkhut" in client.get(f"/photo/t{a}/details").text and "Add location" in client.get(f"/photo/t{c}/details").text

    # Among your birds later, it has that place too, and in the list of places you know.
    shutil.copy2(tmp_path / "trip" / "keep" / "a.jpg", photos / "other name.jpg")
    read(db, data, photos)
    assert chosen(db) == [("Kijkhut", 51.3, 4.5)] and not places.waiting(db)
    now = client.post("/choose-place/now", data={"keys": f"t{c}"}).json
    assert now["known"] == [{"name": "Kijkhut", "lat": 51.3, "lng": 4.5}] and now["places"] == [] and not now["same"]
    now = client.post("/choose-place/now", data={"keys": f"t{a},t{b}"}).json
    assert now["same"] and now["chosen"] and now["places"] == now["known"]
    # Another place in the trip counts for that photo as well.
    client.post("/choose-place", data={"keys": f"t{a}", **HIDE, "name": ""})
    assert chosen(db) == [("", 51.3, 4.5)] and "51.30000, 4.50000" in client.get(f"/photo/t{a}/details").text


def test_undo(env, tmp_path):
    client, db, photos, data = env
    _, (a, b) = trip_with(client, db, tmp_path / "trip", "a.jpg", "b.jpg")
    client.post("/choose-place", data={"keys": f"t{a}", **HIDE})
    client.post("/choose-place", data={"keys": f"t{a},t{b}", "lat": "50", "lng": "4"})
    answer = client.post("/undo", headers={"Accept": "application/json"}).json
    assert answer["done"] and answer["url"] is None and answer["text"] == "Location of 2 photos changed."
    assert chosen(db, "trip_photos") == [("Kijkhut", 51.3, 4.5), (None, None, None)]

    save(scene(5), photos / "p.jpg", gps(*ANTWERP), "2025:07:02 10:00:00")
    read(db, data, photos)
    places.run(db)
    number = photo(db, "p.jpg")["id"]
    client.post("/choose-place", data={"keys": f"p{number}", **HIDE})
    answer = client.post("/undo", headers={"Accept": "application/json"}).json
    assert answer["done"] and answer["url"] is None  # not to Review
    assert near(chosen(db)[0][1:], ANTWERP) and chosen(db)[0][0] is None and not places.waiting(db)


def test_your_own_place_goes_first_on_the_map(env):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", gps(*ANTWERP), "2025:03:02 09:16:00")  # fits a sighting with a place
    save(scene(2), photos / "b.jpg", gps(*ANTWERP), "2025:07:01 10:00:00")  # without a sighting
    read(db, data, photos)
    places.run(db)
    a, b = (photo(db, name)["id"] for name in ("a.jpg", "b.jpg"))
    for number in (a, b):
        client.post("/review", data={"photo": number, "species": "Merel"})
    now = client.post("/choose-place/now", data={"keys": f"p{a}"}).json
    assert now["places"] == [{"name": "Testbos", "lat": 51, "lng": 4}] and not now["chosen"]
    assert client.post("/choose-place", data={"keys": f"p{a},p{b},o501", **HIDE}).json["messages"][0][1] == "2 photos now at Kijkhut."
    client.post("/settings/photo-places", data={"photo_places": "off"})  # that is about the places in the files
    found = on_map(client)[0].values()
    assert [(s["lat"], s["chosenPlace"]) for s in found] == [(51.3, "Kijkhut")] * 2
    assert "Kijkhut" in client.get(f"/photo/{a}").text and "Testbos" not in client.get(f"/photo/p{a}/details").text
    client.post("/settings/photo-places", data={"photo_places": "on"})

    client.post("/choose-place", data={"keys": f"p{a},p{b}", "forget": "1"})
    [loose] = on_map(client)[0].values()
    assert "chosenPlace" not in loose and near((loose["lat"], loose["lng"]), ANTWERP)
    assert "Testbos" in client.get(f"/photo/p{a}/details").text


def test_what_is_not_a_place(env):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", {})
    read(db, data, photos)
    for wrong in ({"lat": "91"}, {"lng": "nan"}, {"lat": ""}, {"keys": "p99"}, {"keys": "x1"}, {"keys": "p"}):
        assert client.post("/choose-place", data={"keys": "p1", **HIDE, **wrong}).status_code in (400, 404)
    assert "problem" in client.post("/choose-place", data={"keys": "o501", **HIDE}).json
    assert client.post("/choose-place/now", data={"keys": "o501"}).json["count"] == 0
    assert chosen(db) == [(None, None, None)]


@pytest.mark.parametrize("same_computer", [False, True])
def test_in_the_backup(env, tmp_path, same_computer):
    client, db, photos, data = env
    _, (a, b) = trip_with(client, db, tmp_path / "trip", "a.jpg", "b.jpg")
    save(scene(5), photos / "p.jpg", {}, "2025:07:02 10:00:00")
    read(db, data, photos)
    client.post("/choose-place", data={"keys": f"p1,t{a}", **HIDE})
    content = transfer.to_text(db, same_computer) if same_computer else None
    zipped = transfer.build(db, data)
    if content:
        import zipfile
        zipped = io.BytesIO()
        with zipfile.ZipFile(zipped, "w") as archive:
            archive.writestr(transfer.DATA_FILE, content)
        zipped.seek(0)
    prepare(tmp_path / "new")
    fresh = connect(tmp_path / "new")
    transfer.load(fresh, tmp_path / "new", zipped, same_computer)
    assert chosen(fresh) == [("Kijkhut", 51.3, 4.5)]
    if same_computer:
        assert [tuple(row) for row in fresh.execute("SELECT location, lat, heart FROM trip_photos")] == [("Kijkhut", 51.3, 0)]
    fresh.close()
