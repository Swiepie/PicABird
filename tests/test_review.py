"""Faster reviewing: undo, keys, sure suggestions, the best photo and several photos at once."""
import io

from helpers import load, photo, read, save, scene
from PIL import ImageFilter
from test_recognise import look_at, model  # noqa: F401

from picabird import history, keys, match
from picabird.names import dutch

JSON = {"Accept": "application/json"}


def burst(env, count=3, when="2025-03-02T09:16"):
    client, db, photos, data = env
    load(client)
    for i in range(count):
        save(scene(i), photos / f"{i}.jpg", f"{when}:0{i}")
    read(db, data, photos)
    return [photo(db, f"{i}.jpg")["id"] for i in range(count)]


def row(db, photo_id):
    return db.execute("SELECT * FROM photos WHERE id = ?", [photo_id]).fetchone()


def test_choice_without_reload_and_undo(env):
    client, db, photos, _ = env
    ids = burst(env)
    answer = client.post("/review", data={"photo": ids[:2], "all": ids, "species": "Merel"}, headers=JSON).json
    assert answer["done"] and answer["waiting"] == 1 and answer["messages"] == [["undo", "2 photos added to Merel."]]
    assert f'name="all" value="{ids[2]}"' in answer["html"] and f'name="all" value="{ids[0]}"' not in answer["html"]
    assert "birds" in row(db, ids[0])["path"].lower()
    back = client.post("/undo", headers=JSON).json
    assert back["done"] and back["url"] == f"/review?photo={ids[0]}"
    assert row(db, ids[0])["status"] == "new" and row(db, ids[0])["species_id"] is None
    assert (photos / "0.jpg").exists()          # the file is back too
    assert not client.post("/undo", headers=JSON).json["done"]


def test_size_slider_only_with_photos(env):
    client, *_ = env
    burst(env)
    assert 'id="per-row"' in client.get("/review").text
    ids = [photo["id"] for photo in env[1].execute("SELECT id FROM photos")]
    client.post("/review", data={"photo": ids, "all": ids, "species": "Merel"})
    assert 'id="per-row"' not in client.get("/review").text


def test_wrong_choice_changes_nothing(env):
    client, db, *_ = env
    ids = burst(env)
    answer = client.post("/review", data={"photo": ids, "all": ids, "species": "Does not exist"}, headers=JSON).json
    assert not answer["done"] and answer["messages"][0][0] == "unknown"
    assert not client.post("/review", data={"all": ids, "skip": ""}, headers=JSON).json["done"]
    assert history.undo(db) is None


def test_a_bird_that_is_not_in_the_list_yet(env):
    client, db, *_ = env
    ids = burst(env)
    choice = {"photo": ids, "all": ids, "species": "Kanoet"}
    assert client.post("/review", data=choice, headers=JSON).json["messages"][0][1][1] == "Kanoet"
    assert client.post("/review", data={**choice, "add_species": "1"}, headers=JSON).json["done"]
    added = db.execute("SELECT * FROM species WHERE name = 'Kanoet'").fetchone()
    assert added["key"] == "Calidris canutus" and row(db, ids[0])["species_id"] == added["id"]
    assert client.post("/undo", headers=JSON).json["photos"] == ids
    assert not db.execute("SELECT 1 FROM species WHERE name = 'Kanoet'").fetchone()
    # On a page that loads again, the notice has the button.
    page = client.post(f"/photo/{ids[0]}", data={"species": "Wit<vogel"}, follow_redirects=True).text
    assert 'data-new-species="Wit&lt;vogel"' in page


def test_notes_save_without_a_notice(env):
    client, db, *_ = env
    ids = burst(env)
    assert client.post(f"/photo/{ids[0]}", data={"action": "notes", "notes": " sings "}).status_code == 204
    assert row(db, ids[0])["notes"] == "sings" and 'id="toast"' not in client.get("/").text


def test_undo_restores_each_photo_in_order(env):
    client, db, *_ = env
    a, b, _ = burst(env)
    client.post("/review", data={"photo": a, "species": "Merel"})
    client.post(f"/photo/{a}", data={"action": "good"})
    client.post("/photos/together", data={"photo": [a, b], "species": "Buizerd", "action": "move"})
    buzzard = db.execute("SELECT id FROM species WHERE name = 'Buizerd'").fetchone()[0]
    assert row(db, a)["species_id"] == row(db, b)["species_id"] == buzzard
    client.post("/undo")
    assert row(db, a)["good"] == 1 and row(db, a)["species_id"] not in (None, buzzard)
    assert row(db, b)["status"] == "new"
    client.post("/undo")
    client.post("/undo")
    assert row(db, a)["status"] == "new" and row(db, a)["good"] == 0


