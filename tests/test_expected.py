"""Place and season in the suggestions, with a made-up model. How much the real one helps is in README.md."""
import json
from pathlib import Path

import pytest
from helpers import load, photo, read, save, scene
from test_recognise import look_at, model  # noqa: F401

from picabird import expected, language, match, recognise, spot

SUMMER = "2025-07-01T09:00:00"  # a day without sightings


@pytest.fixture
def here(monkeypatch):
    """`here[name]` is how much you can expect that bird; `here.asked` is where and when the app asked for it."""
    class Scores(dict):
        asked = None
    scores = Scores()

    def answer(place, day):
        scores.asked = place, day
        return scores
    monkeypatch.setattr(expected, "available", lambda: True)
    monkeypatch.setattr(expected, "scores", answer)
    return scores


def test_a_bird_that_is_seldom_here_goes_down(env, model, here):
    model(buizerd=0.55, merel=0.45)
    here["Buteo buteo"] = 0.01
    first, second = look_at(env, SUMMER)[:2]
    assert (first.name, second.name) == ("Merel", "Buizerd")
    assert "seldom here at this time of year" in second.reason and "seldom" not in first.reason
    assert here.asked == ((51, 4), "2025-07-01")


def test_a_rare_bird_that_is_recognised_well_stays_first(env, model, here):
    model(buizerd=0.99, merel=0.01)
    here["Buteo buteo"] = 0
    top = look_at(env, SUMMER)[0]
    assert (top.name, top.strength) == ("Buizerd", "possible")  # first, but not one to approve without looking


def test_a_bird_you_entered_that_day_is_not_lowered(env, model, here):
    model(merel=0.5, buizerd=0.5)
    here["Turdus merula"] = 0
    top = look_at(env)[0]
    assert top.name == "Merel" and "seldom" not in top.reason


def test_the_new_species_is_one_you_can_expect(env, model, here):
    model(kauw=0.5, roodborst=0.45)
    here["Corvus monedula"] = 0
    assert [s.name for s in look_at(env, SUMMER) if s.species_id is None] == ["Roodborst"]


def test_switched_off_it_does_not_count(env, model, here):
    model(buizerd=0.55, merel=0.45)
    here["Buteo buteo"] = 0
    look_at(env, SUMMER)
    client, db, *_ = env
    client.post("/settings", json={"weights": {"place": 0}})
    top = match.suggest(db, [photo(db, "a.jpg")])[0]
    assert top.name == "Buizerd" and "seldom" not in top.reason


def test_in_dutch(env, model, here):
    model(buizerd=0.9)
    here["Buteo buteo"] = 0
    env[0].post("/settings/language", data={"language": "nl"})
    try:
        assert "hier zelden in deze tijd van het jaar" in look_at(env, SUMMER)[0].reason
    finally:
        language.current = language.ENGLISH


def test_where_a_photo_was_taken(env):
    client, db, photos, data = env

    def place(day, **where):
        return expected.place_of(db, [{"day": day, "lat": None, "lng": None, **where}])
    assert place("2025-03-02") is None  # nothing to go by
    load(client)
    # A holiday in Spain: only for the photos of those days.
    db.execute("INSERT INTO sightings (species_id, day, lat, lng) SELECT id, '2025-08-10', 37, -6 FROM species LIMIT 1")
    assert place("2025-08-12") == (37, -6)
    assert place("2025-08-20") == place(None) == (51, 4)
    assert place("2025-08-10", lat=60.0, lng=5.0) == (60, 5)


def test_weeks():
    assert [expected.week(day) for day in ("2025-01-01", "2025-01-31", "2025-02-08", "2025-12-31")] == [1, 4, 6, 48]


def test_every_species_has_a_place_in_the_model():
    folder = Path(__file__).parent.parent / "tools" / "model"
    names = {name for _, name in json.loads((folder / "species.json").read_text("utf-8")) if name}
    places = json.loads((folder / "expected.json").read_text("utf-8"))
    assert places.keys() == names and len(set(places.values())) > 690


@pytest.mark.skipif(not (spot.libraries() and expected.MODEL.is_file()), reason="without the model, see tools/get_model.py")
def test_the_real_model_knows_the_seasons():
    ghent = 51.05, 3.72
    winter, summer, always = (expected.scores(ghent, day) for day in ("2025-01-10", "2025-06-10", None))
    assert winter["Hirundo rustica"] < expected.SELDOM < 0.5 < summer["Hirundo rustica"] <= always["Hirundo rustica"]
    assert winter["Turdus merula"] > 0.5 and always["Passer italiae"] < expected.SELDOM
