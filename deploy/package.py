"""Bundle the API/PWA source inputs for deployment, never local data or credentials."""

from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[1]
target = ROOT / "dist" / "touareg-cloud-source.tar.gz"
target.parent.mkdir(parents=True, exist_ok=True)
files = [
    "deploy/compose.yaml",
    "deploy/Dockerfile",
    "deploy/Dockerfile.offline",
    "apps/api/requirements.txt",
    "apps/api/backend/main.py",
    "apps/api/backend/notifications.py",
    "apps/api/backend/observation.py",
    "apps/api/backend/outbox.py",
    "apps/api/backend/tenancy.py",
    "apps/worker/worker.py",
    "tools/backup_restore.py",
    "tools/ota_release.py",
    "apps/web/package.json",
    "apps/web/package-lock.json",
    "apps/web/index.html",
    "apps/web/main.jsx",
    "apps/web/Maintenance.jsx",
    "apps/web/Observation.jsx",
    "apps/web/DateField.jsx",
    "apps/web/Pagination.jsx",
    "apps/web/style.css",
    "apps/web/tripFlow.js",
    "apps/web/vite.config.js",
    "apps/web/scripts/stamp-sw.mjs",
]
files.extend(
    "apps/web/public/" + f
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
        source = ROOT / name
        if source.is_symlink() or not source.is_file():
            raise ValueError(name)
        info = archive.gettarinfo(str(source), arcname=name)
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.mode = 0o644
        with source.open("rb") as data:
            archive.addfile(info, data)
print(target)
