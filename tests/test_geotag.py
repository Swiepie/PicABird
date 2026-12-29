"""The place you chose, in the JPG and its RAW file. These are originals, so most of this is about what must not change."""
import hashlib
import io
import os
import shutil

import pytest
from helpers import photo, read, save_raw, scene
from PIL import Image
from test_choose_place import HIDE, trip_with
from test_places import ANTWERP, gps, near, save, tiff

from picabird import formats, geotag, places, scan
from picabird.exif import GPS

needs_raw = pytest.mark.skipif(not formats.rawpy, reason="without the library for RAW files")
TIME = "2025-07-01T10:00:00"


def files(folder, **more):
    """One of every kind that works."""
    save(scene(1, (300, 200)), folder / "with place.jpg", gps(*ANTWERP))
    scene(2, (300, 200)).save(folder / "without anything.jpg")
    phone = Image.Exif()
    phone[0x0110] = "Phone"
    scene(3, (300, 200)).save(folder / "big endian.jpg", exif=b"Exif\0\0MM" + phone.tobytes()[8:] if phone.tobytes()[6:8] == b"MM" else phone)
    (folder / "a.orf").write_bytes(tiff(gps(*ANTWERP), magic=b"IIRO", inside=True))
    (folder / "odd.rw2").write_bytes(tiff(gps(*ANTWERP), magic=b"IIU\0", inside=True) + b"x")
    if formats.rawpy:
        save_raw(scene(4, (300, 200)), folder / "real.dng", preview=(240, 160))
    return sorted(folder.iterdir())


def test_there_and_back_again(tmp_path):
    for path in files(tmp_path):
        before = path.read_bytes()
        for place in ((-33.918861, -18.4233), ANTWERP, (0.5, 179.999999)):
            geotag.write(path, *place)
            assert near(places.place_of(path), place), path.name
            assert scan.file_sha(path) == hashlib.sha1(before).hexdigest()
        now = path.read_bytes()
        geotag.write(path, 0.5, 179.999999)
        assert path.read_bytes() == now
        if formats.is_raw(path):  # everything is where it was
            assert now[:4] + before[4:8] + now[8:len(before)] == before
        else:
            assert Image.open(io.BytesIO(now)).tobytes() == Image.open(io.BytesIO(before)).tobytes()
        assert len(now) < len(before) + 700
        geotag.restore(path)
        assert path.read_bytes() == before
        geotag.restore(path)
        assert path.read_bytes() == before
    assert not [path for path in tmp_path.iterdir() if path.name.startswith(".")]


@needs_raw
def test_a_raw_file_still_opens(tmp_path):
    save_raw(scene(4, (300, 200)), tmp_path / "a.dng")
    with formats.rawpy.imread(str(tmp_path / "a.dng")) as raw:
        before = raw.raw_image.copy()
    geotag.write(tmp_path / "a.dng", *ANTWERP)
    with formats.rawpy.imread(str(tmp_path / "a.dng")) as raw:
        assert (raw.raw_image == before).all()


@pytest.mark.parametrize("wrong", ["_save", "_check", "_replace"])
def test_when_it_goes_wrong_the_file_stays(tmp_path, monkeypatch, wrong):
    paths = files(tmp_path)
    for path in paths[::2]:  # also when there already is one
        geotag.write(path, 1, 1)
    before = {path: path.read_bytes() for path in paths}
    real, count = getattr(geotag, wrong), []

    def fail(*args):
        count.append(1)
        if len(count) == 1:
            raise OSError(28, "No space left on device")
        return real(*args)
    for path in paths:
        if wrong == "_save" and not formats.is_raw(path) or wrong == "_replace" and formats.is_raw(path):
            continue
        count.clear()
        monkeypatch.setattr(geotag, wrong, fail)
        with pytest.raises(OSError):
            geotag.write(path, *ANTWERP)
        monkeypatch.setattr(geotag, wrong, real)
        assert path.read_bytes() == before[path], path.name
    assert sorted(tmp_path.iterdir()) == paths


