"""Sort PDFs into category folders based on their content.

Usage:
    python sort_pdfs.py <folder>            # dry run: shows what would happen
    python sort_pdfs.py <folder> --apply    # actually moves files
    python sort_pdfs.py <folder> --undo     # moves files back using the last log

Category sub-folders are created inside one parent folder
(default: <folder>/Sorted_PDFs; change with --output <path>).

Each file is classified by:
  1. An explicit "Document category: X" line, if present.
  2. Keyword scoring on the extracted text (title/first lines weigh more).
  3. Keyword scoring on the filename.
Files with no extractable text (scanned images) go to "_Needs_Review_Scanned";
files with no confident match go to "_Needs_Review".
A CSV log (sort_log.csv) is written in the folder for every --apply run.
"""
import argparse
import csv
import re
import shutil
import sys
from pathlib import Path

from pypdf import PdfReader

# Category -> keywords. Multi-word phrases count more than single words.
CATEGORIES = {
    "Resumes_CVs": ["curriculum vitae", "resume", "cv", "skills", "experience",
                    "education", "projects", "references available", "profile"],
    "Bank_Statements": ["bank statement", "account summary", "statement period",
                        "opening balance", "closing balance", "account holder",
                        "total credits", "total debits", "account ending"],
    "Certificates": ["certificate", "certificate of completion", "presented to",
                     "certify", "certificate id", "awarded", "completion date"],
    "Utility_Bills": ["electricity bill", "water bill", "gas bill", "utility",
                      "units consumed", "kwh", "consumer id", "billing month",
                      "due date", "amount due", "broadband", "mobile bill"],
    "Invoices": ["tax invoice", "invoice", "invoice number", "bill to", "gst",
                 "grand total", "unit price", "supplier", "quantity"],
    "Receipts": ["payment receipt", "receipt", "receipt no", "amount paid",
                 "paid by", "received by", "payment method", "status paid"],
    "Offer_Letters_Employment": ["offer letter", "letter of engagement",
                                 "appointment letter", "joining", "start date",
                                 "compensation", "salary", "reporting to",
                                 "candidate", "role", "employment"],
    "Insurance": ["insurance", "policy schedule", "policyholder", "sum insured",
                  "premium", "nominee", "coverage period", "insured members",
                  "policy reference"],
    "Travel": ["travel itinerary", "itinerary", "traveller", "traveler",
               "departure", "return", "boarding pass", "pnr", "booking",
               "flight", "hotel", "trip"],
    "Meeting_Notes": ["meeting notes", "minutes of meeting", "attendees",
                      "action items", "action 1", "agenda", "next meeting",
                      "decision", "discussion"],
}

CATEGORY_ALIASES = {  # "Document category: X" value -> folder
    "resume": "Resumes_CVs", "cv": "Resumes_CVs",
    "bank statement": "Bank_Statements",
    "certificate": "Certificates",
    "utility bill": "Utility_Bills",
    "invoice": "Invoices",
    "receipt": "Receipts",
    "offer letter": "Offer_Letters_Employment",
    "insurance": "Insurance",
    "travel document": "Travel",
    "meeting notes": "Meeting_Notes",
}

REVIEW = "_Needs_Review"
SCANNED = "_Needs_Review_Scanned"
LOG_NAME = "sort_log.csv"
MIN_SCORE = 3


def extract_text(path: Path, max_pages: int = 3) -> str:
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                return ""
        pages = reader.pages[:max_pages]
        return "\n".join((p.extract_text() or "") for p in pages)
    except Exception as e:
        print(f"  ! could not read {path.name}: {e}", file=sys.stderr)
        return ""


def score(text: str, weight_head: str = "") -> dict:
    text = text.lower()
    head = weight_head.lower()
    scores = {}
    for cat, kws in CATEGORIES.items():
        s = 0
        for kw in kws:
            pat = r"\b" + re.escape(kw) + r"\b"
            w = 2 if " " in kw else 1
            if re.search(pat, text):
                s += w
            if head and re.search(pat, head):
                s += 2 * w  # title / first lines count extra
        scores[cat] = s
    return scores


