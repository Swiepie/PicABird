"""Dutch or English. The first test finds every text in the code, so a new one is never left without a translation."""
import ast
import json
import re
from pathlib import Path

import pytest
from helpers import load

from picabird import desktop, keys, language, looks, trash, weights
from picabird.pages import settings, trip

ROOT = Path(__file__).parent.parent
STRING = r'"(?:[^"\\]|\\.)*"'
IN_SCRIPTS = re.compile(rf'\btr\(({STRING})(?:, (?:{{}}, )?("one")\))?|\btrn\([^"]*({STRING}),\s*({STRING})')


@pytest.fixture(autouse=True)
def english_again():
    yield
    language.current = language.ENGLISH


def in_python(source: str):
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "trn"):
            for argument in node.args[1:3] if node.func.id == "trn" else node.args[:1]:
                if isinstance(argument, ast.Constant):
                    yield argument.value


def in_code() -> set[str]:
    found = set()
    for path in (ROOT / "picabird").rglob("*.py"):
        found.update(in_python(path.read_text("utf-8")))
    scripts = [*(ROOT / "picabird" / "templates").glob("*.html"), *(ROOT / "picabird" / "static").glob("*.js"),
               *(ROOT / "frontend" / "ts").rglob("*.ts")]
    for path in scripts:
        for text, context, one, many in IN_SCRIPTS.findall(path.read_text("utf-8")):
            found.update(json.loads(part) for part in (one, many) if part)
            if text:
                found.add(json.loads(text) + (" [one]" if context else ""))
    # Lists that are only translated where they are shown.
    found.update(looks.COLOURS.values(), looks.SIZES.values(), looks.STYLES.values(), looks.NAMES.values())
    found.update(text for pair in weights.LABELS.values() for text in pair)
    found.update(text for text, _ in keys.ACTIONS.values())
    found.update(name for name, *_ in settings.ACCENTS)
    found.update(trip.NAMES.values())
    found.update(("strong", "possible", "weak", "bin", "Recycle Bin", "the folder", "Explorer"))  # match, trash, desktop
    found.update(("the old version does not close", "the app is still in use"))  # update.py, before there is a language
    found.update(("{count} species [one]", "{count} species in total [one]"))
    return found


def test_every_text_has_a_translation():
    dutch, found = json.loads((ROOT / "picabird" / "nl.json").read_text("utf-8")), in_code()
    assert sorted(found - dutch.keys()) == [], "without a Dutch text"
    assert sorted(dutch.keys() - found) == [], "no longer used"
    assert {trash.NAME, desktop.FILE_MANAGER} - {"Finder"} <= dutch.keys()

    def gaps(text):
        return set(re.findall(r"\{\w+\}", text))
    assert [text for text, translated in dutch.items() if gaps(text) != gaps(translated)] == []


def test_choosing_dutch(env):
    client, db, *_ = env
    load(client)
    page = client.get("/settings").get_data(as_text=True)
    assert '<html lang="en"' in page and "texts.js" not in page and "Keyboard shortcuts" in page

    page = client.post("/settings/language", data={"language": "nl"}, follow_redirects=True).get_data(as_text=True)
    assert '<html lang="nl"' in page and "texts.js" in page and "Toetsen" in page and "Keyboard" not in page
    texts = client.get(re.search(r'/settings/texts\.js\?v=[^"]+', page)[0])
    assert '"Undo": "Ongedaan maken"' in texts.get_data(as_text=True) and "max-age" in texts.headers["Cache-Control"]
    page = client.get("/").get_data(as_text=True)
    assert "1 waarneming<" in page and "Soorten" in page
    assert "Nog geen hartjes." in client.get("/hearts").get_data(as_text=True)
    client.post("/species", data={"name": "Merel"})
    assert "Merel staat al in je database." in client.get("/data").get_data(as_text=True)

    # Resetting the styling keeps the language, and so does starting the app again.
    client.post("/settings/reset")
    language.current = language.ENGLISH
    language.load(db)
    assert language.current == "nl"


def test_an_unknown_language_changes_nothing(env):
    client, *_ = env
    client.post("/settings/language", data={"language": "../x"})
    assert language.current == "en" and '<html lang="en"' in client.get("/settings").get_data(as_text=True)


def test_plural_and_filling_in():
    assert language.trn(1, "{count} photo", "{count} photos") == "1 photo"
    language.current = language.DUTCH
    assert language.trn(2, "{count} photo", "{count} photos") == "2 foto's"
    assert (language.tr("Species"), language.tr("Species", "one")) == ("Soorten", "Soort")
    # Braces in a name of your own stay as they are.
    assert language.tr("Photo added to {bird}.", bird="{x}") == "Foto bij {x} gezet."
