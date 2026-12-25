"""Bundle only the FastAPI/PWA build inputs, never local databases or credentials."""

from pathlib import Path
import tarfile

root = Path(__file__).resolve().parent
target = root.parent / "src/out/cloud-check/mytouareg.tar.gz"
target.parent.mkdir(parents=True, exist_ok=True)
files = [
    "compose.yaml",
    "Dockerfile",
    ".dockerignore",
    "requirements.txt",
    "backend/main.py",
    "backend/relay.py",
    "backend/observation.py",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/index.html",
    "frontend/main.jsx",
    "frontend/style.css",
    "frontend/Observation.jsx",
    "frontend/vite.config.js",
    "frontend/scripts/stamp-sw.mjs",
]
files.extend(
    "frontend/public/" + f
    for f in (
        "sw.js",
        "192.png",
        "512.png",
        "icon.svg",
        "manifest.webmanifest",
        "touareg-cr.webp",
        "touareg.svg",
        "vw.svg",
        "vw-180.png",
        "vw-192.png",
        "vw-512.png",
        "vw-maskable-512.png",
    )
)
with tarfile.open(target, "w:gz") as archive:
    for name in files:
        source = root / name
        if source.is_symlink() or not source.is_file():
            raise ValueError(name)
        info = archive.gettarinfo(str(source), arcname=name)
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.mode = 0o644
        with source.open("rb") as data:
            archive.addfile(info, data)
print(target)
