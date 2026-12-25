"""Your own colours and text size."""
import json
import re
from pathlib import Path

from helpers import load, photo, read, save, scene
from PIL import ImageFilter

from pickabird import looks, match
from pickabird.weights import Weights
from pickabird.weights import load as weights_of


def test_choices_are_kept_and_shown_on_every_page(env):
    client, *_ = env
    assert '<style id="own-looks"></style>' in client.get("/").text
    data = {"scheme": "standard", "own": {"light": {"accent": "#FFEE00"}}, "sizes": {"title-size": 120}}
    answer = client.post("/settings", json=data).json
    assert "main colour" in answer["warnings"]["light"] and not answer["warnings"]["dark"]
    page = client.get("/map").text
    assert "--accent:#ffee00;--on-accent:#0c1a13" in page and "--title-size:1.2" in page
    assert 'value="#ffee00"' in client.get("/settings").text
    client.post("/settings/reset")
    assert '<style id="own-looks"></style>' in client.get("/").text


def test_weights_change_the_order(env):
    client, db, photos, data = env
    load(client)
    # The time fits the Wintertaling of 11:00, the colours fit the Merel.
    save(scene(1), photos / "merel.jpg", "2025-03-02T07:00:00")
    save(scene(7), photos / "eend.jpg", "2025-03-02T10:50:00")
    save(scene(1).filter(ImageFilter.GaussianBlur(20)), photos / "nieuw.jpg", "2025-03-02T11:00:00")
    read(db, data, photos)
    for name, bird in (("merel.jpg", "Merel"), ("eend.jpg", "Wintertaling")):
        client.post("/review", data={"photo": photo(db, name)["id"], "species": bird})

    def first(**weights):
        answer = client.post("/settings", json={"weights": weights}).json
        new = db.execute("SELECT * FROM photos WHERE status = 'new'").fetchone()
        found = match.suggest(db, [new])
        assert len(found) == 2 and ("example" not in answer or found[0].name in answer["example"])
        return found[0].name
    assert first(colour=300, time=0) == "Merel"
    assert first(colour=0, time=300) == "Wintertaling"
    first(colour=0, time=0)
    assert client.get("/settings").text.count('value="0"') == 2
    client.post("/settings", json={"weights": {"colour": 9999, "time": "5"}})
    assert weights_of(db) == Weights()


def test_nonsense_falls_back_to_the_usual(env):
    client, *_ = env
    for wrong in (None, [], {"scheme": "standard", "own": {"light": {"accent": "red;}</style>"}}},
                  {"scheme": "standard", "own": {"light": 3}, "sizes": {"text-size": 900}},
                  {"scheme": [], "own": 5, "sizes": {"text-size": "120"}}):
        assert client.post("/settings", json=wrong).json["css"] == ""
    client.post("/settings/style", data={"style": "roze", "set": "x"})
    assert "lighttable.css" not in client.get("/").text


def test_the_usual_colours_match_the_stylesheet():
    text = (Path(looks.__file__).parent / "static" / "base.css").read_text("utf-8")
    light, dark = text.split(':root[data-theme="dark"] {', 1)
    for mode, block in (("light", light), ("dark", dark)):
        for name, value in looks.SCHEMES["standard"][mode].items():
            assert re.search(rf"--{name}: (#\w+);", block)[1] == value
    for name, (top, percent) in looks.MIXED.items():
        assert f"--{name}: color-mix(in srgb, var(--{top}) {percent}%, var(--{looks.OVER}));" in light


def test_every_set_of_colours_is_readable():
    assert looks.warnings(looks.clean({})) == {"light": "", "dark": ""}
    for preset in looks.PRESETS:
        assert looks.warnings(looks.clean({"style": "lighttable", "preset": preset})) == {"light": "", "dark": ""}


