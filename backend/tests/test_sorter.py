import hashlib
import json
import shutil
from pathlib import Path

import pytest

from app import claude_code, media, sorter
from conftest import make_audio, make_video, picture

CALLS: list[tuple] = []


def _answer(items, cats, rename):
    return {i["id"]: (cats[0]["key"], "fake summary", "Clear name" if rename else "", 10 if rename else None)
            for i in items}, 1, 1, 0.0


@pytest.fixture(autouse=True)
def fake_claude(monkeypatch):
    CALLS.clear()
    sorter.CATEGORIES_FILE.unlink(missing_ok=True)

    def batch(items, cats, model="sonnet", rename=False):
        CALLS.append(("document", items, cats))
        return _answer(items, cats, rename)

    def sheets(items, paths, cats, kind, model="sonnet", rename=False):
        assert all(Path(p).is_file() for p in paths)
        CALLS.append((kind, items, cats))
        return _answer(items, cats, rename)

    def audio(items, cats, model="sonnet", rename=False):
        CALLS.append(("audio", items, cats))
        return _answer(items, cats, rename)

    monkeypatch.setattr(claude_code, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_code, "classify_batch", batch)
    monkeypatch.setattr(claude_code, "classify_sheets", sheets, raising=False)
    monkeypatch.setattr(claude_code, "classify_audio", audio, raising=False)
    monkeypatch.setattr(media, "transcribe", lambda path, seconds=60: "namaste this is a voice note")


def mixed(folder: Path) -> Path:
    (folder / "bill.csv").write_text("item,amount\nelectricity,500\n", encoding="utf-8")
    picture(1).save(folder / "IMG_1.jpg")
    make_video(folder / "VID_1.mp4")
    make_audio(folder / "song.mp3", tags={"artist": "A", "album": "B", "title": "C"})
    make_audio(folder / "AUD-2.wav", freq=300)
    return folder


def run(folder: Path, **kw) -> sorter.Job:
    job = sorter.Job(folder, sorter.default_destination(folder), kw.pop("mode", "claude"), False, **kw)
    job.run()
    assert job.status == "done", job.error
    return job


def hashes(folder: Path) -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}


def where(job) -> dict:
    return {f["name"]: Path(f["dest"]).parent.relative_to(job.destination).as_posix() for f in job.files.values()}


def test_default_folders_cover_all_four_kinds():
    assert {c["kind"] for c in sorter.load_categories()} == {"document", "photo", "video", "audio"}


def test_old_folder_list_without_kinds_gets_media_folders():
    sorter.CATEGORIES_FILE.parent.mkdir(parents=True, exist_ok=True)
    sorter.CATEGORIES_FILE.write_text(json.dumps([{"key": "mine", "label": "Mine", "rule": ""}]), encoding="utf-8")
    cats = sorter.load_categories()
    assert cats[0] == {"key": "mine", "label": "Mine", "rule": "", "kind": "document"}
    assert {"photo", "video", "audio"} <= {c["kind"] for c in cats}


def test_scan_counts_kinds(folder):
    mixed(folder)
    assert sorter.scan(folder, False, None)["kinds"] == {"document": 1, "photo": 1, "video": 1, "audio": 2}


def test_mixed_folder_goes_into_the_right_places_and_originals_stay(folder):
    mixed(folder)
    before = hashes(folder)
    job = run(folder)
    assert where(job) == {"bill.csv": "Documents/Invoices", "IMG_1.jpg": "Photos/Selfies",
                          "VID_1.mp4": "Videos/Talking and selfie videos",
                          "song.mp3": "Audio/Songs and music", "AUD-2.wav": "Audio/Songs and music"}
    assert hashes(folder) == before
    for kind, _, cats in CALLS:
        assert {c["kind"] for c in cats} == {kind}


def test_only_untagged_audio_is_listened_to(folder):
    mixed(folder)
    run(folder)
    items = {i["name"]: i for kind, its, _ in CALLS if kind == "audio" for i in its}
    assert items["song.mp3"]["speech"] == "" and items["song.mp3"]["artist"] == "A"
    assert items["AUD-2.wav"]["speech"] == "namaste this is a voice note"


def test_speech_unavailable_warns_once_and_finishes(folder, monkeypatch):
    def broken(path, seconds=60):
        raise media.SpeechUnavailable("offline")
    monkeypatch.setattr(media, "transcribe", broken)
    make_audio(folder / "a.wav", freq=300)
    make_audio(folder / "b.wav", freq=500)
    job = run(folder)
    assert job.processed == 2 and job.review == 0
    assert len([w for w in job.warnings if "listen" in w.lower()]) == 1


def test_broken_and_empty_media_go_to_review(folder):
    (folder / "bad.jpg").write_bytes(b"junk")
    (folder / "empty.mp3").write_bytes(b"")
    (folder / "empty.mp4").write_bytes(b"")
    job = run(folder)
    assert set(where(job).values()) == {"_Needs_Review"} and job.review == 3


def test_resized_photo_is_a_duplicate_and_the_larger_one_is_kept(folder):
    picture(7, (1200, 900)).save(folder / "big.jpg", quality=95)
    picture(7, (600, 450)).save(folder / "small.jpg")
    got = where(run(folder))
    assert got["small.jpg"] == "_Duplicates" and got["big.jpg"].startswith("Photos/")


def test_two_recordings_of_one_song_are_not_duplicates(folder):
    tags = {"title": "Tum Hi Ho", "album": "X", "artist": "Singer one"}
    make_audio(folder / "one.mp3", tags=tags, freq=300)
    make_audio(folder / "two.mp3", tags={**tags, "artist": "Singer two"}, freq=500)
    assert run(folder).duplicates == 0


