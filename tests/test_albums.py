"""Finishing a trip, and the album it becomes."""
import io
import zipfile

import pytest
from helpers import read, save, save_raw, scene
from test_trip import number, tree, trip, undo  # noqa: F401 (trip is a fixture)

from picabird import trash
from picabird.db import prepare


@pytest.fixture
def album(trip):  # noqa: F811
    """P1 (with its ORF) and P2 kept, P3 rejected, and P4 and P9 not chosen."""
    client, db, root, data = trip
    client.post("/trips/1", data={"photo": [number(db, "P1"), number(db, "P2")], "to": "keep"})
    client.post("/trips/1", data={"photo": number(db, "P3"), "to": "drop"})
    client.post("/trips/1/finish")
    return client, db, root, data


@pytest.fixture
def bin_folder(monkeypatch):
    """Instead of the real bin."""
    gone = []

    def away(path):
        gone.append(path.name)
        path.unlink()
    monkeypatch.setattr(trash, "_to_trash", away)
    return gone


def test_finish_and_reopen(trip):  # noqa: F811
    client, db, root, _ = trip
    assert "No albums yet" in client.get("/albums").text
    page = client.post("/trips/1/finish", follow_redirects=True).text
    assert "Keep at least one photo first." in page and "Texel" not in client.get("/albums").text
    client.post("/trips/1", data={"photo": [number(db, "P1"), number(db, "P2")], "to": "keep"})
    before = tree(root)
    page = client.post("/trips/1/finish", follow_redirects=True).text
    assert "Trip finished. 3 photos you did not choose are not in the album." in page
    assert page.count('class="thumb"') == 2 and "P1.JPG" in page and " · ORF" in page and "P3.JPG" not in page
    assert "Texel" in client.get("/albums").text and "Texel" not in client.get("/trips").text
    assert client.get("/trips/1").location == "/albums/1"
    # Choosing the same folder again takes you to the album.
    client.post("/trips", data={"path": str(root)})
    assert db.execute("SELECT COUNT(*) FROM trips").fetchone()[0] == 1
    assert client.post("/albums/1/reopen").location == "/trips/1"
    assert "Texel" in client.get("/trips").text and client.get("/albums/1").status_code == 404
    assert tree(root) == before


def test_name_and_cover(album):
    client, db, root, _ = album
    assert f"/trips/image/{number(db, 'P1')}" in client.get("/albums").text
    client.post(f"/heart/t{number(db, 'P2')}", data={"on": "1"})
    page = client.get("/albums").text
    assert f"/trips/image/{number(db, 'P2')}" in page and "2 photos, 1/5/2025" in page
    client.post("/albums/1", data={"name": "Weekend <3"})
    assert "Weekend &lt;3" in client.get("/albums/1").text and "Weekend &lt;3" in client.get("/albums").text
    client.post("/albums/1", data={"name": root.name})
    assert db.execute("SELECT name FROM trips").fetchone()[0] == ""


def test_take_out_and_undo(album):
    client, db, root, _ = album
    before = tree(root)
    page = client.post("/albums/1/take-out", data={"trip": number(db, "P1")}, follow_redirects=True).text
    assert "1 photo taken out of the album." in page and page.count('class="thumb"') == 1
    assert {"reject/P1.JPG", "reject/P1.ORF"} <= set(tree(root))
    assert undo(client)["done"] and tree(root) == before
    assert client.get("/albums/1").text.count('class="thumb"') == 2


def test_delete(album, bin_folder):
    client, db, root, data = album
    first, second = number(db, "P1"), number(db, "P2")
    page = client.post("/photos/delete", data={"trip": first}, headers={"Referer": "http://localhost/albums/1"}, follow_redirects=True).text
    assert "1 photo moved to the" in page and "1 RAW file went along." in page and page.count('class="thumb"') == 1
    assert bin_folder == ["P1.JPG", "P1.ORF"] and not (data / f"trips/{first}.jpg").exists()
    # What changed in the meantime stays.
    (root / "keep/P2.JPG").write_bytes(b"edited")
    assert "P2.JPG (changed in the meantime)" in client.post("/photos/delete", data={"trip": second}, follow_redirects=True).text
    assert (root / "keep/P2.JPG").read_bytes() == b"edited"
    # Undo cannot reach the bin, so it says where the photo is.
    before = tree(root)
    answer = undo(client)
    assert not answer["done"] and "yourself" in answer["text"] and tree(root) == before


