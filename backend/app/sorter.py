"""The sorting job: scan, find duplicates, read with Claude in batches, copy into folders.

Originals are never moved, renamed or deleted: the tool only makes sorted copies.
"""
import csv
import hashlib
import json
import os
import random
import re
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import claude_code, classify_keywords, media, sheets
from .paths import DATA, RESOURCES
from .media import MEDIA_KINDS, SUPPORTED, kind_of
from .pdf_utils import read_file, sha256, squash

CATEGORIES_FILE = DATA / "categories.json"
LOG_NAME = "sorted.csv"
# Progress, saved as it goes in the SORTED folder (never in the original one), so a stopped run can carry on.
PROGRESS_NAME = "sorter-progress.json"
SAVE_EVERY = 3.0  # seconds between progress saves while sorting
RECENT_PER_CARD = 24
BATCH = int(os.environ.get("SORTER_BATCH", 25))
WORKERS = int(os.environ.get("CLAUDE_WORKERS", 4))
DEMO_DELAY = float(os.environ.get("SORTER_DEMO_DELAY", "0") or 0)  # keyword mode: pause per file, to watch it

# photos and videos go to Claude as numbered sheets, two per call
SHEET_LAYOUT = {"photo": (16, 4), "video": (12, 2)}  # (cells per sheet, columns)
SHEETS_PER_CALL = 2
PREVIEW_PX = 384
KIND_DIRS = {"document": "Documents", "photo": "Photos", "video": "Videos", "audio": "Audio"}
KINDS = ("document", *MEDIA_KINDS)

DUP, REVIEW = "_duplicates", "_review"
# notes on a file that mean "Claude should look at this again when carrying on"
FAILED, FALLBACK = "claude failed", "sorted by keywords"
SPECIAL = {DUP: "_Duplicates", REVIEW: "_Needs_Review"}


# ---------------------------------------------------------------- folders

def load_categories() -> list[dict]:
    # categories.json is the person's own list (kept out of git); a fresh copy starts from the defaults
    path = CATEGORIES_FILE if CATEGORIES_FILE.exists() else RESOURCES / "categories.default.json"
    with open(path, encoding="utf-8") as f:
        cats = json.load(f)
    for c in cats:
        c.setdefault("kind", "document")  # lists saved before photos, videos and audio had no kind
    have = {c["kind"] for c in cats}
    return cats + [c for c in default_categories() if c["kind"] not in have]


def default_categories() -> list[dict]:
    with open(RESOURCES / "categories.default.json", encoding="utf-8") as f:
        return json.load(f)


def clean_categories(cats: list[dict]) -> list[dict]:
    out, seen = [], set()
    for c in cats:
        label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(c.get("label", ""))).replace("&", "and").strip(" .")
        if not label:
            continue
        key = re.sub(r"[^a-z0-9_]", "", str(c.get("key") or label).lower().replace(" ", "_"))[:40] or f"f{len(out)}"
        while key in seen or key in SPECIAL:
            key += "_"
        seen.add(key)
        kind = c.get("kind") if c.get("kind") in KINDS else "document"
        out.append({"key": key, "label": label[:50], "rule": str(c.get("rule", "")).strip()[:300], "kind": kind})
    if not out:
        raise ValueError("Keep at least one folder")
    return out


def save_categories(cats: list[dict]) -> list[dict]:
    cats = clean_categories(cats)
    CATEGORIES_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CATEGORIES_FILE, "w", encoding="utf-8") as f:
        json.dump(cats, f, indent=1)
    return cats


KEYWORD_CATEGORIES = [{"key": k.lower(), "label": k.replace("_", " "), "rule": "", "kind": "document"}
                      for k in classify_keywords.CATEGORIES]


def keyword_folders() -> list[dict]:
    """The fixed folders of Keywords mode: documents, then the standard photo, video and audio folders."""
    return (KEYWORD_CATEGORIES + [{"key": "other", "label": "Other", "rule": "", "kind": "document"}]
            + [c for c in default_categories() if c["kind"] != "document"])


# ---------------------------------------------------------------- scanning

def default_destination(source: Path) -> Path:
    return source.parent / f"{source.name} (sorted)"


def list_files(source: Path, recursive: bool = False, exclude: Path | None = None) -> list[Path]:
    items = source.rglob("*") if recursive else source.iterdir()
    out = []
    for p in items:
        try:
            if not (p.is_file() and p.suffix.lower() in SUPPORTED) or p.name.startswith("._"):
                continue
        except OSError:
            continue
        if exclude is not None and (p == exclude or exclude in p.parents):
            continue
        out.append(p)
    return sorted(out, key=lambda p: str(p).lower())


def scan(source: Path, recursive: bool, exclude: Path | None) -> dict:
    files = list_files(source, recursive, exclude)
    total = 0
    kinds: dict[str, int] = {}
    for p in files:
        kinds[kind_of(p)] = kinds.get(kind_of(p), 0) + 1
        try:
            total += p.stat().st_size
        except OSError:
            pass
    return {"count": len(files), "bytes": total, "kinds": kinds}


_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def safe_name(suggested: str, original: str) -> str:
    """Claude's suggested name made safe for Windows, with the original extension. '' means keep the original."""
    ext = Path(original).suffix
    stem = suggested.strip()
    if stem.lower().endswith(ext.lower()):
        stem = stem[: -len(ext)]
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", stem)   # characters Windows does not allow
    stem = re.sub(r"\s+", " ", stem).strip(" .")[:80].strip(" .")
    if not stem or stem.lower() in _RESERVED or stem.lower() == Path(original).stem.lower():
        return ""
    return stem + ext


