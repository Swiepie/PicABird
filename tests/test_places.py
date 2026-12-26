"""The place that a camera or phone stores in a photo, on the map."""
import io
import struct

import pytest
from helpers import load, photo, read, save_raw, scene
from PIL import Image

from picabird import formats, places
from picabird.db import prepare
from picabird.exif import GPS

ANTWERP = (51.2194, 4.4025)


def gps(lat, lng, **more):
    def parts(value):
        value = abs(value)
        return (int(value), round(value % 1 * 60, 6), 0)
    return {1: "S" if lat < 0 else "N", 2: parts(lat), 3: "W" if lng < 0 else "E", 4: parts(lng), **more}


def save(image, path, tags, taken="2025:03:02 09:16:00", kind="JPEG"):
    exif = Image.Exif()
    exif.get_ifd(0x8769)[0x9003] = taken
    exif.get_ifd(GPS).update(tags)
    image.save(path, kind, exif=exif)


def near(found, expected):
    return found is not None and found == pytest.approx(expected, abs=1e-5)


def tiff(tags, base=0, magic=b"II*\0", inside=None):
    """A TIFF with these GPS tags: right at the start, or in a list of their own as in most RAW files."""
    def table(start, rows):
        out, extra, after = struct.pack("<H", len(rows)), b"", start + 2 + 12 * len(rows) + 4
        for tag, value in sorted(rows.items()):
            if isinstance(value, int):
                kind, count, data = 4, 1, struct.pack("<I", value)
            elif isinstance(value, str):
                kind, count, data = 2, len(value) + 1, value.encode() + b"\0"
            else:
                kind, count, data = 5, len(value), b"".join(struct.pack("<II", round(v * 1000), 1000) for v in value)
            if len(data) > 4:
                data, extra = struct.pack("<I", after + len(extra)), extra + data
            out += struct.pack("<HHI", tag, kind, count) + data.ljust(4, b"\0")
        return out + b"\0\0\0\0" + extra
    head = magic + struct.pack("<I", 8)
    if inside:
        return head + table(8, {GPS: 26}) + table(26, tags)
    return head + table(8, tags)


def test_ordinary_photos(tmp_path):
    for number, place in enumerate((ANTWERP, (-33.8568, 151.2153), (40.6892, -74.0445))):
        save(scene(1, (300, 200)), tmp_path / f"{number}.jpg", gps(*place))
        assert near(places.place_of(tmp_path / f"{number}.jpg"), place)
    if ".avif" in formats.PHONE:  # stored like in a HEIC
        exif = Image.Exif()
        exif[0x0110] = "Phone"
        exif.get_ifd(GPS).update(gps(*ANTWERP))
        scene(1, (300, 200)).save(tmp_path / "a.avif", exif=exif)
        assert near(places.place_of(tmp_path / "a.avif"), ANTWERP)


@pytest.mark.parametrize("name, magic", [("a.orf", b"IIRO"), ("a.orf", b"IIRS"), ("a.rw2", b"IIU\0"), ("a.arw", b"II*\0"),
                                         ("a.nef", b"II*\0"), ("a.dng", b"II*\0")])
def test_raw_built_like_a_tiff(tmp_path, name, magic):
    (tmp_path / name).write_bytes(tiff(gps(*ANTWERP), magic=magic, inside=True))
    assert near(places.place_of(tmp_path / name), ANTWERP)


def test_canon_cr3(tmp_path):
    (tmp_path / "a.cr3").write_bytes(b"\0\0\0\x18ftypcrx \0\0\0\1crx isom" + b"\0" * 50 + b"CMT4" + tiff(gps(*ANTWERP)))
    assert near(places.place_of(tmp_path / "a.cr3"), ANTWERP)


def test_no_usable_place(tmp_path):
    for number, tags in enumerate(({}, gps(0, 0), gps(*ANTWERP) | {9: "V"}, gps(*ANTWERP) | {1: ""}, {1: "N"},
                                   gps(*ANTWERP) | {2: (99, 0, 0)})):
        save(scene(1, (300, 200)), tmp_path / f"{number}.jpg", tags)
        assert places.place_of(tmp_path / f"{number}.jpg") is None
    if formats.rawpy:
        save_raw(scene(1, (300, 200)), tmp_path / "a.dng")
    for name in ("b.orf", "b.cr3", "b.raf", "b.jpg", "b.heic"):
        (tmp_path / name).write_bytes(b"II*\0 not a photo")
    for path in tmp_path.iterdir():
        assert places.place_of(path) is None
    assert places.place_of(tmp_path / "not there.jpg") is None


