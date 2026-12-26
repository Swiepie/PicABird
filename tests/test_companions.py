"""The RAW file goes along with its photo, and never with another one. Always with drawn photos in a temporary folder."""
import errno
import os
import shutil
from pathlib import Path

import pytest
from helpers import load, photo, read, save, save_raw, scene

from picabird import companions, formats, organise, trash

NINE, TEN = "2025-03-02T09:16:00", "2025-03-02T10:00:00"


@pytest.fixture
def bin_folder(tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setattr(trash, "_to_trash", lambda path: shutil.move(path, folder / path.name))
    return folder


@pytest.fixture
def app(env, bin_folder):
    load(env[0])
    return env


def files(folder):
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())


def contents(folder):
    return sorted(path.read_bytes() for path in folder.rglob("*") if path.is_file())


def pair(folder, name, seed, taken=NINE, kind=".dng", raw_taken=None, raw_seed=None):
    folder.mkdir(exist_ok=True)
    save(scene(seed), folder / f"{name}.JPG", taken)
    save_raw(scene(seed if raw_seed is None else raw_seed), folder / f"{name}{kind}", raw_taken or taken, preview=(1200, 800))


def number(db, name):
    return photo(db, name)["id"]


def bird(client, *ids, name="Merel"):
    client.post("/review", data={"photo": list(ids), "species": name})


def delete(client, *ids):
    return client.post("/photos/delete", data={"photo": list(ids)}, follow_redirects=True).get_data(as_text=True)


def test_to_birds_and_back_with_editing(app):
    client, db, photos, data = app
    pair(photos, "P1", 1)
    for name in ("P1.xmp", "P1.dng.xmp", "P1.JPG.dop", "P10.xmp"):
        (photos / name).write_text(name)
    read(db, data, photos)
    start, before = files(photos), contents(photos)
    one = number(db, "P1.JPG")
    bird(client, one)
    assert files(photos) == ["P10.xmp"] + [f"birds/Merel 2025-03-02.{end}" for end in ("dng", "dng.xmp", "jpg", "jpg.dop", "xmp")]
    assert read(db, data, photos)["new"] == 0 and contents(photos) == before
    bird(client, one, name="Buizerd")
    assert "birds/Buizerd 2025-03-02.dng.xmp" in files(photos)
    client.post(f"/photo/{one}", data={"action": "reset"})
    assert files(photos) == start and contents(photos) == before
    assert read(db, data, photos)["new"] == 0
    bird(client, one)
    assert organise.undo(db).moved == 1
    assert files(photos) == start


@pytest.mark.parametrize("kind", formats.RAW)
def test_every_brand(app, bin_folder, kind):
    """The time is in the file as text, so also if LibRaw does not know the camera."""
    client, db, photos, data = app
    save(scene(1), photos / "P1.JPG", NINE)
    (photos / f"P1{kind.upper()}").write_bytes(b"new camera\0" + b"2025:03:02 09:16:00\0" + kind.encode())
    read(db, data, photos)
    bird(client, number(db, "P1.JPG"))
    assert files(photos) == sorted(["birds/Merel 2025-03-02.jpg", f"birds/Merel 2025-03-02{kind}"])
    delete(client, number(db, ".jpg"))
    assert files(photos) == [] and len(files(bin_folder)) == 2


def test_two_photos_of_a_day_keep_their_own_raw_file(app, bin_folder):
    client, db, photos, data = app
    pair(photos / "a", "P1", 1)
    pair(photos / "b", "P1", 2, TEN)
    wanted = {name: (photos / name / "P1.dng").read_bytes() for name in "ab"}
    read(db, data, photos)
    a, b = number(db, "a/P1.JPG"), number(db, "b/P1.JPG")
    bird(client, a, b)
    for key, stem in (("a", "Merel 2025-03-02"), ("b", "Merel 2025-03-02 (2)")):
        assert (photos / "birds" / f"{stem}.dng").read_bytes() == wanted[key]
    page = delete(client, a)
    assert "1 RAW file went along" in page
    assert files(photos) == ["birds/Merel 2025-03-02 (2).dng", "birds/Merel 2025-03-02 (2).jpg"]
    assert (photos / "birds" / "Merel 2025-03-02 (2).dng").read_bytes() == wanted["b"]


