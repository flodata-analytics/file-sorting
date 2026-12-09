from pathlib import Path

import pytest
from PIL import Image

from app import media, sheets
from conftest import make_audio, make_video, picture, screen


def test_kind_of():
    got = [media.kind_of(Path(n)) for n in ("a.PDF", "b.HEIC", "c.mov", "d.MP3", "e.opus")]
    assert got == ["document", "photo", "video", "audio", "audio"]
    assert {".pdf", ".jpg", ".mp4", ".mp3"} <= media.SUPPORTED


def test_sideways_phone_photo_is_shown_upright(folder):
    exif = Image.Exif()
    exif[0x0112] = 6  # stored lying on its side
    p = folder / "phone.jpg"
    picture(1, (640, 480)).save(p, exif=exif)
    img = media.photo_preview(p, 256)
    assert img.height > img.width and max(img.size) == 256 and img.mode == "RGB"


def test_broken_photo_raises(folder):
    p = folder / "broken.jpg"
    p.write_bytes(b"not a picture")
    with pytest.raises(Exception):
        media.photo_preview(p, 256)


def test_video_gives_three_different_frames_and_its_length(folder):
    frames, seconds = media.video_frames(make_video(folder / "v.mp4", seconds=3), 3, 128)
    assert len(frames) == 3 and 2.5 < seconds < 3.5
    assert frames[0].tobytes() != frames[2].tobytes()


def test_tagged_mp3_details(folder):
    p = make_audio(folder / "s.mp3", tags={"artist": "Arijit Singh", "album": "Aashiqui 2", "title": "Tum Hi Ho"})
    info = media.audio_info(p)
    assert (info["artist"], info["album"], info["title"]) == ("Arijit Singh", "Aashiqui 2", "Tum Hi Ho")
    assert 1.5 < info["duration"] < 2.5
    assert media.tags_enough(info)


def test_untagged_audio_needs_listening(folder):
    info = media.audio_info(make_audio(folder / "AUD-001.wav"))
    assert info["artist"] == "" and info["duration"] > 1.5
    assert not media.tags_enough(info)


def test_resized_copy_is_the_same_picture():
    a = picture(5, (1200, 900))
    assert media.same_picture(media.fingerprint(a), media.fingerprint(a.resize((600, 450))))


def test_different_screens_are_not_the_same_picture():
    a, b = screen([150, 200, 250]), screen([150, 200, 320, 360])
    assert not media.same_picture(media.fingerprint(a), media.fingerprint(b))
    assert not media.same_picture(media.fingerprint(picture(1)), media.fingerprint(picture(2)))


def test_sheets_hold_every_item(folder):
    items = [(str(i), [picture(i)]) for i in range(1, 20)]
    out = sheets.make_sheets(items, folder, per_sheet=16, cols=4)
    assert len(out) == 2 and all(p.is_file() for p in out)
    with Image.open(out[0]) as im:
        assert max(im.size) <= 1568


def test_two_different_dark_photos_are_not_the_same():
    a, b = Image.new("RGB", (800, 600), (6, 6, 8)), Image.new("RGB", (800, 600), (6, 6, 8))
    from PIL import ImageDraw
    ImageDraw.Draw(a).ellipse((100, 100, 220, 220), fill=(35, 35, 30))
    ImageDraw.Draw(b).rectangle((500, 300, 700, 420), fill=(30, 30, 40))
    assert not media.same_picture(media.fingerprint(a), media.fingerprint(b))


def test_receipts_differing_only_in_the_amount_are_not_the_same():
    from PIL import ImageDraw, ImageFont
    def receipt(total):
        img = Image.new("RGB", (600, 900), "white")
        d = ImageDraw.Draw(img)
        font = ImageFont.load_default(34)
        for y, t in ((60, "FRESH MART"), (200, "Milk"), (260, "Bread"), (500, f"TOTAL  {total}")):
            d.text((80, y), t, font=font, fill="black")
        return img
    assert not media.same_picture(media.fingerprint(receipt(517)), media.fingerprint(receipt(893)))


def test_iphone_photo_can_be_read(folder):
    p = folder / "IMG_1.heic"
    picture(3).save(p)
    assert max(media.photo_preview(p, 128).size) == 128


def test_powerpoint_documents_are_supported_and_readable(folder):
    import zipfile
    from app import pdf_utils, thumbs

    pptx = folder / "deck.pptx"
    slide_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
        ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<p:cSld><p:spTree><p:sp><p:txBody>'
        '<a:p><a:r><a:t>Quarterly </a:t></a:r><a:r><a:t>Review</a:t></a:r></a:p>'
        '<a:p><a:r><a:t>Revenue grew 20%</a:t></a:r></a:p>'
        '</p:txBody></p:sp></p:spTree></p:cSld></p:sld>'
    )
    with zipfile.ZipFile(pptx, "w") as zf:
        zf.writestr("ppt/slides/slide1.xml", slide_xml)
        zf.writestr("ppt/slides/slide2.xml", slide_xml.replace("Quarterly ", "Annual "))

    ppt = folder / "legacy.ppt"
    ppt.write_bytes(b"\x00\x01" + "Project Kickoff Presentation".encode("utf-16-le") + b"\x00\x00")

    for p in (pptx, ppt):
        assert media.kind_of(p) == "document"
        assert p.suffix in media.SUPPORTED
        assert thumbs.thumb(p).is_file()

    text, pages = pdf_utils.read_file(pptx)
    assert pages == 2
    assert "Quarterly Review" in text and "Revenue grew 20%" in text and "Annual Review" in text

    ppt_text, ppt_pages = pdf_utils.read_file(ppt)
    assert ppt_pages == 1
    assert "Project Kickoff Presentation" in ppt_text


def test_speech_model_loads_locally_when_cached_and_only_downloads_when_missing(folder, monkeypatch):
    import sys
    import types

    calls = []

    class FakeSeg:
        text = "hello world"

    class FakeWhisper:
        def __init__(self, name, **kw):
            calls.append((name, kw.get("local_files_only")))
            if kw.get("local_files_only") and not (
                media.DATA / "models" / "models--Systran--faster-whisper-small" / "snapshots" / "rev1" / "model.bin"
            ).exists():
                raise FileNotFoundError("not cached")

        def transcribe(self, audio, **kw):
            return [FakeSeg()], None

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisper))
    monkeypatch.setattr(media, "DATA", folder)
    monkeypatch.setattr(media, "_speech_model", None)

    wav = make_audio(folder / "note.wav", freq=300)
    assert not media.speech_model_cached()
    assert media.transcribe(wav) == "hello world"
    assert calls == [("small", True), ("small", False)]  # tried local first, downloaded once

    # Second call in same session reuses in-memory model
    assert media.speech_model_cached()
    assert media.transcribe(wav) == "hello world"
    assert len(calls) == 2

    # Simulate restart with cached model.bin on disk: loads local_files_only=True with zero download
    snap = folder / "models" / "models--Systran--faster-whisper-small" / "snapshots" / "rev1"
    snap.mkdir(parents=True)
    (snap / "model.bin").write_bytes(b"weights")
    monkeypatch.setattr(media, "_speech_model", None)
    calls.clear()
    assert media.speech_model_cached()
    assert media.transcribe(wav) == "hello world"
    assert calls == [("small", True)]
