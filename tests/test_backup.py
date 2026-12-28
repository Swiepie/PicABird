"""The daily backup, and going back to one."""
import io
import time
import zipfile

import pytest
from helpers import load, photo, read, save, scene
from test_trip import number, trip  # noqa: F401 (trip is a fixture)

from picabird import backup
from picabird.app import create_app
from picabird.db import connect, prepare, set_setting


@pytest.fixture
def chosen(env):
    """A photo with a bird, a heart, a note and a box."""
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    save(scene(2), photos / "b.jpg", "2025-03-02T11:00:00")
    read(db, data, photos)
    client.post("/review", data={"photo": photo(db, "a.jpg")["id"], "species": "Merel"})
    db.execute("UPDATE photos SET heart = 1, notes = 'on the fence', settled = 1, "
               """area = '{"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}' WHERE status = 'confirmed'""")
    set_setting(db, "clock_offset", "5")
    set_setting(db, "language", "en")
    db.commit()
    return env


def restore(client, name):
    assert client.post("/data/backup/restore", data={"backup": name}).status_code == 302
    for _ in range(200):
        state = client.get("/data/task").json
        if not state["running"]:
            return state
        time.sleep(0.05)
    raise AssertionError("still running")


def names(data):
    return [path.name for path in backup.files(data)]


def test_only_when_something_changed(chosen):
    client, db, _, data = chosen
    assert "No backup yet." in client.get("/data").text
    keeper = client.application.config["BACKUP"]
    keeper.daily()
    first = names(data)
    assert len(first) == 1
    with zipfile.ZipFile(data / "backup" / first[0]) as archive:
        assert archive.namelist() == ["picabird.json"]
    keeper.daily()
    assert "Nothing has changed" in client.post("/data/backup", follow_redirects=True).text and names(data) == first

    # The next day: only if there is something new.
    old = data / "backup" / "picabird-2025-01-01-120000.zip"
    (data / "backup" / first[0]).rename(old)
    keeper.checked = None
    keeper.daily()
    assert names(data) == [old.name]
    db.execute("UPDATE photos SET heart = 0")
    db.commit()
    keeper.daily()  # looked already today
    assert names(data) == [old.name]
    keeper.checked = None
    keeper.daily()
    assert len(names(data)) == 2


def test_choices_come_back(chosen):
    client, db, photos, data = chosen
    assert "Backup made." in client.post("/data/backup", follow_redirects=True).text
    made = names(data)[0]
    merel = photo(db, "Merel%.jpg")
    # Everything of this photo gone, and since then another one got a bird.
    client.post(f"/photo/{merel['id']}", data={"action": "back"})
    db.execute("UPDATE photos SET species_id = NULL, status = 'new', heart = 0, notes = '', settled = 0, area = NULL, "
               "embedding = ?, sharp = 1 WHERE id = ?", [b"old", merel["id"]])
    db.commit()
    client.post("/review", data={"photo": photo(db, "b.jpg")["id"], "species": "Buizerd"})
    set_setting(db, "clock_offset", "9")
    db.commit()

    state = restore(client, made)
    assert "Backup restored." in state["message"] and not state["error"]
    back = photo(db, "Merel 2025-03-02.jpg")
    assert back["id"] == merel["id"] and not back["missing"]
    assert (back["status"], back["heart"], back["notes"], back["settled"]) == ("confirmed", 1, "on the fence", 1)
    assert back["area"] == merel["area"] and back["sighting_id"]
    assert back["embedding"] != b"old"  # that was of another box; with the model it has been looked at again already
    assert photo(db, "Buizerd%.jpg")["status"] == "confirmed"  # stays
    assert db.execute("SELECT value FROM settings WHERE key = 'clock_offset'").fetchone()[0] == "9"
    assert len(names(data)) == 2  # also how it was just before


