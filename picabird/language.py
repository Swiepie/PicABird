"""The language of the app. The English texts are in the code itself; nl.json has the Dutch text for each of them.

There is one user, so one choice for the whole app: tasks in the background use it too.
"""
import json
import sqlite3
from functools import cache
from pathlib import Path

from .db import set_setting, setting

ENGLISH, DUTCH = "en", "nl"
LANGUAGES = {ENGLISH: "English", DUTCH: "Nederlands"}
current = ENGLISH
TEXTS = Path(__file__).parent / "nl.json"


@cache
def _dutch() -> dict[str, str]:
    return json.loads(TEXTS.read_text("utf-8"))


def texts() -> dict[str, str]:
    """The translations for the scripts on the page; nothing in English."""
    return _dutch() if current == DUTCH else {}


def tr(text: str, context: str = "", /, **values) -> str:
    """The text in the chosen language, with `values` filled in for {names}.

    `context` is for an English text that has more than one translation.
    """
    text = texts().get(f"{text} [{context}]" if context else text, text)
    return text.format(**values) if values else text


def trn(count: int, one: str, many: str, /, **values) -> str:
    """Singular or plural. {count} is filled in by itself."""
    return tr(one if count == 1 else many, count=count, **values)


def load(db: sqlite3.Connection) -> None:
    global current
    chosen = setting(db, "language", ENGLISH)
    current = chosen if chosen in LANGUAGES else ENGLISH


def choose(db: sqlite3.Connection, language: str) -> None:
    if language in LANGUAGES:
        set_setting(db, "language", language)
        db.commit()
        load(db)
