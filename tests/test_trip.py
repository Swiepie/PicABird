"""Sorting a trip, always with drawn photos and made-up RAW files in a temporary folder."""
import errno
import io
import json
import os
import re
import threading
from pathlib import Path

import pytest
from helpers import read, save, save_raw, scene

from picabird import trips
from picabird.db import prepare


def tree(root):
    """Every file with its contents, to see that nothing gets lost or changes."""
    return {str(path.relative_to(root)).replace("\\", "/"): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


@pytest.fixture
def trip(env, tmp_path):
    client, db, _, data = env
    root = tmp_path / "Texel é"
    (root / "card 2").mkdir(parents=True)
    for number in range(1, 5):
        folder = root if number < 4 else root / "card 2"
        save(scene(number, (900, 600)), folder / f"P{number}.JPG", f"2025-05-01T10:0{number}:00")
        if number != 2:
            (folder / f"P{number}.ORF").write_bytes(b"raw %d" % number)
    (root / "P9.ORF").write_bytes(b"alone")
    (root / "notes.txt").write_text("do not touch")
    client.post("/trips", data={"path": str(root)})
    client.get("/trips/1")
    client.application.config["TRIPS"].threads[1].join()
    return client, db, root, data


def number(db, name):
    return db.execute("SELECT id FROM trip_photos WHERE name LIKE ?", [f"%{name}.JPG"]).fetchone()["id"]


def undo(client):
    return client.post("/undo", headers={"Accept": "application/json"}).json


def test_sorting_takes_the_raw_file_along(trip):
    client, db, root, _ = trip
    before = tree(root)
    page = client.get("/trips/1").get_data(as_text=True)
    # The ORF file without a JPG is a photo itself.
    assert page.count('class="thumb"') == 5 and "stays where it is" not in page
    assert page.count("Show ORF in") == 4 and page.count("Show JPG in") == 1
    client.post("/trips/1", data={"photo": [number(db, "P1"), number(db, "P2"), number(db, "P4")], "to": "keep"})
    client.post("/trips/1", data={"photo": number(db, "P3"), "to": "drop"})
    after = tree(root)
    assert sorted(after) == ["P9.ORF", "keep/P1.JPG", "keep/P1.ORF", "keep/P2.JPG",
                             "keep/card 2/P4.JPG", "keep/card 2/P4.ORF", "notes.txt",
                             "reject/P3.JPG", "reject/P3.ORF"]
    assert sorted(after.values()) == sorted(before.values())
    assert client.get("/trips/1?folder=keep").get_data(as_text=True).count('class="thumb"') == 3
    assert undo(client)["done"] and undo(client)["done"]
    assert tree(root) == before


def test_change_your_mind(trip):
    client, db, root, _ = trip
    before = tree(root)
    photo = number(db, "P1")
    for place, there in (("drop", "reject/P1.ORF"), ("keep", "keep/P1.ORF"), ("open", "P1.ORF")):
        client.post("/trips/1", data={"photo": photo, "to": place})
        assert there in tree(root)
    assert tree(root) == before
    assert number(db, "P1") == photo  # the photo does not need to be looked at again


def test_reset_all_choices(trip):
    client, db, root, _ = trip
    before = tree(root)
    assert "/trips/1/reset" not in client.get("/trips/1?folder=keep").get_data(as_text=True)
    client.post("/trips/1", data={"photo": [number(db, "P1"), number(db, "P4")], "to": "keep"})
    client.post("/trips/1", data={"photo": number(db, "P3"), "to": "drop"})
    chosen = tree(root)
    for view, there in (("open", False), ("doubles", False), ("keep", True), ("drop", True)):
        assert ("/trips/1/reset" in client.get(f"/trips/1?folder={view}").get_data(as_text=True)) == there
    page = client.post("/trips/1/reset", follow_redirects=True).get_data(as_text=True)
    assert tree(root) == before and "3 photos put back." in page and page.count('class="thumb"') == 5
    # One undo brings all choices back.
    assert undo(client)["done"] and tree(root) == chosen


def test_reset_without_the_folder(trip):
    client, db, root, _ = trip
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"})
    away = root.rename(root.with_name("away"))
    assert "not available now" in client.post("/trips/1/reset", follow_redirects=True).get_data(as_text=True)
    assert db.execute("SELECT COUNT(*) FROM trip_photos").fetchone()[0] == 5
    away.rename(root)
    client.post("/trips/1/reset")
    assert "P1.ORF" in tree(root)


def test_nothing_is_overwritten(trip):
    client, db, root, _ = trip
    (root / "keep").mkdir()
    (root / "keep/P1.ORF").write_bytes(b"from before")
    before = tree(root)
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"})
    after = tree(root)
    assert after["keep/P1.ORF"] == b"from before"
    # The photo and its ORF get the same number together.
    assert (after["keep/P1 (2).JPG"], after["keep/P1 (2).ORF"]) == (before["P1.JPG"], b"raw 1")
    undo(client)
    assert tree(root) == before
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"})
    (root / "P1.JPG").write_bytes(b"something new")
    client.post("/undo")
    after = tree(root)
    assert after["P1.JPG"] == b"something new" and after["keep/P1 (2).JPG"] == before["P1.JPG"]
    assert after["keep/P1 (2).ORF"] == b"raw 1"


def test_raw_file_that_cannot_move_keeps_the_photo_too(trip, monkeypatch):
    client, db, root, _ = trip
    before, replace = tree(root), os.replace

    def fail(source, target):
        if str(source).endswith("P1.ORF"):
            raise OSError(errno.EACCES, "in use")
        replace(source, target)
    monkeypatch.setattr(trips.os, "replace", fail)
    page = client.post("/trips/1", data={"photo": [number(db, "P1"), number(db, "P3")], "to": "keep"},
                       follow_redirects=True).get_data(as_text=True)
    assert "1 photo not moved: P1.JPG (in use)" in page
    after = tree(root)
    assert "P1.JPG" in after and "P1.ORF" in after and "keep/P1.JPG" not in after
    assert "keep/P3.ORF" in after and sorted(after.values()) == sorted(before.values())


@pytest.mark.parametrize("stop", range(1, 5))
def test_stopped_halfway(trip, monkeypatch, stop):
    """The power fails at the nth step. After that photo and ORF are together again, and nothing is gone."""
    client, db, root, data = trip
    before, replace, count = tree(root), os.replace, 0

    class PowerCut(BaseException):
        pass

    def cut(source, target):
        nonlocal count
        count += 1
        if count == stop:
            raise PowerCut
        replace(source, target)
    row = db.execute("SELECT * FROM trips").fetchone()
    wanted = {number(db, "P1"): "keep", number(db, "P3"): "keep"}
    monkeypatch.setattr(trips.os, "replace", cut)
    with pytest.raises(PowerCut):
        trips.move(db, data, row, wanted, str)
    db.rollback()
    monkeypatch.setattr(trips.os, "replace", replace)
    trips.refresh(db, data, row)
    after = tree(root)
    assert sorted(after.values()) == sorted(before.values())
    for name in ("P1", "P3"):
        assert (f"{name}.JPG" in after) == (f"{name}.ORF" in after)
        assert (f"keep/{name}.JPG" in after) == (f"keep/{name}.ORF" in after)
    assert db.execute("SELECT busy FROM trips").fetchone()["busy"] is None


def test_raw_files_in_their_own_folder(env, tmp_path):
    client, db, _, _ = env
    root = tmp_path / "trip"
    (root / "JPG").mkdir(parents=True)
    (root / "ORF").mkdir()
    save(scene(1, (900, 600)), root / "JPG/P1.jpg")
    (root / "ORF/P1.orf").write_bytes(b"ruw")
    (root / "JPG/._P1.jpg").write_bytes(b"from a Mac")
    client.post("/trips", data={"path": str(root)})
    client.get("/trips/1")
    client.application.config["TRIPS"].threads[1].join()
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"})
    assert {"keep/JPG/P1.jpg", "keep/ORF/P1.orf"} <= set(tree(root))


def test_choose_from_similar(trip):
    client, db, root, _ = trip
    picture = scene(7, (900, 600))
    for shot in range(3):
        save(picture.crop((shot * 3, 0, 890 + shot * 3, 600)), root / f"S{shot}.JPG", f"2025-05-01T12:00:0{shot}")
    client.get("/trips/1")
    client.application.config["TRIPS"].threads[1].join()
    page = client.get("/trips/1?folder=doubles").get_data(as_text=True)
    assert page.count('name="all"') == 3 and "Compare" in page
    numbers = [number(db, f"S{shot}") for shot in range(3)]
    assert " checked>" not in page  # not measured yet
    best = client.post("/trips/sharpest", data={"photo": numbers}).json["photo"]
    assert best in numbers
    # From then on the page comes with the suggestion.
    page = client.get("/trips/1?folder=doubles").get_data(as_text=True)
    assert re.findall(r'name="photo" value="(\d+)"[^>]* checked>', page) == [str(best)]
    client.post("/trips/1/from-group", data={"all": numbers, "photo": numbers[1]})
    assert {"keep/S1.JPG", "reject/S0.JPG", "reject/S2.JPG"} <= set(tree(root))
    client.post("/undo")
    assert {"S0.JPG", "S1.JPG", "S2.JPG"} <= set(tree(root))


def test_stays_out_of_the_bird_database(trip):
    client, db, _, _ = trip
    assert db.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM folders").fetchone()[0] == 0


def test_inside_the_photo_folder(env):
    """A trip in your photo folder: the bird database follows the photo to its new folder."""
    client, db, photos, data = env
    save(scene(1), photos / "sub/P1.jpg", "2025-03-02T09:16:00")
    read(db, data, photos)
    client.post("/trips", data={"path": str(photos / "sub")})
    client.get("/trips/1")
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"})
    assert Path(db.execute("SELECT path FROM photos").fetchone()[0]) == (photos / "sub/keep/P1.jpg").resolve()
    assert read(db, data, photos)["new"] == 0


def test_folders_that_are_refused(env):
    client, db, photos, data = env
    db.execute("INSERT INTO folders VALUES (?)", [str(photos)])
    db.commit()
    (photos / "sub/keep").mkdir()
    for path, reason in ((photos, "already contains your birds"), (photos.parent, "already contains your birds"), (data, "its data"),
                         (photos / "gone", "does not exist"), (photos / "sub/keep", "Choose the folder that contains")):
        assert reason in client.post("/trips", data={"path": str(path)}, follow_redirects=True).get_data(as_text=True)
    assert db.execute("SELECT COUNT(*) FROM trips").fetchone()[0] == 0


def test_images_reveal_and_forget(trip, monkeypatch):
    client, db, root, data = trip
    photo = number(db, "P1")
    assert client.get(f"/trips/image/{photo}").mimetype == "image/jpeg"
    assert client.get(f"/trips/image/{photo}?large=1").data == (root / "P1.JPG").read_bytes()
    assert client.get(f"/trips/image/{photo}?medium=1").status_code == 200
    shown = []
    monkeypatch.setattr("picabird.desktop.reveal", shown.append)
    client.post(f"/trips/image/{photo}/show")
    client.post(f"/trips/image/{number(db, 'P2')}/show")
    assert [path.name for path in shown] == ["P1.ORF", "P2.JPG"]
    before = tree(root)
    client.post("/trips/1/remove")
    assert tree(root) == before and not list((data / "trips").iterdir())


def test_folder_gone_and_broken_photo(trip):
    client, db, root, _ = trip
    (root / "kapot.jpg").write_bytes(b"not a photo")
    assert client.get("/trips/1").status_code == 200
    client.application.config["TRIPS"].threads[1].join()
    broken = db.execute("SELECT id FROM trip_photos WHERE name = 'kapot.jpg'").fetchone()[0]
    assert client.get(f"/trips/image/{broken}").status_code == 404
    root.rename(root.with_name("weg"))
    assert "is not available now" in client.get("/trips/1", follow_redirects=True).get_data(as_text=True)
    assert "Folder not found" in client.get("/trips").get_data(as_text=True)


def test_undo_order(trip):
    """Undo runs through your choices for trips and birds together."""
    client, db, root, _ = trip
    client.post("/species", data={"name": "Merel"})
    raw = io.BytesIO()
    save(scene(30), raw)
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"})
    client.post("/species/1/photos", data={"photos": (io.BytesIO(raw.getvalue()), "m.jpg")})
    assert undo(client)["text"].startswith("m.jpg") and (root / "keep/P1.JPG").exists()
    assert undo(client)["done"] and (root / "P1.JPG").exists()
    assert json.loads(client.post("/undo", headers={"Accept": "application/json"}).data)["done"] is False


def test_folder_with_only_jpgs(env, tmp_path, monkeypatch):
    """Without a single ORF file everything works too: sorting, choosing from a series, showing and undoing."""
    client, db, _, _ = env
    root = tmp_path / "trip"
    root.mkdir()
    picture = scene(7, (900, 600))
    for shot in range(3):
        save(picture.crop((shot * 3, 0, 890 + shot * 3, 600)), root / f"S{shot}.JPG", f"2025-05-01T12:00:0{shot}")
    save(scene(1, (900, 600)), root / "P1.JPG", "2025-05-01T14:00:00")
    before = tree(root)
    client.post("/trips", data={"path": str(root)})
    client.get("/trips/1")
    client.application.config["TRIPS"].threads[1].join()
    page = client.get("/trips/1").get_data(as_text=True)
    assert page.count("Show JPG in") == 4 and "ORF" not in page and "data-compare" in page
    numbers = [number(db, f"S{shot}") for shot in range(3)]
    assert client.get("/trips/1?folder=doubles").get_data(as_text=True).count('name="all"') == 3
    assert client.post("/trips/sharpest", data={"photo": numbers}).json["photo"] in numbers
    shown = []
    monkeypatch.setattr("picabird.desktop.reveal", shown.append)
    assert client.post(f"/trips/image/{number(db, 'P1')}/show").json["problem"] == ""
    assert [path.name for path in shown] == ["P1.JPG"]
    client.post("/trips/1/from-group", data={"all": numbers, "photo": numbers[1]})
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"})
    assert sorted(tree(root)) == ["keep/P1.JPG", "keep/S1.JPG", "reject/S0.JPG",
                                  "reject/S2.JPG"]
    assert undo(client)["done"] and undo(client)["done"]
    assert tree(root) == before


def test_one_by_one(trip):
    """The large view: every choice separately, changing your mind, and going back step by step."""
    client, db, root, _ = trip
    before, first = tree(root), number(db, "P1")
    assert "data-decide-url" in client.get("/trips/1").get_data(as_text=True)
    assert "data-decide-url" not in client.get("/trips/1?folder=keep").get_data(as_text=True)

    def choose(photo, to):
        answer = client.post("/trips/1", data={"photo": photo, "to": to}, headers={"Accept": "application/json"})
        return answer.json["problem"]
    (root / "keep").mkdir()
    (root / "keep/P1.JPG").write_bytes(b"another one")
    assert choose(first, "keep") == "" and (root / "keep/P1 (2).ORF").exists()
    # Right after that the photo can still be seen, even though it got a number.
    assert client.get(f"/trips/image/{first}?large=1").data == before["P1.JPG"]
    assert choose(first, "drop") == "" and (root / "reject/P1 (2).JPG").exists()
    assert choose(number(db, "P2"), "keep") == ""
    for _ in range(3):
        assert client.post("/trips/1/back").json["problem"] == ""
    assert client.get(f"/trips/image/{first}?large=1").data == before["P1.JPG"]
    (root / "keep/P1.JPG").unlink()
    assert tree(root) == before
    assert client.post("/trips/1/back").json["problem"]
    (root / "P3.JPG").unlink()
    assert choose(number(db, "P3"), "keep") == "This photo is no longer there."


def test_photo_that_is_being_read(trip):
    """Windows refuses to move a file while it is open; the app then waits a moment."""
    client, db, root, _ = trip
    reading = open(root / "P1.JPG", "rb")
    threading.Timer(0.3, reading.close).start()
    answer = client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"},
                         headers={"Accept": "application/json"})
    assert answer.json["problem"] == "" and (root / "keep/P1.ORF").exists()


