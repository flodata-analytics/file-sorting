"""Free, offline classifier: keyword scoring (same rules as sort_pdfs.py)."""
import re
from pathlib import Path

REVIEW = "_Needs_Review"

CATEGORIES = {
    "Resumes_CVs": ["curriculum vitae", "resume", "cv", "biodata", "skills", "technical skills", "key skills",
                    "experience", "work experience", "professional experience", "education",
                    "educational qualification", "academic qualification", "projects", "internship",
                    "career objective", "objective", "professional summary", "profile summary",
                    "achievements", "hobbies", "languages known", "linkedin", "references available",
                    "profile", "declaration"],
    "Bank_Statements": ["bank statement", "account summary", "statement period",
                        "opening balance", "closing balance", "account holder",
                        "total credits", "total debits", "account ending",
                        "ledger", "general ledger", "cash book", "bank reconciliation", "txn date",
                        "transaction date", "withdrawal", "deposit"],
    "Certificates": ["certificate", "certificate of completion", "presented to",
                     "certify", "certificate id", "awarded", "completion date"],
    "Utility_Bills": ["electricity bill", "water bill", "gas bill", "utility",
                      "units consumed", "kwh", "consumer id", "billing month",
                      "due date", "amount due", "broadband", "mobile bill"],
    "Invoices": ["tax invoice", "invoice", "invoice number", "invoice no", "invoice date", "proforma invoice",
                 "bill to", "ship to", "bill of supply", "gst", "gstin", "hsn", "sac", "cgst", "sgst", "igst",
                 "taxable value", "place of supply", "amount in words", "sub total", "subtotal",
                 "grand total", "unit price", "rate", "qty", "quantity", "supplier", "buyer", "seller",
                 "payment terms", "purchase order", "quotation", "credit note", "debit note",
                 "price list", "rate list", "rate card", "item code", "sku"],
    "Receipts": ["payment receipt", "receipt", "receipt no", "amount paid",
                 "paid by", "received by", "payment method", "status paid"],
    "Offer_Letters_Employment": ["offer letter", "letter of engagement",
                                 "appointment letter", "joining", "start date",
                                 "compensation", "salary", "reporting to",
                                 "candidate", "role", "employment",
                                 "attendance", "attendance sheet", "payroll", "salary sheet", "employee id",
                                 "emp code", "basic salary", "net pay", "leave balance"],
    "Insurance": ["insurance", "policy schedule", "policyholder", "sum insured",
                  "premium", "nominee", "coverage period", "insured members",
                  "policy reference"],
    "Travel": ["travel itinerary", "itinerary", "traveller", "traveler",
               "departure", "return", "boarding pass", "pnr", "booking",
               "flight", "hotel", "trip"],
    "Meeting_Notes": ["meeting notes", "minutes of meeting", "attendees",
                      "action items", "action 1", "agenda", "next meeting",
                      "decision", "discussion"],
    "Maps_and_Plans": ["map", "maps", "location map", "route map", "key map", "key plan", "site plan",
                       "layout plan", "master plan", "floor plan", "ground floor plan", "zoning", "land use",
                       "survey no", "survey number", "khasra", "khasra no", "plot no", "plot area", "sector",
                       "scale", "not to scale", "north", "legend", "latitude", "longitude", "coordinates",
                       "boundary", "road width", "setback", "site area"],
    "Government_Notices": ["government of", "govt of", "government", "govt", "ministry of", "department of",
                           "directorate", "notification", "circular", "office order", "office memorandum",
                           "gazette", "public notice", "notice", "order no", "memo no", "under section",
                           "hereby notified", "is hereby", "by order of", "in exercise of the powers",
                           "competent authority", "municipal corporation", "nagar nigam", "development authority",
                           "collector", "collectorate", "tehsil", "panchayat", "district magistrate",
                           "right to information", "rti", "secretary to the government",
                           "भारत सरकार", "सरकार", "अधिसूचना", "परिपत्र", "आदेश", "कार्यालय", "सूचना"],
}
MIN_SCORE = 3


def _score(text: str, head: str = "") -> dict:
    text, head = text.lower(), head.lower()
    out = {}
    for cat, kws in CATEGORIES.items():
        s = 0
        for kw in kws:
            # whole words only; lookarounds (not \b) so Hindi words ending in a vowel sign also match
            pat = r"(?<!\w)" + re.escape(kw) + r"(?!\w)"
            w = 2 if " " in kw else 1
            if re.search(pat, text):
                s += w
            if head and re.search(pat, head):
                s += 2 * w
        out[cat] = s
    return out


def classify(path: Path, text: str) -> tuple[str, str]:
    """Returns (folder, reason)."""
    clean = text.strip()
    fn = re.sub(r"[_\-.]+", " ", path.stem)
    if len(clean) < 20:
        s = _score(fn)
        best = max(s, key=s.get)
        return (best, "filename only (no text)") if s[best] >= 1 else (REVIEW, "no readable text")
    s = _score(clean, "\n".join(clean.splitlines()[:4]))
    for cat, v in _score(fn).items():
        s[cat] += v
    ranked = sorted(s.items(), key=lambda kv: kv[1], reverse=True)
    (best, top), (_, second) = ranked[0], ranked[1]
    if top < MIN_SCORE or top == second:
        return REVIEW, "no category matched clearly"
    return best, f"matched {best.replace('_', ' ').lower()} keywords"


def classify_media(name: str, kind: str, info: dict | None = None) -> tuple[str | None, str]:
    """Photos, videos and audio without Claude: file name and stored details only.
    Returns (default folder key, reason), or (None, reason) for the kind's catch-all folder."""
    words = " " + re.sub(r"[_\-.()]+", " ", Path(name).stem).lower() + " "
    screen = re.search(r"screen ?shot|screen ?record", words)
    if kind == "photo":
        return ("p_screenshots", "screenshot by its name") if screen else (None, "keywords cannot see pictures")
    if kind == "video":
        return ("v_screen", "screen recording by its name") if screen else (None, "keywords cannot see videos")
    info = info or {}
    genre = info.get("genre", "").lower()
    if re.search(r" call |call ?rec", words):
        return "a_calls", "call recording by its name"
    if re.search(r"podcast|audio ?book", genre + words):
        return "a_podcasts", "podcast or audiobook by its details"
    if re.search(r"lecture|lesson| class |seminar|meeting|interview", words):
        return "a_lectures", "talk by its name"
    if re.search(r"^ ptt |^ aud \d|voice|whatsapp (audio|ptt)", words) or name.lower().endswith(".opus"):
        return "a_voice", "voice note by its name"
    if info.get("artist") or info.get("album"):
        return "a_music", "has artist or album details"
    return None, "no helpful name or details"