def test_raw_file_of_two_photos_stays_until_the_last(album, bin_folder):
    client, db, root, _ = album
    save(scene(1, (900, 600)), root / "keep/P1.jpeg", "2025-05-01T10:01:00")
    client.get("/albums/1")
    other = db.execute("SELECT id FROM trip_photos WHERE name = 'P1.jpeg'").fetchone()["id"]
    page = client.post("/photos/delete", data={"trip": number(db, "P1")}, follow_redirects=True).text
    assert "1 RAW file stays where it is" in page and bin_folder == ["P1.JPG"]
    client.get("/albums/1")
    client.post("/photos/delete", data={"trip": other})
    assert bin_folder == ["P1.JPG", "P1.jpeg", "P1.ORF"]


def test_delete_a_photo_that_also_has_a_bird(env, bin_folder):
    """A trip in your photo folder: then the bird database knows it too."""
    client, db, photos, data = env
    save(scene(1), photos / "sub/P1.JPG", "2025-03-02T09:16:00")
    read(db, data, photos)
    client.post("/trips", data={"path": str(photos / "sub")})
    client.get("/trips/1")
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"})
    client.post("/trips/1/finish")
    client.post("/photos/delete", data={"trip": number(db, "P1")})
    assert bin_folder == ["P1.JPG"] and db.execute("SELECT trashed FROM photos").fetchone()[0]
    assert "No photos here." in client.get("/albums/1").text


def test_hearts_details_and_export(album):
    client, db, root, _ = album
    first = number(db, "P1")
    assert client.post(f"/heart/t{first}", data={"on": "1"}).json["on"]
    page = client.get("/hearts").text
    assert f'data-heart="t{first}"' in page and 'href="/albums/1"' in page
    text = client.get(f"/photo/t{first}/details").text
    assert "P1.JPG" in text and "Texel" in text and "900 × 600" in text and "Compare and edit" not in text

    def names(**form):
        return sorted(zipfile.ZipFile(io.BytesIO(client.post("/data/photos", data=form).data)).namelist())
    assert names(what="hearts") == names(trip=first) == ["Texel é/Texel é 2025-05-01.JPG"]
    assert len(names(keys=f"t{first},t{number(db, 'P2')}")) == 2
    # Back in Trips it is not in an album any more, but the heart is kept.
    client.post("/albums/1/reopen")
    assert "No hearts yet" in client.get("/hearts").text
    client.post("/trips/1/finish")
    assert f'data-heart="t{first}"' in client.get("/hearts").text


def test_folder_gone(album):
    """You still see the small photos, and nothing is forgotten."""
    client, db, root, _ = album
    away = root.rename(root.with_name("away"))
    page = client.get("/albums/1").text
    assert "is not available now" in page and page.count('class="thumb"') == 2
    assert "Folder not found" in client.get("/albums").text
    first = number(db, "P1")
    assert client.get(f"/trips/image/{first}").status_code == 200
    assert client.get(f"/photo/t{first}/details").status_code == 200
    assert "not available now" in client.post("/albums/1/take-out", data={"trip": first}, follow_redirects=True).text
    assert "file not found" in client.post("/photos/delete", data={"trip": first}, follow_redirects=True).text
    away.rename(root)
    assert client.get("/albums/1").text.count('class="thumb"') == 2


def test_only_a_raw_file(album):
    client, db, root, _ = album
    save_raw(scene(8), root / "keep/N1.dng", preview=(1200, 800))
    page = client.get("/albums/1").text
    assert "Show DNG in" in page and page.count('class="thumb"') == 3


def test_database_from_before_albums(trip):  # noqa: F811
    client, db, _, data = trip
    db.executescript("ALTER TABLE trips DROP COLUMN finished; ALTER TABLE trips DROP COLUMN name; "
                     "ALTER TABLE trip_photos DROP COLUMN heart; PRAGMA user_version = 12;")
    prepare(data)
    assert client.get("/trips/1").text.count('class="thumb"') == 5 and client.get("/albums").status_code == 200


def test_all_photos_of_a_trip(trip):  # noqa: F811
    """What finish.js needs to ask whether you are done, and the page with every photo."""
    client, db, root, _ = trip
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"})
    client.post("/trips/1", data={"photo": number(db, "P3"), "to": "drop"})
    page = client.get("/trips/1?folder=all").text
    assert page.count('class="thumb"') == 5 and page.count('class="rejected"') == 1 and " · Keep" in page
    assert 'data-left="3" data-kept="1" data-rejected="1"' in page and 'data-all-url="/trips/1?folder=all"' in page
    # Changing your mind works here too.
    client.post("/trips/1", data={"photo": [number(db, "P1"), number(db, "P3")], "to": "keep"})
    assert {"keep/P1.ORF", "keep/P3.ORF"} <= set(tree(root))


