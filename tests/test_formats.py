"""Other kinds of photo files: HEIC of a phone, RAW files of a camera, and the rest."""
import io
import shutil
import zipfile
from pathlib import Path

import pytest
from helpers import load, photo, read, save, save_raw, scene
from PIL import Image

from picabird import export_photos, formats, images, recognise, transfer
from picabird.db import connect, prepare

PHONE = Path(__file__).parent / "phone.heic"  # scene(11), held upright


def files(root):
    return sorted(str(path.relative_to(root)).replace("\\", "/") for path in root.rglob("*") if path.is_file())


def like(source, image, need=None):
    return images.distance(images.fingerprint(images.to_srgb(formats.read(source, need).image)), images.fingerprint(image))


def test_heic_of_a_phone():
    seen = formats.read(PHONE)
    assert (seen.size, seen.taken) == ((600, 900), "2025-03-02T09:16:30")
    assert like(PHONE, scene(11, (900, 600)).rotate(-90, expand=True)) < 10


@pytest.mark.parametrize("orientation, turn", [(1, 0), (6, -90), (8, 90), (3, 180)])
@pytest.mark.parametrize("preview", [None, (1200, 800), (300, 200)])
def test_raw_with_and_without_a_photo_inside(tmp_path, orientation, turn, preview):
    path = tmp_path / "é.dng"
    save_raw(scene(3), path, orientation=orientation, preview=preview)
    upright = scene(3).rotate(turn, expand=True)
    seen = formats.read(path)
    assert (seen.size, seen.taken) == (upright.size, "2025-03-02T09:16:00")
    assert max(seen.image.size) >= 900  # large enough to look at, so not the small photo inside
    assert like(path, upright) < 50 and like(path, upright, 1280) < 50


@pytest.mark.parametrize("name, mode", [("a.png", "RGBA"), ("a.png", "P"), ("a.png", "L"), ("a.png", "I;16"), ("a.tif", "RGB"),
                                        ("a.tiff", "CMYK"), ("a.webp", "RGB"), ("a.avif", "RGB")])
def test_other_kinds(tmp_path, name, mode):
    if not name.endswith(formats.READABLE):
        pytest.skip("not on this computer")
    path, image = tmp_path / name, scene(4)
    if mode == "I;16":
        grey = image.convert("L")
        Image.frombytes("I;16", image.size, b"".join(bytes((0, value)) for value in grey.tobytes())).save(path)
    else:
        image.convert(mode).save(path)
    assert like(path, image) < 25
    info = images.analyse(path, tmp_path / "small.jpg")
    assert (info["width"], info["height"]) == (1800, 1200)
    content, mimetype = images.for_screen(path)
    assert Image.open(content).size == (1800, 1200) and mimetype == f"image/{name[2:] if name[2:] in ('png', 'webp') else 'jpeg'}"


def test_unreadable_files_are_an_oserror(tmp_path):
    for name in ("a.heic", "a.orf", "a.tif", "a.jpg", "a.cr3"):
        (tmp_path / name).write_bytes(b"II*\0 not a photo")
        with pytest.raises(OSError):
            formats.read(tmp_path / name)


