"""The desktop app: the sorter in its own window. No terminal, no start/stop scripts.

It runs the same backend inside the app, serves the built dashboard from it, and shows it in a native window
(Edge WebView2 on Windows, WebKit on Mac). Closing the window stops everything.

Run from the code:  python backend/desktop.py   (after `npm run build` in frontend/)
Build the app:      python desktop/build.py
"""
import os
import socket
import sys
import threading
import time
from pathlib import Path

from app.paths import DATA, FROZEN, RESOURCES

TITLE = "Sortify - Powered by Claude"
PORT = 48765  # kept the same between runs, so the window remembers the chosen folders and the theme


def _prepare():
    DATA.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None or sys.stderr is None:  # a windowed app has no console to print to
        log = open(DATA / "app.log", "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    if sys.platform == "darwin":  # apps opened from Finder get a very short PATH, so `claude`/`node` are missed
        extra = [str(Path.home() / ".local" / "bin"), "/opt/homebrew/bin", "/usr/local/bin"]
        os.environ["PATH"] = os.pathsep.join(extra + [os.environ.get("PATH", "")])


def _free_port() -> int:
    for port in (PORT, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise OSError("No free port on this computer")


def _running(jobs) -> list:
    return [j for j in list(jobs.values()) if j.status in ("queued", "running")]


def main():
    _prepare()
    import uvicorn
    import webview

    from app import main as backend

    dashboard = RESOURCES / "dist" if FROZEN else RESOURCES.parent / "frontend" / "dist"
    if not (dashboard / "index.html").is_file():
        raise SystemExit("The dashboard is not built yet. Run `npm run build` in the frontend folder.")
    backend.serve_dashboard(dashboard)

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(backend.app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.time() + 30
    while not server.started:
        if time.time() > deadline:
            raise SystemExit("The sorter did not start. See app.log.")
        time.sleep(0.05)

    window = webview.create_window(TITLE, f"http://127.0.0.1:{port}", width=1360, height=900, min_size=(900, 640),
                                   text_select=True)

    def pick_folder() -> str:  # the app's own folder picker, used by the Browse buttons
        chosen = window.create_file_dialog(webview.FileDialog.FOLDER)
        return str(Path(chosen[0])) if chosen else ""

    backend.FOLDER_PICKER = pick_folder

    def guard():  # ask "are you sure?" on closing, but only while a sort is running
        while True:
            window.confirm_close = bool(_running(backend.JOBS))
            time.sleep(0.5)

    webview.start(
        lambda: threading.Thread(target=guard, daemon=True).start(),
        private_mode=False, storage_path=str(DATA / "webview"),
        localization={"global.quitConfirmation":
                      "A sort is still running. Close anyway? Files already sorted are kept, "
                      "and you can carry on next time."},
    )

    # the window is closed: stop any sort and save its progress, then leave without waiting for Claude calls
    jobs = _running(backend.JOBS)
    for job in jobs:
        job.cancel_event.set()
    for job in jobs:
        job._write_log()
    os._exit(0)


if __name__ == "__main__":
    main()
