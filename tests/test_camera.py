"""The camera, the lens and the settings, next to the large photo and on the page of a photo."""
import pytest
from helpers import photo, read, save, scene
from PIL import Image

from picabird import camera, language

KNOWN = {0x8827: 200, 0x920A: 45.0, 0x9204: -1.0, 0x829D: 1.8, 0x829A: 1 / 10000, 0xA434: "OLYMPUS M.45mm F1.8"}


def shot(path, details, model="OM-1MarkII", kind="JPEG"):
    exif = Image.Exif()
    if model:
        exif[0x0110] = model
    exif.get_ifd(0x8769).update(details)
    scene(1, (300, 200)).save(path, kind, exif=exif)
    return path


def test_everything_known(tmp_path):
    found = camera.of(shot(tmp_path / "a.jpg", KNOWN))
    assert found.names == ["OM-1MarkII", "OLYMPUS M.45mm F1.8"]
    assert found.settings == ["ISO 200", "45 mm", "-1 ev", "ƒ1.8", "1/10000 s"]


def tiff(main, details=None) -> bytes:
    """Most RAW files are built like this, and so are the parts of a CR3."""
    exif = Image.Exif()
    exif.endian = "<"
    exif.update(main)
    if details:
        exif.get_ifd(0x8769).update(details)
    return exif.tobytes().removeprefix(b"Exif\0\0")


@pytest.mark.parametrize("name, magic", [("a.orf", b"IIRO"), ("a.rw2", b"IIU\0"), ("a.nef", b"II*\0"), ("a.cr3", None)])
def test_raw(tmp_path, name, magic):
    model = {0x0110: "OM-1MarkII"}
    if magic:
        content = magic + tiff(model, KNOWN)[4:]
    else:
        content = b"\0\0\0\x18ftypcrx " + b"\0" * 50 + b"CMT1" + tiff(model) + b"CMT2" + tiff(KNOWN)
    (tmp_path / name).write_bytes(content)
    assert camera.of(tmp_path / name) == camera.Camera(["OM-1MarkII", "OLYMPUS M.45mm F1.8"],
                                                       ["ISO 200", "45 mm", "-1 ev", "ƒ1.8", "1/10000 s"])


def test_only_what_is_known(tmp_path):
    old_lens = shot(tmp_path / "a.jpg", {0x8827: 400, 0x920A: 0.0, 0x829D: 0.0, 0x9204: 0.0, 0x829A: 0.5, 0xA434: "----"})
    assert camera.of(old_lens) == camera.Camera(["OM-1MarkII"], ["ISO 400", "0 ev", "0.5 s"])
    assert camera.of(shot(tmp_path / "b.jpg", {0x8827: 65535, 0x8832: 102400}, None)).settings == ["ISO 102400"]
    save(scene(1, (300, 200)), tmp_path / "c.jpg")
    for name in ("broken.jpg", "broken.orf", "broken.cr3", "broken.raf"):
        (tmp_path / name).write_bytes(b"II*\0 not a photo")
    for name in ("c.jpg", "broken.jpg", "broken.orf", "broken.cr3", "broken.raf", "not there.jpg"):
        assert camera.of(tmp_path / name) == camera.Camera()
    assert camera.of("") == camera.Camera()


def test_on_the_page(env, monkeypatch):
    client, db, photos, data = env
    shot(photos / "a.jpg", KNOWN | {0x9204: 0.7})
    save(scene(2), photos / "b.jpg", "2025-03-02T09:16:00")
    read(db, data, photos)
    known, unknown = photo(db, "a.jpg")["id"], photo(db, "b.jpg")["id"]
    monkeypatch.setattr(language, "current", language.DUTCH)
    page = client.get(f"/photo/{known}").text
    assert "OM-1MarkII · OLYMPUS M.45mm F1.8 · ISO 200 · 45 mm · +0,7 ev · ƒ1,8 · 1/10000 s" in page
    panel = client.get(f"/photo/p{known}/details").text
    assert "<p>OM-1MarkII</p>" in panel and "<li>ƒ1,8</li>" in panel
    assert 'class="camera"' not in client.get(f"/photo/p{unknown}/details").text
    assert "ISO" not in client.get(f"/photo/{unknown}").text
