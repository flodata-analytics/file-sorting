"""Small helpers for reading documents (PDF, Word, PowerPoint, Excel, CSV). Originals are only ever read."""
import csv
import hashlib
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from pypdf import PdfReader

# Document types. Photo, video and audio types are in media.py. Anything else in the folder is left alone.
SUPPORTED = {".pdf", ".docx", ".doc", ".pptx", ".pptm", ".ppt", ".xlsx", ".xlsm", ".xls", ".csv"}
MAX_CHARS = 6000  # enough to judge a document; Claude sees at most 1500 of it anyway


def sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def read_file(path: Path, max_pages: int = 3) -> tuple[str, int]:
    """(text from the start of the document, page or sheet count). Text is '' when nothing readable is found."""
    reader = _READERS.get(path.suffix.lower())
    if not reader:
        return "", 0
    try:
        text, pages = reader(path, max_pages)
        return text[:MAX_CHARS], pages
    except Exception:
        return "", 0


def read_pdf(path: Path, max_pages: int = 3) -> tuple[str, int]:
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            return "", 0
    pages = len(reader.pages)
    return "\n".join((p.extract_text() or "") for p in reader.pages[:max_pages]), pages


def read_docx(path: Path, _max_pages: int) -> tuple[str, int]:
    import docx  # python-docx
    d = docx.Document(str(path))
    lines, size = [], 0
    for p in d.paragraphs:
        if p.text.strip():
            lines.append(p.text)
            size += len(p.text)
            if size > MAX_CHARS:
                break
    if size < MAX_CHARS:  # invoices and forms often keep their text in tables
        for t in d.tables:
            for row in t.rows:
                cells = []
                for c in row.cells:
                    if c.text.strip() and c.text not in cells:  # merged cells repeat their text
                        cells.append(c.text.strip())
                if cells:
                    lines.append(" | ".join(cells))
                    size += len(lines[-1])
            if size > MAX_CHARS:
                break
    return "\n".join(lines), 1


def _sheet_text(name: str, rows) -> tuple[list[str], int]:
    lines, size = [f"[Sheet: {name}]"], 0
    for i, row in enumerate(rows):
        if i >= 80 or size > MAX_CHARS:
            break
        cells = [str(v).strip() for v in row if v is not None and str(v).strip()]
        if cells:
            lines.append(" | ".join(cells))
            size += len(lines[-1])
    return lines, size


def read_xlsx(path: Path, _max_pages: int) -> tuple[str, int]:
    from openpyxl import load_workbook
    wb = load_workbook(str(path), read_only=True, data_only=True)
    try:
        lines, size = [], 0
        for ws in wb.worksheets[:5]:
            got, n = _sheet_text(ws.title, ws.iter_rows(values_only=True))
            lines += got
            size += n
            if size > MAX_CHARS:
                break
        return "\n".join(lines), len(wb.sheetnames)
    finally:
        wb.close()


def read_xls(path: Path, _max_pages: int) -> tuple[str, int]:
    import xlrd
    wb = xlrd.open_workbook(str(path), on_demand=True)
    try:
        lines, size = [], 0
        for i in range(min(wb.nsheets, 5)):
            sh = wb.sheet_by_index(i)
            got, n = _sheet_text(sh.name, (sh.row_values(r) for r in range(min(sh.nrows, 80))))
            lines += got
            size += n
            if size > MAX_CHARS:
                break
        return "\n".join(lines), wb.nsheets
    finally:
        wb.release_resources()


def read_csv(path: Path, _max_pages: int) -> tuple[str, int]:
    raw = path.open("rb").read(64 * 1024)
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            data = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(data[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    lines, _ = _sheet_text(path.stem, csv.reader(io.StringIO(data), dialect))
    return "\n".join(lines[1:]), 1


_DOC_RUN = re.compile(r"[\w][\w .,:;/&@#%()'\"₹$€£+\-]{3,}")


_SLIDE_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")


def read_pptx(path: Path, _max_pages: int) -> tuple[str, int]:
    """PowerPoint (.pptx/.pptm). Reads slide text directly from the presentation XML."""
    with zipfile.ZipFile(path) as zf:
        slides = sorted(
            ((int(m.group(1)), name) for name in zf.namelist() if (m := _SLIDE_RE.match(name))),
            key=lambda item: item[0],
        )
        if not slides:
            return "", 0
        lines, size = [], 0
        for num, name in slides:
            root = ET.fromstring(zf.read(name))
            slide_lines = []
            for p in root.iter():
                if not p.tag.endswith("}p"):
                    continue
                text = "".join(t.text for t in p.iter() if t.tag.endswith("}t") and t.text).strip()
                if text:
                    slide_lines.append(text)
            if slide_lines:
                lines.append(f"[Slide {num}]")
                lines.extend(slide_lines)
                size += sum(len(s) for s in slide_lines)
            if size > MAX_CHARS:
                break
        return "\n".join(lines), len(slides)


def _read_legacy_office(path: Path) -> tuple[str, int]:
    """Old Word/PowerPoint (.doc/.ppt, 1997-2003). Pulls readable text runs out of the binary file.
    Office stores this text either as 2-byte (UTF-16) or 1-byte characters, so both are tried."""
    raw = path.open("rb").read(4 * 1024 * 1024)
    found = []
    for chunk in (raw.decode("utf-16-le", "ignore"), raw[1:].decode("utf-16-le", "ignore"), raw.decode("cp1252", "ignore")):
        runs = [m.group(0).strip() for m in _DOC_RUN.finditer(chunk)]
        found.append([r for r in runs if len(r) >= 6 and sum(ch.isalpha() for ch in r) >= len(r) * 0.6])
    best = max(found, key=lambda rs: sum(map(len, rs)))
    return "\n".join(best), 1


def read_doc(path: Path, _max_pages: int) -> tuple[str, int]:
    """Old Word (.doc, 1997-2003)."""
    return _read_legacy_office(path)


def read_ppt(path: Path, _max_pages: int) -> tuple[str, int]:
    """Old PowerPoint (.ppt, 1997-2003)."""
    return _read_legacy_office(path)


_READERS = {".pdf": read_pdf, ".docx": read_docx, ".doc": read_doc, ".pptx": read_pptx, ".pptm": read_pptx,
            ".ppt": read_ppt, ".xlsx": read_xlsx, ".xlsm": read_xlsx, ".xls": read_xls, ".csv": read_csv}


def squash(text: str) -> str:
    """Whitespace-normalised text, for prompts and same-text duplicate checks."""
    return " ".join(text.split())