def on_map(client):
    content = client.get("/website/data?places=1").json
    return {s["id"]: s for s in content["sightings"] if s["lat"] is not None and s.get("fromPhoto")}, content


def test_photos_without_a_sighting_are_on_the_map(env):
    client, db, photos, data = env
    load(client)
    client.post("/species", data={"name": "Koolmees"})
    tit = db.execute("SELECT id FROM species WHERE name = 'Koolmees'").fetchone()[0]
    client.post(f"/species/{tit}/sightings", data={"day": "2025-06-01"})
    save(scene(1), photos / "a.jpg", gps(*ANTWERP), "2025:07:01 10:00:00")
    save(scene(2), photos / "b.jpg", gps(51.21941, 4.40251), "2025:07:01 10:00:05")  # from the same series
    save(scene(3), photos / "c.jpg", gps(50.85, 4.35), "2025:06:01 10:00:00")
    save(scene(4), photos / "d.jpg", gps(50.85, 4.35), "2025:03:02 09:16:00")        # fits a sighting with a place
    save(scene(5), photos / "e.jpg", {}, "2025:07:01 10:00:09")
    save(scene(6), photos / "f.jpg", gps(50, 4), "2025:07:01 10:00:09")               # no bird yet
    read(db, data, photos)
    assert places.run(db) == 5 and not places.waiting(db)
    for name, bird in (("a", "Merel"), ("b", "Merel"), ("c", "Koolmees"), ("d", "Merel"), ("e", "Merel")):
        client.post("/review", data={"photo": photo(db, f"{name}.jpg")["id"], "species": bird})
    found, content = on_map(client)
    assert len(found) == 2
    [loose] = [s for s in found.values() if not s["locationId"]]
    [entered] = [s for s in found.values() if s["locationId"]]
    assert (loose["speciesId"], loose["date"], loose["lat"]) == ("Turdus merula", "2025-07-01", 51.2194)
    assert len([p for p in content["photos"] if p["sightingId"] == loose["id"]]) == 2
    assert (entered["date"], entered["lat"], entered["lng"]) == ("2025-06-01", 50.85, 4.35)
    assert next(s for s in content["sightings"] if s["id"] == 1)["lat"] == 51  # that of the sighting stays
    assert "places=1" in client.get("/map").text and "places=1" not in client.get("/overview").text
    assert not any(s.get("fromPhoto") for s in client.get("/website/data?loose=1").json["sightings"])


def test_turning_it_off_forgets_the_places(env, monkeypatch):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", gps(*ANTWERP), "2025:07:01 10:00:00")
    read(db, data, photos)
    places.run(db)
    client.post("/review", data={"photo": photo(db, "a.jpg")["id"], "species": "Merel"})
    assert len(on_map(client)[0]) == 1
    client.post("/settings/photo-places", data={"photo_places": "off"})
    assert not on_map(client)[0]
    assert db.execute("SELECT COUNT(*) FROM photos WHERE lat IS NOT NULL").fetchone()[0] == 0
    assert places.run(db) == 0 and not places.waiting(db)

    started = []
    monkeypatch.setattr(client.application.config["JOB"], "start", lambda title, work: started.append(work))
    client.post("/settings/photo-places", data={"photo_places": "on"})
    [work] = started
    assert work(db, lambda *_: None) == "1 photo with a place found."
    assert len(on_map(client)[0]) == 1


def test_an_added_photo_and_an_older_database(env):
    client, db, _, data = env
    load(client)
    merel = db.execute("SELECT id FROM species WHERE name='Merel'").fetchone()[0]
    buffer = io.BytesIO()
    save(scene(3), buffer, gps(*ANTWERP), "2025:07:01 10:00:00")
    client.post(f"/species/{merel}/photos", data={"photos": [(io.BytesIO(buffer.getvalue()), "x.jpg")]})
    assert len(on_map(client)[0]) == 1
    db.executescript("DROP VIEW kept; DROP VIEW only_online")
    for column in ("lat", "lng", "place_sha"):
        db.execute(f"ALTER TABLE photos DROP COLUMN {column}")
    db.execute("PRAGMA user_version = 10")
    db.commit()
    prepare(data)
    assert places.waiting(db) and places.run(db) == 1
    assert len(on_map(client)[0]) == 1