def unique_dest(dest: Path) -> Path:
    if not dest.exists():
        return dest
    i = 1
    while True:
        cand = dest.with_name(f"{dest.stem} ({i}){dest.suffix}")
        if not cand.exists():
            return cand
        i += 1


def suggest(source: Path, recursive: bool, group_by: str, model: str = claude_code.MODEL) -> dict:
    """Ask Claude to propose folders from a random sample of files across all present types."""
    all_files = list_files(source, recursive, default_destination(source))
    rng = random.Random(7)
    doc_files = [p for p in all_files if kind_of(p) == "document"]
    sample = rng.sample(doc_files, min(60, len(doc_files)))
    items = []
    for i, p in enumerate(sample):
        text, pages = read_file(p, max_pages=1)
        items.append({"id": str(i), "name": p.name, "pages": pages, "text": squash(text), "path": str(p)})
    media_samples: dict[str, list[str]] = {}
    for k in MEDIA_KINDS:
        k_files = [p for p in all_files if kind_of(p) == k]
        if k_files:
            chosen = rng.sample(k_files, min(25, len(k_files)))
            media_samples[k] = [p.name for p in chosen]
    if not any(i["text"] for i in items) and not media_samples:
        raise ValueError("None of the sampled files has readable text or media, so there is nothing to suggest from.")
    folders, tin, tout, cost = claude_code.suggest_folders(items, group_by, model, media_samples=media_samples)
    folders = clean_categories(folders)
    if any(i["text"] for i in items) and not any(f["kind"] == "document" and f["key"] == "other" for f in folders):
        folders.append({"key": "other", "label": "Other", "rule": "anything that fits none of the folders above",
                        "kind": "document"})
    sampled = len(items) + sum(len(v) for v in media_samples.values())
    return {"folders": folders, "sampled": sampled, "tokens_in": tin, "tokens_out": tout, "cost_usd": cost}


# ---------------------------------------------------------------- the job

def shown(rec: dict) -> str:
    """The name the sorted copy really has (new name, plus " (1)" if that name was taken), else the original."""
    return Path(rec["dest"]).name if rec.get("dest") else (rec.get("renamed") or rec["name"])


