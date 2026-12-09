# Sortify

*Powered by Claude*

Point it at a folder of documents, photos, videos and audio. Claude looks at every file, sorts copies into
folders, writes a one-line summary of each, finds duplicates, and you watch it happen on a live dashboard on
your own computer.

Built on the same idea as [claude-photo-sorter](https://github.com/kairothq/claude-photo-sorter): it runs
**Claude Code in the background on your own Claude plan, so no API key is needed.**

```
backend/     FastAPI (Python): scan, duplicates, Claude Code labelling, copying
frontend/    React + Tailwind dashboard (Vite)
desktop/     PyInstaller build scripts for Sortify.exe / Sortify.app
sort_pdfs.py the original command-line keyword sorter (still works on its own)
```

## Running guide (from source)

### First-time setup (Windows)

Open **Command Prompt** or **PowerShell** (press Windows key, type `cmd`, press Enter) and run these steps:

**1. Install the tools** (skip any you already have)
```
winget install Git.Git
winget install Python.Python.3.12
winget install OpenJS.NodeJS.LTS
```
Then **close Command Prompt and open it again** (so it finds the new tools).

**2. Install Claude Code and sign in**
```
npm install -g @anthropic-ai/claude-code
claude
```
A browser opens: log in with your Claude account. Then type `/exit` to come back.
(Only needed for Claude mode. Keywords mode works without it.)

**3. Download the code**
```
cd Desktop
git clone https://github.com/ayushrathaur-collab/file-sorting.git
cd file-sorting
```

**4. Set it up (once)**
```
.\setup.bat
```

**5. Start it**
```
.\start.bat
```
The dashboard opens at http://localhost:5173. Pick your **folder**, then **Start sorting**.

**After downloading a newer version:** run `.\setup.bat` once more.

**Next time:** just double-click `start.bat` in the `file-sorting` folder. It runs hidden in the background
(no black windows) and opens the dashboard. To stop it, double-click `stop.bat`.
If something goes wrong, the `logs` folder has its messages.

### Running manually (for development)

- **Backend:** from `backend/`, run `.venv\Scripts\python -m uvicorn app.main:app --port 8000` (add `--reload` while editing Python files).
- **Frontend:** from `frontend/`, run `npm run dev` and open http://localhost:5173.
- **Desktop window from source:** build the frontend (`npm run build` in `frontend/`), then run `backend\.venv\Scripts\python backend\desktop.py`.
- **Tests:** run `pytest backend\tests -q` from the project root.

## Build guide (desktop app)

Sortify can be packaged as a standalone desktop app that opens in its own window (no terminal, no `start.bat` or `stop.bat`—just close the window to stop it).

- **Windows (`release\Sortify.exe`):** double-click `build_exe.bat` (or run `python desktop/build.py` in a Python environment with `backend/requirements.txt` and `desktop/requirements.txt` installed, plus Node.js for the frontend build).
- **Mac (`release\Sortify-mac-<chip>.zip`):** run `python desktop/build.py` on a Mac, or on the GitHub page open **Actions > Build desktop app > Run workflow** and download the artifact for Apple Silicon or Intel.

Whoever uses the built app does not need Python or Node.js. For sorting with Claude they still need
[Claude Code](https://claude.com/claude-code) installed and signed in; **Keywords (free)** mode works without it.

The app is not code-signed, so the first launch shows a warning. Windows: **More info > Run anyway**.
Mac: try to open it, then **System Settings > Privacy & Security > Open Anyway**.

The packaged app keeps your folder list, logs, cached thumbnails, and downloaded speech model in `%LOCALAPPDATA%\Sortify`
(Mac: `~/Library/Application Support/Sortify`).

## The dashboard

| | |
|---|---|
| **Edit folders** | See and edit your folder list across **Documents**, **Photos**, **Videos**, and **Audio**. Each folder has a *rule* that Claude reads to decide. **Suggest folders** (at the top of the modal) samples your files across all present types and proposes folders in one click—grouped by document type or by client / project. |
| **Engine & Model** | **Claude (your plan)** with **Haiku**, **Sonnet**, or **Opus** (each showing cost/speed/accuracy tags). **Keywords (free)** sorts offline using fixed folders. |
| **Options** | **Rename unclear file names** (renames sorted copies only; originals stay untouched), **Try 50 files first** (test on a 50-file sample), and **Include subfolders**. |
| **File types** | Checkboxes for **Documents**, **Photos**, **Videos**, and **Audio** with all supported extensions listed. Unchecked types are ignored; if you sort one type now and all types later, already-sorted files are skipped automatically. |
| **Click a folder** | Inspect every sorted file with Claude's summary, open a file, or **Move to** another folder of the same type. |
| **Remove sorted copies** | Deletes the sorted copies and `sorted.csv` (your originals are untouched), so you can sort again. |
| ☀ / ☾ | Light or dark theme. |

## Files it sorts

| Type | Files | How it is read |
|---|---|---|
| Documents | `.pdf`, `.docx`, `.doc`, `.pptx`, `.pptm`, `.ppt`, `.xlsx`, `.xlsm`, `.xls`, `.csv` | extracted text (first 3 pages for PDFs, slides for PowerPoint, first 5 sheets / 80 rows for Excel); scanned PDFs are opened by Claude directly |
| Photos | `.jpg`, `.jpeg`, `.png`, `.heic`, `.heif`, `.webp`, `.gif`, `.bmp`, `.tif`, `.tiff` | small previews packed onto numbered contact sheets |
| Videos | `.mp4`, `.mov`, `.m4v`, `.3gp`, `.avi`, `.mkv`, `.webm` | 3 frames (start, middle, end) packed onto numbered contact sheets |
| Audio | `.mp3`, `.m4a`, `.wav`, `.aac`, `.flac`, `.ogg`, `.opus` | stored tags and name; if those are not enough, the first 60 seconds of speech |

Claude cannot hear audio. When a file has no artist and album or genre, your computer transcribes what is said
in its first 60 seconds using a local Whisper model (`small`). The first time only, this downloads the model (about 500 MB) into `models/`; every future run loads it directly from disk with no re-download.
The audio itself never leaves your computer; only the transcribed text goes to Claude.

Sorted copies are grouped into `<destination>\Documents\<Folder>`, `<destination>\Photos\<Folder>`, `<destination>\Videos\<Folder>`, and `<destination>\Audio\<Folder>`, with `_Duplicates\` and `_Needs_Review\` at the top level.
A photo that was only resized or saved again counts as a duplicate. Videos and audio must be exact copies, so
two singers' versions of one song are both kept.

**Keywords (free)** mode cannot see or hear: photos, videos and audio are sorted by name and stored details only.

## How it works

1. **Read**: extracts text from documents, previews photos/videos, reads audio details (and transcribes untagged audio locally),
   and fingerprints every file. Originals are only read. Preview thumbnails for the globe/dashboard are cleared automatically whenever you start a new sort.
2. **Duplicates**: identical files, files with identical text, and resized/re-saved photos.
   The oldest copy is sorted normally; the others go to `_Duplicates`.
3. **Label**: runs `claude -p` (Claude Code, headless) with 25 documents/audio (or 32 photos / 24 videos on contact sheets) per call, 4 calls at a time. Claude picks a
   folder from your list and writes a summary for each file. Scanned PDFs (no text) are opened by Claude with its Read tool.
   Token use is shown live; it counts against your Claude plan's usage limits, not a bill.
4. **Copy**: copies each file into `<destination>\<Type>\<Folder>\`. Default destination: `<your folder> (sorted)`, next
   to your folder. `sorted.csv` and `sorter-progress.json` track every sorted copy so stopped or partial runs can resume cleanly.

**Your original files are never moved, renamed or deleted.**

Settings (environment variables): `CLAUDE_MODEL` (default `sonnet`), `CLAUDE_WORKERS` (default 4),
`SORTER_BATCH` (files per call, default 25).

## If something breaks

- *"Claude Code was not found"*: install it, run `claude` once in a terminal to sign in, then run `stop.bat` and `start.bat` again.
- *"Claude Code stopped: … usage limit"*: your plan's limit was reached. Wait for it to reset, press
  **Remove sorted copies**, and start again (or use **Try 50 files first** to sort in smaller runs).
- A file in `_Needs_Review`: Claude couldn't label it. Click the folder and move it by hand.
