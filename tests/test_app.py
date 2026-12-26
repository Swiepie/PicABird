"""Loading, linking and the pages."""
import io
import re
import ssl
import time
import urllib.error

from helpers import CSV, HEAD, KML, load, photo, read, save, scene
from PIL import Image, ImageFilter

from picabird import jobs, match, online
from picabird.db import set_setting
from picabird.images import distance
from picabird.names import in_dutch


def downloader(data, get):
    return online.Downloader(data, jobs.Job(data), allowed=True, get=get, pause=0)


def finish(loader, db):
    loader.start(db)
    loader.thread.join(30)
    while loader.job.running:
        time.sleep(0.02)


def stay(db):
    """Moving switched off: that has its own tests."""
    set_setting(db, "organise", "0")
    db.commit()


def test_import_groups_subspecies_and_repeats_safely(env):
    client, db, *_ = env
    assert "3 bird sightings and 1 photo link" in load(client).text
    load(client)
    assert [tuple(r) for r in db.execute("SELECT key, name FROM species ORDER BY key")] == [
        ("Anas crecca", "Wintertaling"), ("Buteo buteo", "Buizerd"), ("Turdus merula", "Merel")]
    assert db.execute("SELECT COUNT(*) FROM sightings").fetchone()[0] == 3
    wrong = client.post("/data/export", data={"csv": (io.BytesIO(b"a,b\n1,2"), "x.csv")}, follow_redirects=True)
    assert "does not look like a CSV export" in wrong.text


def test_export_of_observation_org_in_english(env):
    client, db, *_ = env
    text = (CSV.replace("Vogels", "Birds").replace("waarnemingen.be", "observation.org")
            .replace(",soort,", ",species,").replace("ondersoort", "subspecies")
            .replace("Merel", "Common Blackbird").replace("Buizerd", "Common Buzzard")
            + "5,2025-05-01,,Hybrid Goose,Anser anser x Branta canadensis,,hybrid,Birds,1,Veld,51,4,,"
            "https://observation.org/observation/5/\n")
    client.post("/data/export", data={
        "csv": (io.BytesIO(text.encode()), "a.csv"),
        "kml": (io.BytesIO(KML.replace("waarnemingen.be", "observation.org").encode()), "a.kml")})
    names = dict(db.execute("SELECT key, name FROM species").fetchall())
    assert names["Turdus merula"] == "Common Blackbird" and names["Buteo buteo"] == "Common Buzzard" and len(names) == 4
    assert names["Anser anser x Branta canadensis"] == "Hybrid Goose"
    assert not in_dutch(db)
    row = online.pending(db, env[3])[0]
    assert online.image_url(row["link"], row["id"]) == "https://observation.org/media/photo/501.jpg"


def test_english_export_in_a_dutch_list(env):
    client, db, *_ = env
    load(client)
    assert in_dutch(db)
    text = HEAD + ("6,2025-05-01,,Eurasian Jackdaw,Corvus monedula,,species,Birds,1,Veld,51,4,,"
                   "https://observation.org/observation/6/\n")
    client.post("/data/export", data={"csv": (io.BytesIO(text.encode()), "b.csv")})
    assert db.execute("SELECT name FROM species WHERE key = 'Corvus monedula'").fetchone()[0] == "Kauw"


def test_online_photo_names_its_original_and_then_the_burst(env):
    client, db, photos, data = env
    load(client)
    stay(db)
    good, blurry, other = scene(1), scene(1).filter(ImageFilter.GaussianBlur(25)), scene(2)
    save(good, photos / "goed.jpg", "2025-03-02T09:16:00")
    save(blurry, photos / "sub" / "wazig.JPG", "2025-03-02T09:16:05")
    save(other, photos / "eend.jpg", "2025-03-02T11:02:00")
    save(good, photos / "other-day.jpg", "2025-03-03T09:16:00", quality=80)
    assert read(db, data, photos)["new"] == 4

    buffer = io.BytesIO()
    good.resize((900, 600)).save(buffer, "JPEG", quality=60)
    asked = []
    loader = downloader(data, lambda url: asked.append(url) or buffer.getvalue())
    finish(loader, db)
    assert asked == ["https://waarnemingen.be/media/photo/501.jpg"]
    assert "1 online photo found" in loader.job.state["message"]
    assert (data / "online-photos" / "501.jpg").read_bytes() == buffer.getvalue()
    finish(loader, db)
    assert len(asked) == 1  # what we already have, we do not fetch again

    found = photo(db, "goed.jpg")
    assert (found["status"], found["good"], found["online_id"]) == ("auto", 1, 501)
    assert photo(db, "other-day.jpg")["status"] == "new"
    top = match.suggest(db, [photo(db, "wazig.JPG")])[0]
    assert (top.name, top.strength) == ("Merel", "strong")
    assert match.suggest(db, [photo(db, "eend.jpg")])[0].name == "Wintertaling"
    assert match.closest(db, photo(db, "wazig.JPG"), found["species_id"])[0]["photo"]["id"] == found["id"]
    assert "Merel" in client.get(f"/photo/{photo(db, 'wazig.JPG')['id']}").text


