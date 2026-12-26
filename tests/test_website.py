"""The pages from the Observation visualiser: do they get the right data?"""
import json

from helpers import load, photo, read, save, scene


def test_data_for_the_pages(env):
    client, db, photos, data = env
    load(client)
    db.execute("INSERT INTO species (key, name, source) VALUES ('Anser anser x Branta canadensis', 'Hybride', 'hand')")
    db.execute("INSERT INTO sightings (species_id, day, place) "
               "VALUES (last_insert_rowid(), '2025-06-01', 'Bos - Noord')")
    db.execute("INSERT INTO sightings (species_id, day) SELECT id, '2025-06-02' FROM species WHERE name = 'Merel'")
    db.commit()
    content = client.get("/website/data").json
    assert {s["id"]: s["hybrid"] for s in content["species"]} == {
        "Turdus merula": False, "Anas crecca": False, "Buteo buteo": False, "Anser anser x Branta canadensis": True}
    assert {"id": "Bos - Noord", "area": "Bos", "subarea": "Noord"} in content["locations"]
    assert "No location" in [place["id"] for place in content["locations"]]
    ids = [s["id"] for s in content["sightings"]]
    assert len(set(ids)) == 5 and sum(number < 0 for number in ids) == 2
    [online] = content["photos"]
    assert online["page"] == "https://waarnemingen.be/photos/501/" and online["sightingId"] == 1

    # With a photo on the computer it is added, replacing the same online photo.
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    read(db, data, photos)
    number = photo(db, "a.jpg")["id"]
    client.post("/review", data={"photo": number, "species": "Merel"})
    assert len(client.get("/website/data").json["photos"]) == 2
    db.execute("UPDATE photos SET online_id = 501")
    db.commit()
    [own] = client.get("/website/data").json["photos"]
    assert own["page"] == f"/photo/{number}" and own["id"] == 501


def test_every_page_opens(env):
    client, db, *_ = env
    load(client)
    for page in ("/map", "/species/table", "/locations", "/location?g=Bos", "/photos", "/overview"):
        assert 'data-url="/website/data' in client.get(page).text
    merel = db.execute("SELECT id FROM species WHERE name='Merel'").fetchone()[0]
    assert client.get("/species/find?s=Turdus+merula").location == f"/species/{merel}"
    page = client.get(f"/species/{merel}").text
    assert "1</strong> sighting, on 2/3/2025, in" in page and "/location?g=Testbos" in page


def test_photo_without_a_sighting_is_only_on_the_photos_page(env):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    save(scene(2), photos / "b.jpg")
    read(db, data, photos)
    client.post("/species", data={"name": "Koolmees"})
    for name, bird in (("a.jpg", "Buizerd"), ("b.jpg", "Koolmees")):       # not seen that day, and never seen
        client.post("/review", data={"photo": photo(db, name)["id"], "species": bird})
    usual, content = client.get("/website/data").json, client.get("/website/data?loose=1").json
    assert len(usual["photos"]) == 1 and len(content["photos"]) == 3
    assert len(content["species"]) == len(usual["species"]) + 1 and content["locations"] == usual["locations"]
    extra = content["sightings"][len(usual["sightings"]):]
    assert [(s["date"], s["time"], s["locationId"]) for s in extra] == [("", "", ""), ("2025-03-02", "09:16", "")]
    assert {s["id"] for s in extra} < {p["sightingId"] for p in content["photos"]}
    assert "loose=1" in client.get("/photos").text and "loose=1" not in client.get("/overview").text


def test_a_page_comes_with_its_data(env):
    """No second look at the page while the data is on the way, unless that takes long."""
    client, db, photos, _ = env
    load(client)

    def inside():
        page = client.get("/overview").text
        return json.loads(page.partition('id="data">')[2].partition("</script>")[0])
    usual = client.get("/website/data").json  # the first time the app does not know yet how long it takes
    assert inside() == usual
    db.execute("UPDATE species SET name = '</script><b>' WHERE key = 'Turdus merula'")
    db.commit()
    assert "</script><b>" in [species["name"] for species in inside()["species"]]

    kept = client.application.config["DATASET"]
    db.execute("UPDATE species SET name = 'Merel' WHERE key = 'Turdus merula'")
    db.commit()
    kept.took = {question: 5 for question in kept.took}
    page = client.get("/overview").text
    assert 'id="data"' not in page and 'class="skeleton"' in page
    client.get("/website/data")
    assert "Merel" in [species["name"] for species in inside()["species"]]