def test_undo_removes_the_species_it_added(env, model):  # noqa: F811
    model(roodborst=0.99)
    client, db, *_ = env
    top = look_at(env, "2025-07-01T09:00:00")[0]
    client.post("/review", data={"photo": photo(db, "a.jpg")["id"], "new_species": top.number})
    found = "SELECT COUNT(*) FROM species WHERE name = 'Roodborst'"
    assert db.execute(found).fetchone()[0] == 1
    client.post("/undo")
    assert db.execute(found).fetchone()[0] == 0


def test_sure_ones_together(env, model):  # noqa: F811
    model(merel=0.99)
    client, db, photos, data = env
    look_at(env)
    first = photo(db, "a.jpg")["id"]
    blackbird = db.execute("SELECT id FROM species WHERE name = 'Merel'").fetchone()[0]
    value = f"{blackbird}:{first}"
    assert value in client.get("/review/sure").text
    client.post("/review/sure", data={"all": value})                    # unticked
    assert row(db, first)["status"] == "new" and value not in client.get("/review/sure").text
    assert f'value="{first}"' in client.get("/review").text
    db.execute("UPDATE photos SET doubt = 0")
    db.commit()
    assert "1 photo approved" in client.post("/review/sure", data={"all": value, "ok": value},
                                               follow_redirects=True).text
    assert row(db, first)["species_id"] == blackbird
    client.post("/undo")
    assert row(db, first)["status"] == "new"


def test_sharpest_of_the_series_is_proposed(env):
    client, db, photos, data = env
    load(client)
    for i, blur in enumerate((12, 0, 6)):
        save(scene(1).filter(ImageFilter.GaussianBlur(blur)), photos / f"{i}.jpg", f"2025-03-02T09:16:0{i}")
    save(scene(2), photos / "later.jpg", "2025-03-02T15:00:00")
    read(db, data, photos)
    ids = [photo(db, f"{i}.jpg")["id"] for i in range(3)]
    text = client.get(f"/photo/{ids[0]}/series").text
    assert text.count("Choose as best") == 3
    assert text.index(f"/photo/{ids[1]}\"") < text.index("Sharpest") < text.index(f"/photo/{ids[2]}\"")
    client.post(f"/photo/{ids[1]}/series")
    client.post("/review", data={"photo": ids, "species": "Merel"})
    assert [row(db, i)["good"] for i in ids] == [0, 1, 0]


def test_bulk_actions(env):
    client, db, *_ = env
    ids = burst(env)
    client.post("/review", data={"photo": ids, "species": "Merel"})
    client.post("/photos/together", data={"photo": ids[:2], "action": "good"})
    assert [row(db, i)["good"] for i in ids] == [1, 1, 0]
    client.post("/photos/together", data={"photo": ids, "action": "reset"})
    assert {row(db, i)["status"] for i in ids} == {"new"}
    assert "at least one photo" in client.post("/photos/together", data={"action": "good"}, follow_redirects=True).text


def test_several_photos_of_one_bird(env):
    client, db, *_ = env
    load(client)
    ids = []
    for seed, when in ((1, "2025-03-02T09:16:00"), (2, "2025-05-01T10:00:00")):
        file = io.BytesIO()
        save(scene(seed), file, when)
        file.seek(0)
        ids.append(client.post("/add", data={"photo": (file, f"{seed}.jpg"), "together": "1"}).json["id"])
    page = client.get(f"/add/together?photo={ids[0]}&photo={ids[1]}").text
    assert page.count('class="group"') == 1 and "Merel" in page and "Buizerd" in page   # each its own day
    answer = client.post("/review", data={"photo": ids, "all": ids, "uploaded": "1", "good": "on",
                                            "species": "Merel"}, headers=JSON).json
    assert [kind for kind, _ in answer["messages"]] == ["undo", "link"]  # you stay in Add
    assert answer["messages"][1][1][1].startswith("/species/") and {row(db, i)["good"] for i in ids} == {1}