def test_sighting_without_time_is_only_a_weak_suggestion(env):
    client, db, photos, data = env
    load(client)
    save(scene(5), photos / "b.jpg", "2025-05-01T10:00:00")
    read(db, data, photos)
    top = match.suggest(db, [photo(db, "b.jpg")])[0]
    assert (top.name, top.strength) == ("Buizerd", "weak")


def test_camera_clock_offset(env):
    client, db, photos, data = env
    load(client)
    save(scene(5), photos / "b.jpg", "2025-03-02T10:15:00")
    read(db, data, photos)
    client.post("/data/clock", data={"offset": "60"})
    top = match.suggest(db, [photo(db, "b.jpg")])[0]
    assert top.name == "Merel" and top.reason.startswith("0 sec")


def test_review_and_species_page(env):
    client, db, photos, data = env
    load(client)
    stay(db)
    for i in range(3):
        save(scene(i), photos / f"{i}.jpg", f"2025-03-02T09:16:0{i}")
    save(scene(9), photos / "no-date.jpg")
    read(db, data, photos)
    page = client.get("/review").text
    assert page.count('class="group"') == 2 and "without a date" in page
    merel = db.execute("SELECT id FROM species WHERE name='Merel'").fetchone()[0]
    ids = [photo(db, f"{i}.jpg")["id"] for i in range(3)]
    client.post("/review", data={"photo": ids[:2], "species": "merel"})
    client.post("/review", data={"photo": ids[2:], "skip": ""})
    assert photo(db, "0.jpg")["species_id"] == merel and photo(db, "0.jpg")["sighting_id"]
    assert photo(db, "2.jpg")["status"] == "skipped"
    assert "not in your database yet" in client.post(
        "/review", data={"photo": ids[:1], "species": "Dodo"}, follow_redirects=True).text
    assert client.get(f"/species/{merel}").text.count("data-large=") == 3  # 2 photos and 1 online
    assert client.get("/skipped").status_code == 200
    client.post(f"/photo/{ids[2]}", data={"action": "reset"})
    assert photo(db, "2.jpg")["status"] == "new"


def test_moved_edited_and_removed_files_keep_their_bird(env):
    client, db, photos, data = env
    load(client)
    stay(db)
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    read(db, data, photos)
    row = photo(db, "a.jpg")
    client.post("/review", data={"photo": row["id"], "species": "Merel"})
    (photos / "a.jpg").rename(photos / "sub" / "b.jpg")
    assert read(db, data, photos)["new"] == 0
    assert photo(db, "b.jpg")["id"] == row["id"]
    save(scene(1), photos / "sub" / "b.jpg", "2025-03-02T09:16:00", quality=50)
    assert read(db, data, photos)["new"] == 0
    (photos / "sub" / "b.jpg").unlink()
    read(db, data, photos)
    gone = db.execute("SELECT * FROM photos").fetchone()
    assert gone["missing"] == 1 and gone["species_id"]
    assert client.get(f"/image/{row['id']}?large=1").status_code == 200


def test_offline_folder_and_broken_file(env):
    _, db, photos, data = env
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    (photos / "kapot.jpg").write_bytes(b"not a photo")
    assert len(read(db, data, photos)["failed"]) == 1
    photos.rename(photos.parent / "weg")
    assert read(db, data, photos)["offline"]
    assert photo(db, "a.jpg")["missing"] == 0


