"""Recognition without the real model: that is measured with tools/measure.py."""
import numpy as np
import pytest
from helpers import load, photo, read, save, scene

from tools.get_model import compact, lay_out
from picabird import match, recognise

LABELS = [("Common Blackbird", "Turdus merula"), ("Green-winged Teal", "Anas crecca"), ("Common Buzzard", "Buteo buteo"),
          ("Eurasian Jackdaw", "Corvus monedula"), ("European Robin", "Erithacus rubecula")]


@pytest.fixture
def model(monkeypatch):
    """A fake model with five species; `see` determines what it sees in every photo."""
    recognise._index.cache_clear()
    chances = {}
    monkeypatch.setattr(recognise, "available", lambda: True)
    monkeypatch.setattr(recognise, "_species", lambda: LABELS)
    monkeypatch.setattr(recognise, "embed", lambda source: (np.stack([chances["now"]] * 2).astype("float16").tobytes(), ""))

    def see(**wanted):
        values = [wanted.get(name, 0.001) for name in ("merel", "taling", "buizerd", "kauw", "roodborst")]
        chances["now"] = np.log(np.array(values) / sum(values))
    yield see
    recognise._index.cache_clear()


def look_at(env, when="2025-03-02T09:16:00"):
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "a.jpg", when)
    read(db, data, photos)
    assert recognise.run(db, lambda *_: None) == 1
    return match.suggest(db, [photo(db, "a.jpg")])


def test_recognition_and_sighting_together_are_strong(env, model):
    model(merel=0.7, buizerd=0.3)
    top = look_at(env)[0]
    assert (top.name, top.strength) == ("Merel", "strong") and top.reason.startswith("recognised, ")


def test_recognition_beats_a_nearby_sighting(env, model):
    model(taling=0.97, merel=0.01)
    names = [s.name for s in look_at(env)]
    assert names[0] == "Wintertaling" and "Merel" in names


def test_unsure_recognition_follows_the_sighting(env, model):
    model(merel=0.3, buizerd=0.35, roodborst=0.35)
    assert look_at(env)[0].name == "Merel"


def test_weight_of_recognition_and_of_what_was_seen(env, model):
    model(taling=0.6, merel=0.4)
    client, db, *_ = env

    def first(**weights):
        client.post("/settings", json={"weights": weights})
        return match.suggest(db, [photo(db, "a.jpg")])[0].name
    look_at(env)
    assert first(seen=0) == "Wintertaling"      # only what the model sees
    assert first(recognition=0) == "Merel"      # only colour and time
    assert first(seen=300) == "Merel"


def test_new_species_can_be_chosen(env, model):
    model(roodborst=0.99)
    client, db, *_ = env
    top = look_at(env, "2025-07-01T09:00:00")[0]
    assert (top.species_id, top.name, top.strength) == (None, "Roodborst", "strong")
    page = client.get("/review").text
    assert 'name="new_species" value="4"' in page and "not looked at yet" not in page
    client.post("/review", data={"photo": photo(db, "a.jpg")["id"], "new_species": "4"})
    assert db.execute("SELECT s.key FROM photos p JOIN species s ON s.id = p.species_id").fetchone()[0] \
        == "Erithacus rubecula"


def test_other_scientific_names_are_found(model):
    assert recognise.find("Coloeus monedula") == 3
    assert recognise.find("Turdus merula") == 0
    assert recognise.find("Anas crecca x Buteo buteo") != 1
    assert recognise.find("Turdus viscivorus") is None


def test_edited_photo_is_looked_at_again(env, model):
    model(merel=0.9)
    look_at(env)
    _, db, photos, data = env
    save(scene(1), photos / "a.jpg", "2025-03-02T09:16:00", quality=50)
    read(db, data, photos)
    assert len(recognise.pending(db)) == 1


def test_photo_with_a_box_keeps_it(env, model, monkeypatch):
    model(merel=0.9)
    look_at(env)
    _, db, *_ = env
    asked = []
    monkeypatch.setattr(recognise, "embed_area", lambda path, area: asked.append(tuple(area)) or b"broken")
    db.execute("UPDATE photos SET embedding = NULL, area = ?", ['{"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}'])
    assert recognise.run(db, lambda *_: None) == 1 and asked == [(0.1, 0.2, 0.3, 0.4)]


def test_photos_from_before_the_app_found_the_bird(env, model, monkeypatch):
    model(merel=0.9)
    look_at(env)
    client, db, *_ = env
    db.execute("UPDATE photos SET bird = NULL")
    monkeypatch.setattr(recognise.spot, "available", lambda: False)
    assert not recognise.pending(db)
    monkeypatch.setattr(recognise.spot, "available", lambda: True)
    assert len(recognise.pending(db)) == 1 and match.suggest(db, [photo(db, "a.jpg")])[0].name == "Merel"
    assert recognise.run(db, lambda *_: None) == 1 and not recognise.pending(db)


def test_box_drawn_while_the_app_is_looking_stays(env, model, monkeypatch):
    model(merel=0.9)
    look_at(env)
    _, db, *_ = env
    box = '{"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}'

    def embed(path):
        db.execute("UPDATE photos SET embedding = ?, area = ?", [b"box", box])
        return b"whole", ""
    db.execute("UPDATE photos SET embedding = NULL")
    monkeypatch.setattr(recognise, "embed", embed)
    recognise.run(db, lambda *_: None)
    assert (photo(db, "a.jpg")["embedding"], photo(db, "a.jpg")["area"]) == (b"box", box)


