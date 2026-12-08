# File sorter (Sortify): instructions for the agent

This project sorts a folder of documents, photos, videos and audio into folders with a live dashboard. The person using it is not a developer:
do the technical work yourself, keep messages short, and use plain words ("folder", not "directory").

## Ground rules

1. Never move, rename or delete the person's original files. The tool only reads them and makes sorted copies.
2. Never commit or share anything in `backend/work/`, or any sorted output: it contains their documents.

## "Open my PDF sorter"

1. If `backend/.venv` or `frontend/node_modules` is missing, run `setup.bat` (or the commands inside it).
2. Start both servers in the background:
   - `backend/.venv/Scripts/python -m uvicorn app.main:app --port 8000` (from `backend/`)
   - `npm run dev` (from `frontend/`)
3. Tell them: the dashboard is at http://localhost:5173. Choose the folder, check the folders under
   **Edit folders** (or press **Suggest folders**), then **Start sorting**.

If port 8000 is already taken, a copy is probably already running: just send them the link.

## Doing it from the chat instead

The backend API does everything the dashboard does (`backend/app/main.py`): `POST /api/suggest`,
`PUT /api/categories`, `POST /api/jobs`, `GET /api/jobs/{id}`, `POST /api/remove-copies`.
