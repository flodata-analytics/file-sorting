"""Small helpers for reading PDFs. Originals are only ever read."""
import hashlib
from pathlib import Path

from pypdf import PdfReader


def sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def read_pdf(path: Path, max_pages: int = 3) -> tuple[str, int]:
    """(text of the first few pages, page count). Text is '' for scanned or unreadable PDFs."""
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                return "", 0
        pages = len(reader.pages)
        text = "\n".join((p.extract_text() or "") for p in reader.pages[:max_pages])
        return text, pages
    except Exception:
        return "", 0


def squash(text: str) -> str:
    """Whitespace-normalised text, for prompts and same-text duplicate checks."""
    return " ".join(text.split())
