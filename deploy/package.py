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
    "apps/api/backend/admin_api.py",
    "apps/api/backend/admin_store.py",
    "apps/api/backend/install_package.py",
    "apps/api/backend/notifications.py",
    "apps/api/backend/observation.py",
    "apps/api/backend/outbox.py",
    "apps/api/backend/tenancy.py",
    "apps/worker/worker.py",
    "apps/admin/index.html",
    "apps/admin/main.js",
    "apps/admin/style.css",
    "apps/signer/main.py",
    "apps/signer/requirements.txt",
    "apps/signer/README.md",
    "deploy/signer.Dockerfile",
    "deploy/compose.signer.yaml",
    ".github/workflows/release-build.yml",
    "edge/installer/build_usb.py",
    "edge/installer/cloudagent_configure.py",
    "docs/licenses/THIRD_PARTY_NOTICES.md",
    "LICENSE",
    "tools/backup_restore.py",
    "tools/ota_release.py",
    "tools/build_pipeline.py",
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
for directory in ("edge/packages", "docs/licenses"):
    for path in sorted((ROOT / directory).rglob("*")):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo"):
            continue
        relative = path.relative_to(ROOT).as_posix()
        if relative not in files:
            files.append(relative)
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
