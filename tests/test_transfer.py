"""Taking everything to another computer, and opening an older database."""
import csv
import io
import shutil
import zipfile

from helpers import CSV, KML, load, photo, read, save, scene

from picabird import desktop, looks, online
from picabird.app import create_app
from picabird.db import connect, prepare


def test_everything_arrives_on_another_computer(env, tmp_path):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    save(scene(2), photos / "b.jpg", "2025-03-02T11:00:00")
    read(db, data, photos)
    client.post("/review", data={"photo": photo(db, "a.jpg")["id"], "species": "Merel"})
    client.post(f"/photo/{photo(db, 'Merel%.jpg')['id']}", data={"action": "good"})
    client.post("/species", data={"name": "Tuinfluiter", "key": "Sylvia borin"})
    own = db.execute("SELECT id FROM species WHERE name='Tuinfluiter'").fetchone()[0]
    buffer = io.BytesIO()
    save(scene(3), buffer, "2025-06-01T08:00:00")
    buffer.seek(0)
    client.post(f"/species/{own}/photos", data={"photos": [(buffer, "x.jpg")]})
    client.post(f"/species/{own}/sightings", data={"day": "2025-06-01", "place": "Garden"})

    client.post("/settings/colour-set", data={"name": "My colours"})
    raw = client.get("/data/download").data
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert archive.read("export/a.csv").decode("utf-8-sig") == CSV and archive.read("export/a.kml").decode() == KML
        rows = list(csv.reader(io.StringIO(archive.read("photos-and-birds.csv").decode("utf-8-sig")), delimiter=";"))
        assert ["Merel 2025-03-02.jpg", "Merel", "Turdus merula", "2025-03-02", "09:16:00", "Testbos", "yes", ""] in rows
        assert not [name for name in archive.namelist() if name.startswith("own-photos")]  # is in the photo folder

    other = tmp_path / "other computer"
    stick = tmp_path / "stick" / "birds"
    shutil.copytree(photos / "birds", stick)
    new = create_app(other).test_client()
    for _ in range(2):  # loading twice doubles nothing
        page = new.post("/data/load", data={"zip": (io.BytesIO(raw), "v.zip")}, follow_redirects=True).text
        assert "Loaded: 2 photo" in page
    there = connect(other)
    assert [row["name"] for row in looks.load(there)["saved"].values()] == ["My colours"]
    counts = [there.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("species", "sightings", "photos")]
    assert counts == [4, 4, 2]
    merel = there.execute("SELECT * FROM photos WHERE missing = 1 AND good = 1").fetchone()
    assert new.get(f"/image/{merel['id']}").status_code == 200  # still without a file
    assert read(there, other, stick)["new"] == 0
    merel = photo(there, "Merel 2025-03-02.jpg")
    assert merel["missing"] == 0 and merel["good"] == 1 and merel["sighting_id"]
    assert (other / "thumbs" / f"{merel['sha']}.jpg").exists()
    there.close()


def test_own_photos_travel_along_without_a_photo_folder(env, tmp_path):
    client, db, _, data = env
    load(client)
    buffer = io.BytesIO()
    save(scene(3), buffer, "2025-03-02T09:20:00")
    merel = db.execute("SELECT id FROM species WHERE name='Merel'").fetchone()[0]
    client.post(f"/species/{merel}/photos", data={"photos": [(io.BytesIO(buffer.getvalue()), "x.jpg")]})
    online.store(db, data, 501, buffer.getvalue())
    raw = client.get("/data/download").data
    other = tmp_path / "other computer"
    new = create_app(other).test_client()
    for _ in range(2):
        new.post("/data/load", data={"zip": (io.BytesIO(raw), "v.zip")})
    assert [p.name for p in (other / "own-photos").iterdir()] == ["Merel 2025-03-02.jpg"]
    assert (other / "online-photos" / "501.jpg").read_bytes() == buffer.getvalue()
    assert (other / "online" / "501.jpg").exists()


def test_wrong_zip_changes_nothing(env):
    client, db, *_ = env
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("picabird.json", '{"version": 1, "species": [{"key": "x"}]}')
    for raw in (b"not a zip", buffer.getvalue()):
        page = client.post("/data/load", data={"zip": (io.BytesIO(raw), "v.zip")}, follow_redirects=True)
        assert page.status_code == 200 and "not a usable download" in page.text
    assert db.execute("SELECT COUNT(*) FROM species").fetchone()[0] == 0


def test_database_of_the_first_version_opens(env):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    read(db, data, photos)
    look = photo(db, "a.jpg")["look"]
    db.execute("DROP INDEX photos_cards")
    db.execute("ALTER TABLE photos DROP COLUMN orig_path")
    for column in ("area", "sharp", "doubt", "heart"):
        db.execute(f"ALTER TABLE photos DROP COLUMN {column}")
    db.execute("UPDATE photos SET look = ?, embedding = ?", [bytes(112), b"from the previous model"])
    db.execute("PRAGMA user_version = 0")
    db.commit()
    prepare(data)
    row = photo(db, "a.jpg")
    assert row["orig_path"] is None and row["embedding"] is None and len(row["look"]) == 108
    assert sum(abs(a - b) for a, b in zip(row["look"], look)) < 60  # recalculated from the small image


def test_saving_from_the_window(env, tmp_path, monkeypatch):
    client, *_ = env
    load(client)
    target = tmp_path / "my stick.zip"
    monkeypatch.setattr(desktop, "choose_save_path", lambda name: str(target))
    assert "Saved as" in client.post("/data/download", follow_redirects=True).text
    assert "picabird.json" in zipfile.ZipFile(target).namelist()
    monkeypatch.setattr(desktop, "choose_save_path", lambda name: "")
    assert client.post("/data/download", follow_redirects=True).status_code == 200
