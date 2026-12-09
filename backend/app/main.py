"""FastAPI server for the Sortify dashboard.

Run:  uvicorn app.main:app --port 8000   (from the backend folder)
"""
import asyncio
import json
import os
import random
import subprocess
import sys
import threading
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import claude_code, thumbs
from .paths import RESOURCES
from .media import AUDIO, PHOTO, SUPPORTED, VIDEO, kind_of, speech_model_cached
from .pdf_utils import SUPPORTED as DOCUMENTS
from .sorter import (BATCH, WORKERS, Job, default_destination, keyword_folders, load_categories, remove_copies,
                     list_files, previous_progress, save_categories, scan, suggest)

app = FastAPI(title="Sortify")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

JOBS: dict[str, Job] = {}
DEFAULT_CATEGORIES = RESOURCES / "categories.default.json"
FOLDER_PICKER = None  # the desktop app puts its own folder picker here (see desktop.py)
_CLAUDE_VERSION: dict = {}


def clean(path: str | None) -> str:
    return (path or "").strip().strip('"').strip()


def resolve_dest(source: Path, destination: str | None) -> Path:
    d = clean(destination)
    return Path(d).expanduser() if d else default_destination(source)


@app.get("/api/health")
def health():
    if "v" not in _CLAUDE_VERSION:
        _CLAUDE_VERSION["v"] = claude_code.version()
    return {"ok": True, "claude_code": _CLAUDE_VERSION["v"], "model": claude_code.MODEL if claude_code.MODEL in claude_code.MODELS else "sonnet",
            "models": list(claude_code.MODELS),
            "batch": BATCH, "workers": WORKERS, "speech_cached": speech_model_cached(),
            "formats": {"document": sorted(DOCUMENTS), "photo": sorted(PHOTO),
                        "video": sorted(VIDEO), "audio": sorted(AUDIO)}}


@app.get("/api/scan")
def scan_folder(path: str, recursive: bool = False, destination: str | None = None):
    src = Path(clean(path)).expanduser()
    if not clean(path) or not src.is_dir():
        return {"exists": False, "count": 0, "bytes": 0}
    dest = resolve_dest(src, destination)
    return {"exists": True, **scan(src, recursive, dest), "default_destination": str(default_destination(src))}


@app.get("/api/progress")
def progress(path: str, recursive: bool = False, destination: str | None = None,
             kinds: list[str] | None = Query(default=None)):
    """What an earlier run already sorted from this folder (read only), so the dashboard can show it
    before Start is pressed. {"exists": False} when nothing was sorted yet."""
    src = Path(clean(path)).expanduser()
    if not clean(path) or not src.is_dir():
        return {"exists": False}
    return previous_progress(src, resolve_dest(src, destination), recursive, kinds=kinds)


PREVIEW_MAX = 320  # pages on the globe


@app.get("/api/previews")
def previews(path: str, recursive: bool = False, destination: str | None = None,
             kinds: list[str] | None = Query(default=None)):
    """A random (but stable) sample of the folder's files, for the globe before sorting starts."""
    src = Path(clean(path)).expanduser()
    if not clean(path) or not src.is_dir():
        return {"files": []}
    allowed = set(kinds) if kinds is not None else None
    files = [str(p) for p in list_files(src, recursive, resolve_dest(src, destination))
             if allowed is None or kind_of(p) in allowed]
    random.Random(0).shuffle(files)
    return {"files": files[:PREVIEW_MAX]}


