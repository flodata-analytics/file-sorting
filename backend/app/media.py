"""Reading photos, videos and audio. Originals are only ever read; nothing here leaves the computer."""
import os
import threading
import zlib
from pathlib import Path

from PIL import Image, ImageOps

from .paths import DATA
from .pdf_utils import SUPPORTED as DOCUMENTS

PHOTO = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
VIDEO = {".mp4", ".mov", ".m4v", ".3gp", ".avi", ".mkv", ".webm"}
AUDIO = {".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg", ".opus"}
SUPPORTED = DOCUMENTS | PHOTO | VIDEO | AUDIO
MEDIA_KINDS = ("photo", "video", "audio")

try:  # iPhone photos
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass


def kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    return "photo" if ext in PHOTO else "video" if ext in VIDEO else "audio" if ext in AUDIO else "document"


# ---------------------------------------------------------------- photos and videos

def photo_preview(path: Path, size: int) -> Image.Image:
    """A small upright RGB copy (long side = size). Raises if the file cannot be read."""
    with Image.open(path) as im:
        im.draft("RGB", (size * 2, size * 2))  # much faster for large JPEGs
        out = ImageOps.exif_transpose(im)
        if out.mode in ("RGBA", "LA", "P"):  # see-through areas would otherwise turn black
            rgba = out.convert("RGBA")
            out = Image.new("RGB", rgba.size, "white")
            out.paste(rgba, mask=rgba.getchannel("A"))
        out = out.convert("RGB")
    out.thumbnail((size, size))
    return out


def video_frames(path: Path, count: int, size: int) -> tuple[list[Image.Image], float]:
    """`count` upright frames spread through the video (10% to 90%), and its length in seconds."""
    import av
    frames = []
    with av.open(str(path)) as c:
        if not c.streams.video:
            raise ValueError("no picture in this video")
        stream = c.streams.video[0]
        seconds = (c.duration or 0) / av.time_base
        start = float((stream.start_time or 0) * stream.time_base)
        for i in range(count):
            at = start + seconds * (0.5 if count == 1 else 0.1 + 0.8 * i / (count - 1))
            try:
                c.seek(int(at / stream.time_base), stream=stream)
            except av.FFmpegError:
                c.seek(0)
            found = None
            for n, frame in enumerate(c.decode(stream)):
                found = frame
                if frame.time is None or frame.time >= at or n >= 600:
                    break
            if found is None:
                continue
            img = found.to_image()
            turn = getattr(found, "rotation", 0)  # phones store portrait videos sideways
            if turn:
                img = img.rotate(turn, expand=True)
            img.thumbnail((size, size))
            frames.append(img.convert("RGB"))
    if not frames:
        raise ValueError("no frames could be read")
    return frames, seconds


def fingerprint(img: Image.Image) -> tuple[int, bytes]:
    """(256-bit difference hash, packed 256x256 copy) of a picture, to spot resized or re-saved copies."""
    small = img.convert("L").resize((17, 16), Image.LANCZOS).tobytes()
    bits = 0
    for y in range(16):
        for x in range(16):
            bits = (bits << 1) | (small[y * 17 + x] > small[y * 17 + x + 1])
    return bits, zlib.compress(img.convert("RGB").resize((256, 256), Image.LANCZOS).tobytes(), 1)


def same_picture(a: tuple[int, bytes], b: tuple[int, bytes]) -> bool:
    """Strict on purpose: similar screenshots, receipts or burst shots must not count as copies.
    Every small 8x8 area has to match, so one changed number is enough to keep two pictures apart."""
    if (a[0] ^ b[0]).bit_count() > 12:
        return False
    import numpy as np
    x, y = (np.frombuffer(zlib.decompress(v[1]), np.uint8).astype(np.int16) for v in (a, b))
    diff = np.abs(x - y).reshape(256, 256, 3).max(axis=2)
    # re-saved copies differ by under 30 in their worst area; a changed digit by over 80
    return float(diff.reshape(32, 8, 32, 8).mean(axis=(1, 3)).max()) <= 45


# ---------------------------------------------------------------- audio

def audio_info(path: Path) -> dict:
    info = {"title": "", "artist": "", "album": "", "genre": "", "duration": 0.0}
    try:
        import mutagen
        f = mutagen.File(str(path), easy=True)
        if f is not None:
            info["duration"] = float(getattr(f.info, "length", 0) or 0)
            for key in ("title", "artist", "album", "genre"):
                value = (f.tags or {}).get(key)
                if isinstance(value, list) and value:
                    info[key] = " ".join(str(value[0]).split())[:120]
    except Exception:  # damaged tags must not stop a sort
        pass
    if not info["duration"]:
        try:
            import av
            with av.open(str(path)) as c:
                if c.streams.audio:
                    info["duration"] = (c.duration or 0) / av.time_base
        except Exception:
            pass
    return info


def tags_enough(info: dict) -> bool:
    """Details good enough to sort on without listening."""
    return bool(info["artist"] and (info["album"] or info["genre"]))


class SpeechUnavailable(Exception):
    pass


SPEECH_MODEL = "small"  # multilingual; about 500 MB, downloaded once into DATA/models
_speech_lock = threading.Lock()  # one file at a time: the model already uses several processor cores
_speech_model = None


def speech_model_cached() -> bool:
    """True when the speech model is already loaded in memory or cached in DATA/models."""
    if _speech_model is not None:
        return True
    return any((DATA / "models").glob(f"models--*faster-whisper-{SPEECH_MODEL}*/snapshots/*/model.bin"))


def _first_seconds(path: Path, seconds: int):
    """The start of the audio as 16 kHz mono numbers, without decoding the rest of a long file."""
    import av
    import numpy as np
    rate, chunks, have = 16000, [], 0
    with av.open(str(path)) as c:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
        for frame in c.decode(audio=0):
            for out in resampler.resample(frame):
                chunk = out.to_ndarray().reshape(-1)
                chunks.append(chunk)
                have += len(chunk)
            if have >= rate * seconds:
                break
    if not chunks:
        return None
    return np.concatenate(chunks)[: rate * seconds].astype(np.float32) / 32768.0


def transcribe(path: Path, seconds: int = 60) -> str:
    """What is said at the start of the file ('' when nothing). Raises SpeechUnavailable without the model."""
    global _speech_model
    try:
        audio = _first_seconds(path, seconds)
    except Exception:
        return ""
    if audio is None:
        return ""
    with _speech_lock:
        if _speech_model is None:
            try:
                os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
                os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
                from faster_whisper import WhisperModel
                models_dir = DATA / "models"
                models_dir.mkdir(parents=True, exist_ok=True)
                try:
                    _speech_model = WhisperModel(SPEECH_MODEL, device="cpu", compute_type="int8",
                                                 download_root=str(models_dir), local_files_only=True)
                except Exception:
                    _speech_model = WhisperModel(SPEECH_MODEL, device="cpu", compute_type="int8",
                                                 download_root=str(models_dir), local_files_only=False)
            except Exception as e:
                raise SpeechUnavailable(str(e)) from e
        try:
            segments, _ = _speech_model.transcribe(audio, vad_filter=True, beam_size=1,
                                                   condition_on_previous_text=False)
            return " ".join(" ".join(s.text for s in segments).split())
        except Exception:
            return ""
