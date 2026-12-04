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

from . import claude_code, classify_keywords
from .pdf_utils import read_pdf, sha256, squash

ROOT = Path(__file__).resolve().parent.parent
CATEGORIES_FILE = ROOT / "categories.json"
LOG_NAME = "sorted.csv"
RECENT_PER_CARD = 24
BATCH = int(os.environ.get("SORTER_BATCH", 25))
WORKERS = int(os.environ.get("CLAUDE_WORKERS", 4))
DEMO_DELAY = float(os.environ.get("SORTER_DEMO_DELAY", "0") or 0)  # keyword mode: pause per file, to watch it

DUP, REVIEW = "_duplicates", "_review"
SPECIAL = {DUP: "_Duplicates", REVIEW: "_Needs_Review"}


# ---------------------------------------------------------------- folders

def load_categories() -> list[dict]:
    # categories.json is the person's own list (kept out of git); a fresh copy starts from the defaults
    path = CATEGORIES_FILE if CATEGORIES_FILE.exists() else ROOT / "categories.default.json"
    with open(path, encoding="utf-8") as f:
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
        out.append({"key": key, "label": label[:50], "rule": str(c.get("rule", "")).strip()[:300]})
    if not out:
        raise ValueError("Keep at least one folder")
    return out


def save_categories(cats: list[dict]) -> list[dict]:
    cats = clean_categories(cats)
    with open(CATEGORIES_FILE, "w", encoding="utf-8") as f:
        json.dump(cats, f, indent=1)
    return cats


KEYWORD_CATEGORIES = [{"key": k.lower(), "label": k.replace("_", " "), "rule": ""} for k in classify_keywords.CATEGORIES]


# ---------------------------------------------------------------- scanning

def default_destination(source: Path) -> Path:
    return source.parent / f"{source.name} (sorted)"


def list_pdfs(source: Path, recursive: bool = False, exclude: Path | None = None) -> list[Path]:
    items = source.rglob("*") if recursive else source.iterdir()
    out = []
    for p in items:
        try:
            if not (p.is_file() and p.suffix.lower() == ".pdf"):
                continue
        except OSError:
            continue
        if exclude is not None and (p == exclude or exclude in p.parents):
            continue
        out.append(p)
    return sorted(out, key=lambda p: str(p).lower())


def scan(source: Path, recursive: bool, exclude: Path | None) -> dict:
    files = list_pdfs(source, recursive, exclude)
    total = 0
    for p in files:
        try:
            total += p.stat().st_size
        except OSError:
            pass
    return {"count": len(files), "bytes": total}


def unique_dest(dest: Path) -> Path:
    if not dest.exists():
        return dest
    i = 1
    while True:
        cand = dest.with_name(f"{dest.stem} ({i}){dest.suffix}")
        if not cand.exists():
            return cand
        i += 1


def suggest(source: Path, recursive: bool, group_by: str) -> dict:
    """Ask Claude to propose folders from a random sample of up to 60 files."""
    files = list_pdfs(source, recursive, default_destination(source))
    sample = random.Random(7).sample(files, min(60, len(files)))
    items = []
    for i, p in enumerate(sample):
        text, pages = read_pdf(p, max_pages=1)
        items.append({"id": str(i), "name": p.name, "pages": pages, "text": squash(text), "path": str(p)})
    if not any(i["text"] for i in items):
        raise ValueError("None of the sampled files has readable text, so there is nothing to suggest from.")
    folders, tin, tout, cost = claude_code.suggest_folders(items, group_by)
    folders = clean_categories(folders)
    if folders[-1]["key"] != "other":
        folders = [f for f in folders if f["key"] != "other"] + [
            {"key": "other", "label": "Other", "rule": "anything that fits none of the folders above"}]
    return {"folders": folders, "sampled": len(items), "tokens_in": tin, "tokens_out": tout, "cost_usd": cost}


# ---------------------------------------------------------------- the job