def test_remove_raws_and_undo(album):
    client, db, root, _ = album
    before, first = tree(root), number(db, "P1")
    # Under "With RAW" are only the photos that have one, with the ticks of a trip.
    whole, choosing = client.get("/albums/1").text, client.get("/albums/1?folder=raws").text
    assert "With RAW" in whole and "Remove RAW files" not in whole
    assert "Remove RAW files" in choosing and "0 of 1 selected" in choosing
    assert "P1.JPG" in choosing and "P2.JPG" not in choosing
    both = {"trip": [first, number(db, "P2")]}
    page = client.post("/albums/1/remove-raws", data=both, follow_redirects=True).text
    after = tree(root)
    assert "1 RAW file moved to “reject”." in page and page.count('class="thumb"') == 2
    assert after["reject/P1.ORF"] == b"raw 1" and sorted(after.values()) == sorted(before.values())
    assert {name for name in after if name.startswith("keep/")} == {"keep/P1.JPG", "keep/P2.JPG"}
    # The page no longer mentions it, and a second time there is nothing left to do.
    assert " · ORF" not in page and "Show ORF" not in page and "With RAW" not in page
    assert client.get("/albums/1?folder=raws").location == "/albums/1"
    assert "have no separate RAW file" in client.post("/albums/1/remove-raws", data=both, follow_redirects=True).text
    assert "Tick at least one photo." in client.post("/albums/1/remove-raws", follow_redirects=True).text
    assert undo(client)["done"] and tree(root) == before


def test_removed_raw_still_belongs_to_its_photo(album):
    client, db, root, _ = album
    first = number(db, "P1")
    client.post("/albums/1/remove-raws", data={"trip": first})
    removed = tree(root)
    # Out of the album: both keep their name.
    client.post("/albums/1/take-out", data={"trip": first})
    assert {"reject/P1.JPG", "reject/P1.ORF"} <= set(tree(root))
    assert undo(client)["done"] and tree(root) == removed
    # Back to choosing: the RAW file comes along again.
    client.post("/albums/1/reopen")
    client.post("/trips/1", data={"photo": first, "to": "open"})
    assert {"P1.JPG", "P1.ORF"} <= set(tree(root))


def test_remove_raws_leaves_the_rest_alone(album):
    """A photo that is a RAW file itself, and another photo with the same name in reject."""
    client, db, root, _ = album
    save_raw(scene(8), root / "keep/N1.dng", preview=(1200, 800))
    save(scene(9, (900, 600)), root / "reject/P1.JPG", "2025-05-02T10:00:00")
    client.get("/albums/1")
    alone = db.execute("SELECT id FROM trip_photos WHERE name = 'N1.dng'").fetchone()["id"]
    first = db.execute("SELECT id FROM trip_photos WHERE name = 'P1.JPG' AND place = 'keep'").fetchone()["id"]
    rejected = db.execute("SELECT id FROM trip_photos WHERE name = 'P3.JPG'").fetchone()["id"]
    before = tree(root)
    client.post("/albums/1/remove-raws", data={"trip": [alone, first, rejected]})
    after = tree(root)
    assert "keep/N1.dng" in after and after["reject/P1 (2).ORF"] == b"raw 1" and "reject/P3.ORF" in after
    assert undo(client)["done"] and tree(root) == before


def test_remove_raws_without_the_folder(album):
    client, db, root, _ = album
    away = root.rename(root.with_name("away"))
    page = client.post("/albums/1/remove-raws", data={"trip": number(db, "P1")}, follow_redirects=True).text
    assert "not available now" in page and "keep/P1.ORF" in tree(away)


def test_raws_one_by_one(album):
    """With the arrows in the large view: up keeps the RAW file, down removes it."""
    client, db, root, _ = album
    before, first = tree(root), number(db, "P1")
    page = client.get("/albums/1?folder=raws").text
    assert 'data-decide-url="/albums/1/raws" data-decide-raws' in page and "data-one-by-one" in page
    assert "data-decide-url" not in client.get("/albums/1").text

    def choose(to, photo=first):
        return client.post("/albums/1/raws", data={"photo": photo, "to": to}).json
    assert choose("keep") == {"problem": "", "moved": False} and tree(root) == before
    assert choose("drop") == {"problem": "", "moved": True}
    after = tree(root)
    assert "reject/P1.ORF" in after and "keep/P1.JPG" in after
    assert choose("drop") == {"problem": "", "moved": False}
    # Changing your mind, and undoing that and the first choice.
    assert choose("keep")["moved"] and tree(root) == before
    assert client.post("/albums/1/raws/back").json["problem"] == "" and tree(root) == after
    assert client.post("/albums/1/raws/back").json["problem"] == "" and tree(root) == before
    assert "file not found" in choose("keep", number(db, "P2"))["problem"]
    assert client.post("/albums/1/raws", data={"photo": first, "to": "open"}).status_code == 400