def test_hindi_names_are_sorted(folder):
    picture(2).save(folder / "शादी की फोटो.jpg")
    got = where(run(folder, rename=False))
    assert got == {"शादी की फोटो.jpg": "Photos/Selfies"}


def test_rename_keeps_each_files_own_extension(folder):
    picture(2).save(folder / "IMG_2.png")
    job = run(folder, rename=True)
    assert [Path(f["dest"]).name for f in job.files.values()] == ["Clear name.png"]


def test_second_run_skips_done_media(folder):
    mixed(folder)
    run(folder)
    CALLS.clear()
    job = run(folder)
    assert job.resumed == 5 and CALLS == []


def test_documents_only_progress_still_carries_on(folder):
    mixed(folder)
    media_files = [p for p in folder.iterdir() if p.suffix != ".csv"]
    away = folder.parent / "away"
    away.mkdir()
    for p in media_files:
        shutil.move(p, away / p.name)
    first = run(folder)
    for p in away.iterdir():
        shutil.move(p, folder / p.name)
    job = run(folder)
    assert first.total == 1 and job.resumed == 1 and job.total == 5


def test_move_refuses_a_folder_of_another_kind(folder):
    picture(2).save(folder / "a.jpg")
    job = run(folder)
    fid = next(iter(job.files))
    with pytest.raises(ValueError):
        job.move(fid, "a_music")
    job.move(fid, "p_food")
    assert where(job) == {"a.jpg": "Photos/Food and drinks"}


def test_keywords_mode_uses_names_and_details(folder):
    picture(1).save(folder / "Screenshot_2026.png")
    picture(2).save(folder / "IMG_5.jpg")
    make_video(folder / "Screen Recording 1.mp4")
    make_audio(folder / "song.mp3", tags={"artist": "A"}, freq=300)
    make_audio(folder / "PTT-20260101-WA0001.wav", freq=500)
    make_audio(folder / "Call recording Mom.wav", freq=700)
    got = where(run(folder, mode="keywords"))
    assert got == {"Screenshot_2026.png": "Photos/Screenshots", "IMG_5.jpg": "Photos/Other photos",
                   "Screen Recording 1.mp4": "Videos/Screen recordings", "song.mp3": "Audio/Songs and music",
                   "PTT-20260101-WA0001.wav": "Audio/Voice notes",
                   "Call recording Mom.wav": "Audio/Call recordings"}
    assert CALLS == []


def test_documents_and_ppts_go_inside_documents_folder(folder):
    import zipfile
    pptx = folder / "q1_invoice.pptx"
    with zipfile.ZipFile(pptx, "w") as zf:
        zf.writestr(
            "ppt/slides/slide1.xml",
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
            ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Tax Invoice 2026</a:t></a:r></a:p>'
            '</p:txBody></p:sp></p:spTree></p:cSld></p:sld>',
        )
    ppt = folder / "deck.ppt"
    ppt.write_bytes("Annual Report Summary".encode("utf-16-le"))
    job = run(folder)
    assert where(job) == {"q1_invoice.pptx": "Documents/Invoices", "deck.ppt": "Documents/Invoices"}
    assert not (job.destination / "Presentations").exists()
    assert not (job.destination / "Invoices").exists()
    assert all(c["label"] != "Presentations" for c in sorter.default_categories())


def test_sorting_only_selected_kinds_ignores_others_and_resumes_all_later(folder):
    mixed(folder)
    # 1. Sort only photos first
    first = run(folder, kinds=["photo"])
    assert where(first) == {"IMG_1.jpg": "Photos/Selfies"}
    assert [k for k, _, _ in CALLS] == ["photo"]

    # Previous progress reports 1 photo sorted when checking all kinds, and 0 when checking only documents
    dest = sorter.default_destination(folder)
    assert sorter.previous_progress(folder, dest, False, kinds=["document"]) == {"exists": False}
    prog_all = sorter.previous_progress(folder, dest, False, kinds=["document", "photo", "video", "audio"])
    assert prog_all["processed"] == 1 and prog_all["left"] == 4

    # 2. Add a new photo (and a duplicate of IMG_1.jpg), then run with ALL kinds selected
    CALLS.clear()
    picture(2).save(folder / "IMG_2.jpg")
    picture(1).save(folder / "IMG_1_copy.jpg")
    second = run(folder, kinds=["document", "photo", "video", "audio"])
    assert second.resumed == 1
    sent_names = {i["name"] for _, its, _ in CALLS for i in its}
    assert "IMG_1.jpg" not in sent_names
    assert {"IMG_2.jpg", "bill.csv", "VID_1.mp4", "song.mp3", "AUD-2.wav"} <= sent_names
    assert where(second)["IMG_1_copy.jpg"] == "_Duplicates"
    assert where(second)["IMG_2.jpg"] == "Photos/Selfies"


def test_partial_kind_runs_preserve_earlier_sorted_kinds_in_progress(folder):
    mixed(folder)
    # Run 1: photos only
    run(folder, kinds=["photo"])
    # Run 2: documents only (must not erase photos from sorter-progress.json / sorted.csv)
    run(folder, kinds=["document"])
    CALLS.clear()
    # Run 3: all kinds -> both IMG_1.jpg and bill.csv are skipped!
    third = run(folder, kinds=["document", "photo", "video", "audio"])
    assert third.resumed == 2
    sent_names = {i["name"] for _, its, _ in CALLS for i in its}
    assert sent_names == {"VID_1.mp4", "song.mp3", "AUD-2.wav"}
