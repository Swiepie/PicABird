"""Cleaning up and deleting, always with drawn photos in a temporary folder."""
import io
import json
import re
import shutil
import sqlite3
from pathlib import Path

import pytest
from helpers import load, read, save, scene
from PIL import Image

from picabird import export_photos, match, online, similar, trash
from picabird.app import create_app
from picabird.db import connect


@pytest.fixture
def bin_folder(tmp_path, monkeypatch):
    """A bin of our own, so we can see what is in it and put it back."""
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setattr(trash, "_to_trash", lambda path: shutil.move(path, folder / path.name))
    return folder


def burst(photos, count=3, seed=1, start=0, day="2025-03-02"):
    """Nearly the same photos: shifted a little each time."""
    picture = scene(seed)
    for number in range(count):
        save(picture.crop((number * 6, 0, 1780 + number * 6, 1200)), photos / f"b{seed}-{start + number}.jpg",
             f"{day}T09:16:{number:02}")


def merel(client, db, *photos):
    species = db.execute("SELECT id FROM species WHERE name = 'Merel'").fetchone()[0]
    client.post("/review", data={"photo": [p["id"] for p in photos], "species_id": species})
    return species


def everything(db):
    return db.execute("SELECT * FROM photos ORDER BY id").fetchall()


def ids(rows):
    return [row["id"] for row in rows]


def files(folder):
    return sorted(str(path.relative_to(folder)).replace("\\", "/") for path in folder.rglob("*.jpg"))


@pytest.fixture
def birds(env):
    """Three nearly identical photos of a blackbird, and a very different one."""
    client, db, photos, data = env
    load(client)
    burst(photos)
    save(scene(9), photos / "ander.jpg", "2025-03-02T11:00:00")
    read(db, data, photos)
    species = merel(client, db, *everything(db))
    return client, db, photos, data, species


def test_doubles_and_many(birds):
    client, db, photos, data, _ = birds
    assert [len(group) for group in similar.doubles(db)] == [3]
    assert similar.many(db) == []  # four photos is not many
    page = client.get("/cleanup").get_data(as_text=True)
    assert page.count('name="all"') == 3 and "Merel" in page
    burst(photos, 2, seed=5, day="2025-03-02")
    read(db, data, photos)
    merel(client, db, *db.execute("SELECT * FROM photos WHERE status = 'new'").fetchall())
    assert [len(group) for group in similar.many(db)] == [6]
    assert client.get("/cleanup?many=1").get_data(as_text=True).count('name="all"') == 6


def test_undated_copy_is_a_double(env):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    save(scene(1, (900, 600)), photos / "verkleind.jpg")
    save(scene(2), photos / "b.jpg", "2025-03-02T09:16:02")
    read(db, data, photos)
    assert [len(group) for group in similar.doubles(db)] == [2]


def test_sharpest(birds):
    client, db, _, _, _ = birds
    rows = everything(db)[:3]
    assert client.post("/cleanup/sharpest", data={"photo": ids(rows)}).json["photo"] in ids(rows)
    assert client.post("/cleanup/sharpest", data={}).json["photo"] is None


def test_page_comes_with_the_suggestion(birds):
    """Otherwise the other photos only become lighter once you already see the page."""
    client, db, _, _, _ = birds

    def ticks():
        return re.findall(r'name="photo" value="(\d+)"[^>]* checked>', client.get("/cleanup").get_data(as_text=True))

    rows = similar.doubles(db)[0]
    assert ticks() == []  # not measured yet
    best = client.post("/cleanup/sharpest", data={"photo": ids(rows)}).json["photo"]
    assert ticks() == [str(best)]
    assert client.get("/cleanup").get_data(as_text=True).count("<span data-sharpest>") == 1
    # What you find good yourself goes first.
    other = next(number for number in ids(rows) if number != best)
    db.execute("UPDATE photos SET heart = 1 WHERE id = ?", [other])
    db.commit()
    assert ticks() == [str(other)]


def test_aside_and_undo(birds):
    client, db, photos, data, species = birds
    group = similar.doubles(db)[0]
    keep, *rest = ids(group)
    client.post(f"/heart/p{rest[0]}", data={"on": "1"})
    client.post("/cleanup", data={"all": ids(group), "photo": keep, "kind": "1"})
    # There the photos have their own names again.
    assert files(photos / "set aside") == sorted(Path(row["orig_path"]).name for row in group[1:])
    assert similar.doubles(db) == []
    shown = client.get(f"/species/{species}").get_data(as_text=True)
    assert f"/image/{keep}" in shown and f"/image/{rest[0]}" not in shown
    assert f"/image/{rest[0]}" not in client.get("/hearts").get_data(as_text=True)
    assert len(client.get("/website/data").json["photos"]) == 3  # with the online photo
    aside = client.get("/aside").get_data(as_text=True)
    assert all(f"/image/{number}" in aside for number in rest)
    # Reading in again changes nothing.
    read(db, data, photos)
    assert similar.doubles(db) == [] and len(files(photos / "set aside")) == 2

    assert client.post("/undo", headers={"Accept": "application/json"}).json["done"]
    assert not files(photos / "set aside") and len(files(photos / "birds")) == 4
    row = db.execute("SELECT * FROM photos WHERE id = ?", [rest[0]]).fetchone()
    assert (row["species_id"], row["status"], row["heart"], row["settled"]) == (species, "confirmed", 1, 0)
    assert len(similar.doubles(db)) == 1


