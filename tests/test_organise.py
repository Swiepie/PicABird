"""Moving to "birds": a photo must never get lost."""
import errno
import os

import pytest
from helpers import load, photo, read, save, scene

from pickabird import organise
from pickabird.db import set_setting


@pytest.fixture
def linked(env):
    """Three photos, two of which belong to the Merel."""
    client, db, photos, data = env
    load(client)
    for i, name in enumerate(("DSC1.JPG", "sub/DSC1.JPG", "DSC3.jpg")):
        save(scene(i), photos / name, f"2025-03-02T09:16:0{i}")
    read(db, data, photos)
    return client, db, photos, data


def contents(folder):
    return sorted(p.read_bytes() for p in folder.rglob("*") if p.is_file())


def files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def choose(client, db, name, bird):
    row = photo(db, name)
    client.post("/review", data={"photo": row["id"], "species": bird})
    return row["id"]


def test_linking_moves_and_names_and_reset_puts_back(linked):
    client, db, photos, data = linked
    before = contents(photos)
    first, second = choose(client, db, "é/DSC1.JPG", "Merel"), choose(client, db, "sub/DSC1.JPG", "Merel")
    assert files(photos) == ["DSC3.jpg", "birds/Merel 2025-03-02 (2).jpg", "birds/Merel 2025-03-02.jpg"]
    assert contents(photos) == before
    assert read(db, data, photos)["new"] == 0  # reading in again changes nothing
    assert organise.waiting(db, data) == 0

    client.post(f"/photo/{first}", data={"species": "Buizerd"})
    assert (photos / "birds" / "Buizerd 2025-03-02.jpg").exists()
    client.post("/species/" + str(db.execute("SELECT id FROM species WHERE name='Buizerd'").fetchone()[0]),
                data={"name": "Buizerd: licht/donker?"})
    assert (photos / "birds" / "Buizerd- licht-donker- 2025-03-02.jpg").exists()

    for photo_id in (first, second):
        client.post(f"/photo/{photo_id}", data={"action": "reset"})
    assert files(photos) == ["DSC1.JPG", "DSC3.jpg", "sub/DSC1.JPG"]
    assert contents(photos) == before


def test_existing_files_are_never_overwritten(linked):
    client, db, photos, _ = linked
    (photos / "birds").mkdir()
    (photos / "birds" / "Merel 2025-03-02.jpg").write_bytes(b"someone else's")
    photo_id = choose(client, db, "DSC3.jpg", "Merel")
    assert (photos / "birds" / "Merel 2025-03-02.jpg").read_bytes() == b"someone else's"
    (photos / "DSC3.jpg").write_bytes(b"new photo in the old place")
    client.post(f"/photo/{photo_id}", data={"action": "reset"})
    assert (photos / "DSC3.jpg").read_bytes() == b"new photo in the old place"
    assert (photos / "DSC3 (2).jpg").exists()


def test_failed_move_leaves_everything_in_place(linked, monkeypatch):
    client, db, photos, _ = linked
    before = files(photos)

    def locked(*_):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(os, "replace", locked)
    row = photo(db, "DSC3.jpg")
    page = client.post("/review", data={"photo": row["id"], "species": "Merel"}, follow_redirects=True).text
    assert "in use" in page
    assert files(photos) == before
    assert photo(db, "DSC3.jpg")["species_id"]


def test_to_another_disk_is_a_checked_copy(linked, monkeypatch):
    client, db, photos, _ = linked
    before = contents(photos)

    def other_disk(*_):
        raise OSError(errno.EXDEV, "other disk")
    monkeypatch.setattr(os, "replace", other_disk)
    monkeypatch.setattr(organise, "file_sha", lambda _: "broken")
    choose(client, db, "DSC3.jpg", "Merel")
    assert (photos / "DSC3.jpg").exists() and contents(photos) == before
    monkeypatch.undo()
    monkeypatch.setattr(os, "replace", other_disk)
    choose(client, db, "DSC3.jpg", "Merel")
    assert (photos / "birds" / "Merel 2025-03-02.jpg").exists() and contents(photos) == before


def test_changed_file_waits_for_a_new_scan(linked):
    client, db, photos, _ = linked
    save(scene(8), photos / "DSC3.jpg")
    choose(client, db, "DSC3.jpg", "Merel")
    assert (photos / "DSC3.jpg").exists()


def test_undo_and_switching_off(linked):
    client, db, photos, data = linked
    before = files(photos)
    choose(client, db, "DSC3.jpg", "Merel")
    set_setting(db, "organise", "0")
    db.commit()
    assert organise.undo(db).moved == 1
    assert files(photos) == before
    choose(client, db, "sub/DSC1.JPG", "Merel")
    assert files(photos) == before


def test_folder_that_is_already_birds(env):
    client, db, photos, data = env
    load(client)
    (photos / "Birds").mkdir()
    save(scene(1), photos / "Birds" / "a.jpg", "2025-03-02T09:16:00")
    read(db, data, photos / "Birds")
    choose(client, db, "a.jpg", "Merel")
    assert files(photos) == ["Birds/Merel 2025-03-02.jpg"]


@pytest.mark.parametrize("name, expected", [
    ("A/B: c?", "A-B- c-"), ("con", "con_"), ("...", "Bird"), ("Merel.", "Merel")])
def test_names_work_on_every_computer(name, expected):
    assert organise.file_name(name, None) == expected


def test_skipped_photos_keep_their_name_in_their_own_folder(linked):
    client, db, photos, data = linked
    before, start = contents(photos), files(photos)
    ids = [photo(db, name)["id"] for name in ("é/DSC1.JPG", "sub/DSC1.JPG")]
    client.post("/review", data={"photo": ids, "skip": "1"})
    assert files(photos) == ["DSC3.jpg", "skipped/DSC1 (2).JPG", "skipped/DSC1.JPG"]
    assert contents(photos) == before
    assert read(db, data, photos)["new"] == 0 and organise.waiting(db, data) == 0
    assert organise.tidy(db, data).moved == 0
    # A bird after all, and then not again.
    client.post(f"/photo/{ids[0]}", data={"species": "Merel"})
    assert "birds/Merel 2025-03-02.jpg" in files(photos)
    client.post("/undo")
    assert files(photos) == ["DSC3.jpg", "skipped/DSC1 (2).JPG", "skipped/DSC1.JPG"]
    client.post("/undo")
    assert files(photos) == start
    client.post("/review", data={"photo": ids, "skip": "1"})
    assert organise.undo(db).moved == 2
    assert files(photos) == start and contents(photos) == before