def test_new_folder_after_removing_one(trip, tmp_path):
    """The numbers of a removed trip do not come back: the window remembers images by number."""
    client, db, root, data = trip
    old = {row["id"] for row in db.execute("SELECT id FROM trip_photos")}
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"})
    client.post("/trips/1/remove")
    after = tree(root)
    other = tmp_path / "Zwin"
    other.mkdir()
    for shot in range(1, 5):
        save(scene(shot + 20, (900, 600)), other / f"P{shot}.JPG", f"2025-06-01T10:0{shot}:00")
    page = client.post("/trips", data={"path": str(other)})
    assert page.location == "/trips/2"
    client.get("/trips/2")
    client.application.config["TRIPS"].threads[2].join()
    new = {row["id"] for row in db.execute("SELECT id FROM trip_photos")}
    assert len(new) == 4 and not old & new
    for shot in range(1, 5):
        large = client.get(f"/trips/image/{number(db, f'P{shot}')}?large=1").data
        assert large == (other / f"P{shot}.JPG").read_bytes()
    # The last choice was for the removed trip: nothing touches that any more.
    mine = tree(other)
    assert undo(client)["done"] is False
    assert tree(root) == after and tree(other) == mine
    assert client.get("/trips/2").status_code == 200


def test_trips_from_an_earlier_version(env, tmp_path):
    """Version 8 reused numbers. Your trips stay, with new numbers for their photos."""
    client, db, _, data = env
    root = tmp_path / "trip"
    (root / "keep").mkdir(parents=True)
    save(scene(1, (900, 600)), root / "keep/P1.JPG")
    db.executescript(f"""
        DROP TABLE trip_photos; DROP TABLE trips;
        CREATE TABLE trips (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, busy TEXT);
        CREATE TABLE trip_photos (id INTEGER PRIMARY KEY,
            trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE, name TEXT NOT NULL, place TEXT NOT NULL, mtime REAL NOT NULL, size INTEGER NOT NULL, taken TEXT, day TEXT,
            width INTEGER, height INTEGER, hash TEXT, look BLOB, sharp REAL);
        INSERT INTO trips VALUES (3, '{str(root).replace("'", "''")}', NULL);
        INSERT INTO trip_photos (id, trip_id, name, place, mtime, size) VALUES (7, 3, 'P1.JPG', 'keep', 1, 1);
        PRAGMA user_version = 8;
    """)
    (data / "trips/7.jpg").write_bytes(b"old")
    gone = {"trip": 3, "groups": [[[str(tmp_path / "weg/P1.JPG"), str(tmp_path / "weg/keep/P1.JPG")]]]}
    db.execute("INSERT INTO history (text, photos, moves) VALUES ('x', '[]', ?)", [json.dumps(gone)])
    db.commit()
    prepare(data)
    prepare(data)
    assert not (data / "trips/7.jpg").exists()
    assert "P1.JPG" in client.get("/trips/3?folder=keep").get_data(as_text=True)
    assert db.execute("SELECT id FROM trip_photos").fetchone()["id"] > 1000000
    assert undo(client)["done"] is False