def test_clean_up_and_undo(app, bin_folder):
    client, db, photos, data = app
    for index in range(2):  # a burst: the same second, nearly the same picture
        picture = scene(1).crop((index * 6, 0, 1780 + index * 6, 1200))
        save(picture, photos / f"P{index}.JPG", NINE)
        save_raw(picture, photos / f"P{index}.dng", NINE, preview=(1200, 800))
    assert read(db, data, photos)["new"] == 2
    start, before = files(photos), contents(photos)
    keep, other = number(db, "P0.JPG"), number(db, "P1.JPG")
    client.post("/cleanup", data={"all": [keep, other], "photo": keep})
    assert files(photos) == ["P0.JPG", "P0.dng", "set aside/P1.JPG", "set aside/P1.dng"]
    client.post("/undo")
    assert files(photos) == start and contents(photos) == before
    delete(client, other)
    assert files(photos) == ["P0.JPG", "P0.dng"] and files(bin_folder) == ["P1.JPG", "P1.dng"]
    # Put back from the bin: with its RAW file, not as a second photo.
    for name in ("P1.dng", "P1.JPG"):
        shutil.move(bin_folder / name, photos / name)
        assert read(db, data, photos)["new"] == 0
    assert number(db, "P1.JPG") == other


@pytest.mark.parametrize("raw_taken, raw_seed", [(TEN, 5), ("2024-03-02T09:16:00", 1)])
def test_another_photo_with_the_same_name_stays(app, bin_folder, raw_taken, raw_seed):
    client, db, photos, data = app
    pair(photos, "P1", 1, raw_taken=raw_taken, raw_seed=raw_seed)
    read(db, data, photos)
    one = number(db, "P1.JPG")
    bird(client, one)
    assert files(photos) == ["P1.dng", "birds/Merel 2025-03-02.jpg"]
    assert "may belong to another photo: P1.dng" in delete(client, one)
    assert files(photos) == ["P1.dng"]


def test_unreadable_raw_file_moves_but_is_not_deleted(app, bin_folder):
    client, db, photos, data = app
    save(scene(1), photos / "P1.JPG", NINE)
    (photos / "P1.ARW").write_bytes(b"no idea")
    read(db, data, photos)
    bird(client, number(db, "P1.JPG"))
    assert files(photos) == ["birds/Merel 2025-03-02.arw", "birds/Merel 2025-03-02.jpg"]
    assert "stays where it is" in delete(client, number(db, ".jpg"))
    assert files(photos) == ["birds/Merel 2025-03-02.arw"]


def test_jpg_and_hif_share_a_raw_file(app, bin_folder):
    client, db, photos, data = app
    pair(photos, "P1", 1)
    save(scene(1), photos / "P1.jpeg", NINE, quality=70)
    read(db, data, photos)
    one, two = number(db, "P1.JPG"), number(db, "P1.jpeg")
    assert "stays where it is" in delete(client, one)
    assert files(photos) == ["P1.dng", "P1.jpeg"]
    assert "went along" in delete(client, two)
    assert files(photos) == []


def test_raw_file_of_an_edited_version_you_keep(app, bin_folder):
    client, db, photos, data = app
    pair(photos, "P1", 1)
    save(scene(1), photos / "P1 edited.jpg", NINE, quality=60)
    read(db, data, photos)
    one, edited = number(db, "P1.JPG"), number(db, "P1 edited.jpg")
    client.post("/cleanup", data={"all": [one, edited], "photo": edited})
    assert files(photos) == ["P1 edited.jpg", "P1.dng", "set aside/P1.JPG"]
    delete(client, one)
    assert files(photos) == ["P1 edited.jpg", "P1.dng"]


def test_both_versions_at_once(app, bin_folder):
    client, db, photos, data = app
    pair(photos, "P1", 1)
    save(scene(1), photos / "P1 edited.jpg", NINE, quality=60)
    read(db, data, photos)
    delete(client, number(db, "P1.JPG"), number(db, "P1 edited.jpg"))
    assert files(photos) == []


def test_raw_files_in_their_own_folder(app, bin_folder):
    """Like with two cards in a Sony. A copy next to the photo wins, and one of two copies elsewhere is not chosen."""
    client, db, photos, data = app
    pair(photos / "jpg", "P1", 1)
    (photos / "raw").mkdir()
    (photos / "jpg" / "P1.dng").rename(photos / "raw" / "P1.dng")
    read(db, data, photos)
    start, one = files(photos), number(db, "P1.JPG")
    bird(client, one)
    assert files(photos) == ["birds/Merel 2025-03-02.dng", "birds/Merel 2025-03-02.jpg"]
    client.post(f"/photo/{one}", data={"action": "reset"})
    assert files(photos) == start
    (photos / "backup").mkdir()
    shutil.copy2(photos / "raw" / "P1.dng", photos / "backup" / "P1.dng")
    read(db, data, photos)
    delete(client, one)
    assert files(photos) == ["backup/P1.dng", "raw/P1.dng"]