def test_what_we_leave_alone(tmp_path):
    full = Image.Exif()
    full.get_ifd(0x8769)[0x9286] = b"x" * 65_450  # no room left
    scene(1, (300, 200)).save(tmp_path / "full.jpg", exif=full)
    scene(1, (300, 200)).save(tmp_path / "really.jpg", "PNG")
    scene(1, (300, 200)).save(tmp_path / "a.png")
    for name in ("broken.jpg", "broken.orf", "b.cr3", "b.raf", "b.heic", "empty.orf"):
        (tmp_path / name).write_bytes(b"" if name == "empty.orf" else b"II*\0\x08\0\0\0\xff\xff not a photo")
    for path in tmp_path.iterdir():
        before = path.read_bytes()
        with pytest.raises(geotag.NotPossible):
            geotag.write(path, *ANTWERP)
        geotag.restore(path)
        assert path.read_bytes() == before, path.name


def test_changed_by_another_program(tmp_path):
    save(scene(1, (300, 200)), tmp_path / "a.jpg", {})
    geotag.write(tmp_path / "a.jpg", *ANTWERP)
    with Image.open(tmp_path / "a.jpg") as image:
        exif = image.getexif()
        exif.get_ifd(GPS)[2] = (10, 0, 0)
        image.save(tmp_path / "a.jpg", exif=exif)
    before = (tmp_path / "a.jpg").read_bytes()
    geotag.restore(tmp_path / "a.jpg")
    assert (tmp_path / "a.jpg").read_bytes() == before


@needs_raw
def test_a_trip_with_raw_files(env, tmp_path):
    client, db, photos, data = env
    url, (a, b) = trip_with(client, db, tmp_path / "trip", "a.jpg", "b.jpg")
    trip = tmp_path / "trip"
    save_raw(scene(0, (300, 200)), trip / "a.dng", TIME)
    (trip / "b.cr3").write_bytes(b"cannot be changed")
    client.post(url, data={"photo": [a, b], "to": "keep"})
    before = {path: path.read_bytes() for path in (trip / "keep").iterdir()}
    assert len(before) == 4
    messages = client.post("/choose-place", data={"keys": f"t{a},t{b}", **HIDE}).json["messages"]
    assert [kind for kind, _ in messages] == ["undo", "error"] and "b.cr3" in messages[1][1] and "a.dng" not in messages[1][1]
    for name in ("a.jpg", "a.dng", "b.jpg"):
        assert near(places.place_of(trip / "keep" / name), (51.3, 4.5))
    client.get(url)  # they are still the same photos
    assert [row["id"] for row in db.execute("SELECT id FROM trip_photos WHERE location = 'Kijkhut' ORDER BY id")] == [a, b]

    # A copy among your birds is the same photo, with its RAW file.
    for name in ("a.jpg", "a.dng"):
        shutil.copy2(trip / "keep" / name, photos / name)
    read(db, data, photos)
    assert db.execute("SELECT COUNT(*) FROM photos WHERE location = 'Kijkhut'").fetchone()[0] == 1
    client.post("/undo")
    assert {path: path.read_bytes() for path in before} == before


@needs_raw
def test_a_photo_among_your_birds(env):
    client, db, photos, data = env
    save(scene(1), photos / "a.jpg", gps(*ANTWERP), "2025:07:01 10:00:00")
    save_raw(scene(1), photos / "a.dng", TIME)
    save_raw(scene(9), photos / "sub" / "a.dng", "2024-01-01T10:00:00")  # another photo with that name
    before = {path: path.read_bytes() for path in photos.rglob("a.*")}
    read(db, data, photos)
    places.run(db)
    row = photo(db, "é/a.jpg")
    assert len(client.post("/choose-place", data={"keys": f"p{row['id']}", **HIDE}).json["messages"]) == 1
    assert [near(places.place_of(photos / name), (51.3, 4.5)) for name in ("a.jpg", "a.dng", "sub/a.dng")] == [True, True, False]
    result = read(db, data, photos)
    after = photo(db, "é/a.jpg")
    assert result["new"] == 0 and (after["id"], after["sha"]) == (row["id"], row["sha"])
    assert (after["mtime"], after["size"]) == (os.stat(photos / "a.jpg").st_mtime, os.stat(photos / "a.jpg").st_size)
    client.post("/choose-place", data={"keys": f"p{row['id']}", "forget": "1"})
    assert {path: path.read_bytes() for path in before} == before
    assert near((photo(db, "é/a.jpg")["lat"], photo(db, "é/a.jpg")["lng"]), ANTWERP)  # of the camera again
    # Not there now, for example an unplugged disk: then you hear it.
    (photos / "a.jpg").unlink()
    messages = client.post("/choose-place", data={"keys": f"p{row['id']}", **HIDE}).json["messages"]
    assert messages[1][0] == "error" and "a.jpg: file not found" in messages[1][1]
