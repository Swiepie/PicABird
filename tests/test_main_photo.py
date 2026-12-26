"""The main photo of a species: the one you see in Species."""
import io
import re

from helpers import load, photo, read, save, scene

from picabird import match, online
from picabird.app import create_app
from picabird.db import connect, prepare


def cover(client):
    """The photo of the Merel in Species, as in the address."""
    card = client.get("/").text.split("<strong>Merel</strong>")[0].rsplit("<li", 1)[1]
    return re.search(r'<img src="/(\w+/\d+)"', card)[1]


def pressed(client, species):
    return re.findall(r'data-main="(\w+)" aria-pressed="true"', client.get(f"/species/{species}").text)


def three(env):
    """Three Merels, the first two good; the second is the newest of those."""
    client, db, photos, data = env
    load(client)
    for i, when in enumerate(("2025-03-02T09:16:00", "2025-03-03T09:16:00", "2025-03-04T09:16:00")):
        save(scene(i), photos / f"{i}.jpg", when)
    read(db, data, photos)
    ids = [photo(db, f"{i}.jpg")["id"] for i in range(3)]
    client.post("/review", data={"photo": ids, "species": "Merel"})
    for number in ids[:2]:
        client.post(f"/good/{number}", data={"on": "1"})
    return ids, photo(db, "%")["species_id"]


def test_choosing_the_main_photo(env):
    client, *_ = env
    (first, second, third), species = three(env)
    assert cover(client) == f"image/{second}" and pressed(client, species) == [f"p{second}"]
    assert client.post(f"/main/p{first}").status_code == 204
    assert cover(client) == f"image/{first}" and pressed(client, species) == [f"p{first}"]
    assert client.post(f"/main/p{third}").status_code == 400  # not a good photo
    assert client.post("/main/p999").status_code == 400
    assert cover(client) == f"image/{first}"


def test_a_main_photo_that_no_longer_fits_gives_way(env):
    client, *_ = env
    (first, second, _), species = three(env)
    client.post(f"/main/p{first}")
    client.post(f"/good/{first}", data={"on": "0"})
    assert cover(client) == f"image/{second}"
    client.post("/undo")
    assert cover(client) == f"image/{first}"
    client.post(f"/photo/{first}/bird", data={"species": "Buizerd"})
    assert cover(client) == f"image/{second}" and pressed(client, species) == [f"p{second}"]


def test_online_photo_stays_the_main_photo_once_found(env):
    client, db, photos, data = env
    three(env)
    assert client.post("/main/o501").status_code == 400  # not downloaded yet
    raw = io.BytesIO()
    save(scene(7, (750, 500)), raw)
    online.store(db, data, 501, raw.getvalue())
    db.commit()
    assert client.post("/main/o501").status_code == 204
    assert cover(client) == "online/501"
    save(scene(7), photos / "original.jpg", "2025-03-02T09:16:30")
    read(db, data, photos)
    match.link_online(db)
    db.commit()
    found = db.execute("SELECT id FROM photos WHERE online_id = 501").fetchone()["id"]
    assert cover(client) == f"image/{found}"


def test_main_photo_moves_to_another_computer(env, tmp_path):
    client, db, *_ = env
    (first, *_), _ = three(env)
    client.post(f"/main/p{first}")
    raw = client.get("/data/download").data
    new = create_app(tmp_path / "other").test_client()
    new.post("/data/load", data={"zip": (io.BytesIO(raw), "v.zip")})
    there = connect(tmp_path / "other")
    sha = db.execute("SELECT sha FROM photos WHERE id = ?", [first]).fetchone()[0]
    assert cover(new) == f"image/{there.execute('SELECT id FROM photos WHERE sha = ?', [sha]).fetchone()[0]}"
    there.close()


def test_older_database_gets_the_columns(env):
    client, db, _, data = env
    (first, second, _), _ = three(env)
    for column in ("main_photo", "main_online"):
        db.execute(f"ALTER TABLE species DROP COLUMN {column}")
    db.execute("PRAGMA user_version = 11")
    db.commit()
    prepare(data)
    assert cover(client) == f"image/{second}"
    client.post(f"/main/p{first}")
    assert cover(client) == f"image/{first}"