def test_bring_back_from_aside(birds):
    client, db, photos, _, _ = birds
    keep, *rest = ids(similar.doubles(db)[0])
    client.post("/cleanup", data={"all": [keep, *rest], "photo": keep})
    client.post("/aside", data={"photo": rest[0]})
    assert len(files(photos / "set aside")) == 1 and len(files(photos / "birds")) == 3
    # You already chose from this group, so it does not come back.
    assert similar.doubles(db) == []


def test_new_photo_goes_back_to_its_place(env):
    """You can clean up without a bird too; undo puts the photo back in Review."""
    client, db, photos, data = env
    burst(photos, 2)
    read(db, data, photos)
    keep, other = ids(everything(db))
    client.post("/cleanup", data={"all": [keep, other], "photo": keep})
    assert files(photos) == ["b1-0.jpg", "set aside/b1-1.jpg"]
    client.post("/undo")
    assert files(photos) == ["b1-0.jpg", "b1-1.jpg"]
    assert [row["status"] for row in everything(db)] == ["new", "new"]


def test_nothing_chosen_changes_nothing(birds):
    client, db, photos, _, _ = birds
    before = files(photos)
    answer = client.post("/cleanup", data={"all": ids(everything(db))}, follow_redirects=True)
    assert "Choose at least one photo" in answer.get_data(as_text=True)
    assert files(photos) == before


def test_keep_everything(birds):
    client, db, photos, _, _ = birds
    client.post("/cleanup", data={"all": ids(similar.doubles(db)[0]), "everything": "1"})
    assert similar.doubles(db) == [] and len(files(photos)) == 4


def test_delete_goes_to_trash_and_stays_away(birds, bin_folder):
    client, db, photos, data, species = birds
    first = everything(db)[0]
    content = Path(first["path"]).read_bytes()
    page = client.post("/photos/delete", data={"photo": first["id"]}, follow_redirects=True).get_data(as_text=True)
    assert f"1 photo moved to the {trash.NAME}." in page
    assert [path.read_bytes() for path in bin_folder.iterdir()] == [content]
    assert len(files(photos)) == 3
    assert f"/image/{first['id']}" not in client.get(f"/species/{species}").get_data(as_text=True)
    # A copy elsewhere must not bring it back, and it is not new either.
    (photos / "kopie.jpg").write_bytes(content)
    assert read(db, data, photos)["new"] == 0
    assert db.execute("SELECT COUNT(*) FROM kept WHERE sha = ?", [first["sha"]]).fetchone()[0] == 0
    assert (photos / "kopie.jpg").exists()
    # Undo cannot reverse this, so it does not change anything else either.
    answer = client.post("/undo", headers={"Accept": "application/json"}).json
    assert not answer["done"] and "finds them" in answer["text"]


def test_back_from_the_trash(birds, bin_folder):
    client, db, photos, data, species = birds
    first = everything(db)[0]
    db.execute("UPDATE photos SET good = 1, online_id = 501 WHERE id = ?", [first["id"]])
    db.commit()
    client.post("/photos/delete", data={"photo": first["id"]})
    assert online.pending(db, data) == []  # its online version is no longer downloaded either
    assert match.link_online(db) == 0
    assert len(client.get("/website/data").json["photos"]) == 3
    shutil.move(next(bin_folder.iterdir()), first["path"])  # like "Put Back" in the bin
    read(db, data, photos)
    row = db.execute("SELECT * FROM kept WHERE id = ?", [first["id"]]).fetchone()
    assert (row["species_id"], row["good"], row["missing"], row["path"]) == (species, 1, 0, first["path"])
    assert (data / "thumbs" / f"{row['sha']}.jpg").exists()
    assert [row["id"] for row in online.pending(db, data)] == [501]


def test_added_again_by_hand(birds, bin_folder):
    client, db, _, _, species = birds
    first = everything(db)[0]
    content = Path(first["path"]).read_bytes()
    client.post("/photos/delete", data={"photo": first["id"]})
    client.post(f"/species/{species}/photos", data={"photos": (io.BytesIO(content), "back.jpg")})
    assert db.execute("SELECT COUNT(*) FROM kept WHERE sha = ? AND missing = 0", [first["sha"]]).fetchone()[0] == 1


