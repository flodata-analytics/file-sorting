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
sort_pdfs.py the original command-line keyword sorter (still works on its own)
```

## Run it for the first time (on any Windows computer)

Open **Command Prompt** or **PowerShell** (press Windows key, type `cmd`, press Enter) and type these one by one.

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

## The app (no start.bat or stop.bat)

Sortify can also be built as an app that opens in its own window. Close the window to stop it.

- **Windows:** double-click `build_exe.bat`. The app appears as `release\Sortify.exe`.
- **Mac:** on the GitHub page, open **Actions > Build desktop app > Run workflow**. Download the zip for your
  Mac (Apple chip or Intel) from the bottom of the finished run.

Whoever uses the app does not need Python or Node.js. For sorting with Claude they still need
[Claude Code](https://claude.com/claude-code) installed and signed in; keyword sorting works without it.

The app is not code-signed, so the first launch shows a warning. Windows: **More info > Run anyway**.
Mac: try to open it, then **System Settings > Privacy & Security > Open Anyway**.

The app keeps your folder list and its log in `%LOCALAPPDATA%\Sortify`
(Mac: `~/Library/Application Support/Sortify`).

## The dashboard  (dummy)

| | |
|---|---|
| **Edit folders** | See and change the folder list. Each folder has a *rule* that Claude reads to decide. **Suggest folders** lets Claude look at a sample of your files and propose folders, by document type or by client / project. |
| **Engine** | **Claude (your plan)**: reads every PDF, including scanned ones. **Keywords (free)**: 12 fixed folders, offline. |
| **Try 50 files first** | Sort a random 50 to check the folders before doing everything. |
| **Click a folder** | Every file with Claude's summary. Open a PDF, or **Move to** another folder if it's wrong. |
| **Remove sorted copies** | Deletes the copies (your originals are untouched), so you can sort again. |
| ☀ / ☾ | Light or dark. |

## Files it sorts

| Type | Files | How it is read |
|---|---|---|
| Documents | PDF, Word, Excel, CSV | the text; scanned PDFs are looked at |
| Photos | JPG, PNG, HEIC, WEBP, GIF, BMP, TIFF | small previews, many on one sheet |
| Videos | MP4, MOV, M4V, 3GP, AVI, MKV, WEBM | 3 frames from each |
| Audio | MP3, M4A, WAV, AAC, FLAC, OGG, OPUS | stored details and name; if those are not enough, the first minute of speech |

Claude cannot hear audio. When a file has no artist and album or genre, your computer writes down what is said
in its first 60 seconds and Claude reads that. The first time, this downloads a speech helper (about 500 MB).
The audio itself never leaves your computer; the written words go to Claude, like document text does.

Photos go to `<destination>\Photos\<Folder>`, videos to `Videos\`, audio to `Audio\`. Documents stay as before.
A photo that was only resized or saved again counts as a duplicate. Videos and audio must be exact copies, so
two singers' versions of one song are both kept.

**Keywords (free)** mode cannot see or hear: photos, videos and audio are sorted by name and stored details only.

## How it works

1. **Read**: extracts the text of the first 3 pages of each document, previews each photo, reads audio details,
   and fingerprints every file. Originals are only read.
2. **Duplicates**: identical files, and files with exactly the same text (re-saved or re-exported copies).
   The oldest copy is sorted normally; the others go to `_Duplicates`.
3. **Label**: runs `claude -p` (Claude Code, headless) with 25 files per call, 4 calls at a time. Claude picks a
   folder and writes a summary for each file. Scanned PDFs (no text) are opened by Claude with its Read tool.
   Token use is shown live; it counts against your Claude plan's usage limits, not a bill.
4. **Copy**: copies each file into `<destination>\<Folder>\`. Default destination: `<your folder> (sorted)`, next
   to your folder. `sorted.csv` lists every file, its folder, summary and original path.

**Your original files are never moved, renamed or deleted.**

Settings (environment variables): `CLAUDE_MODEL` (default `sonnet`), `CLAUDE_WORKERS` (default 4),
`SORTER_BATCH` (files per call, default 25).

## If something breaks

- *"Claude Code was not found"*: install it, run `claude` once in a terminal to sign in, then run `stop.bat` and `start.bat` again.
- *"Claude Code stopped: … usage limit"*: your plan's limit was reached. Wait for it to reset, press
  **Remove sorted copies**, and start again (or use **Try 50 files first** to sort in smaller runs).
- A file in `_Needs_Review`: Claude couldn't label it. Click the folder and move it by hand.