class Job:
    def __init__(self, source: Path, destination: Path, mode: str, recursive: bool, limit: int = 0,
                 model: str = claude_code.MODEL, rename: bool = False, keywords_fallback: bool = False,
                 kinds: list[str] | tuple[str, ...] | set[str] | None = None):
        self.id = uuid.uuid4().hex[:10]
        self.source, self.destination = source, destination
        self.mode, self.recursive, self.limit, self.model = mode, recursive, limit, model
        self.rename = rename and mode == "claude"  # rename unclear names of the sorted copies (Claude mode only)
        self.renamed = 0
        # "finish the rest with keywords": Claude's folders, but keyword rules decide (after a plan limit)
        self.keywords_fallback = keywords_fallback and mode == "claude"
        if kinds is None:
            self.selected_kinds = KINDS
        else:
            wanted = set(kinds)
            self.selected_kinds = tuple(k for k in KINDS if k in wanted)
            if not self.selected_kinds:
                raise ValueError("Select at least one file type to sort.")
        self.stop: dict | None = None  # why the run stopped early: {"kind", "message", "resets"} (for the pop-up)
        self.cats = load_categories() if mode == "claude" else keyword_folders()
        self.kinds = {c["key"]: c["kind"] for c in self.cats}  # folder key -> what it holds
        self.no_speech = False  # the speech model could not be loaded: sort audio on details and names
        self.labels = {c["key"]: c["label"] for c in self.cats} | {DUP: "Duplicates", REVIEW: "Needs review"}
        self.lock = threading.Lock()
        self.cancel_event = threading.Event()
        self.version = 0

        self.status, self.phase, self.error = "queued", "Waiting", None
        self.total = self.total_bytes = 0
        self.prepared = 0
        self.batches_total = self.batches_done = 0
        self.processed = self.duplicates = self.dup_bytes = self.review = 0
        self.tokens_in = self.tokens_out = 0
        self.cost = 0.0
        self.files: dict[str, dict] = {}           # id -> record
        self.counts: dict[str, dict] = {}          # folder key -> {"count", "bytes", "recent": [ids]}
        self.in_flight: dict[str, dict] = {}
        self.warnings: list[str] = []
        self.extra_folders: list[str] = []         # folders from an earlier run that are not in today's list
        self.resumed = 0
        self.save_lock = threading.Lock()
        self.prev_meta: dict = {}  # totals saved by an earlier run into this sorted folder (tokens…)
        self.preserved_prev: list[dict] = []  # already-sorted entries of other file types, kept across partial runs
        self.last_save = 0.0
        self.started = time.time()
        self.finished: float | None = None

    # ---------- state ----------
    def _bump(self):
        self.version += 1

    def folder_dir(self, key: str) -> Path:
        if key in SPECIAL:
            return self.destination / SPECIAL[key]
        group = KIND_DIRS.get(self.kinds.get(key, "document"))
        base = self.destination / group if group else self.destination
        return base / self.labels.get(key, key)

    def _card(self, key: str) -> dict:
        c = self.counts.get(key, {"count": 0, "bytes": 0, "recent": []})
        return {"key": key, "name": self.labels.get(key, key), "kind": self.kinds.get(key), "count": c["count"], "bytes": c["bytes"],
                "recent": [{"id": i, "name": shown(self.files[i]), "reason": self.files[i]["summary"]}
                           for i in c["recent"][-RECENT_PER_CARD:]]}

    def snapshot(self) -> dict:
        with self.lock:
            elapsed = (self.finished or time.time()) - self.started
            order = [c["key"] for c in self.cats] + self.extra_folders
            regular = [self._card(k) for k in order if k in self.counts]
            return {
                "id": self.id, "version": self.version,
                "status": self.status, "phase": self.phase, "error": self.error, "warnings": self.warnings[-3:],
                "source": str(self.source), "destination": str(self.destination),
                "mode": self.mode, "model": self.model if self.mode == "claude" else None,
                "total": self.total, "total_bytes": self.total_bytes, "prepared": self.prepared,
                "batches_total": self.batches_total, "batches_done": self.batches_done,
                "processed": self.processed, "sorted": self.processed - self.duplicates - self.review,
                "duplicates": self.duplicates, "dup_bytes": self.dup_bytes, "review": self.review,
                "folders": len(regular),
                "tokens_in": self.tokens_in, "tokens_out": self.tokens_out, "cost_usd": round(self.cost, 4),
                "elapsed": round(elapsed, 1),
                "categories": regular, "special": [self._card(DUP), self._card(REVIEW)],
                "all_folders": [{"key": c["key"], "name": c["label"], "kind": c["kind"]} for c in self.cats],
                "in_flight": list(self.in_flight.values())[:40],
                "in_flight_count": len(self.in_flight),
                "resumed": self.resumed, "rename": self.rename, "renamed": self.renamed,
                "stop": self.stop, "keywords_fallback": self.keywords_fallback,
            }

    def folder_files(self, key: str) -> list[dict]:
        with self.lock:
            return [{**{k: f[k] for k in ("id", "summary", "bytes", "pages", "dest", "src", "note", "kind", "duration")},
                     "name": shown(f), "original_name": f["name"] if f.get("renamed") else None,
                     "name_score": f.get("name_score")}
                    for f in self.files.values() if f["folder"] == key]

    def renamed_files(self) -> list[dict]:
        """Every sorted copy that got a new name: old name, new name, how well the old one fitted, and its folder."""
        with self.lock:
            return [{"id": f["id"], "name": shown(f), "original_name": f["name"], "name_score": f.get("name_score"),
                     "folder": self.labels.get(f["folder"], f["folder"]), "summary": f["summary"],
                     "dest": f["dest"], "src": f["src"]}
                    for f in self.files.values() if f.get("renamed") and f.get("dest") and f["folder"] != DUP]

    # ---------- placing ----------
    def _place(self, fid: str, key: str, summary: str, note: str = "", new_name: str = "",
               name_score: int | None = None, match_name: str = ""):
        """match_name: for a duplicate, the new name its kept copy got, so the two are easy to match."""
        rec = self.files[fid]
        if match_name:
            renamed = safe_name(Path(match_name).stem, rec["name"])  # same name, but keeps its own extension
        else:
            renamed = safe_name(new_name, rec["name"]) if new_name and key not in SPECIAL else ""
        dest = unique_dest(self.folder_dir(key) / (renamed or rec["name"]))
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rec["src"], dest)  # a copy: the original keeps its name and place
        with self.lock:
            rec.update(folder=key, summary=summary, dest=str(dest), note=note, renamed=renamed, name_score=name_score)
            if renamed and key != DUP:  # duplicates follow their kept copy's name; not counted twice
                self.renamed += 1
            c = self.counts.setdefault(key, {"count": 0, "bytes": 0, "recent": []})
            c["count"] += 1
            c["bytes"] += rec["bytes"]
            c["recent"].append(fid)
            del c["recent"][:-RECENT_PER_CARD]
            self.in_flight.pop(fid, None)
            self.processed += 1
            if key == DUP:
                self.duplicates += 1
                self.dup_bytes += rec["bytes"]
            elif key == REVIEW:
                self.review += 1
            self._bump()
        if time.time() - self.last_save > SAVE_EVERY:
            self._write_log(wait=False)

    def move(self, fid: str, to: str) -> dict:
        """Fix a mistake: move one sorted copy into another folder."""
        if to not in self.labels:
            raise ValueError("Unknown folder")
        with self.lock:
            rec = self.files.get(fid)
            if not rec or not rec.get("dest"):
                raise ValueError("File not found")
            old = rec["folder"]
            if old == to:
                return rec
            if to not in SPECIAL and self.kinds.get(to, "document") != rec["kind"]:
                raise ValueError(f"This {rec['kind']} cannot go into a folder of another kind")
            src = Path(rec["dest"])
            dest = unique_dest(self.folder_dir(to) / Path(rec["dest"]).name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest))
            for parent in (src.parent, src.parent.parent):  # also an emptied Documents / Photos / Videos / Audio
                if parent != self.destination and parent.exists() and not any(parent.iterdir()):
                    parent.rmdir()
            for k, delta in ((old, -1), (to, 1)):
                c = self.counts.setdefault(k, {"count": 0, "bytes": 0, "recent": []})
                c["count"] += delta
                c["bytes"] += delta * rec["bytes"]
                if delta < 0 and fid in c["recent"]:
                    c["recent"].remove(fid)
                if delta > 0:
                    c["recent"].append(fid)
                if c["count"] <= 0:
                    self.counts.pop(k, None)
            if old == REVIEW:
                self.review -= 1
            if to == REVIEW:
                self.review += 1
            if old == DUP:
                self.duplicates -= 1
                self.dup_bytes -= rec["bytes"]
            if to == DUP:
                self.duplicates += 1
                self.dup_bytes += rec["bytes"]
            rec.update(folder=to, dest=str(dest), note="moved by hand")
            self._bump()
        self._write_log()
        return rec

    # ---------- work ----------
    def _check(self):
        if self.cancel_event.is_set():
            raise InterruptedError

    def run(self):
        try:
            self._run()
            with self.lock:
                self.status, self.phase = "done", "Finished"
        except InterruptedError:
            with self.lock:
                self.status, self.phase = ("error" if self.error else "cancelled"), "Stopped"
        except Exception as e:
            with self.lock:
                self.status, self.phase = "error", "Stopped"
                self.error = self.error or f"{type(e).__name__}: {e}"
        finally:
            self._write_log()
            with self.lock:
                self.in_flight.clear()
                self.finished = time.time()
                self._bump()

    def _run(self):
        with self.lock:
            self.status, self.phase = "running", "Finding files"
            self._bump()
        if self.mode == "claude" and not self.keywords_fallback and not claude_code.find_claude():
            self.error = "Claude Code was not found on this computer. Install it and sign in, or use Keywords mode."
            self.stop = {"kind": "missing", "message": self.error, "resets": None}
            raise InterruptedError
        paths = [p for p in list_files(self.source, self.recursive, self.destination)
                 if kind_of(p) in self.selected_kinds]
        if self.limit and self.limit < len(paths):
            paths = sorted(random.Random(0).sample(paths, self.limit), key=lambda p: str(p).lower())
        for i, p in enumerate(paths):
            try:
                st = p.stat()
                size, mtime = st.st_size, st.st_mtime_ns
            except OSError:
                size, mtime = 0, 0
            self.files[f"f{i}"] = {"id": f"f{i}", "name": p.name, "src": str(p), "bytes": size, "mtime_ns": mtime,
                                   "pages": 0, "folder": None, "summary": "", "dest": None, "note": "", "text": "",
                                   "done": False, "kind": kind_of(p), "duration": 0.0}
        self._restore_previous()
        with self.lock:
            self.total, self.total_bytes = len(paths), sum(f["bytes"] for f in self.files.values())
            self.phase = "Reading files and checking for duplicates"
            self._bump()

        # 1. read text + fingerprints (parallel, local only)
        def prep(rec):
            self._check()
            self._look(rec)
            if rec["done"]:
                if not rec.get("sha"):
                    try:
                        rec["sha"] = sha256(Path(rec["src"]))
                    except OSError:
                        rec["sha"] = "unreadable:" + rec["id"]
                return rec, rec["text"], rec["pages"], rec["sha"], rec.get("text_hash")
            text, pages = read_file(Path(rec["src"])) if rec["kind"] == "document" else ("", 0)
            text = squash(text)
            try:
                h = sha256(Path(rec["src"]))
            except OSError:
                h = "unreadable:" + rec["id"]
            th = hashlib.sha256(text.encode()).hexdigest() if len(text) > 200 else None
            return rec, text, pages, h, th

        by_hash: dict[str, list[dict]] = {}
        with self.lock:
            self.prepared = self.resumed  # those are not read again
            self._bump()
        with ThreadPoolExecutor(8) as pool:
            todo = [r for r in self.files.values() if not r["done"]] + [r for r in self.files.values() if r["done"]]
            for rec, text, pages, h, th in pool.map(prep, todo):
                rec.update(text=text, pages=pages, sha=h, text_hash=th)
                # empty files are broken, not copies of each other
                by_hash.setdefault(h if rec["bytes"] else "empty:" + rec["id"], []).append(rec)
                if rec["done"]:
                    continue
                with self.lock:
                    self.prepared += 1
                    if self.prepared % 10 == 0 or self.prepared == self.total:
                        self._bump()

        # 2. duplicates: identical bytes, or identical text (re-saved copies). Keep the oldest, then shortest name.
        def age(rec):
            # a file already sorted on an earlier run stays the kept copy, so nothing done gets redone
            try:
                return (not rec["done"], os.path.getmtime(rec["src"]), len(rec["name"]), rec["name"].lower())
            except OSError:
                return (not rec["done"], float("inf"), len(rec["name"]), rec["name"].lower())

        keepers, dupes = [], []
        for group in by_hash.values():
            keep, *rest = sorted(group, key=age)
            keepers.append(keep)
            dupes += [(r, keep, "identical file") for r in rest]
        by_text: dict[str, list[dict]] = {}
        for r in keepers:
            if r["text_hash"]:
                by_text.setdefault(r["text_hash"], []).append(r)
        originals = [r for r in keepers if not r["text_hash"] or len(by_text[r["text_hash"]]) == 1]
        for group in by_text.values():
            if len(group) > 1:
                keep, *rest = sorted(group, key=age)
                originals.append(keep)
                dupes += [(r, keep, "same text, different file") for r in rest]
        originals, resaved = self._similar_photos(originals)
        dupes += resaved
        originals = sorted((r for r in originals if not r["done"]), key=lambda r: r["name"].lower())
        dupes = [d for d in dupes if not d[0]["done"]]

        # 3. label
        if self.mode == "claude" and not self.keywords_fallback:
            self._label_with_claude(originals)
        else:
            self._label_with_keywords(originals)

        # 4. duplicates last, so a stopped job never leaves them half-done
        with self.lock:
            self.phase = "Setting aside duplicates"
            self._bump()
        for rec, keep, kind in dupes:
            self._check()
            # if the kept copy was renamed, the duplicate gets the same name, so the pair is easy to match
            self._place(rec["id"], DUP, f"{kind}: copy of {shown(keep)}", match_name=keep.get("renamed") or "")

    def _look(self, rec: dict):
        """Local reading of a photo, video or audio file, before duplicates are checked. Never raises."""
        path = Path(rec["src"])
        if rec["kind"] == "photo":
            try:
                rec["print"] = media.fingerprint(media.photo_preview(path, PREVIEW_PX))
            except Exception:
                rec["broken"] = True
        elif rec["kind"] == "audio":
            rec["info"] = media.audio_info(path)
            rec["duration"] = rec["info"]["duration"]
            rec["broken"] = not rec["duration"]
        elif rec["kind"] == "video":
            rec["broken"] = not rec["bytes"]

    def _similar_photos(self, keepers: list[dict]) -> tuple[list[dict], list[tuple]]:
        """Resized or re-saved copies of a photo. The one already sorted, else the largest file, is kept."""
        photos = sorted((r for r in keepers if r.get("print")), key=lambda r: (not r["done"], -r["bytes"], r["name"]))
        kept: list[dict] = []
        dupes = []
        for rec in photos:
            self._check()
            twin = next((k for k in kept if media.same_picture(k["print"], rec["print"])), None)
            if twin:
                dupes.append((rec, twin, "same picture, saved again"))
            else:
                kept.append(rec)
        copies = {r["id"] for r, _, _ in dupes}
        return [r for r in keepers if r["id"] not in copies], dupes

    def _catch_all(self, kind: str) -> str:
        return [c["key"] for c in self.cats if c["kind"] == kind][-1]

    def _keyword_map(self) -> dict[str, str]:
        """Keyword folder -> the person's own folder with a matching word (e.g. Bank_Statements -> "bank").
        Keyword folders with no match send their files to Needs review instead of guessing."""
        words = {
            "Resumes_CVs": ("resume", "cv", "biodata"), "Bank_Statements": ("bank", "statement"),
            "Certificates": ("certificate",), "Utility_Bills": ("bill", "utilit"), "Invoices": ("invoice",),
            "Receipts": ("receipt",), "Offer_Letters_Employment": ("hr", "job", "offer", "employ", "salary"),
            "Insurance": ("insurance", "polic"), "Travel": ("travel", "ticket", "trip"),
            "Meeting_Notes": ("meeting", "minutes", "report"), "Maps_and_Plans": ("map", "plan"),
            "Government_Notices": ("government", "govt", "notice"),
        }
        out = {}
        for kw, hints in words.items():
            for c in self.cats:
                text = f"{c['key']} {c['label']}".lower()
                if any(re.search(rf"(?<![a-z]){h}", text) for h in hints):
                    out[kw] = c["key"]
                    break
        return out

    def _label_with_keywords(self, originals: list[dict]):
        mapped = self._keyword_map() if self.keywords_fallback else None
        with self.lock:
            self.phase = "Finishing with keywords (free)" if mapped is not None else "Sorting with keywords"
            self._bump()

        def one(rec):
            self._check()
            with self.lock:
                self.in_flight[rec["id"]] = {"id": rec["id"], "name": rec["name"]}
                self._bump()
            if DEMO_DELAY:
                time.sleep(DEMO_DELAY)
            if rec["kind"] != "document":
                self._media_by_keywords(rec)
                return
            folder, reason = classify_keywords.classify(Path(rec["src"]), rec["text"])
            if mapped is not None:  # into the person's own folders; marked so Claude can re-check it later
                key = mapped.get(folder, REVIEW)
                self._place(rec["id"], key, f"keywords (Claude limit): {reason}", note=FALLBACK)
                return
            key = REVIEW if folder == classify_keywords.REVIEW else folder.lower()
            self._place(rec["id"], key, reason)

        with ThreadPoolExecutor(4) as pool:
            for f in as_completed([pool.submit(one, r) for r in originals]):
                f.result()

    def _media_by_keywords(self, rec: dict):
        if rec.get("broken"):
            self._place(rec["id"], REVIEW, "could not open this file")
            return
        key, reason = classify_keywords.classify_media(rec["name"], rec["kind"], rec.get("info"))
        if self.keywords_fallback:  # the person's own folders: only certain matches, and Claude re-checks later
            ok = key and self.kinds.get(key) == rec["kind"]
            self._place(rec["id"], key if ok else REVIEW, f"keywords (Claude limit): {reason}", note=FALLBACK)
            return
        self._place(rec["id"], key or self._catch_all(rec["kind"]), reason)

    # ---------- asking Claude ----------
    def _listen(self, batch: list[dict]):
        """Writes down the start of audio files whose stored details are not enough to sort them."""
        for rec in batch:
            if self.cancel_event.is_set() or self.no_speech:
                return
            if media.tags_enough(rec["info"]):
                continue
            with self.lock:  # only mention the 500 MB download when the model is not cached yet
                msg = ("Listening to audio" if media.speech_model_cached()
                       else "Listening to audio (first time: a 500 MB download)")
                before, self.phase = self.phase, msg
                self._bump()
            try:
                rec["speech"] = media.transcribe(Path(rec["src"]))
            except media.SpeechUnavailable as e:
                with self.lock:
                    if not self.no_speech:
                        self.no_speech = True
                        self.warnings.append("Could not listen to audio (the speech helper did not load), so audio "
                                             f"is sorted by its details and names. {str(e)[:120]}")
                        self._bump()
            finally:
                with self.lock:
                    if not before.startswith("Listening"):
                        self.phase = before
                    self._bump()

    def _prepare_batch(self, kind: str, batch: list[dict]) -> dict[str, list]:
        """Slow local work done once per batch: frames of photos and videos, speech of audio."""
        frames: dict[str, list] = {}
        if kind == "audio":
            self._listen(batch)
        elif kind in SHEET_LAYOUT:
            for rec in batch:
                try:
                    if kind == "photo":
                        frames[rec["id"]] = [media.photo_preview(Path(rec["src"]), PREVIEW_PX)]
                    else:
                        frames[rec["id"]], rec["duration"] = media.video_frames(Path(rec["src"]), 3, PREVIEW_PX)
                except Exception:
                    frames[rec["id"]] = []
        return frames

    def _ask(self, kind: str, batch: list[dict], frames: dict[str, list]):
        """One call to Claude about files of one kind."""
        cats = [c for c in self.cats if c["kind"] == kind]
        if kind == "document":
            items = [{"id": r["id"], "name": r["name"], "pages": r["pages"], "text": r["text"], "path": r["src"]}
                     for r in batch]
            return claude_code.classify_batch(items, cats, self.model, self.rename)
        if kind == "audio":
            items = [{"id": r["id"], "name": r["name"], "parent": Path(r["src"]).parent.name,
                      "speech": r.get("speech", ""), **r["info"]} for r in batch]
            return claude_code.classify_audio(items, cats, self.model, self.rename)
        items = [{"id": r["id"], "num": str(i + 1), "name": r["name"], "seen": bool(frames[r["id"]]),
                  "duration": r["duration"]} for i, r in enumerate(batch)]
        per_sheet, cols = SHEET_LAYOUT[kind]
        pages = sheets.make_sheets([(i["num"], frames[i["id"]]) for i in items if i["seen"]],
                                   claude_code.WORK / "sheets", per_sheet, cols)
        try:
            return claude_code.classify_sheets(items, pages, cats, kind, self.model, self.rename)
        finally:
            for p in pages:
                p.unlink(missing_ok=True)

    def _label_with_claude(self, originals: list[dict]):
        for rec in [r for r in originals if r.get("broken")]:
            self._check()
            self._place(rec["id"], REVIEW, "could not open this file")
        batches = []
        for kind in KINDS:
            group = [r for r in originals if r["kind"] == kind and not r.get("broken")]
            size = SHEET_LAYOUT[kind][0] * SHEETS_PER_CALL if kind in SHEET_LAYOUT else BATCH
            batches += [(kind, group[i:i + size]) for i in range(0, len(group), size)]
        with self.lock:
            self.batches_total = len(batches)
            self.phase = f"Claude is reading ({self.model.capitalize()}, {WORKERS} at a time)"
            self._bump()
        fatal: list[dict] = []

        def one(kind: str, batch: list[dict]):
            if self.cancel_event.is_set():
                return
            with self.lock:
                for r in batch:
                    self.in_flight[r["id"]] = {"id": r["id"], "name": r["name"]}
                self._bump()
            frames = self._prepare_batch(kind, batch)
            # a photo that cannot be drawn is not worth asking about; a video can still be judged by its name
            asking = [r for r in batch if kind != "photo" or frames[r["id"]]]
            answers, why = {}, "" if asking else "could not open this file"
            for attempt in range(3):
                if not asking:
                    break
                if self.cancel_event.is_set():
                    return
                if attempt:
                    time.sleep(10 * attempt)
                try:
                    got, tin, tout, cost = self._ask(kind, asking, frames)
                except claude_code.NotInstalled as e:
                    fatal.append({"kind": "missing", "message": str(e), "resets": None})
                    self.cancel_event.set()
                    return
                except claude_code.ClaudeCodeError as e:
                    why = str(e)
                    p = claude_code.problem(why)
                    if p:  # plan limit or signed out: retrying will not help, so stop the whole run cleanly
                        fatal.append({**p, "message": why})
                        self.cancel_event.set()
                        return
                    continue
                with self.lock:
                    self.tokens_in += tin
                    self.tokens_out += tout
                    self.cost += cost
                    self._bump()
                answers.update(got)
                missing = [r for r in asking if r["id"] not in answers]
                if not missing:
                    break
                asking = missing  # ask again only for the ones it skipped
                why = f"{len(missing)} files were not answered"
            # place one by one so the dashboard can fly them in
            gap = min(0.06, 1.5 / max(len(batch), 1))
            for r in batch:
                if self.cancel_event.is_set():
                    return
                if r["id"] in answers:
                    key, summary, new_name, score = answers[r["id"]]
                    if key == claude_code.UNSURE:
                        key, new_name = REVIEW, ""
                    self._place(r["id"], key, summary, new_name=new_name, name_score=score)
                else:
                    # marked, so carrying on later asks Claude again instead of keeping it in Needs review
                    self._place(r["id"], REVIEW, f"Claude could not label it ({why[:80]})", note=FAILED)
                time.sleep(gap)
            with self.lock:
                self.batches_done += 1
                self._bump()

        with ThreadPoolExecutor(WORKERS) as pool:
            for f in as_completed([pool.submit(one, *b) for b in batches]):
                f.result()
        if fatal:
            self.stop = fatal[0]
            self.error = f"Claude Code stopped: {fatal[0]['message']}"
            raise InterruptedError
        self._check()

    # ---------- log + progress ----------
    def _write_log(self, wait: bool = True):
        """Writes sorted.csv (for people) and sorter-progress.json (to carry on later), both in the sorted folder."""
        if not self.save_lock.acquire(blocking=wait):
            return  # another thread is saving right now; the next save catches up
        try:
            self.last_save = time.time()
            with self.lock:
                rows = [dict(f) for f in self.files.values() if f.get("dest")]
                preserved = list(self.preserved_prev)
            if not rows and not preserved:
                return
            self.destination.mkdir(parents=True, exist_ok=True)
            tmp = self.destination / (LOG_NAME + ".tmp")
            csv_rows = [
                (os.path.relpath(f["dest"], self.destination), self.labels.get(f["folder"], f["folder"]),
                 f["summary"], f["pages"], f["src"], f["name"] if f.get("renamed") else "",
                 "" if f.get("name_score") is None else f["name_score"])
                for f in rows
            ] + [
                (p["dest"], p.get("label") or self.labels.get(p["folder"], p["folder"]),
                 p.get("summary", ""), p.get("pages", 0), p["src"],
                 Path(p["src"]).name if p.get("renamed") else p.get("renamed_from", ""),
                 "" if p.get("name_score") is None else p["name_score"])
                for p in preserved
            ]
            with open(tmp, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow(["file", "folder", "summary", "pages", "original_path", "renamed_from", "name_score"])
                for r in sorted(csv_rows, key=lambda r: (r[1], Path(r[0]).name.lower())):
                    w.writerow(r)
            tmp.replace(self.destination / LOG_NAME)
            prog_files = [
                {"src": f["src"], "bytes": f["bytes"], "mtime_ns": f.get("mtime_ns", 0),
                 "sha": f.get("sha"), "text_hash": f.get("text_hash"),
                 "folder": f["folder"], "label": self.labels.get(f["folder"], f["folder"]),
                 "kind": self.kinds.get(f["folder"]), "duration": round(f.get("duration") or 0, 1),
                 "dest": os.path.relpath(f["dest"], self.destination), "summary": f["summary"],
                 "pages": f["pages"], "note": f["note"], "renamed": f.get("renamed", ""),
                 "name_score": f.get("name_score")}
                for f in rows
            ] + [
                {"src": p["src"], "bytes": p.get("bytes", 0), "mtime_ns": p.get("mtime_ns", 0),
                 "sha": p.get("sha"), "text_hash": p.get("text_hash"),
                 "folder": p["folder"], "label": p.get("label") or self.labels.get(p["folder"], p["folder"]),
                 "kind": p.get("kind") or self.kinds.get(p["folder"]), "duration": p.get("duration", 0.0),
                 "dest": p["dest"], "summary": p.get("summary", ""),
                 "pages": p.get("pages", 0), "note": p.get("note", ""), "renamed": p.get("renamed", ""),
                 "name_score": p.get("name_score")}
                for p in preserved
            ]
            progress = {
                "about": "Progress of the file sorter, so a stopped run can carry on. Safe to delete: the next run "
                         "then starts from the beginning.",
                "version": 1, "source": str(self.source), "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                "mode": self.mode, "model": self.model if self.mode == "claude" else None,
                "tokens_in": self.tokens_in, "tokens_out": self.tokens_out, "cost_usd": round(self.cost, 4),
                "files": prog_files,
            }
            tmp = self.destination / (PROGRESS_NAME + ".tmp")
            tmp.write_text(json.dumps(progress, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.destination / PROGRESS_NAME)
        except OSError as e:
            with self.lock:
                if not any("progress" in w for w in self.warnings):
                    self.warnings.append(f"Could not save progress: {e}")
        finally:
            self.save_lock.release()

    def _previous(self) -> list[dict]:
        """What an earlier run into this sorted folder already did: from sorter-progress.json, or else sorted.csv."""
        prog, log = self.destination / PROGRESS_NAME, self.destination / LOG_NAME
        try:
            if prog.exists():
                data = json.loads(prog.read_text(encoding="utf-8"))
                self.prev_meta = {k: v for k, v in data.items() if k != "files"}
                return data.get("files", [])
            if log.exists():  # sorted by an older version: no fingerprints, so trust it if the copy is still there
                by_label = {v: k for k, v in self.labels.items() if self.kinds.get(k, "document") == "document"}
                with open(log, encoding="utf-8-sig") as f:
                    return [{"src": r["original_path"], "dest": r["file"], "summary": r["summary"],
                             "pages": int(r["pages"] or 0), "label": r["folder"],
                             "folder": by_label.get(r["folder"]) or re.sub(r"[^a-z0-9_]", "", r["folder"].lower().replace(" ", "_")),
                             "note": ""} for r in csv.DictReader(f)]
        except (OSError, ValueError, KeyError) as e:
            self.warnings.append(f"Could not read the earlier progress, so starting from the beginning ({e})")
        return []

    def _restore_previous(self):
        """Mark files already sorted on an earlier run as done, so they are not read or sent to Claude again."""
        prev_list = self._previous()
        if not prev_list:
            return
        prev = {os.path.normcase(str(Path(p["src"]))): p for p in prev_list}
        seen_srcs = {os.path.normcase(rec["src"]) for rec in self.files.values()}
        preserved = [p for p in prev_list
                     if os.path.normcase(str(Path(p["src"]))) not in seen_srcs
                     and (self.destination / p["dest"]).is_file()]
        n = 0
        with self.lock:
            self.preserved_prev = preserved
            for rec in self.files.values():
                p = prev.get(os.path.normcase(rec["src"]))
                if not p:
                    continue
                dest = self.destination / p["dest"]
                if "bytes" in p and (p["bytes"] != rec["bytes"] or p.get("mtime_ns") != rec["mtime_ns"]):
                    # the file changed since: drop its old sorted COPY (never the original) and sort it again
                    try:
                        if (self.destination.resolve() in dest.resolve().parents
                                and dest.resolve() != Path(rec["src"]).resolve() and dest.is_file()):
                            dest.unlink()
                    except OSError:
                        pass
                    continue
                redo = p.get("note") == FAILED or (p.get("note") == FALLBACK and not self.keywords_fallback)
                if "bytes" in p and redo:
                    # Claude failed on it last time (or keywords stood in): drop that copy and let Claude try again
                    try:
                        if (self.destination.resolve() in dest.resolve().parents
                                and dest.resolve() != Path(rec["src"]).resolve() and dest.is_file()):
                            dest.unlink()
                    except OSError:
                        pass
                    continue
                if not dest.is_file():
                    continue  # its sorted copy was deleted: sort it again
                key = p["folder"]
                if key not in self.labels:
                    self.labels[key] = p.get("label") or key
                    self.extra_folders.append(key)
                    self.kinds[key] = p.get("kind") or "document"
                rec.update(folder=key, summary=p.get("summary", ""), dest=str(dest), pages=p.get("pages", 0),
                           note=p.get("note", ""), sha=p.get("sha"), text_hash=p.get("text_hash"), done=True,
                           renamed=p.get("renamed", ""), name_score=p.get("name_score"),
                           duration=rec["duration"] or p.get("duration") or 0.0)
                if rec["renamed"] and key != DUP:
                    self.renamed += 1
                c = self.counts.setdefault(key, {"count": 0, "bytes": 0, "recent": []})
                c["count"] += 1
                c["bytes"] += rec["bytes"]
                c["recent"].append(rec["id"])
                del c["recent"][:-RECENT_PER_CARD]
                self.processed += 1
                if key == DUP:
                    self.duplicates += 1
                    self.dup_bytes += rec["bytes"]
                elif key == REVIEW:
                    self.review += 1
                n += 1
            self.resumed = n
            if n:  # carry on counting tokens from where the earlier run left off
                self.tokens_in += int(self.prev_meta.get("tokens_in") or 0)
                self.tokens_out += int(self.prev_meta.get("tokens_out") or 0)
                self.cost += float(self.prev_meta.get("cost_usd") or 0)
            if n:
                self.warnings.append(f"Carrying on from last time: {n:,} files were already sorted and are skipped.")
            self._bump()


def previous_progress(source: Path, destination: Path, recursive: bool,
                      kinds: list[str] | tuple[str, ...] | set[str] | None = None) -> dict:
    """What an earlier (stopped or finished) run already sorted from this folder into this sorted folder.
    Read only: nothing is copied, moved or deleted. Shown on the dashboard before Start is pressed."""
    job = Job(source, destination, "claude", recursive)
    prev = job._previous()
    if not prev:
        return {"exists": False}
    allowed = set(KINDS) if kinds is None else set(kinds)
    now = {}
    for p in list_files(source, recursive, destination):
        if kind_of(p) not in allowed:
            continue
        try:
            st = p.stat()
            now[os.path.normcase(str(p))] = (st.st_size, st.st_mtime_ns)
        except OSError:
            pass
    counts: dict[str, dict] = {}
    labels: dict[str, str] = {}
    done = dups = review = renamed = 0
    for i, p in enumerate(prev):
        cur = now.get(os.path.normcase(str(Path(p["src"]))))
        if not cur:
            continue  # no longer in the folder (or now outside the chosen subfolders)
        if "bytes" in p and (p["bytes"], p.get("mtime_ns")) != cur:
            continue  # changed since: it will be sorted again
        dest = destination / p["dest"]
        if not dest.is_file():
            continue  # its copy was deleted: it will be sorted again
        key = p["folder"]
        labels[key] = SPECIAL.get(key) and {DUP: "Duplicates", REVIEW: "Needs review"}[key] or p.get("label") or key
        c = counts.setdefault(key, {"count": 0, "bytes": 0, "recent": []})
        c["count"] += 1
        c["bytes"] += cur[0]
        c["recent"].append({"id": f"p{i}", "name": dest.name, "reason": p.get("summary", ""), "path": str(dest)})
        done += 1
        dups += key == DUP
        review += key == REVIEW
        renamed += bool(p.get("renamed")) and key != DUP
    if not done:
        return {"exists": False}
    order = [c["key"] for c in job.cats]
    cards = lambda keys: [{"key": k, "name": labels[k], "kind": job.kinds.get(k), "count": counts[k]["count"], "bytes": counts[k]["bytes"],
                           "recent": counts[k]["recent"][-RECENT_PER_CARD:]} for k in keys]
    regular = [k for k in order if k in counts] + [k for k in counts if k not in order and k not in SPECIAL]
    meta = job.prev_meta
    return {
        "exists": True, "total": len(now), "processed": done, "left": max(len(now) - done, 0),
        "sorted": done - dups - review, "duplicates": dups, "review": review, "renamed": renamed,
        "dup_bytes": counts.get(DUP, {}).get("bytes", 0), "folders": len(regular),
        "tokens_in": int(meta.get("tokens_in") or 0), "tokens_out": int(meta.get("tokens_out") or 0),
        "cost_usd": float(meta.get("cost_usd") or 0), "mode": meta.get("mode"), "model": meta.get("model"),
        "saved": meta.get("saved"),
        "categories": cards(regular),
        "special": [{"key": k, "name": n, "count": counts.get(k, {}).get("count", 0),
                     "bytes": counts.get(k, {}).get("bytes", 0), "recent": counts.get(k, {}).get("recent", [])[-RECENT_PER_CARD:]}
                    for k, n in ((DUP, "Duplicates"), (REVIEW, "Needs review"))],
    }


def remove_copies(destination: Path) -> int:
    """Delete the sorted copies listed in sorted.csv. Originals are never touched."""
    log = destination / LOG_NAME
    if not log.exists():
        raise FileNotFoundError(f"No {LOG_NAME} in {destination}")
    with open(log, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    removed = 0
    for r in rows:
        p = destination / r["file"]
        orig = Path(r["original_path"])
        if p.is_file() and p.resolve() != orig.resolve():
            p.unlink()
            removed += 1
    log.unlink()
    (destination / PROGRESS_NAME).unlink(missing_ok=True)  # so the next run starts from the beginning
    for d, _, _ in sorted(os.walk(destination), key=lambda t: len(t[0]), reverse=True):
        if not os.listdir(d):
            os.rmdir(d)
    return removed