def test_every_kind_in_a_trip(trip):
    client, db, root, _ = trip
    phone = (Path(__file__).parent / "phone.heic").read_bytes()
    (root / "IMG_1.HEIC").write_bytes(phone)
    save_raw(scene(8), root / "N1.dng", preview=(1200, 800))
    (root / "P2.NEF").write_bytes(b"one")
    (root / "P2.dng").write_bytes(b"two")
    (root / "raw").mkdir()
    (root / "raw/P1.CR3").write_bytes(b"which P1?")
    before = tree(root)
    page = client.get("/trips/1").text
    assert "1 RAW file stays where it is" in page and "Show HEIC in" in page and " · NEF · DNG" in page
    client.application.config["TRIPS"].threads[1].join()
    ids = {Path(row["name"]).name: row["id"] for row in db.execute("SELECT id, name FROM trip_photos WHERE hash IS NOT NULL")}
    for name in ("IMG_1.HEIC", "N1.dng"):
        for size in ("", "?medium=1", "?large=1"):
            assert client.get(f"/trips/image/{ids[name]}{size}").mimetype == "image/jpeg"
    client.post("/trips/1", data={"photo": [ids[name] for name in ("IMG_1.HEIC", "N1.dng", "P2.JPG")], "to": "keep"})
    after = tree(root)
    assert {"keep/IMG_1.HEIC", "keep/N1.dng", "keep/P2.JPG", "keep/P2.NEF", "keep/P2.dng", "raw/P1.CR3"} <= set(after)
    undo(client)
    assert tree(root) == before
