"""Small first-page previews for the dashboard animation. Originals are only read; previews are cached in work/thumbs."""
import hashlib
import threading
from pathlib import Path

import pypdfium2 as pdfium

CACHE = Path(__file__).resolve().parent.parent / "work" / "thumbs"
WIDTH = 72            # px: sharp enough for the 28 px card tiles on high-DPI screens, ~2-4 KB each
_lock = threading.Lock()  # pdfium is not thread-safe


# Word, Excel and CSV files are not drawn page by page: they get one coloured badge per file type.
BADGES = {".docx": ("DOCX", (43, 87, 154)), ".doc": ("DOC", (43, 87, 154)), ".xlsx": ("XLSX", (33, 115, 70)),
          ".xlsm": ("XLSM", (33, 115, 70)), ".xls": ("XLS", (33, 115, 70)), ".csv": ("CSV", (22, 128, 110))}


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
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    img.save(tmp, "JPEG", quality=85)
    tmp.replace(out)
    return out


def thumb(path: Path) -> Path | None:
    """JPEG of page 1, made once and cached. None if the PDF can't be drawn (encrypted, broken)."""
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
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        img.save(tmp, "JPEG", quality=70, optimize=True)
        tmp.replace(out)
        return out