class Job:
    def __init__(self, source: Path, destination: Path, mode: str, recursive: bool, limit: int = 0):
        self.id = uuid.uuid4().hex[:10]
        self.source, self.destination = source, destination
        self.mode, self.recursive, self.limit = mode, recursive, limit
        self.cats = load_categories() if mode == "claude" else KEYWORD_CATEGORIES + [
            {"key": "other", "label": "Other", "rule": ""}]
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
        self.started = time.time()
        self.finished: float | None = None

    # ---------- state ----------
    def _bump(self):
        self.version += 1

    def folder_dir(self, key: str) -> Path:
        return self.destination / (SPECIAL.get(key) or self.labels.get(key, key))

    def _card(self, key: str) -> dict:
        c = self.counts.get(key, {"count": 0, "bytes": 0, "recent": []})
        return {"key": key, "name": self.labels.get(key, key), "count": c["count"], "bytes": c["bytes"],
                "recent": [{"id": i, "name": self.files[i]["name"], "reason": self.files[i]["summary"]}
                           for i in c["recent"][-RECENT_PER_CARD:]]}

    def snapshot(self) -> dict:
        with self.lock:
            elapsed = (self.finished or time.time()) - self.started
            order = [c["key"] for c in self.cats]
            regular = [self._card(k) for k in order if k in self.counts]
            return {
                "id": self.id, "version": self.version,
                "status": self.status, "phase": self.phase, "error": self.error, "warnings": self.warnings[-3:],
                "source": str(self.source), "destination": str(self.destination),
                "mode": self.mode, "model": claude_code.MODEL if self.mode == "claude" else None,
                "total": self.total, "total_bytes": self.total_bytes, "prepared": self.prepared,
                "batches_total": self.batches_total, "batches_done": self.batches_done,
                "processed": self.processed, "sorted": self.processed - self.duplicates - self.review,
                "duplicates": self.duplicates, "dup_bytes": self.dup_bytes, "review": self.review,
                "folders": len(regular),
                "tokens_in": self.tokens_in, "tokens_out": self.tokens_out, "cost_usd": round(self.cost, 4),
                "elapsed": round(elapsed, 1),
                "categories": regular, "special": [self._card(DUP), self._card(REVIEW)],
                "all_folders": [{"key": c["key"], "name": c["label"]} for c in self.cats],
                "in_flight": list(self.in_flight.values())[:40],
                "in_flight_count": len(self.in_flight),
            }

    def folder_files(self, key: str) -> list[dict]:
        with self.lock:
            return [{k: f[k] for k in ("id", "name", "summary", "bytes", "pages", "dest", "src", "note")}
                    for f in self.files.values() if f["folder"] == key]

    # ---------- placing ----------
    def _place(self, fid: str, key: str, summary: str, note: str = ""):
        rec = self.files[fid]
        dest = unique_dest(self.folder_dir(key) / rec["name"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rec["src"], dest)
        with self.lock:
            rec.update(folder=key, summary=summary, dest=str(dest), note=note)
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
            src = Path(rec["dest"])
            dest = unique_dest(self.folder_dir(to) / rec["name"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest))
            if src.parent.exists() and not any(src.parent.iterdir()):
                src.parent.rmdir()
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
            self.status, self.phase = "running", "Finding PDFs"
            self._bump()
        if self.mode == "claude" and not claude_code.find_claude():
            self.error = "Claude Code was not found on this computer. Install it and sign in, or use Keywords mode."
            raise InterruptedError
        paths = list_pdfs(self.source, self.recursive, self.destination)
        if self.limit and self.limit < len(paths):
            paths = sorted(random.Random(0).sample(paths, self.limit), key=lambda p: str(p).lower())
        for i, p in enumerate(paths):
            try:
                size = p.stat().st_size
            except OSError:
                size = 0
            self.files[f"f{i}"] = {"id": f"f{i}", "name": p.name, "src": str(p), "bytes": size, "pages": 0,
                                   "folder": None, "summary": "", "dest": None, "note": "", "text": ""}
        with self.lock:
            self.total, self.total_bytes = len(paths), sum(f["bytes"] for f in self.files.values())
            self.phase = "Reading PDFs and checking for duplicates"
            self._bump()

        # 1. read text + fingerprints (parallel, local only)
        def prep(rec):
            self._check()
            text, pages = read_pdf(Path(rec["src"]))
            text = squash(text)
            try:
                h = sha256(Path(rec["src"]))
            except OSError:
                h = "unreadable:" + rec["id"]
            th = hashlib.sha256(text.encode()).hexdigest() if len(text) > 200 else None
            return rec, text, pages, h, th

        by_hash: dict[str, list[dict]] = {}
        with ThreadPoolExecutor(8) as pool:
            for rec, text, pages, h, th in pool.map(prep, list(self.files.values())):
                rec.update(text=text, pages=pages, sha=h, text_hash=th)
                by_hash.setdefault(h, []).append(rec)
                with self.lock:
                    self.prepared += 1
                    if self.prepared % 10 == 0 or self.prepared == self.total:
                        self._bump()

        # 2. duplicates: identical bytes, or identical text (re-saved copies). Keep the oldest, then shortest name.
        def age(rec):
            try:
                return (os.path.getmtime(rec["src"]), len(rec["name"]), rec["name"].lower())
            except OSError:
                return (float("inf"), len(rec["name"]), rec["name"].lower())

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
        originals.sort(key=lambda r: r["name"].lower())

        # 3. label
        if self.mode == "claude":
            self._label_with_claude(originals)
        else:
            self._label_with_keywords(originals)

        # 4. duplicates last, so a stopped job never leaves them half-done
        with self.lock:
            self.phase = "Setting aside duplicates"
            self._bump()
        for rec, keep, kind in dupes:
            self._check()
            self._place(rec["id"], DUP, f"{kind}: copy of {keep['name']}")

    def _label_with_keywords(self, originals: list[dict]):
        with self.lock:
            self.phase = "Sorting with keywords"
            self._bump()

        def one(rec):
            self._check()
            with self.lock:
                self.in_flight[rec["id"]] = {"id": rec["id"], "name": rec["name"]}
                self._bump()
            if DEMO_DELAY:
                time.sleep(DEMO_DELAY)
            folder, reason = classify_keywords.classify(Path(rec["src"]), rec["text"])
            key = REVIEW if folder == classify_keywords.REVIEW else folder.lower()
            self._place(rec["id"], key, reason)

        with ThreadPoolExecutor(4) as pool:
            for f in as_completed([pool.submit(one, r) for r in originals]):
                f.result()

    def _label_with_claude(self, originals: list[dict]):
        batches = [originals[i:i + BATCH] for i in range(0, len(originals), BATCH)]
        with self.lock:
            self.batches_total = len(batches)
            self.phase = f"Claude is reading ({claude_code.MODEL}, {WORKERS} at a time)"
            self._bump()
        fatal = []

        def one(batch: list[dict]):
            if self.cancel_event.is_set():
                return
            with self.lock:
                for r in batch:
                    self.in_flight[r["id"]] = {"id": r["id"], "name": r["name"]}
                self._bump()
            items = [{"id": r["id"], "name": r["name"], "pages": r["pages"], "text": r["text"], "path": r["src"]}
                     for r in batch]
            answers, why = {}, ""
            for attempt in range(3):
                if self.cancel_event.is_set():
                    return
                if attempt:
                    time.sleep(10 * attempt)
                try:
                    got, tin, tout, cost = claude_code.classify_batch(items, self.cats)
                except claude_code.NotInstalled as e:
                    fatal.append(str(e))
                    self.cancel_event.set()
                    return
                except claude_code.ClaudeCodeError as e:
                    why = str(e)
                    low = why.lower()
                    if "login" in low or "api key" in low or "authenticat" in low or "usage limit" in low:
                        fatal.append(why)
                        self.cancel_event.set()
                        return
                    continue
                with self.lock:
                    self.tokens_in += tin
                    self.tokens_out += tout
                    self.cost += cost
                    self._bump()
                answers.update(got)
                missing = [i for i in items if i["id"] not in answers]
                if not missing:
                    break
                items = missing  # ask again only for the ones it skipped
                why = f"{len(missing)} files were not answered"
            # place one by one so the dashboard can fly them in
            gap = min(0.06, 1.5 / max(len(batch), 1))
            for r in batch:
                if self.cancel_event.is_set():
                    return
                if r["id"] in answers:
                    key, summary = answers[r["id"]]
                    self._place(r["id"], key, summary)
                else:
                    self._place(r["id"], REVIEW, f"Claude could not label it ({why[:80]})")
                time.sleep(gap)
            with self.lock:
                self.batches_done += 1
                self._bump()

        with ThreadPoolExecutor(WORKERS) as pool:
            for f in as_completed([pool.submit(one, b) for b in batches]):
                f.result()
        if fatal:
            self.error = f"Claude Code stopped: {fatal[0]}"
            raise InterruptedError
        self._check()

    # ---------- log ----------
    def _write_log(self):
        rows = [f for f in self.files.values() if f.get("dest")]
        if not rows:
            return
        self.destination.mkdir(parents=True, exist_ok=True)
        with open(self.destination / LOG_NAME, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(["file", "folder", "summary", "pages", "original_path"])
            for f in sorted(rows, key=lambda f: (self.labels.get(f["folder"], ""), f["name"].lower())):
                w.writerow([os.path.relpath(f["dest"], self.destination), self.labels.get(f["folder"], f["folder"]),
                            f["summary"], f["pages"], f["src"]])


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
    for d, _, _ in sorted(os.walk(destination), key=lambda t: len(t[0]), reverse=True):
        if not os.listdir(d):
            os.rmdir(d)
    return removed
