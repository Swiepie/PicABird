"""Possible mistakes: photos where recognition clearly sees another bird than the one you chose."""
import io

import numpy as np
from test_recognise import LABELS, model  # noqa: F401
from test_review import JSON, burst, row

from picabird import mistakes, recognise
from picabird.app import create_app
from picabird.db import connect


def chosen(env, model, bird="Merel", **seen):  # noqa: F811
    """Three photos of one series that recognition looked at, all with the same bird."""
    client, db, *_ = env
    model(**seen)
    ids = burst(env)
    recognise.run(db, lambda *_: None)
    client.post("/review", data={"photo": ids, "species": bird}, follow_redirects=True)
    return ids


def number(db, name):
    return db.execute("SELECT id FROM species WHERE name = ?", [name]).fetchone()[0]


def test_only_a_clear_other_bird_is_a_mistake(env, model):  # noqa: F811
    client, db, *_ = env
    ids = chosen(env, model, merel=0.001, taling=0.99)
    (group,) = mistakes.find(db)
    assert [p["id"] for p in group.photos] == ids and group.off == ()
    assert [s.name for s in group.suggestions] == ["Wintertaling", "Merel"]
    page = client.get("/review/mistakes").text
    assert "your choice" in page and page.count('class="pick"') == 3 and "not looked at" not in page
    for seen in ({"merel": 0.99}, {"merel": 0.1, "taling": 0.9}, {"taling": 0.5, "buizerd": 0.5}):
        model(**seen)
        db.execute("UPDATE photos SET embedding = ?", [recognise.embed(None)[0]])
        assert not mistakes.find(db)
    db.commit()
    assert "No possible mistakes" in client.get("/review/mistakes").text


def test_a_bird_the_model_does_not_know_is_no_mistake(env, model):  # noqa: F811
    client, db, *_ = env
    chosen(env, model, taling=0.99)
    db.execute("UPDATE species SET key = 'Turdus merula x philomelos' WHERE name = 'Merel'")
    assert not mistakes.find(db)


def test_corrected_and_undone(env, model):  # noqa: F811
    client, db, *_ = env
    ids = chosen(env, model, taling=0.99)
    seen = LABELS.index(("Green-winged Teal", "Anas crecca"))
    form = {"photo": ids[:2], "all": ids, "seen": seen, "species_id": number(db, "Wintertaling")}
    answer = client.post("/review/mistakes", data=form, headers=JSON).json
    assert answer["done"] and answer["messages"] == [["undo", "2 photos added to Wintertaling."]]
    # What you unticked is still a possible mistake.
    assert f'name="all" value="{ids[2]}"' in answer["html"] and f'name="all" value="{ids[0]}"' not in answer["html"]
    assert "Wintertaling" in row(db, ids[0])["path"] and [g.photos[0]["id"] for g in mistakes.find(db)] == [ids[2]]
    client.post("/undo")
    assert "Merel" in row(db, ids[0])["path"] and len(mistakes.find(db)[0].photos) == 3


def test_right_after_all_does_not_come_back(env, model):  # noqa: F811
    client, db, *_ = env
    ids = chosen(env, model, taling=0.99)
    db.execute("UPDATE photos SET status = 'auto', sighting_id = NULL")
    db.commit()
    assert "from your online photo" in client.get("/review/mistakes").text
    blackbird = number(db, "Merel")
    page = client.post("/review/mistakes", data={"photo": ids, "species_id": blackbird}, follow_redirects=True).text
    assert "3 photos stay with Merel." in page and not mistakes.find(db)
    assert row(db, ids[0])["status"] == "auto" and row(db, ids[0])["sighting_id"] is None  # nothing else changes
    # That was about this bird: with another one it counts again.
    client.post(f"/photo/{ids[0]}", data={"species_id": number(db, "Buizerd")})
    assert [g.photos[0]["id"] for g in mistakes.find(db)] == [ids[0]]
    client.post("/undo")
    client.post("/undo")
    assert len(mistakes.find(db)[0].photos) == 3


def test_the_whole_series_with_only_the_clear_ones_ticked(env, model):  # noqa: F811
    client, db, *_ = env
    ids = chosen(env, model, taling=0.99)
    model(taling=0.5, merel=0.5)
    db.execute("UPDATE photos SET embedding = ? WHERE id = ?", [recognise.embed(None)[0], ids[1]])
    db.commit()
    (group,) = mistakes.find(db)
    assert len(group.photos) == 3 and group.off == (ids[1],)
    assert client.get("/review/mistakes").text.count(' checked autocomplete="off" aria-label="Photo') == 2


def test_new_species_no_bird_and_nothing_ticked(env, model):  # noqa: F811
    client, db, *_ = env
    ids = chosen(env, model, roodborst=0.99)
    assert 'name="new_species" value="4"' in client.get("/review/mistakes").text
    assert not client.post("/review/mistakes", data={"all": ids}, headers=JSON).json["done"]
    client.post("/review/mistakes", data={"photo": ids[0], "new_species": "4"})
    assert row(db, ids[0])["species_id"] == number(db, "Roodborst")
    assert client.post("/review/mistakes", data={"photo": ids[1], "skip": ""}, headers=JSON).json["done"]
    assert row(db, ids[1])["status"] == "skipped" and [g.photos[0]["id"] for g in mistakes.find(db)] == [ids[2]]


def test_looks_at_photos_that_have_a_bird_only_when_asked(env, model):  # noqa: F811
    client, db, *_ = env
    ids = chosen(env, model, taling=0.99)
    db.execute("UPDATE photos SET embedding = NULL")
    db.commit()
    assert not recognise.pending(db) and recognise.run(db, lambda *_: None) == 0
    assert "has not looked at 3 photos with a bird" in client.get("/review/mistakes").text
    assert recognise.run(db, lambda *_: None, named=True) == 3 and len(mistakes.find(db)[0].photos) == len(ids)


def test_what_you_approved_travels_along(env, model, tmp_path):  # noqa: F811
    client, db, *_ = env
    ids = chosen(env, model, taling=0.99)
    client.post("/review/mistakes", data={"photo": ids, "species_id": number(db, "Merel")})
    raw = client.get("/data/download").data
    create_app(tmp_path / "other").test_client().post("/data/load", data={"zip": (io.BytesIO(raw), "v.zip")})
    there = connect(tmp_path / "other")
    assert {photo["approved"] for photo in there.execute("SELECT approved FROM photos")} == {"Turdus merula"}
    there.close()


def test_each_photo_counts_on_its_own(monkeypatch, model):  # noqa: F811
    looks = [np.log(np.array(row)).astype("float16").tobytes() for row in ([.9, .05, .02, .02, .01], [.1, .6, .1, .1, .1])]
    rows = recognise.each(looks)
    assert rows.argmax(axis=1).tolist() == [0, 1] and np.allclose(rows.mean(axis=0), recognise.probabilities(looks))
