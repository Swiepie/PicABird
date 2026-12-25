"""Carrying on with the data of Vogelfotos, the earlier name of this app."""
import io
import json
import zipfile

from helpers import load, photo, read, save, scene

from pickabird import db as database
from pickabird import looks, organise, transfer, trips
from pickabird.app import create_app
from pickabird.db import connect, data_dir


def test_data_folder_of_before(tmp_path, monkeypatch):
    monkeypatch.delenv("PICKABIRD_DATA", raising=False)
    monkeypatch.setattr(database.Path, "home", lambda: tmp_path)
    assert data_dir() == tmp_path / "PickABird-data"
    (tmp_path / "Vogelfotos-gegevens").mkdir()
    assert data_dir() == tmp_path / "Vogelfotos-gegevens"


def test_database_and_photos_of_before(tmp_path):
    data, photos = tmp_path / "Vogelfotos-gegevens", tmp_path / "photos"
    for name in ("online-fotos", "eigen-fotos"):
        (data / name).mkdir(parents=True)
    (photos / "vogels").mkdir(parents=True)
    (data / "vogelfotos.sqlite").touch()
    client = create_app(data).test_client()
    load(client)
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    with connect(data) as db:
        read(db, data, photos)
        number = photo(db, "a.jpg")["id"]
        client.post(f"/photo/{number}", data={"species": "Merel"})
        assert (photos / "vogels" / "Merel 2025-03-02.jpg").exists() and not (photos / "birds").exists()
        assert organise.waiting(db, data) == 0
        added = io.BytesIO()
        save(scene(2), added, "2025-03-02T09:17:00")
        client.post("/add", data={"photo": (io.BytesIO(added.getvalue()), "b.jpg")})
        assert (data / "eigen-fotos" / "b.jpg").exists()
    assert {path.name for path in data.iterdir()}.isdisjoint({"pickabird.sqlite", "online-photos", "own-photos"})


def test_styling_of_before(tmp_path):
    create_app(tmp_path)
    everything = {mode: dict.fromkeys(looks.COLOURS, "#010203") for mode in looks.MODES}
    old = {"style": "lichttafel", "plain": "gewoon", "preset": "eigen-1", "own": {"gewoon": {"light": {"accent": "#ff0000"}}},
           "saved": {"eigen-1": {"name": "paars", **everything}}, "sizes": {}}
    with connect(tmp_path) as db:
        db.execute("INSERT INTO settings VALUES ('looks', ?)", [json.dumps(old)])
        db.execute("PRAGMA user_version = 9")
    create_app(tmp_path)
    with connect(tmp_path) as db:
        now = looks.load(db)
    assert now["style"] == "lighttable" and now["preset"] == "own-1" and now["saved"]["own-1"]["name"] == "paars"
    assert now["own"]["standard"]["light"] == {"accent": "#ff0000"}


def test_download_of_before(env):
    client, db, photos, data = env
    load(client)
    packed = io.BytesIO()
    with zipfile.ZipFile(transfer.build(db, data)) as new, zipfile.ZipFile(packed, "w") as old:
        for name in new.namelist():
            old.writestr(name.replace("pickabird.json", "vogelfotos.json"), new.read(name))
        picture = io.BytesIO()
        save(scene(3), picture)
        old.writestr("eigen-fotos/c.jpg", picture.getvalue())
    packed.seek(0)
    transfer.load(db, data, packed)
    assert (data / "own-photos" / "c.jpg").exists()


def test_trip_of_before(tmp_path):
    (tmp_path / "bijhouden").mkdir()
    save(scene(1), tmp_path / "bijhouden" / "P1.JPG")
    assert trips.contents(tmp_path).photos == [("keep", "P1.JPG")]
    assert trips.full(tmp_path, "keep", "P1.JPG").exists() and trips.folder(tmp_path, "drop").name == "reject"
