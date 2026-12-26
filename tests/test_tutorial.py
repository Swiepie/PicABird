"""The tutorial: when it starts by itself, and that it leaves your own data alone."""
import re
from pathlib import Path

from helpers import load

STEPS = (Path(__file__).parent.parent / "picabird" / "static" / "tutorial.js").read_text("utf-8")


def starts(client) -> bool:
    return " data-tutorial>" in client.get("/").text


def test_it_starts_until_you_have_done_it(env):
    client, *_ = env
    assert starts(client)
    client.post("/tutorial/done")
    assert not starts(client)
    client.post("/settings/reset")
    assert not starts(client) and "data-start-tutorial" in client.get("/settings").text


def test_it_does_not_start_if_you_already_use_the_app(env):
    client, *_ = env
    load(client)
    assert not starts(client)


def test_practising_changes_nothing(env):
    client, db, *_ = env
    page = client.get("/tutorial").text
    assert page.count("data-practice=") == 2 and "species_id" not in page
    for name in re.findall(r"/static/(tutorial/[^\"]+)", page):
        assert client.get(f"/static/{name}").status_code == 200
    assert not db.execute("SELECT 1 FROM species UNION SELECT 1 FROM photos").fetchone()


def test_what_it_points_at_exists(env):
    client, *_ = env
    for name in re.findall(r'getElementById\("(\w+)"\)', STEPS):
        assert f'id="{name}"' in client.get("/data").text
    for link in re.findall(r'a\[href="([^"]+)"\]', STEPS):
        assert f'href="{link}"' in client.get("/tutorial").text


def test_every_step_has_a_way_back_and_says_what_to_do():
    # Only the first step has no way back, and a step without a Next button says what to do.
    assert "if (number) button(tr(\"Previous\")" in STEPS
    assert len(re.findall(r"^ +act: ", STEPS, re.M)) == len(re.findall(r"^ +task: ", STEPS, re.M)) == 4
