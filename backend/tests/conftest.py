"""Sample media files made on the spot, so no real documents or pictures are ever needed for tests."""
import os
import sys
import tempfile
from pathlib import Path

# the app writes its folder list, previews and speech model under DATA: keep tests out of the real one
os.environ["SORTER_DATA"] = tempfile.mkdtemp(prefix="sortify-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import av
import numpy as np
import pytest
from PIL import Image, ImageDraw


def picture(seed: int, size=(640, 480)) -> Image.Image:
    """A picture with large random blocks: two seeds look clearly different."""
    rnd = np.random.default_rng(seed)
    return Image.fromarray(rnd.integers(0, 256, (6, 8, 3), dtype=np.uint8)).resize(size, Image.NEAREST)


def screen(text_rows: list[int]) -> Image.Image:
    """Two app screens that differ only in a few lines of 'text'."""
    img = Image.new("RGB", (400, 800), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 400, 80), fill=(30, 30, 120))
    for y in text_rows:
        d.rectangle((30, y, 360, y + 14), fill=(40, 40, 40))
    return img


def make_video(path: Path, seconds: int = 3, fps: int = 10) -> Path:
    with av.open(str(path), "w") as c:
        s = c.add_stream("mpeg4", rate=fps)
        s.width, s.height, s.pix_fmt = 320, 240, "yuv420p"
        for i in range(seconds * fps):
            frame = av.VideoFrame.from_image(picture(i // fps, (320, 240)))
            c.mux(s.encode(frame))
        c.mux(s.encode())
    return path


def make_audio(path: Path, seconds: float = 2.0, tags: dict | None = None, freq: int = 440) -> Path:
    rate = 44100
    t = np.arange(int(rate * seconds)) / rate
    wave = (np.sin(2 * np.pi * freq * t) * 8000).astype(np.int16).reshape(1, -1)
    with av.open(str(path), "w") as c:
        s = c.add_stream("mp3" if path.suffix == ".mp3" else "pcm_s16le", rate=rate, layout="mono")
        frame = av.AudioFrame.from_ndarray(wave, format="s16", layout="mono")
        frame.sample_rate = rate
        for packet in s.encode(frame):
            c.mux(packet)
        for packet in s.encode(None):
            c.mux(packet)
    if tags:
        from mutagen.easyid3 import EasyID3
        from mutagen.id3 import ID3NoHeaderError
        try:
            audio = EasyID3(str(path))
        except ID3NoHeaderError:
            audio = EasyID3()
        audio.update(tags)
        audio.save(str(path))
    return path


@pytest.fixture
def folder(tmp_path) -> Path:
    d = tmp_path / "stuff"
    d.mkdir()
    return d