def thumb_response(p: Path):
    if p.suffix.lower() not in SUPPORTED or not p.is_file():
        raise HTTPException(404, "Not a supported file")
    out = thumbs.thumb(p)
    if not out:
        raise HTTPException(404, "No preview")
    return FileResponse(out, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@app.get("/api/thumb")
def thumb(path: str):
    """Preview of one file (read only); Word, Excel and audio files get a badge."""
    return thumb_response(Path(clean(path)).expanduser())


@app.get("/api/categories")
def get_categories():
    return load_categories()


@app.get("/api/categories/keywords")
def keyword_categories():
    """The fixed folders of Keywords mode, so the dashboard can show them before sorting starts."""
    return keyword_folders()


@app.get("/api/categories/default")
def default_categories():
    with open(DEFAULT_CATEGORIES, encoding="utf-8") as f:
        return json.load(f)


@app.put("/api/categories")
def put_categories(cats: list[dict]):
    try:
        return save_categories(cats)
    except ValueError as e:
        raise HTTPException(400, str(e))


class SuggestRequest(BaseModel):
    source: str
    group_by: Literal["type", "client"] = "type"
    recursive: bool = False
    model: Literal["haiku", "sonnet", "opus"] | None = None


@app.post("/api/suggest")
def suggest_folders(req: SuggestRequest):
    src = Path(clean(req.source)).expanduser()
    if not src.is_dir():
        raise HTTPException(400, f"Source folder not found: {src}")
    try:
        return suggest(src, req.recursive, req.group_by, req.model or claude_code.MODEL)
    except (ValueError, claude_code.ClaudeCodeError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/pick-folder")
def pick_folder():
    """Open the native folder picker on this computer and return the chosen path."""
    if FOLDER_PICKER:
        return {"path": FOLDER_PICKER()}
    code = (
        "import tkinter as tk\nfrom tkinter import filedialog\n"
        "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
        "print(filedialog.askdirectory(title='Choose a folder') or '')"
    )
    try:
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600)
    except Exception as e:
        raise HTTPException(500, f"Folder picker unavailable: {e}")
    path = out.stdout.strip()
    return {"path": str(Path(path)) if path else ""}


class JobRequest(BaseModel):
    source: str
    destination: str | None = None
    mode: Literal["claude", "keywords"] = "claude"
    recursive: bool = False
    limit: int = 0
    model: Literal["haiku", "sonnet", "opus"] | None = None  # None: the default (sonnet, or CLAUDE_MODEL)
    rename: bool = False  # give sorted copies with meaningless names a clear one (Claude mode only)
    finish_with_keywords: bool = False  # after a plan limit: sort what is left with keywords, into Claude's folders
    kinds: list[Literal["document", "photo", "video", "audio"]] | None = None


@app.post("/api/jobs")
def start_job(req: JobRequest):
    src = Path(clean(req.source)).expanduser()
    if not src.is_dir():
        raise HTTPException(400, f"Source folder not found: {src}")
    dest = resolve_dest(src, req.destination)
    if dest.resolve() == src.resolve():
        raise HTTPException(400, "Choose a destination different from the source folder.")
    for j in JOBS.values():
        if j.status in ("queued", "running"):
            raise HTTPException(409, "A sort is already running. Stop it first.")
    # a sorted folder from an earlier run is fine: the job carries on and skips what is already sorted
    try:
        job = Job(src, dest, req.mode, req.recursive, max(req.limit, 0), req.model or claude_code.MODEL, req.rename,
                  keywords_fallback=req.finish_with_keywords, kinds=req.kinds)
    except ValueError as e:
        raise HTTPException(400, str(e))
    thumbs.clear()
    JOBS[job.id] = job
    threading.Thread(target=job.run, daemon=True).start()
    return {"id": job.id}


def get_job(job_id: str) -> Job:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "This sort is no longer in memory (the backend was restarted).")
    return job


@app.get("/api/jobs/{job_id}")
def job_state(job_id: str):
    return get_job(job_id).snapshot()


@app.get("/api/jobs/{job_id}/events")
async def job_events(job_id: str):
    """Server-sent events: a fresh snapshot whenever something changes."""
    job = get_job(job_id)

    async def stream():
        last, idle = -1, 0
        while True:
            if job.version != last:
                last, idle = job.version, 0
                snap = job.snapshot()
                yield f"data: {json.dumps(snap)}\n\n"
                if snap["status"] in ("done", "cancelled", "error") and job.finished:
                    break
            else:
                idle += 1
                if idle % 75 == 0:  # keep-alive every ~15s
                    yield ": ping\n\n"
            await asyncio.sleep(0.2)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    get_job(job_id).cancel_event.set()
    return {"ok": True}


@app.get("/api/jobs/{job_id}/folder/{key}")
def folder_files(job_id: str, key: str):
    return get_job(job_id).folder_files(key)


@app.get("/api/jobs/{job_id}/renamed")
def renamed_files(job_id: str):
    """The sorted copies that got a new name (old name -> new name)."""
    return get_job(job_id).renamed_files()


@app.get("/api/jobs/{job_id}/files")
def job_files(job_id: str):
    """Every file in the sort as [id, path], so the globe can show the pages it already loaded."""
    return [[f["id"], f["src"]] for f in get_job(job_id).files.values()]


@app.get("/api/jobs/{job_id}/thumb/{file_id}")
def job_thumb(job_id: str, file_id: str):
    rec = get_job(job_id).files.get(file_id)
    if not rec:
        raise HTTPException(404, "Unknown file")
    return thumb_response(Path(rec["src"]))


class MoveRequest(BaseModel):
    file_id: str
    to: str


@app.post("/api/jobs/{job_id}/move")
def move_file(job_id: str, req: MoveRequest):
    job = get_job(job_id)
    if job.status in ("queued", "running"):
        raise HTTPException(409, "Wait until sorting has finished.")
    try:
        job.move(req.file_id, req.to)
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


class RemoveRequest(BaseModel):
    source: str
    destination: str | None = None


@app.post("/api/remove-copies")
def remove_sorted_copies(req: RemoveRequest):
    src = Path(clean(req.source)).expanduser()
    dest = resolve_dest(src, req.destination)
    try:
        return {"removed": remove_copies(dest)}
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))


class OpenRequest(BaseModel):
    path: str


@app.post("/api/open")
def open_path(req: OpenRequest):
    p = Path(req.path)
    if not p.exists():
        raise HTTPException(404, "Not found")
    if sys.platform == "win32":
        os.startfile(str(p))  # noqa: S606 - local desktop app
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)])
    return {"ok": True}


def serve_dashboard(folder: Path):
    """Desktop app only: serve the built dashboard from the backend itself (added after the /api routes)."""
    app.mount("/", StaticFiles(directory=folder, html=True), name="dashboard")