def test_after_losing_the_database(chosen):
    client, db, photos, data = chosen
    client.post("/data/backup")
    made = names(data)
    db.close()
    for path in data.glob("picabird.sqlite*"):
        path.unlink()
    new = create_app(data)
    new.config["BACKUP"].daily()
    assert names(data) == made  # an empty app makes no backup
    restore(new.test_client(), made[0])
    with connect(data) as fresh:
        merel = photo(fresh, "Merel 2025-03-02.jpg")
        assert not merel["missing"] and merel["heart"] and merel["notes"] == "on the fence"
        assert fresh.execute("SELECT path FROM folders").fetchone()[0] == str(photos)
        assert fresh.execute("SELECT value FROM settings WHERE key = 'clock_offset'").fetchone()[0] == "5"
    fresh.close()


def test_albums_come_back(trip):  # noqa: F811
    client, db, root, data = trip
    client.post("/trips/1", data={"photo": [number(db, "P1"), number(db, "P2")], "to": "keep"})
    client.post("/trips/1/finish")
    db.execute("UPDATE trips SET name = 'Island'")
    db.execute("UPDATE trip_photos SET heart = 1 WHERE id = ?", [number(db, "P1")])
    db.commit()
    client.post("/data/backup")
    db.execute("UPDATE trip_photos SET heart = 0")
    db.commit()
    restore(client, names(data)[-1])
    assert [row["id"] for row in db.execute("SELECT id FROM trip_photos WHERE heart")] == [number(db, "P1")]
    db.execute("DELETE FROM trips")
    db.commit()
    restore(client, names(data)[-1])
    back = db.execute("SELECT * FROM trips").fetchone()
    assert (back["name"], back["finished"]) == ("Island", 1)
    client.get(f"/albums/{back['id']}")
    assert db.execute("SELECT COUNT(*) FROM trip_photos WHERE heart AND place = 'keep'").fetchone()[0] == 1


def test_a_damaged_or_unknown_backup_changes_nothing(chosen):
    client, db, _, data = chosen
    client.post("/data/backup")
    broken = data / "backup" / "picabird-2025-01-01-120000.zip"
    broken.write_bytes((data / "backup" / names(data)[0]).read_bytes()[:200])
    state = restore(client, broken.name)
    assert state["error"] and "damaged" in state["message"]
    assert db.execute("SELECT COUNT(*) FROM photos WHERE heart").fetchone()[0] == 1
    for name in ("../picabird.sqlite", "before-loading.sqlite", ""):
        assert client.post("/data/backup/restore", data={"backup": name}).status_code == 404


def test_old_backups_make_room(tmp_path):
    folder = tmp_path / "backup"
    folder.mkdir()
    for day in range(1, 29):
        for month in ("2025-01", "2025-02", "2025-03"):
            (folder / f"picabird-{month}-{day:02}-120000.zip").touch()
    (folder / "picabird-2025-03-28-130000.zip").touch()
    (folder / "before-loading.sqlite").touch()
    backup._clean_up(tmp_path, "2025-03-29")
    assert names(tmp_path) == ["picabird-2025-03-28-130000.zip",
                               *(f"picabird-2025-03-{day}-120000.zip" for day in range(27, 21, -1)),
                               "picabird-2025-02-28-120000.zip", "picabird-2025-01-28-120000.zip"]
    assert (folder / "before-loading.sqlite").exists()


def test_a_problem_is_shown(chosen, monkeypatch):
    client, _, _, data = chosen
    keeper = client.application.config["BACKUP"]

    def full(*_):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(backup.transfer, "write_text", full)
    keeper.daily()
    assert "The last backup failed: No space left on device." in client.get("/data").text and not names(data)
    monkeypatch.undo()
    keeper.daily()  # tries again
    assert names(data) and "failed" not in client.get("/data").text


def test_loads_on_another_computer(chosen, tmp_path):
    client, _, _, data = chosen
    client.post("/data/backup")
    raw = (data / "backup" / names(data)[0]).read_bytes()
    other = tmp_path / "other"
    prepare(other)
    page = create_app(other).test_client().post("/data/load", data={"zip": (io.BytesIO(raw), "b.zip")}, follow_redirects=True)
    assert "Loaded: 1 photo" in page.text
    there = connect(other)
    assert there.execute("SELECT COUNT(*) FROM folders").fetchone()[0] == 0  # those are of the first computer
    there.close()