def test_switching_keeps_the_colours_of_each_set(env):
    client, db, *_ = env
    client.post("/settings", json={"scheme": "standard", "own": {"dark": {"accent": "#aa77ff"}}})
    client.post("/settings/style", data={"style": "lighttable"})
    page = client.get("/").text
    assert "lighttable.css" in page and "--accent:#5aa9ff" in page and "#aa77ff" not in page
    client.post("/settings/style", data={"set": "purple"})
    client.post("/settings", json={"scheme": "purple", "own": {"dark": {"sidebar": "#112233"}}})
    page = client.get("/").text
    assert "--sidebar:#112233" in page and "--second:#ffd25e" in page
    client.post("/settings/style", data={"style": "standard"})
    page = client.get("/").text
    assert "lighttable.css" not in page and "--accent:#aa77ff" in page and "#112233" not in page
    client.post("/settings/style", data={"style": "lighttable"})
    assert "--sidebar:#112233" in client.get("/").text
    client.post("/settings", json={"scheme": "purple", "own": {}})
    assert "#112233" not in client.get("/").text


def test_colours_from_an_earlier_version_stay(env):
    client, db, *_ = env
    old = {mode: dict(looks.SCHEMES["standard"][mode]) for mode in looks.MODES}
    old["light"]["sidebar"] = "#ffd0d0"
    db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('looks', ?)",
               [json.dumps({**old, "sizes": {"text-size": 110}})])
    db.commit()
    page = client.get("/").text
    assert '<style id="own-looks">:root[data-theme="light"]{--sidebar:#ffd0d0}:root{--text-size:1.1}</style>' in page


def test_colours_you_did_not_choose_follow_the_others():
    usual = looks.SCHEMES["midnight"]["dark"]
    changed = looks.colours(usual, {"accent": "#00ff00", "surface": "#000000", "line": "#123456"})
    assert changed["second"] == "#00ff00" and changed["line"] == "#123456"
    assert changed["fill"] != usual["fill"] and changed["background"] == usual["background"]
    assert looks.colours(looks.SCHEMES["purple"]["dark"], {"accent": "#00ff00"})["second"] == "#ffd25e"


def test_own_sets_of_colours(env):
    client, db, *_ = env
    client.post("/settings/style", data={"style": "lighttable"})
    client.post("/settings", json={"scheme": "blue", "own": {"dark": {"accent": "#aa77ff"},
                                                                  "light": {"text": "#010203"}}})
    client.post("/settings/colour-set", data={"name": "  My   <set> "})
    page = client.get("/settings").text
    assert "My &lt;set&gt; has been saved" in page and 'data-scheme="own-1"' in page
    assert "--accent:#aa77ff" in page and "--text:#010203" in page
    assert looks.load(db)["own"]["blue"] == {"light": {}, "dark": {}}
    # A change after that can go back to what you saved.
    client.post("/settings", json={"scheme": "own-1", "own": {"dark": {"accent": "#ff0000"}}})
    assert "--accent:#ff0000" in client.get("/").text
    client.post("/settings", json={"scheme": "own-1", "own": {}})
    assert "--accent:#aa77ff" in client.get("/").text
    # Can also be chosen with the other style, and the standard set stays as it was.
    client.post("/settings/style", data={"style": "standard"})
    assert '<style id="own-looks"></style>' in client.get("/").text
    client.post("/settings/style", data={"set": "own-1"})
    assert "--accent:#aa77ff" in client.get("/").text
    # The same name replaces, another name is added.
    client.post("/settings", json={"scheme": "own-1", "own": {"dark": {"accent": "#00ff00"}}})
    client.post("/settings/colour-set", data={"name": "my <SET>"})
    client.post("/settings/colour-set", data={"name": "Sunset"})
    client.post("/settings/colour-set", data={"name": "   "})
    saved = looks.load(db)["saved"]
    assert [row["name"] for row in saved.values()] == ["my <SET>", "Sunset"]
    assert saved["own-1"]["dark"]["accent"] == "#00ff00"
    client.post("/settings/colour-set/own-2", data={"name": "MY <set>"})  # already exists
    client.post("/settings/colour-set/own-1", data={"name": "First"})
    client.post("/settings/reset")
    assert [row["name"] for row in looks.load(db)["saved"].values()] == ["First", "Sunset"]
    client.post("/settings/style", data={"set": "own-2"})
    client.post("/settings/colour-set/own-2", data={"action": "delete"})
    assert '<style id="own-looks"></style>' in client.get("/").text
    assert "Sunset" not in client.get("/settings").text
    assert client.post("/settings/colour-set/own-2", data={"action": "delete"}).status_code == 404
