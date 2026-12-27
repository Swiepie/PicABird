"""The main photo of a species: the one you see in Species."""
import io
import re
from pathlib import Path

from PIL import Image
from helpers import load, photo, read, save, scene

from picabird import match, online
from picabird.app import create_app
from picabird.db import connect, prepare


def cover(client):
    """The photo of the Merel in Species, as in the address."""
    card = client.get("/").text.split("<strong>Merel</strong>")[0].rsplit("<li", 1)[1]
    return re.search(r'<img src="/(\w+/\d+)["?]', card)[1]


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
    for column in ("main_photo", "main_online", "main_frame"):
        db.execute(f"ALTER TABLE species DROP COLUMN {column}")
    db.execute("PRAGMA user_version = 11")
    db.commit()
    prepare(data)
    assert cover(client) == f"image/{second}"
    client.post(f"/main/p{first}")
    assert cover(client) == f"image/{first}"


HEAD = "0.0000,0.0000,1.0000,0.5000"


def frame(client, species, key, part=None):
    return client.post(f"/species/{species}/frame", data={"photo": key, **({"frame": part} if part else {})})


def address(client):
    """The whole address of the photo of the Merel, with the part that you see."""
    return re.search(r'<img src="([^"]+)"', client.get("/").text.split("<strong>Merel</strong>")[0].rsplit("<li", 1)[1])[1]


def test_choosing_the_part_you_see(env):
    client, db, photos, data = env
    (first, second, _), species = three(env)
    assert frame(client, species, f"p{first}", HEAD).status_code == 400  # not the one you see
    for wrong in ("0,0,1", "0,0,2,1", "nan,0,1,1", "0,0,0,0", "a,b,c,d"):
        assert frame(client, species, f"p{second}", wrong).status_code == 400
    part = "0.5000,0.0000,0.2000,0.2250"
    answer = frame(client, species, f"p{second}", part).json
    assert answer["frame"] == part and address(client) == answer["src"]
    seen = Image.open(io.BytesIO(client.get(answer["src"]).data))
    assert seen.width * 3 == seen.height * 4 and seen.width == 360  # no larger than the photo is
    # It is that part, and it is kept on the disk.
    whole = Image.open(db.execute("SELECT path FROM photos WHERE id = ?", [second]).fetchone()["path"])
    middle = whole.getpixel((900 + 180, 135))
    assert all(abs(a - b) < 12 for a, b in zip(seen.getpixel((180, 135)), middle))
    assert len(list((data / "thumbs").glob("*,*.jpg"))) == 1
    client.get(frame(client, species, f"p{second}", HEAD).json["src"])
    assert len(list((data / "thumbs").glob("*,*.jpg"))) == 1  # only the last one

    # A newer good photo does not take its place; the photo itself is shown whole elsewhere.
    save(scene(5), photos / "5.jpg", "2025-04-02T09:16:00")
    read(db, data, photos)
    new = photo(db, "5.jpg")["id"]
    client.post("/review", data={"photo": [new], "species": "Merel"})
    client.post(f"/good/{new}", data={"on": "1"})
    assert cover(client) == f"image/{second}"
    # The same main photo again keeps the part, another one does not get it.
    client.post(f"/main/p{second}")
    assert "frame=" in address(client)
    client.post(f"/main/p{first}")
    assert address(client) == f"/image/{first}"


def test_the_middle_again(env):
    client, *_ = env
    (_, second, _), species = three(env)
    frame(client, species, f"p{second}", HEAD)
    assert frame(client, species, f"p{second}").json == {"key": f"p{second}", "frame": "", "src": f"/image/{second}"}
    assert address(client) == f"/image/{second}"


def test_zoomed_out_you_see_the_whole_photo(env):
    client, *_ = env
    (_, second, _), species = three(env)
    seen = Image.open(io.BytesIO(client.get(frame(client, species, f"p{second}", "0,0,1,1").json["src"]).data))
    assert abs(seen.width / seen.height - 1.5) < 0.01


def test_framing_without_a_good_photo(env):
    client, *_ = env
    (first, second, third), species = three(env)
    for number in (first, second):
        client.post(f"/good/{number}", data={"on": "0"})
    assert cover(client) == f"image/{third}"
    frame(client, species, f"p{third}", HEAD)
    assert cover(client) == f"image/{third}" and "frame=" in address(client)
    client.post(f"/good/{first}", data={"on": "1"})
    assert address(client) == f"/image/{first}"


def test_the_part_stays_once_an_online_photo_is_found(env):
    client, db, photos, data = env
    _, species = three(env)
    raw = io.BytesIO()
    save(scene(7, (750, 500)), raw)
    online.store(db, data, 501, raw.getvalue())
    db.commit()
    client.post("/main/o501")
    src = frame(client, species, "o501", HEAD).json["src"]
    assert src.startswith("/online/501?frame=") and client.get(src).mimetype == "image/jpeg"
    save(scene(7), photos / "original.jpg", "2025-03-02T09:16:30")
    read(db, data, photos)
    match.link_online(db)
    db.commit()
    assert address(client).startswith("/image/") and "frame=" in address(client)


def test_the_part_moves_along_and_goes_with_the_file(env, tmp_path):
    client, db, _, data = env
    (first, *_), species = three(env)
    client.post(f"/main/p{first}")
    client.get(frame(client, species, f"p{first}", HEAD).json["src"])
    new = create_app(tmp_path / "other").test_client()
    new.post("/data/load", data={"zip": (io.BytesIO(client.get("/data/download").data), "v.zip")})
    assert "frame=" in address(new)
    # The file is gone: then from the small image.
    for old in (data / "thumbs").glob("*,*.jpg"):
        old.unlink()
    Path(db.execute("SELECT path FROM photos WHERE id = ?", [first]).fetchone()["path"]).unlink()
    assert client.get(address(client)).mimetype == "image/jpeg"
    assert not list((data / "thumbs").glob("*,*.jpg"))
