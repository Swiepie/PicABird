import pytest

from picabird import expected
from picabird.app import create_app
from picabird.db import connect


@pytest.fixture(autouse=True)
def anywhere(monkeypatch):
    """Without the model for place and season, whether you fetched it or not. test_expected.py has a made-up one."""
    monkeypatch.setattr(expected, "available", lambda: False)


@pytest.fixture
def env(tmp_path):
    photos = tmp_path / "photos é"
    (photos / "sub").mkdir(parents=True)
    app = create_app(tmp_path / "data")
    db = connect(tmp_path / "data")
    yield app.test_client(), db, photos, tmp_path / "data"
    db.close()
