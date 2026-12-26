"""The update button, with a fake GitHub. The real replacing is in update_check.py."""
import hashlib
import io
import json
import os
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from picabird import update
from picabird.jobs import Stopped


@pytest.fixture
def github(monkeypatch):
    """GitHub redirects a download to another server."""
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        for name in ("PicABird/PicABird.exe", "PicABird.app"):
            archive.writestr(name, "new")
    release = {"tag_name": "v12", "body": "Nicer", "content": packed.getvalue()}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            content = release["content"]
            if self.path == "/storage":
                return self.answer(200, content)
            if release["tag_name"] is None:
                return self.answer(404)
            if self.path == "/file":
                return self.answer(302, Location=url + "storage")
            self.answer(200, json.dumps({**{k: release[k] for k in ("tag_name", "body")}, "assets": [{
                "name": "PicABird-Windows.zip", "url": url + "file", "size": len(content),
                "digest": "sha256:" + hashlib.sha256(packed.getvalue()).hexdigest()}]}).encode())

        def answer(self, code, body=b"", **headers):
            self.send_response(code)
            for name, value in {**headers, "Content-Length": len(body)}.items():
                self.send_header(name, str(value))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{server.server_port}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(update, "LATEST", url)
    monkeypatch.setattr(update, "FILES", {sys.platform: "PicABird-Windows.zip"})
    yield release
    server.shutdown()
    server.server_close()


def find(client):
    return client.post("/settings/version/check").json


def test_looking_for_a_version(env, github):
    client = env[0]
    assert find(client) == {"version": "0.12", "news": "Nicer"}
    github["tag_name"] = None
    assert "no version available yet" in find(client)["problem"]


def test_what_is_new(env):
    client, *_ = env
    first, *earlier = blocks = json.loads(update.NEWS.read_text("utf-8"))
    assert "number" not in first and all(line["en"] and line["nl"] for block in blocks for line in block["lines"])
    numbers = [block["number"] for block in earlier]
    assert numbers == sorted(set(numbers), reverse=True) and all(block["day"] for block in earlier)
    page = client.get("/settings").get_data(as_text=True)
    assert first["lines"][0]["en"] in page and "Version 0.67 from" in page
    client.post("/settings/language", data={"language": "nl"})
    assert update.news()[0]["lines"][0] == first["lines"][0]["nl"]
    client.post("/settings/language", data={"language": "en"})


def test_only_newer_versions(github, monkeypatch):
    for number, newer in ((11, True), (12, False), (13, False)):
        monkeypatch.setattr(update, "current", lambda: {"number": number, "day": ""})
        assert bool(update.newest()) == newer


def test_download_is_checked(env, github):
    data = env[3]
    steps = []
    new = update.fetch(data, update.newest(), lambda *step: steps.append(step))
    assert new.read_text() == "new" and steps[-1][0] == steps[-1][1]
    version = update.newest()
    github["content"] = b"something else"
    with pytest.raises(Stopped, match="damaged"):
        update.fetch(data, version, lambda *_: None)
    assert not new.exists()


@pytest.fixture
def apps(tmp_path):
    for name in ("old", "new"):
        (tmp_path / name / "_internal" / "sub").mkdir(parents=True)
        (tmp_path / name / "_internal" / "sub" / "a.dll").write_text(name)
        (tmp_path / name / "app.exe").write_text(name)
    (tmp_path / "old" / "my photo.jpg").write_text("mine")
    old = tmp_path / "old"
    return old, [(tmp_path / "new" / name, old / name) for name in ("app.exe", "_internal")]


def contents(folder):
    return {str(path.relative_to(folder).as_posix()): path.read_text() for path in folder.rglob("*") if path.is_file()}


@pytest.mark.skipif(sys.platform == "darwin", reason="that is copied by ditto, see update_check.py")
def test_replace_leaves_your_own_files(apps):
    old, pairs = apps
    (old / "app.exe.oud").write_text("from a previous time")
    update.replace(pairs)
    now = contents(old)
    assert now["app.exe"] == now["_internal/sub/a.dll"] == "new" and now["my photo.jpg"] == "mine"


@pytest.mark.parametrize("fails_at", [0, 1])
def test_failed_replace_brings_the_old_version_back(apps, monkeypatch, fails_at):
    old, pairs = apps
    before, copied = contents(old), []

    def copy(new, target):
        if len(copied) == fails_at:
            if new.is_dir():
                target.mkdir()
                (target / "half").touch()
            raise OSError("disk full")
        copied.append(new)
        target.write_text("new")
    monkeypatch.setattr(update, "_copy", copy)
    with pytest.raises(OSError, match="disk full"):
        update.replace(pairs)
    assert contents(old) == before


def test_result_is_told_once(env, monkeypatch):
    client, _, _, data = env
    for problem, text in (("", "The app has been updated."), ("disk full", "Reason: disk full.")):
        (data / update.RESULT).write_text(json.dumps({"problem": problem}), "utf-8")
        assert text in client.get("/settings").text
        assert text not in client.get("/settings").text


def test_no_button_without_a_built_app(env):
    client = env[0]
    page = client.get("/settings").text
    assert "find-version" not in page and "not built by GitHub" in page
    assert client.post("/settings/version").status_code == 404


def test_install_closes_the_app_after_handing_over(env, github, monkeypatch, tmp_path):
    client, _, _, data = env
    done = []
    monkeypatch.setattr(update, "possible", lambda: True)
    monkeypatch.setattr(update, "here", lambda: tmp_path / "PicABird.exe")
    monkeypatch.setattr(update, "hand_over", lambda new, old: done.append((new.read_text(), old)))
    monkeypatch.setattr("picabird.desktop.close", lambda: done.append("dicht"))
    monkeypatch.setattr(update, "PATIENCE", 0)
    assert "find-version" in client.get("/settings").text
    job = client.application.config["JOB"]
    release, started = threading.Event(), threading.Event()
    job.start("Scanning photos", lambda *_: (started.set(), release.wait(10)) and "")
    assert "scanning photos" in client.post("/settings/version").json["problem"]
    release.set()
    while job.running:
        pass
    assert client.post("/settings/version").json == {}
    while job.running:
        pass
    assert done == [("new", tmp_path / "PicABird.exe"), "dicht"]


def test_licences_are_shown(env):
    page = env[0].get("/settings/licences").text
    for part in ("Apache License", "Volodymyr Agafonkin", "David Leaver", "NonCommercial-ShareAlike", "SIL OPEN FONT LICENSE"):
        assert part in page


def test_source_notice_is_only_with_the_credits(env):
    link = 'href="https://observation.org"'
    assert link in env[0].get("/settings/licences").text
    assert link not in env[0].get("/settings").text


def test_version_name(env, monkeypatch):
    monkeypatch.setattr(update, "current", lambda: {"number": 66, "day": "2026-12-26"})
    assert "Version 0.66 from 26/12/2026" in env[0].get("/settings").text
