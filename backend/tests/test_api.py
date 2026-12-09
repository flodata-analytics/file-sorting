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


def test_health_formats_and_kind_filtering_endpoints(folder):
    h = client.get("/api/health").json()
    assert set(h["formats"]) == {"document", "photo", "video", "audio"}
    assert ".pptx" in h["formats"]["document"] and ".jpg" in h["formats"]["photo"]

    picture(1).save(folder / "a.jpg")
    (folder / "b.csv").write_text("x\n1\n", encoding="utf-8")
    p = client.get("/api/previews", params={"path": str(folder), "kinds": ["photo"]}).json()
    assert [x.endswith("a.jpg") for x in p["files"]] == [True]

    r = client.post("/api/jobs", json={"source": str(folder), "kinds": []})
    assert r.status_code == 400


def test_post_jobs_with_only_audio_ignores_other_file_types(folder):
    import time
    from app import sorter

    (folder / "doc.csv").write_text("item,amount\ninvoice,100\n", encoding="utf-8")
    picture(1).save(folder / "pic.jpg")
    make_video(folder / "vid.mp4")
    make_audio(folder / "song.mp3", tags={"artist": "A", "album": "B", "title": "C"})

    r = client.post("/api/jobs", json={"source": str(folder), "mode": "keywords", "kinds": ["audio"]})
    assert r.status_code == 200
    job_id = r.json()["id"]
    for _ in range(100):
        state = client.get(f"/api/jobs/{job_id}").json()
        if state["status"] in ("done", "error", "cancelled"):
            break
        time.sleep(0.05)
    assert state["status"] == "done", state.get("error")
    assert state["total"] == 1 and state["processed"] == 1

    dest = sorter.default_destination(folder)
    assert (dest / "Audio" / "Songs and music" / "song.mp3").is_file()
    assert not (dest / "Documents").exists()
    assert not (dest / "Photos").exists()
    assert not (dest / "Videos").exists()


def test_starting_a_job_clears_previous_thumbnail_cache(folder):
    import time
    from app import thumbs

    old_thumb = thumbs.CACHE / "stale-from-previous-folder.jpg"
    thumbs.CACHE.mkdir(parents=True, exist_ok=True)
    old_thumb.write_bytes(b"old")
    assert old_thumb.is_file()

    (folder / "bill.csv").write_text("item,amount\nrent,1000\n", encoding="utf-8")
    r = client.post("/api/jobs", json={"source": str(folder), "mode": "keywords"})
    assert r.status_code == 200
    assert not old_thumb.exists()

    job_id = r.json()["id"]
    for _ in range(100):
        if client.get(f"/api/jobs/{job_id}").json()["status"] in ("done", "error", "cancelled"):
            break
        time.sleep(0.05)

    # New thumbnails can still be generated and cached normally after clearing
    t = client.get("/api/thumb", params={"path": str(folder / "bill.csv")})
    assert t.status_code == 200


def test_frozen_desktop_paths_and_dashboard_mount(tmp_path, monkeypatch):
    import importlib
    import sys
    from app import main, paths, thumbs

    fake_meipass = tmp_path / "meipass"
    (fake_meipass / "dist").mkdir(parents=True)
    (fake_meipass / "dist" / "index.html").write_text("<html><body>Sortify</body></html>", encoding="utf-8")

    fake_local = tmp_path / "localappdata"
    monkeypatch.delenv("SORTER_DATA", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(fake_local))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)

    reloaded = importlib.reload(paths)
    try:
        assert reloaded.FROZEN is True
        assert reloaded.RESOURCES == fake_meipass
        assert reloaded.DATA == fake_local / "Sortify"
    finally:
        monkeypatch.undo()
        importlib.reload(paths)

    orig_routes = list(app.router.routes)
    try:
        main.serve_dashboard(fake_meipass / "dist")
        assert client.get("/").status_code == 200
        assert client.get("/api/health").json()["ok"] is True
        assert isinstance(thumbs.CACHE, type(tmp_path))
    finally:
        app.router.routes[:] = orig_routes