def test_looks_closely_at_the_bird(monkeypatch, tmp_path):
    save(scene(1, (3000, 2000)), tmp_path / "a.jpg")
    seen = []
    monkeypatch.setattr(recognise, "_embed", lambda image: seen.append(image.size) or np.zeros(5))
    monkeypatch.setattr(recognise.spot, "find", lambda image: None)
    assert recognise.embed(tmp_path / "a.jpg")[1] == "" and len(seen) == 2
    # A small bird: then from the photo itself, and not from the smaller version.
    monkeypatch.setattr(recognise.spot, "find", lambda image: {"x": 0.9, "y": 0.1, "w": 0.05, "h": 0.05})
    assert '"x": 0.9' in recognise.embed(tmp_path / "a.jpg")[1] and seen[-1] == (240, 240)


def test_unknown_is_no_species_and_doubles_count_together(monkeypatch):
    labels = [("Rock dove", "Columba livia"), ("", ""), ("Feral pigeon", "Columba livia"),
              ("Stock dove", "Columba oenas")]
    monkeypatch.setattr(recognise, "_species", lambda: labels)
    recognise._index.cache_clear()
    chances = recognise.probabilities([np.log(np.array([0.2, 0.4, 0.3, 0.1])).astype("float16").tobytes()])
    assert np.allclose(chances, [0.5, 0, 0, 0.1], atol=0.01) and recognise.find("Columba livia") == 0
    recognise._index.cache_clear()


def test_compact_weights():
    table = np.array([[1, -2], [0.5, 4], [-1, 1]], "float32")
    scale, numbers = compact(table, "scale"), compact(table, "numbers")
    assert numbers.shape == (2, 3) and np.abs(numbers).max() == 127
    assert np.abs(numbers * scale - table.T).max() <= scale.max() / 2 + 1e-6
    assert lay_out([1, 64, 65]) == ([0, 64, 128], 256)


def test_without_a_date_only_the_bird_counts(env, model):
    """Your other photos can have the same colours, but that says nothing about which bird this is."""
    model(merel=0.3, buizerd=0.7)
    client, db, photos, data = env
    load(client)
    save(scene(1), photos / "known.jpg", "2025-03-02T09:16:00")
    save(scene(1), photos / "a.jpg", quality=60)
    read(db, data, photos)
    recognise.run(db, lambda *_: None)
    merel = db.execute("SELECT id FROM species WHERE name = 'Merel'").fetchone()[0]
    db.execute("UPDATE photos SET species_id = ?, status = 'confirmed', good = 1 WHERE path LIKE '%known.jpg'", [merel])
    top = match.suggest(db, [photo(db, "a.jpg")])[0]
    assert top.name == "Buizerd" and top.reason == "recognised"


def three_blackbirds(env):
    """A good photo, one with the same colours, and one with other colours. All on another day, so time does not count."""
    client, db, photos, data = env
    load(client)
    for name, seed, day in (("good", 1, "2025-03-02"), ("colours", 1, "2025-03-03"), ("bird", 2, "2025-03-04")):
        save(scene(seed), photos / f"{name}.jpg", f"{day}T09:16:00", quality=92 if name == "good" else 60)
    read(db, data, photos)
    db.execute("UPDATE photos SET species_id = (SELECT id FROM species WHERE name = 'Merel'), status = 'confirmed', "
               "good = path LIKE '%good.jpg'")

    def closest():
        chosen = photo(db, "good.jpg")
        return [item["photo"]["path"].replace("\\", "/").rpartition("/")[2] for item in match.closest(db, chosen, chosen["species_id"])]
    return db, closest


def views(*rows):
    return np.array(rows, "float16").tobytes()


def test_closest_is_about_the_bird(env, model):
    db, closest = three_blackbirds(env)
    assert closest() == ["colours.jpg", "bird.jpg"]  # not looked at yet: then the colours
    around, male, female = [9, 0, 0, 0, 0], [0, 5, 0, 0, 1], [0, 0, 5, 1, 0]
    for name, seen in (("good", male), ("colours", female), ("bird", male)):
        db.execute("UPDATE photos SET embedding = ? WHERE path LIKE ?", [views(around, seen), f"%{name}.jpg"])
    assert closest() == ["bird.jpg", "colours.jpg"]


def test_closest_without_recognition_on_this_computer(env, model, monkeypatch):
    db, closest = three_blackbirds(env)
    db.execute("UPDATE photos SET embedding = ?", [views([1, 2, 3, 4, 5])])
    monkeypatch.setattr(recognise, "available", lambda: False)
    assert closest() == ["colours.jpg", "bird.jpg"]


def test_not_looked_at_yet_is_neither_better_nor_worse(env, model):
    male, female = views([0, 5, 0, 0, 1]), views([0, 0, 5, 1, 0])
    both = recognise.alike(male, [male, None, female])
    assert both[0] == pytest.approx(1) and both[1] is None and both[2] < 0.3
    assert recognise.alike(None, [male, female]) == [None, None]
    row = {"look": bytes(108)}
    high, middle, low = match._looks({**row, "embedding": male}, [{**row, "embedding": e} for e in (male, None, female)])
    assert high > middle > low


def test_photos_that_have_a_bird_already_are_looked_at_later(env, model, monkeypatch):
    model(merel=0.9)
    db, _ = three_blackbirds(env)
    db.execute("UPDATE photos SET sharp = 5, bird = ''")
    assert not recognise.pending(db)                  # Review does not wait for them
    monkeypatch.setattr(recognise, "CATCH_UP", 0)
    assert recognise.catch_up(db, lambda *_: None) == 0
    monkeypatch.setattr(recognise, "CATCH_UP", 60)
    assert recognise.catch_up(db, lambda *_: None) == 3
    assert recognise.catch_up(db, lambda *_: None) == 0
    assert photo(db, "good.jpg")["sharp"] == 5        # the bird is where it was, so this still holds