def test_page_with_the_wanted_photo(env):
    client, db, photos, data = env
    load(client)
    for i in range(12):
        save(scene(i), photos / f"{i}.jpg", f"2025-03-{i + 1:02}T09:00:00")
    read(db, data, photos)
    oldest = photo(db, "/0.jpg")["id"]
    assert f'name="all" value="{oldest}"' in client.get(f"/review?photo={oldest}").text


def test_after_choosing_a_bird_for_one_photo_you_stay_in_review(env):
    client, db, photos, data = env
    load(client)
    for i in range(12):
        for second in (0, 1, 2):
            save(scene(i * 3 + second), photos / f"{i}-{second}.jpg", f"2025-03-{i + 1:02}T09:00:0{second}")
    read(db, data, photos)
    ids = [photo(db, f"/0-{second}.jpg")["id"] for second in (0, 1, 2)]     # the oldest, so on page 2
    before = photo(db, "/1-2.jpg")["id"]

    def choose(photo_id, **more):
        return client.post(f"/photo/{photo_id}", data={"species": "Merel", **more}).location
    assert choose(before) == f"/photo/{before}"                             # not from Review
    assert choose(before, review="sure") == "/review/sure"
    assert choose(ids[2], review=ids[2]) == f"/review?photo={ids[2]}"
    page = client.get(f"/review?photo={ids[2]}").text
    assert f'data-wanted="{ids[1]}"' in page and "2 of 2" in page           # the rest of the series
    choose(ids[0]), choose(ids[1])
    left = photo(db, "/1-0.jpg")["id"]
    assert f'data-wanted="{left}"' in client.get(f"/review?photo={ids[1]}").text  # it was the last one
    middle = [photo(db, f"/5-{second}.jpg")["id"] for second in (0, 1, 2)]
    client.post("/review", data={"photo": middle, "species": "Merel"})
    after = photo(db, "/4-0.jpg")["id"]
    assert f'data-wanted="{after}"' in client.get(f"/review?photo={middle[1]}").text
    assert client.post(f"/photo/{after}", data={"species": "?", "review": after}).location == f"/photo/{after}"
    assert "data-wanted" not in client.get("/review?photo=99999").text


def test_keys_can_be_changed_but_not_doubled(env):
    client, db, *_ = env
    assert client.post("/settings/keys", json={"skip": "x"}).json["keys"]["skip"] == "x"
    assert keys.load(db)["skip"] == "x" and keys.load(db)["undo"] == "Mod+z"
    assert keys.load(db)["back"] == "Escape"
    assert client.post("/settings/keys", json={"back": "q"}).json["keys"]["back"] == "q"
    for wrong in ({"skip": "1"}, {"skip": ""}, {"skip": 3}, []):
        assert client.post("/settings/keys", json=wrong).json["keys"] == keys.defaults()


def test_dutch_names_follow_other_genus():
    assert dutch("Coloeus monedula") == "Kauw" and dutch("Astur gentilis") == "Havik"
    assert dutch("Does not exist") is None


def test_whole_series_stays_with_one_species(env):
    client, db, *_ = env
    ids = burst(env)
    client.post("/review", data={"photo": ids[:2], "species": "Merel"})
    assert [p["id"] for p in match.whole_series(db, row(db, ids[0]))] == ids[:2]
    assert match.series(db, row(db, ids[2])) == []


def test_removed_species_does_not_hand_its_photo_to_the_next(env):
    """A new species can get the number of a deleted one."""
    client, db, photos, data = env
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00")
    read(db, data, photos)
    for name in ("Merel", "Koolmees"):
        client.post("/species", data={"name": name})
    client.post("/photo/1", data={"species": "Koolmees"})
    client.post("/photo/1", data={"species": "Merel"})
    client.post("/species/2/delete")
    client.post("/species", data={"name": "Pimpelmees"})
    client.post("/undo")
    assert db.execute("SELECT species_id, status FROM photos").fetchone()[:] == (None, "new")


def test_choosing_within_a_burst(env):
    client, db, *_ = env
    ids = burst(env)
    page = client.get("/review").text
    assert "3 of 3 selected" in page and page.count('class="select"') == 3
    answer = client.post("/review", data={"photo": ids[:2], "all": ids, "species": "Merel"}, headers=JSON).json
    assert "selected" not in answer["html"]  # one photo left: then there is nothing to choose
    assert keys.clean({"other": "n"})["all"] == "Shift+n"