def test_tiff_on_its_side(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6
    scene(4).save(tmp_path / "a.tif", exif=exif)
    assert formats.read(tmp_path / "a.tif").size == (1200, 1800)
    assert like(tmp_path / "a.tif", scene(4).rotate(-90, expand=True)) < 10


def test_from_scan_to_export(env, tmp_path):
    client, db, photos, data = env
    load(client)
    shutil.copy(PHONE, photos / "IMG_1.HEIC")
    save_raw(scene(3), photos / "P1.DNG")
    scene(4).save(photos / "Screenshot.png")
    (photos / "Photos Library.photoslibrary").mkdir()
    shutil.copy(PHONE, photos / "Photos Library.photoslibrary" / "x.heic")
    result = read(db, data, photos)
    assert (result["new"], result["failed"]) == (2, [])
    ids = [photo(db, name)["id"] for name in ("IMG_1.HEIC", "P1.DNG")]
    for number in ids:
        for size in ("", "?medium=1", "?large=1"):
            answer = client.get(f"/image/{number}{size}")
            assert answer.mimetype == "image/jpeg" and Image.open(io.BytesIO(answer.data)).format == "JPEG"
    client.post("/photos/together", data={"photo": ids, "species": "Merel"})
    assert files(photos) == ["Photos Library.photoslibrary/x.heic", "Screenshot.png", "birds/Merel 2025-03-02 (2).dng",
                             "birds/Merel 2025-03-02.heic"]
    assert read(db, data, photos)["new"] == 0
    target = tmp_path / "out"
    with zipfile.ZipFile(export_photos.to_zip(export_photos.choose(db, data, "all")[0])) as archive:
        archive.extractall(target)
    assert sorted(path.suffix for path in target.rglob("*.*")) == [".dng", ".heic"]
    assert client.get(f"/photo/{ids[0]}/series").status_code == 200  # measures the sharpness
    client.post("/photos/together", data={"photo": ids, "action": "reset"})
    assert {"IMG_1.HEIC", "P1.DNG"} <= set(files(photos))


def test_raw_file_of_a_photo_is_not_a_second_photo(env):
    client, db, photos, data = env
    load(client)
    save(scene(3), photos / "P1.JPG", "2025-03-02T09:16:00")
    save_raw(scene(3), photos / "P1.dng", preview=(1200, 800))
    (photos / "raw").mkdir()
    save_raw(scene(5), photos / "raw" / "P2.dng", "2025-03-02T10:00:00", preview=(1200, 800))
    save(scene(5), photos / "sub" / "P2.JPG", "2025-03-02T10:00:00")
    save_raw(scene(6), photos / "P3.dng", "2025-03-02T10:00:00")  # another photo at the same moment
    assert read(db, data, photos)["new"] == 3
    assert sorted(Path(row["path"]).name for row in db.execute("SELECT path FROM photos")) == ["P1.JPG", "P2.JPG", "P3.dng"]
    # The JPG goes to "birds", with its RAW file, and one was deleted by an earlier version: still no photos of their own.
    client.post("/photos/together", data={"photo": photo(db, "P1.JPG")["id"], "species": "Merel"})
    db.execute("UPDATE photos SET trashed = path, path = '', missing = 1 WHERE path LIKE '%P2.JPG'")
    db.commit()
    (photos / "sub" / "P2.JPG").unlink()
    assert (photos / "birds" / "Merel 2025-03-02.dng").exists() and read(db, data, photos)["new"] == 0
    # If the photo itself is gone, the RAW file is all there is.
    (photos / "birds" / "Merel 2025-03-02.jpg").unlink()
    read(db, data, photos)
    assert read(db, data, photos)["new"] == 1 and photo(db, "Merel 2025-03-02.dng")


def test_raw_file_with_the_name_of_another_photo_in_birds(env, tmp_path):
    client, db, photos, data = env
    load(client)
    save(scene(3), photos / "P1.JPG", "2025-03-02T09:16:00")
    save_raw(scene(7), photos / "P2.dng", "2025-03-02T11:00:00")
    read(db, data, photos)
    client.post("/photos/together", data={"photo": [row["id"] for row in db.execute("SELECT id FROM photos")], "species": "Merel"})
    assert files(photos) == ["birds/Merel 2025-03-02 (2).dng", "birds/Merel 2025-03-02.jpg"]
    # Before, both could have the same name. That may still be so.
    (photos / "birds" / "Merel 2025-03-02 (2).dng").rename(photos / "birds" / "Merel 2025-03-02.dng")
    read(db, data, photos)
    # On another computer both come back with their bird.
    other = tmp_path / "other"
    prepare(other)
    there = connect(other)
    transfer.load(there, other, transfer.build(db, data))
    assert read(there, other, photos)["failed"] == []
    assert there.execute("SELECT COUNT(*) FROM photos WHERE missing = 0 AND species_id IS NOT NULL").fetchone()[0] == 2
    there.close()


def test_adding_by_hand_and_taking_along(env, tmp_path):
    client, db, photos, data = env
    load(client)
    save_raw(scene(3), tmp_path / "a.dng")
    scene(4).save(tmp_path / "b.png")
    for path, name in ((PHONE, "IMG 1.HEIC"), (tmp_path / "a.dng", "a.DNG"), (tmp_path / "b.png", "b.png")):
        answer = client.post("/add", data={"photo": (io.BytesIO(path.read_bytes()), name)}).json
        assert client.get(answer["url"]).status_code == 200, answer
    assert sorted(path.name for path in (data / "own-photos").iterdir()) == ["IMG_1.heic", "a.dng", "b.png"]
    other = tmp_path / "other"
    prepare(other)
    there = connect(other)
    transfer.load(there, other, transfer.build(db, data))
    assert there.execute("SELECT COUNT(*) FROM photos WHERE missing = 0").fetchone()[0] == 3
    there.close()
    # A PNG in a folder of the app itself is read in, because it can only be there if you added it.
    (photos / "birds").mkdir()
    shutil.copy(tmp_path / "b.png", photos / "birds" / "Merel.png")
    (data / "own-photos" / "b.png").unlink()
    read(db, data, photos)
    assert photo(db, "Merel.png")


@pytest.mark.skipif(not recognise.available(), reason="without the model")
def test_recognition_looks_at_every_kind(tmp_path):
    save_raw(scene(3), tmp_path / "a.dng")
    for path in (PHONE, tmp_path / "a.dng"):
        one = len(recognise.embed_area(path, (0.2, 0.2, 0.3, 0.3)))
        assert len(recognise.embed(path)[0]) in (2 * one, 3 * one)
