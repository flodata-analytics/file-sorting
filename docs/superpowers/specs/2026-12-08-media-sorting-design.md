# Design: sort photos, videos and audio in Sortify

Status: approved and built, 2026-12-08

## Intent

Sortify sorts documents today. It should also sort photos, videos and audio, on the same dashboard, the way
[claude-photo-sorter](https://github.com/kairothq/claude-photo-sorter) does for photos and videos, and also
handle MP3s, which that project skips. The person using it is not a developer.

The reason behind the request was not stated.

## Goals

- One chosen folder may mix documents, photos, videos and audio; all get sorted in one run.
- The dashboard looks and behaves as it does now.
- Everything that works for documents works for the new types: try 50 first, stop and carry on, duplicates,
  move to another folder, remove sorted copies, rename unclear names, `sorted.csv`.

## Non-goals

- Face recognition, sorting by date or place, music recognition (identifying a song from its sound).
- "Suggest folders" for photos, videos and audio (it stays for documents).
- Copying the other project's code or look. Only its method is reused.

## Anti-goals

- Touching an original file.
- Uploading original photos, videos or audio anywhere.
- Document sorting behaving differently, or an earlier sorted folder no longer carrying on.

## Approaches

For audio (Claude cannot listen):

1. Stored details and file name only. Fast; unlabelled files end up in Needs review.
2. Write down the speech for every file. Most informed; slow, and wasted on tagged songs.
3. **Chosen:** stored details first, write down speech only when they are not enough. The person was unsure
   what their MP3s mostly are, and this works for music and for recordings.

For where it lives: extending Sortify (chosen, same dashboard as asked) rather than a second app, which would
duplicate the job, progress and folder code.

## Constraints

- Windows first; Python 3.14 in the existing environment. Checked with a dry run: `av`, `faster-whisper`,
  `mutagen` and `pillow-heif` have installable packages.
- No ffmpeg install: `av` decodes both video and audio itself.
- No API key: Claude Code on the person's plan, as now.

## Design

### File types

- Photos: jpg, jpeg, png, heic, heif, webp, gif, bmp, tif, tiff
- Videos: mp4, mov, m4v, 3gp, avi, mkv, webm
- Audio: mp3, m4a, wav, aac, flac, ogg, opus (opus and ogg cover WhatsApp voice notes)

### Folders

Each folder gets a `kind`: `document`, `photo`, `video` or `audio`. Claude only chooses among folders of the
file's own kind. An existing `categories.json` without kinds is read as document folders, and the media
defaults are added. Each kind ends with a catch-all. "Edit folders" gets one tab per kind.

| Kind | Default folders |
|---|---|
| Photos | Selfies; People and family; Pets and animals; Food and drinks; Travel and nature; Home and everyday; Documents and receipts; Memes and saved posts; Screenshots; Other photos |
| Videos | Talking and selfie videos; People and events; Travel clips; Screen recordings; Everyday clips |
| Audio | Songs and music; Voice notes; Call recordings; Lectures and talks; Podcasts and audiobooks; Other audio |

On disk, documents stay at `<sorted>\<Folder>`. Media go to `<sorted>\Photos\<Folder>`, `Videos\<Folder>` and
`Audio\<Folder>`, so names such as "Travel" do not collide. `_Duplicates` and `_Needs_Review` stay shared.

### How each type is read

- **Photos:** a small upright preview of each. Previews are joined into numbered sheets that Claude opens and
  labels together, which keeps use of the plan low.
- **Videos:** 3 frames (about 10%, 50% and 90% through) side by side, then sheets as for photos. A video whose
  frames cannot be read is judged by its name, else Needs review.
- **Audio:** title, artist, album, genre, length, file name and parent folder name. When artist and genre or
  album are missing, the first 60 seconds are written down on this computer (`faster-whisper`, multilingual
  `small` model, about 500 MB, downloaded once when first needed). If the download or listening fails, the
  sort continues on details and name, and the dashboard says so.

The model picker, batching, retries and plan-limit pop-up apply unchanged. A photo or video that Claude's
safety rules decline goes to Needs review.

### Duplicates

Identical files for every type. Photos also match when they look the same (resized or re-saved), using a strict
perceptual-hash threshold; the largest copy is kept. Videos and audio: identical files only.

### Keywords (free) mode

No picture or sound understanding. Media are sorted by file name and stored details only (for example
screenshots, screen recordings, call recordings, tagged songs); the rest go to the kind's catch-all.

### Rename unclear names

Applies to media too: for example `IMG_2041.jpg` gets a short description, a tagged song gets
"Artist - Title". Same scoring rule as documents.

### Dashboard

Same layout and animation. Photos and videos show real previews, audio shows a badge. File lists show length
for audio and video instead of pages. Wording that says "PDF" or "document" becomes general. Folder cards say
which kind they hold.

### Setup, app and docs

New packages go into `backend/requirements.txt` (setup installs them). The desktop build must include them, so
the app gets noticeably bigger. README and CLAUDE.md are updated.

## Checking it works

- Automated tests with generated sample photos, videos and audio, including mixed folders, an old
  `categories.json`, resuming, and proof that originals are unchanged.
- One small real run with Claude (uses a little of the plan) and one with speech to confirm audio.
- Rebuild the Windows app and start it. The Mac build cannot be checked from this computer.

## Left to the builder

Sheet size and layout, the perceptual-hash threshold, code structure.
