# Media sorting Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Sortify also sorts photos, videos and audio on the same dashboard.

**Architecture:** A new `media.py` reads media (previews, frames, tags, speech) and `sheets.py` joins previews into
numbered sheets for Claude. `sorter.Job` stays the single pipeline: folders gain a `kind`, and batches are made per kind.

**Tech Stack:** FastAPI, Pillow, pillow-heif, PyAV (`av`), mutagen, faster-whisper, React.

**Spec:** `docs/superpowers/specs/2026-12-08-media-sorting-design.md`

## Global Constraints

- Originals are only read. Never moved, renamed or deleted.
- Document sorting behaves as before; earlier progress files still carry on.
- Photos: jpg jpeg png heic heif webp gif bmp tif tiff. Videos: mp4 mov m4v 3gp avi mkv webm. Audio: mp3 m4a wav aac flac ogg opus.
- Media copies go to `<sorted>\Photos|Videos|Audio\<Folder>`; documents stay at `<sorted>\<Folder>`.
- Speech: first 60 seconds, multilingual `small` model, only when artist and (album or genre) are missing, never in keywords mode.
- No commits unless the person asks.

## Review Focus

- Empty or broken media file: the run finishes; that file lands in Needs review.
- Sideways phone photo (EXIF rotation): the preview is upright.
- Speech model cannot be downloaded: the run finishes on details and names, with one warning.
- Similar but different pictures (two screenshots, burst shots): not marked duplicate.
- Hindi or other non-Latin file names: sorted and copied normally.

## Interfaces

```python
# media.py
PHOTO, VIDEO, AUDIO: set[str]            # suffixes
SUPPORTED: set[str]                      # documents + media
def kind_of(path: Path) -> str           # "document" | "photo" | "video" | "audio"
def photo_preview(path: Path, size: int) -> PIL.Image          # upright RGB, raises on broken
def video_frames(path: Path, count: int, size: int) -> tuple[list[Image], float]   # frames, seconds
def audio_info(path: Path) -> dict       # {"title","artist","album","genre": str, "duration": float}
def tags_enough(info: dict) -> bool
def transcribe(path: Path, seconds: int = 60) -> str           # raises SpeechUnavailable
def fingerprint(img) -> tuple[int, bytes]                       # 256-bit dhash, 256x256 gray
def same_picture(a, b) -> bool
# sheets.py
def make_sheets(items: list[tuple[str, list[Image]]], out_dir: Path, per_sheet: int, cols: int) -> list[Path]
# claude_code.py  (same return shape as classify_batch)
def classify_sheets(items, sheets: list[Path], categories, kind: str, model, rename)
def classify_audio(items, categories, model, rename)
# sorter.py
KIND_DIRS = {"photo": "Photos", "video": "Videos", "audio": "Audio"}
# category: {"key","label","rule","kind"}; file record adds "kind","duration"
# scan() adds "kinds": {kind: count}
```

## Tasks

### Task 1: Reading media (`media.py`, `sheets.py`, requirements)
- [ ] Add `av`, `mutagen`, `faster-whisper`, `pillow-heif` to `backend/requirements.txt`; install; add `backend/models/` to `.gitignore`.
- [ ] Tests `backend/tests/test_media.py`: `kind_of`; rotated JPEG preview is portrait; broken file raises; generated MP4 gives 3 frames and its length; tagged MP3 gives artist/album and `tags_enough`; resized copy is `same_picture`, two different screens are not; sheets hold all items.
- [ ] See them fail, implement, see them pass.

### Task 2: Folders and the sorting pipeline (`sorter.py`, `categories.default.json`, `claude_code.py`)
- [ ] Tests `backend/tests/test_sorter.py` with Claude calls replaced by fakes: mixed folder lands in the right kind folders; originals unchanged (hashes); old `categories.json` without kinds gets media folders; docs-only progress still resumes; move refuses another kind's folder; broken and Hindi-named files; speech unavailable warns once; keywords mode.
- [ ] See them fail, implement, see them pass.

### Task 3: Previews and server (`thumbs.py`, `main.py`)
- [ ] Tests `backend/tests/test_api.py`: `/api/thumb` returns a JPEG for photo, video and audio; `/api/scan` returns `kinds`; `/api/categories` has all four kinds.
- [ ] See them fail, implement, see them pass.

### Task 4: Dashboard
- [ ] Cards and folder chips only for kinds present in the folder; kind label on media cards.
- [ ] "Edit folders" tabs per kind; "Suggest folders" on the Documents tab only.
- [ ] Move list limited to the file's kind; length shown for audio and video; wording made general.
- [ ] Verify: `npm run build` succeeds; try the dashboard in a browser.

### Task 5: App, docs, real run
- [ ] `desktop/build.py` collects the new packages; README and CLAUDE.md updated.
- [ ] Small real run with Claude and one with speech, on generated files in the scratchpad.
- [ ] Build the Windows app and start it.
- [ ] Run all tests; review the whole diff.