def test_no_trash_means_no_delete(birds, monkeypatch):
    client, db, photos, _, _ = birds

    def refuse(path):
        raise OSError("no bin on this disk")
    monkeypatch.setattr(trash, "_to_trash", refuse)
    before, rows = files(photos), [dict(row) for row in everything(db)]
    page = client.post("/photos/delete", data={"photo": ids(everything(db))}, follow_redirects=True)
    text = page.get_data(as_text=True)
    assert "4 photos not deleted" in text and "cannot be moved to the" in text
    assert files(photos) == before
    assert [dict(row) for row in everything(db)] == rows


def test_changed_or_missing_file_stays(birds, bin_folder):
    client, db, _, _, _ = birds
    changed, gone, *_ = everything(db)
    Image.new("RGB", (50, 50)).save(changed["path"])
    Path(gone["path"]).rename(gone["path"] + ".weg")
    client.post("/photos/delete", data={"photo": [changed["id"], gone["id"]]})
    assert not list(bin_folder.iterdir()) and Path(changed["path"]).exists()
    assert db.execute("SELECT COUNT(*) FROM kept").fetchone()[0] == 4


def test_delete_waits_for_moving_files(birds, bin_folder, monkeypatch):
    client, db, photos, _, _ = birds
    monkeypatch.setattr(trash, "WAIT", 0.1)
    with trash.organise.lock:
        client.post("/photos/delete", data={"photo": everything(db)[0]["id"]})
    assert len(files(photos)) == 4 and not list(bin_folder.iterdir())


def test_online_photo(birds, bin_folder):
    client, db, _, data, species = birds
    raw = io.BytesIO()
    scene(20).save(raw, "JPEG")
    online.store(db, data, 501, raw.getvalue())
    assert "/online/501" in client.get(f"/species/{species}").get_data(as_text=True)
    client.post("/photos/delete", data={"online": 501})
    assert [path.name for path in bin_folder.iterdir()] == ["501.jpg"]
    assert online.pending(db, data) == []
    for page in (f"/species/{species}", "/hearts", "/website/data"):
        assert "/online/501" not in client.get(page).get_data(as_text=True)
    load(client)  # loading the same export again does not bring them back
    assert online.pending(db, data) == []
    assert not export_photos.choose(db, data, "chosen", keys={"o501"})[0]
    assert "1 deleted" in client.get("/data").get_data(as_text=True)
    client.post("/data/online/back")
    assert [row["id"] for row in online.pending(db, data)] == [501]


def test_export_chosen_online_photo(birds):
    client, db, _, data, _ = birds
    raw = io.BytesIO()
    scene(20).save(raw, "JPEG")
    online.store(db, data, 501, raw.getvalue())
    answer = client.post("/data/photos", data={"online": 501, "photo": everything(db)[0]["id"]})
    assert answer.mimetype == "application/zip"


def test_other_computer(birds, bin_folder, tmp_path):
    """The zip takes nothing along that you deleted, and does not bring anything back here either."""
    client, db, photos, data, _ = birds
    first, second, *_ = everything(db)
    earlier = client.get("/data/download").data
    client.post("/cleanup", data={"all": [first["id"], second["id"]], "photo": first["id"]})
    client.post("/photos/delete", data={"photo": first["id"], "online": 501})
    later = client.get("/data/download").data
    client.post("/data/load", data={"zip": (io.BytesIO(earlier), "a.zip")})
    assert db.execute("SELECT trashed FROM photos WHERE id = ?", [first["id"]]).fetchone()[0]
    assert online.pending(db, data) == []

    there = create_app(tmp_path / "daar")
    there.test_client().post("/data/load", data={"zip": (io.BytesIO(later), "b.zip")})
    other = connect(tmp_path / "daar")
    assert not other.execute("SELECT 1 FROM photos WHERE sha = ?", [first["sha"]]).fetchone()
    assert other.execute("SELECT status FROM photos WHERE sha = ?", [second["sha"]]).fetchone()[0] == "aside"
    assert online.pending(other, tmp_path / "daar") == []
    other.close()


def test_older_history_and_database(birds):
    """A choice from before this version can still be undone."""
    client, db, _, data, _ = birds
    row = db.execute("SELECT * FROM history ORDER BY id DESC LIMIT 1").fetchone()
    old = [{key: value for key, value in each.items() if key != "settled"} for each in json.loads(row["photos"])]
    db.execute("UPDATE history SET photos = ? WHERE id = ?", [json.dumps(old), row["id"]])
    db.commit()
    assert client.post("/undo", headers={"Accept": "application/json"}).json["done"]


def test_upgrade(tmp_path):
    create_app(tmp_path)
    db = sqlite3.connect(tmp_path / "picabird.sqlite")
    db.executescript("DROP VIEW kept; DROP VIEW only_online; DROP INDEX photos_online; DROP INDEX photos_cards;"
                     "ALTER TABLE photos DROP COLUMN settled;"
                     "ALTER TABLE photos DROP COLUMN trashed; ALTER TABLE online_photos DROP COLUMN removed;"
                     "PRAGMA user_version = 7;")
    db.close()
    client = create_app(tmp_path).test_client()
    assert client.get("/").status_code == client.get("/cleanup").status_code == 200
