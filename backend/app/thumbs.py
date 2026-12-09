"""Small previews (first page, picture or video frame) for the dashboard animation. Originals are only read; previews are cached in work/thumbs."""
import hashlib
import threading
from pathlib import Path

import pypdfium2 as pdfium

from .media import AUDIO, PHOTO, VIDEO, photo_preview, video_frames
from .paths import DATA

CACHE = DATA / "work" / "thumbs"
WIDTH = 72            # px: sharp enough for the 28 px card tiles on high-DPI screens, ~2-4 KB each
_lock = threading.Lock()  # pdfium is not thread-safe


# Word, PowerPoint, Excel and CSV files are not drawn page by page: they get one coloured badge per file type.
BADGES = {".docx": ("DOCX", (43, 87, 154)), ".doc": ("DOC", (43, 87, 154)),
          ".pptx": ("PPTX", (183, 71, 42)), ".pptm": ("PPTM", (183, 71, 42)), ".ppt": ("PPT", (183, 71, 42)),
          ".xlsx": ("XLSX", (33, 115, 70)), ".xlsm": ("XLSM", (33, 115, 70)), ".xls": ("XLS", (33, 115, 70)),
          ".csv": ("CSV", (22, 128, 110)), **{ext: (ext[1:].upper(), (126, 58, 162)) for ext in AUDIO}}


def badge(ext: str) -> Path | None:
    label, color = BADGES[ext]
    out = CACHE / f"badge-{label.lower()}-{WIDTH}.jpg"
    if out.exists():
        return out
    from PIL import Image, ImageDraw, ImageFont
    w, h = WIDTH, round(WIDTH * 1.32)
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    for i, y in enumerate(range(10, h - 34, 7)):  # grey "text lines" or "table rows"
        d.rectangle((8, y, w - 8 - (i % 3) * 9, y + 2), fill=(214, 214, 218))
    d.rectangle((0, h - 28, w, h), fill=color)
    try:
        font = ImageFont.truetype("arialbd.ttf", 15)
    except OSError:
        font = ImageFont.load_default()
    tw = d.textlength(label, font=font)
    d.text(((w - tw) / 2, h - 23), label, fill="white", font=font)
    return _save(img, out)


def _save(img, out: Path) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(f".{threading.get_ident()}.tmp")  # two requests may draw the same file at once
    img.save(tmp, "JPEG", quality=70, optimize=True)
    try:
        tmp.replace(out)
    except OSError:  # Windows: the other request got there first
        tmp.unlink(missing_ok=True)
    return out


def clear():
    """Remove cached preview thumbnails from earlier runs so they do not accumulate across folders."""
    if not CACHE.is_dir():
        return
    for p in list(CACHE.iterdir()):
        if p.is_file():
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass


def thumb(path: Path) -> Path | None:
    """JPEG of page 1, the picture or a video frame, made once and cached. None if it can't be drawn."""
    if path.suffix.lower() in BADGES:
        try:
            return badge(path.suffix.lower())
        except Exception:
            return None
    try:
        st = path.stat()
    except OSError:
        return None
    key = hashlib.sha1(f"{path.resolve()}|{st.st_mtime_ns}|{st.st_size}|{WIDTH}".encode()).hexdigest()
    out = CACHE / f"{key}.jpg"
    if out.exists():
        return out
    ext = path.suffix.lower()
    if ext in PHOTO or ext in VIDEO:
        try:
            img = photo_preview(path, WIDTH) if ext in PHOTO else video_frames(path, 1, WIDTH)[0][0]
            return _save(img, out)
        except Exception:
            return None
    with _lock:
        if out.exists():
            return out
        try:
            pdf = pdfium.PdfDocument(str(path))
            try:
                page = pdf[0]
                w, _ = page.get_size()
                img = page.render(scale=WIDTH / max(w, 1)).to_pil().convert("RGB")
                page.close()
            finally:
                pdf.close()
        except Exception:
            return None
        return _save(img, out)
