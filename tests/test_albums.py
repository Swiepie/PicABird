"""Finishing a trip, and the album it becomes."""
import io
import zipfile

import pytest
from helpers import load, read, save, save_raw, scene
from test_start import wait
from test_trip import number, tree, trip, undo  # noqa: F401 (trip is a fixture)

from picabird import organise, trash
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


def send(client):
    page = client.post("/albums/1/review", follow_redirects=True).text
    wait(client.application)
    return page


def button(client):
    return client.get("/albums/1").text.split('action="/albums/1/review"')[1].split("</form>")[0]


def test_to_review(album):
    """The photos get a bird, and no file moves."""
    client, db, root, _ = album
    load(client)
    before = tree(root)
    assert " disabled" not in button(client)
    page = send(client)
    assert "2 photos are going to Review." in page and 'data-news-url="/data/news"' in page
    assert client.post("/data/news").json == {"text": "2 photos are now in Review.", "wait": False, "waiting": 2}
    assert " disabled" in button(client)
    assert "went to Review already" in client.post("/albums/1/review", follow_redirects=True).text
    rows = db.execute("SELECT * FROM photos ORDER BY taken").fetchall()
    assert [row["path"] for row in rows] == [str(root / "keep/P1.JPG"), str(root / "keep/P2.JPG")]
    client.post("/review", data={"photo": [row["id"] for row in rows], "species": "Buizerd"})
    assert "Buizerd" in client.get(f"/photo/{rows[0]['id']}").text
    assert db.execute("SELECT COUNT(*) FROM photos WHERE species_id IS NOT NULL").fetchone()[0] == 2
    assert tree(root) == before and client.get("/albums/1").text.count('class="thumb"') == 2


def test_to_review_sends_only_what_is_new(album):
    client, db, root, _ = album
    send(client)
    save(scene(7, (900, 600)), root / "keep/P7.JPG", "2025-05-01T11:00:00")
    assert " disabled" not in button(client)
    assert "1 photo is going to Review." in send(client)
    assert db.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 3


def test_to_review_of_a_photo_you_have_already(album):
    client, db, root, data = album
    copy = root.parent / "photos é" / "copy.jpg"
    copy.write_bytes((root / "keep/P1.JPG").read_bytes())
    load(client)
    read(db, data, copy.parent)
    client.post("/review", data={"photo": 1, "species": "Merel"})
    send(client)
    assert client.post("/data/news").json["text"] == "1 photo is now in Review. 1 photo already has a bird or was skipped."
    assert db.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 2 and " disabled" in button(client)


def test_to_review_without_folder_or_while_busy(album, monkeypatch):
    client, db, root, _ = album
    away = root.rename(root.with_name("away"))
    assert " disabled" in button(client) and "not available now" in send(client)
    away.rename(root)
    job = client.application.config["JOB"]
    monkeypatch.setitem(job.state, "running", True)
    assert "A task is already running." in client.post("/albums/1/review", follow_redirects=True).text and job.news is None
    monkeypatch.setitem(job.state, "running", False)
    assert db.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 0


def test_a_broken_photo_does_not_hold_up_the_rest(album):
    client, _, root, _ = album
    (root / "keep/P0.JPG").write_bytes(b"broken")
    send(client)
    text = client.post("/data/news").json["text"]
    assert text.startswith("2 photos are now in Review. 1 not readable: P0.JPG")


def test_album_in_your_photo_folder_stays_whole(env):
    """Choosing a bird normally moves a photo to "birds". From an album it does not, also not after opening the trip again."""
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "sub/P1.JPG", "2025-03-02T09:16:00")
    save(scene(2), photos / "P2.JPG", "2025-03-02T09:17:00")
    read(db, data, photos)
    client.post("/trips", data={"path": str(photos / "sub")})
    client.get("/trips/1")
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "keep"})
    client.post("/trips/1/finish")
    assert " disabled" in button(client)  # Review has it already
    client.post("/review", data={"photo": [1, 2], "species": "Merel"})
    assert sorted(tree(photos)) == ["birds/Merel 2025-03-02.jpg", "sub/keep/P1.JPG"]
    client.post("/albums/1/reopen")
    assert organise.waiting(db, data) == 0 and organise.tidy(db, data).moved == 0
    # Out of the trip it is an ordinary photo again.
    client.post("/trips/1", data={"photo": number(db, "P1"), "to": "drop"})
    assert organise.tidy(db, data).moved == 1


def test_scanning_follows_photos_from_an_album(album):
    client, db, root, data = album
    send(client)
    photos = root.parent / "photos é"
    kept = db.execute("SELECT id FROM photos ORDER BY taken").fetchall()
    # Taking a photo out of the album keeps it in Review.
    client.post("/albums/1/take-out", data={"trip": number(db, "P1")})
    assert db.execute("SELECT path FROM photos WHERE id = ?", [kept[0]["id"]]).fetchone()[0] == str(root / "reject/P1.JPG")
    save(scene(2, (900, 600)), root / "keep/P2.JPG", "2025-05-01T10:02:00", quality=70)  # edited
    (root / "reject/P1.JPG").unlink()
    read(db, data, photos)
    rows = db.execute("SELECT id, missing, size FROM photos ORDER BY taken").fetchall()
    assert [row["missing"] for row in rows] == [1, 0] and rows[1]["size"] == (root / "keep/P2.JPG").stat().st_size
    assert [row["id"] for row in rows] == [row["id"] for row in kept] and " disabled" in button(client)


def test_database_from_before_to_review(album):
    client, db, _, data = album
    db.execute("ALTER TABLE trip_photos DROP COLUMN photo_id")
    prepare(data)
    send(client)
    assert db.execute("SELECT COUNT(*) FROM trip_photos WHERE photo_id IS NOT NULL").fetchone()[0] == 2
