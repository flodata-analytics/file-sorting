"""Builds the desktop app for the computer it runs on (an app can't be built for Windows on a Mac or the reverse).

    Windows ->  release/Sortify.exe
    Mac     ->  release/Sortify.app  (zipped as release/Sortify-mac-<chip>.zip)

Needs: pip install -r backend/requirements.txt -r desktop/requirements.txt, and Node.js.
Only program files are packed: never the person's folder list, previews, logs or documents.
"""
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import icon  # desktop/icon.py

ROOT = Path(__file__).resolve().parent.parent
BACKEND, FRONTEND, DESKTOP = ROOT / "backend", ROOT / "frontend", ROOT / "desktop"
OUT, WORK = ROOT / "release", ROOT / "build"
NAME = "Sortify"


def run(*cmd, cwd=ROOT):
    print(">", " ".join(map(str, cmd)))
    subprocess.run([str(c) for c in cmd], cwd=cwd, check=True)


def main():
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("Node.js (npm) is needed to build the dashboard.")
    if not (FRONTEND / "node_modules").is_dir():
        run(npm, "ci", cwd=FRONTEND)
    app_icon = icon.make()  # before the dashboard build, which packs the browser tab icon
    run(npm, "run", "build", cwd=FRONTEND)

    mac = sys.platform == "darwin"
    sep = ";" if sys.platform == "win32" else ":"
    args = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
        "--name", NAME, "--icon", app_icon,
        # Windows: one single .exe. Mac: an .app bundle (a single file does not work well there).
        "--onedir" if mac else "--onefile",
        "--paths", BACKEND,
        "--distpath", OUT, "--workpath", WORK, "--specpath", WORK,
        "--add-data", f"{FRONTEND / 'dist'}{sep}dist",
        "--add-data", f"{BACKEND / 'categories.default.json'}{sep}.",
        "--collect-submodules", "uvicorn",
        "--collect-all", "pypdfium2", "--collect-all", "pypdfium2_raw",
        "--collect-data", "docx",
        # photos, videos and audio: these carry their own libraries and data files
        "--collect-all", "av", "--collect-all", "pillow_heif",
        "--collect-all", "faster_whisper", "--collect-all", "ctranslate2", "--collect-all", "onnxruntime",
        "--exclude-module", "tkinter",
    ]
    if mac:
        args += ["--osx-bundle-identifier", "com.sortify.app"]
    run(*args, BACKEND / "desktop.py")

    if mac:
        chip = "apple-silicon" if platform.machine() == "arm64" else "intel"
        zip_path = OUT / f"Sortify-mac-{chip}.zip"
        run("ditto", "-c", "-k", "--keepParent", OUT / f"{NAME}.app", zip_path)  # keeps the app's permissions
        print("\nBuilt:", zip_path)
    else:
        print("\nBuilt:", OUT / (f"{NAME}.exe" if sys.platform == "win32" else NAME))


if __name__ == "__main__":
    main()