def test_filling_in_by_hand(env):
    client, db, photos, data = env
    client.post("/species", data={"name": "Écharlotte", "key": "Avis ficta"})
    client.post("/species", data={"name": "écharlotte"})
    assert db.execute("SELECT COUNT(*) FROM species").fetchone()[0] == 1
    buffer = io.BytesIO()
    save(scene(3), buffer, "2025-06-01T08:00:00")
    buffer.seek(0)
    page = client.post("/species/1/photos", data={"photos": [(buffer, "eigen.jpg"), (io.BytesIO(b"x"), "fout.jpg")]},
                       follow_redirects=True).text
    assert "1 photo added" in page and "fout.jpg is not a photo that the app can read" in page
    assert len(list((data / "own-photos").iterdir())) == 1
    client.post("/species/1/sightings", data={"day": "2025-06-01", "time": "08:00", "count": "3", "place": "Garden"})
    client.post("/species/1", data={"name": "Écharlotte", "notes": "zingt"})
    page = client.get("/species/1").text
    assert "Garden" in page and "zingt" in page
    # A later export leaves manual entries alone.
    load(client)
    assert "Garden" in client.get("/species/1").text
    client.post("/sighting/1/delete")
    assert "Garden" not in client.get("/species/1").text


def test_rotated_photo_matches_upright(env):
    _, db, photos, data = env
    upright = scene(4)
    save(upright, photos / "a.jpg", "2025-03-02T09:00:00")
    save(upright.transpose(Image.Transpose.ROTATE_90), photos / "b.jpg", "2025-03-02T09:00:00", orientation=6)
    read(db, data, photos)
    a, b = photo(db, "a.jpg"), photo(db, "b.jpg")
    assert distance(a["hash"], b["hash"]) < 15 and (b["width"], b["height"]) == (1800, 1200)


def test_site_refusing_stops_the_download(env):
    client, db, photos, data = env
    load(client)

    def refuse(url):
        raise urllib.error.HTTPError(url, 429, "", {}, None)
    loader = downloader(data, refuse)
    finish(loader, db)
    assert "refuses for now (429)" in loader.problem and online.pending(db, data)


def test_stops_with_the_real_error(env):
    client, db, _, data = env
    kml = KML.replace("</a>]]>", "</a>" + "".join(
        f'<a href="https://waarnemingen.be/photos/{i}/">x</a>' for i in range(502, 508)) + "]]>")
    client.post("/data/export", data={"csv": (io.BytesIO(CSV.encode()), "a.csv"),
                                          "kml": (io.BytesIO(kml.encode()), "a.kml")})

    def fail(url):
        raise urllib.error.URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate"))
    loader = downloader(data, fail)
    finish(loader, db)
    assert "secure connection" in loader.problem and "local issuer" in loader.problem
    loader = downloader(data, lambda url: b"<html>")
    finish(loader, db)
    assert "something other than a photo" in loader.problem


def test_downloads_everything_and_can_be_paused(env):
    client, db, _, data = env
    load(client)
    sighting = db.execute("SELECT id FROM sightings WHERE ext_id = 1").fetchone()[0]
    for number in range(600, 640):
        db.execute("INSERT INTO online_photos (id, sighting_id, link) VALUES (?, ?, ?)",
                   [number, sighting, f"https://waarnemingen.be/photos/{number}/"])
    db.commit()
    buffer = io.BytesIO()
    save(scene(1, (300, 200)), buffer)

    def get(url):
        if "/61" in url:  # ten that no longer exist do not hold up the rest
            raise urllib.error.HTTPError(url, 404, "", {}, None)
        return buffer.getvalue()
    loader = downloader(data, get)
    loader.switch(db, on=False)
    loader.start(db)
    assert not loader.running and len(online.pending(db, data)) == 41
    loader.switch(db, on=True)
    loader.thread.join(30)
    assert len(online.pending(db, data)) == 10 and loader.problem.startswith("10 photos failed.")
    assert client.get("/data/online").json["done"] == 31
    assert client.get("/online/600?large=1").data == buffer.getvalue()
    assert client.get("/online/610?large=1").status_code == 302


def test_scan_in_background(env):
    client, db, photos, _ = env
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    client.post("/data/folder", data={"path": str(photos)})
    client.post("/data/scan")
    for _ in range(50):
        state = client.get("/data/task").json
        if not state["running"]:
            break
        time.sleep(0.1)
    assert state["message"].startswith("1 photo checked, 1 new") and not state["error"]


