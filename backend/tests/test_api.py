import io

from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from conftest import make_audio, make_video, picture

client = TestClient(app)


def test_previews_for_photo_video_and_audio(folder):
    picture(1).save(folder / "a.jpg")
    make_video(folder / "b.mp4")
    make_audio(folder / "c.mp3")
    for name in ("a.jpg", "b.mp4", "c.mp3"):
        r = client.get("/api/thumb", params={"path": str(folder / name)})
        assert r.status_code == 200, name
        with Image.open(io.BytesIO(r.content)) as im:
            assert im.format == "JPEG" and im.width <= 72


def test_broken_photo_has_no_preview(folder):
    (folder / "bad.jpg").write_bytes(b"junk")
    assert client.get("/api/thumb", params={"path": str(folder / "bad.jpg")}).status_code == 404


def test_scan_and_folder_lists_know_all_kinds(folder):
    picture(1).save(folder / "a.jpg")
    assert client.get("/api/scan", params={"path": str(folder)}).json()["kinds"] == {"photo": 1}
    for url in ("/api/categories", "/api/categories/default", "/api/categories/keywords"):
        assert {c["kind"] for c in client.get(url).json()} == {"document", "photo", "video", "audio"}, url


def test_saving_folders_keeps_their_kind():
    cats = client.get("/api/categories/default").json()
    saved = client.put("/api/categories", json=cats).json()
    assert [(c["key"], c["kind"]) for c in saved] == [(c["key"], c["kind"]) for c in cats]


def test_many_audio_previews_at_once_all_work():
    from concurrent.futures import ThreadPoolExecutor
    from app import thumbs
    with ThreadPoolExecutor(16) as pool:
        for _ in range(20):
            for old in thumbs.CACHE.glob("badge-*"):
                old.unlink()
            assert all(pool.map(lambda _: thumbs.thumb(thumbs.Path("x.wav")), range(16)))
