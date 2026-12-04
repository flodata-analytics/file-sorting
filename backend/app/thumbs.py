"""Small first-page previews for the dashboard animation. Originals are only read; previews are cached in work/thumbs."""
import hashlib
import threading
from pathlib import Path

import pypdfium2 as pdfium

CACHE = Path(__file__).resolve().parent.parent / "work" / "thumbs"
WIDTH = 72            # px: sharp enough for the 28 px card tiles on high-DPI screens, ~2-4 KB each
_lock = threading.Lock()  # pdfium is not thread-safe


def thumb(path: Path) -> Path | None:
    """JPEG of page 1, made once and cached. None if the PDF can't be drawn (encrypted, broken)."""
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