def test_left_behind_by_an_earlier_version(app, bin_folder, monkeypatch):
    client, db, photos, data = app
    pair(photos, "P1", 1)
    read(db, data, photos)
    one = number(db, "P1.JPG")
    with monkeypatch.context() as earlier:
        earlier.setattr(companions, "raws", lambda *_: companions.Raws())
        bird(client, one)
    assert files(photos) == ["P1.dng", "birds/Merel 2025-03-02.jpg"]
    client.post(f"/photo/{one}", data={"action": "reset"})
    assert files(photos) == ["P1.JPG", "P1.dng"]
    with monkeypatch.context() as earlier:
        earlier.setattr(companions, "raws", lambda *_: companions.Raws())
        bird(client, one)
    # The camera started counting again: this is the RAW file of the new photo.
    save(scene(8), photos / "P1.JPG", TEN)
    read(db, data, photos)
    delete(client, one)
    assert files(photos) == ["P1.JPG", "P1.dng"]


def test_raw_photo_of_its_own_next_to_a_jpg_in_birds(app, bin_folder):
    """How folders from an earlier version can look: the same name, but two photos."""
    client, db, photos, data = app
    (photos / "birds").mkdir()
    save(scene(1), photos / "birds" / "Merel 2025-03-02.jpg", NINE)
    save_raw(scene(7), photos / "x.dng", TEN)
    read(db, data, photos)
    (photos / "x.dng").rename(photos / "birds" / "Merel 2025-03-02.dng")
    read(db, data, photos)
    delete(client, number(db, ".jpg"))
    assert files(photos) == ["birds/Merel 2025-03-02.dng"]


def test_raw_file_in_use_stays_and_is_reported(app, monkeypatch):
    client, db, photos, data = app
    pair(photos, "P1", 1)
    read(db, data, photos)
    real = os.replace

    def replace(source, target):
        if str(source).endswith(".dng"):
            raise PermissionError(13, "in use")
        real(source, target)
    monkeypatch.setattr(os, "replace", replace)
    page = client.post("/review", data={"photo": number(db, "P1.JPG"), "species": "Merel"}, follow_redirects=True).text
    assert "P1.dng (in use)" in page
    assert files(photos) == ["P1.dng", "birds/Merel 2025-03-02.jpg"]
    assert read(db, data, photos)["new"] == 0


def test_raw_file_to_another_disk_is_checked(app, monkeypatch):
    client, db, photos, data = app
    pair(photos, "P1", 1)
    read(db, data, photos)
    before = contents(photos)

    def other_disk(*_):
        raise OSError(errno.EXDEV, "other disk")
    monkeypatch.setattr(os, "replace", other_disk)
    bird(client, number(db, "P1.JPG"))
    assert files(photos) == ["birds/Merel 2025-03-02.dng", "birds/Merel 2025-03-02.jpg"] and contents(photos) == before


def test_no_bin_means_the_raw_file_stays_too(app, monkeypatch):
    client, db, photos, data = app
    pair(photos, "P1", 1)
    read(db, data, photos)

    def refuse(_):
        raise OSError("no bin on this disk")
    monkeypatch.setattr(trash, "_to_trash", refuse)
    delete(client, number(db, "P1.JPG"))
    assert files(photos) == ["P1.JPG", "P1.dng"]


def test_sidecar_of_two_photos_stays(app, bin_folder):
    client, db, photos, data = app
    pair(photos, "P1", 1, raw_taken=TEN, raw_seed=5)
    (photos / "P1.xmp").write_text("editing")
    read(db, data, photos)
    delete(client, number(db, "P1.JPG"))
    assert files(photos) == ["P1.dng", "P1.xmp"]


def test_two_sidecars_with_one_name(app):
    client, db, photos, data = app
    pair(photos / "jpg", "P1", 1)
    (photos / "raw").mkdir()
    (photos / "jpg" / "P1.dng").rename(photos / "raw" / "P1.dng")
    (photos / "jpg" / "P1.xmp").write_text("jpg")
    (photos / "raw" / "P1.XMP").write_text("raw")
    read(db, data, photos)
    bird(client, number(db, "P1.JPG"))
    assert Path(photos / "birds" / "Merel 2025-03-02.xmp").read_text() == "jpg"
    assert (photos / "raw" / "P1.XMP").exists()