def test_other_websites_are_refused(env):
    client, *_ = env
    assert client.post("/species", data={"name": "x"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 403


def test_an_hour_off_with_the_right_colours_beats_the_right_time(env):
    client, db, photos, data = env
    load(client)
    # A Merel at 10:10 and a Wintertaling at 11:00; the photo is from 11:05 but looks like the Merel.
    save(scene(1), photos / "merel.jpg", "2025-03-02T10:10:00")
    save(scene(7), photos / "eend.jpg", "2025-03-02T11:00:00")
    save(scene(1).filter(ImageFilter.GaussianBlur(20)), photos / "nieuw.jpg", "2025-03-02T11:05:00")
    read(db, data, photos)
    for name, bird in (("merel.jpg", "Merel"), ("eend.jpg", "Wintertaling")):
        client.post("/review", data={"photo": photo(db, name)["id"], "species": bird})
    client.post("/data/organise", data={"action": "off"})
    new = db.execute("SELECT * FROM photos WHERE status = 'new'").fetchone()
    assert match.suggest(db, [new])[0].name == "Merel"


def test_photo_page_shows_no_other_species(env):
    client, db, photos, data = env
    load(client)
    for i, name in enumerate(("m1", "m2", "eend", "leeg")):
        save(scene(i), photos / f"{name}.jpg", f"2025-03-02T09:16:0{i}")
    read(db, data, photos)
    ids = {name: photo(db, f"{name}.jpg")["id"] for name in ("m1", "m2", "eend", "leeg")}
    client.post("/review", data={"photo": [ids["m1"], ids["m2"]], "species": "Merel"})
    client.post("/review", data={"photo": ids["eend"], "species": "Wintertaling"})
    client.post(f"/photo/{ids['eend']}", data={"action": "good"})
    page = client.get(f"/photo/{ids['m1']}").text
    assert f"/photo/{ids['m2']}" in page
    assert f"/photo/{ids['eend']}" not in page and f"/photo/{ids['leeg']}" not in page


def test_skipped_photo_compares_with_one_species_at_a_time(env):
    client, db, photos, data = env
    load(client)
    for i, name in enumerate(("merel", "eend", "leeg", "leeg2")):
        save(scene(i), photos / f"{name}.jpg", f"2025-03-02T09:16:0{i}")
    read(db, data, photos)
    ids = {name: photo(db, f"{name}.jpg")["id"] for name in ("merel", "eend", "leeg", "leeg2")}
    client.post("/review", data={"photo": ids["merel"], "species": "Merel"})
    client.post("/review", data={"photo": ids["eend"], "species": "Wintertaling"})
    page = client.get(f"/photo/{ids['leeg']}").text                         # from Review: only its own series
    assert f"/photo/{ids['leeg2']}\"" in page and "Compare with</span>" not in page
    assert f"/photo/{ids['merel']}\"" not in page and f"/photo/{ids['eend']}\"" not in page
    client.post("/review", data={"photo": ids["leeg"], "skip": "1"})
    for bird, shown, hidden in (("Merel", "merel", "eend"), ("Wintertaling", "eend", "merel")):
        number = db.execute("SELECT id FROM species WHERE name = ?", [bird]).fetchone()[0]
        page = client.get(f"/photo/{ids['leeg']}?bird={number}").text
        assert f"/photo/{ids[shown]}\"" in page and f"/photo/{ids[hidden]}\"" not in page


def test_another_bird_for_one_photo(env):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    read(db, data, photos)
    number = photo(db, "a.jpg")["id"]
    assert "not in your database" in client.post(f"/photo/{number}/bird", data={"species": "Mrel"}).json["problem"]
    assert photo(db, "a.jpg")["status"] == "new"
    unknown = client.post(f"/photo/{number}/bird", data={"species": "Testbird"}).json
    assert unknown["unknown"] == "Testbird"
    added = client.post(f"/photo/{number}/bird", data={"species": "Testbird", "add_species": "1"}).json
    assert added == {"name": "Testbird"}   # the button in the window adds it
    window = client.get(f"/photo/{number}/bird").json
    assert "Merel" in window["html"] and window["area"] is None and not window["seen"]
    for bird in ("Wintertaling", "Merel"):
        assert client.post(f"/photo/{number}/bird", data={"species": bird}).json == {"name": bird}
    page = client.get("/hearts").text
    assert "Photo added to Merel." in page and "Photo added to Wintertaling." not in page   # one undo, for the last choice
    client.post("/undo")
    assert client.get(f"/photo/{number}").text.count("<h1>Wintertaling") == 1


def test_species_page_says_what_to_filter_and_sort_on(env):
    client, db, photos, data = env
    load(client)
    stay(db)
    for i, taken in enumerate(("2025-03-02T11:02:00", "2025-05-01T10:00:00")):
        save(scene(i), photos / f"{i}.jpg", taken)
    read(db, data, photos)
    poor, good = photo(db, "0.jpg")["id"], photo(db, "1.jpg")["id"]
    client.post("/review", data={"photo": poor, "species": "Wintertaling"})
    client.post("/review", data={"photo": good, "species": "Buizerd"})
    client.post(f"/photo/{good}", data={"action": "good"})
    client.post("/species", data={"name": "Kauw"})

    def cards():
        found = re.findall(r'data-name="(\w+)[^>]*data-seen="(.*?)"[^>]*data-photos="(\d+)"[^>]*data-is="(.*?)"', client.get("/").text)
        return {name: (seen, int(count), set(kinds.split())) for name, seen, count, kinds in found}
    assert cards() == {
        "merel": ("2025-03-02", 1, set()),  # only online, and that counts as good
        "wintertaling": ("2025-03-02", 1, {"no-good"}),
        "buizerd": ("2025-05-01", 1, set()),
        "kauw": ("", 0, {"no-good", "no-photo"}),
    }
    client.post(f"/heart/p{good}", data={"on": "1"})
    client.post("/heart/o501", data={"on": "1"})
    assert {name for name, (*_, kinds) in cards().items() if "heart" in kinds} == {"buizerd", "merel"}


def test_show_photo_in_finder_or_explorer(env, monkeypatch):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "sub" / "a.jpg", "2025-03-02T09:16:00")
    read(db, data, photos)
    shown = []
    monkeypatch.setattr("picabird.desktop.reveal", shown.append)
    number = photo(db, "a.jpg")["id"]
    assert client.post(f"/image/{number}/show").json == {"problem": ""}
    assert shown == [photos / "sub" / "a.jpg"]
    assert "data-show-label=" in client.get("/").get_data(as_text=True)

    # An online photo only once the app has downloaded it.
    assert "only online" in client.post("/online/501/show").json["problem"]
    copy = online.folder(data) / "501.jpg"
    copy.parent.mkdir(parents=True, exist_ok=True)
    save(scene(2), copy)
    assert client.post("/online/501/show").json == {"problem": ""} and shown[1:] == [copy]

    (photos / "sub" / "a.jpg").unlink()
    assert "no longer there" in client.post(f"/image/{number}/show").json["problem"] and len(shown) == 2
    assert client.post("/image/999/show").status_code == client.post("/online/999/show").status_code == 404

    def refuse(path):
        raise OSError("no")
    monkeypatch.setattr("picabird.desktop.reveal", refuse)
    assert "did not open" in client.post("/online/501/show").json["problem"]


def test_styles_and_scripts_are_kept(env):
    client, *_ = env
    page = client.get("/").get_data(as_text=True)
    address = re.search(r'/static/app\.js\?v=[^"]+', page)[0]
    kept = client.get(address)
    assert kept.status_code == 200 and "max-age=31536000" in kept.headers["Cache-Control"]
    assert "no-cache" not in kept.headers["Cache-Control"]
    # Without a version in the address, the window has to keep asking.
    assert "max-age" not in client.get("/static/app.js").headers["Cache-Control"]


def test_new_version_of_a_script_is_seen(env, tmp_path):
    client, *_ = env
    folder = tmp_path / "static"
    folder.mkdir()
    client.application.static_folder = str(folder)
    addresses = []
    for text in ("one", "three"):
        (folder / "app.js").write_text(text)
        addresses.append(re.search(r'/static/app\.js\?v=[^"]+', client.get("/").get_data(as_text=True))[0])
    assert addresses[0] != addresses[1]