def classify(path: Path):
    text = extract_text(path)
    clean = text.strip()

    m = re.search(r"document category\s*:?\s*([^\n]+)", clean, re.I)
    if m:
        key = m.group(1).strip().lower()
        if key in CATEGORY_ALIASES:
            return CATEGORY_ALIASES[key], "explicit label"

    if len(clean) < 20:
        # No text layer: try filename, otherwise mark as scanned.
        fn = re.sub(r"[_\-.]+", " ", path.stem)
        s = score(fn)
        best = max(s, key=s.get)
        if s[best] >= 1:
            return best, "filename only (no text)"
        return SCANNED, "no extractable text"

    head = "\n".join(clean.splitlines()[:4])
    s = score(clean, head)
    fn = re.sub(r"[_\-.]+", " ", path.stem)
    for cat, v in score(fn).items():
        s[cat] += v
    ranked = sorted(s.items(), key=lambda kv: kv[1], reverse=True)
    (best, top), (_, second) = ranked[0], ranked[1]
    if top < MIN_SCORE or top == second:
        return REVIEW, f"low confidence ({ranked[0][0]}={top}, {ranked[1][0]}={second})"
    return best, f"keywords score {top} (next {second})"


def unique_dest(dest: Path) -> Path:
    if not dest.exists():
        return dest
    i = 1
    while True:
        cand = dest.with_name(f"{dest.stem} ({i}){dest.suffix}")
        if not cand.exists():
            return cand
        i += 1


def run(folder: Path, apply: bool, out: Path):
    pdfs = sorted(p for p in folder.iterdir()
                  if p.is_file() and p.suffix.lower() == ".pdf")
    if not pdfs:
        print("No PDFs found in top level of", folder)
        return
    rows, counts = [], {}
    for p in pdfs:
        cat, why = classify(p)
        counts[cat] = counts.get(cat, 0) + 1
        dest = unique_dest(out / cat / p.name)
        print(f"{p.name:45s} -> {cat:28s} [{why}]")
        rows.append((str(p), str(dest), cat, why))
        if apply:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(dest))

    print("\nSummary:")
    for cat, n in sorted(counts.items()):
        print(f"  {cat:28s} {n}")
    print(f"  {'TOTAL':28s} {len(pdfs)}")

    if apply:
        with open(folder / LOG_NAME, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["original_path", "new_path", "category", "reason"])
            w.writerows(rows)
        print(f"\nMoved. Log written to {folder / LOG_NAME} (use --undo to revert).")
    else:
        print("\nDry run only. Re-run with --apply to move files.")


def undo(folder: Path):
    log = folder / LOG_NAME
    if not log.exists():
        print("No log found:", log)
        return
    with open(log, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        src, orig = Path(r["new_path"]), Path(r["original_path"])
        if src.exists() and not orig.exists():
            shutil.move(str(src), str(orig))
    dirs = {Path(r["new_path"]).parent for r in rows}
    dirs |= {d.parent for d in dirs if d.parent != folder}
    for d in sorted(dirs, key=lambda x: len(x.parts), reverse=True):
        if d.exists() and not any(d.iterdir()):
            d.rmdir()
    log.unlink()
    print(f"Restored {len(rows)} files.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--undo", action="store_true")
    ap.add_argument("--output", type=Path, default=None,
                    help="parent folder for category sub-folders "
                         "(default: <folder>/Sorted_PDFs)")
    a = ap.parse_args()
    if not a.folder.is_dir():
        print(f'Folder not found: "{a.folder}"\n'
              'Check the path: in File Explorer, right-click your PDF folder, '
              'choose "Copy as path", and paste it into the command.')
        sys.exit(1)
    if a.undo:
        undo(a.folder)
    else:
        run(a.folder, a.apply, a.output or a.folder / "Sorted_PDFs")
