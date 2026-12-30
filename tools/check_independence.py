#!/usr/bin/env python3
"""Check the active cloud product paths for legacy module/service dependencies.

This is intentionally source-level: it scans runtime code, installers, configs and
deploy files, not migration records, tests, or the frozen upstream history.
Legacy import-only helpers (manual relay / shortcut generators) are out of the
default runtime chain and are listed by the tool but not scanned.
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
SCAN = (
    "apps/api/backend/main.py",
    "apps/api/backend/notifications.py",
    "apps/api/backend/observation.py",
    "apps/web",
    "edge/cloudagent",
    "edge/cloudsense/src",
    "edge/cloudsense/build.sh",
    "edge/installer",
    "edge/packages/VW_CT/Update",
    "edge/packages/VW_CTS/Update",
    "deploy",
)
SKIP_PARTS = {"node_modules", "dist", "__pycache__", ".venv", "out", "tests"}
SKIP_SUFFIXES = {".md", ".png", ".jpg", ".webp", ".ico", ".woff", ".woff2", ".jar", ".zip", ".gz"}
TEXT_NAMES = {"Dockerfile", "Dockerfile.offline", ".dockerignore"}
FORBIDDEN = (
    "VW_CloudProbe", "VW_CloudSense", "vwcs.", "cloudprobe", "cloudsense_snapshot",
    "cloudsense_probe", "probe.conf", "mytouareg.ishere.cn", "127.0.0.1:6001",
    "VoiceClimate", "local_host", "local_port", "/tmp/dash.state", ".ota_pending",
)
LEGACY_ONLY = (
    "apps/api/backend/relay.py",
    "apps/api/backend/import_snapshot.py",
    "tools/shortcuts/",
    "edge/updater/ (awaiting independent allowlist rewrite)",
)


def iter_files(entry):
    path = ROOT / entry
    if path.is_file():
        yield path
        return
    if not path.is_dir():
        return
    for child in sorted(path.rglob("*")):
        if not child.is_file() or any(part in SKIP_PARTS for part in child.parts):
            continue
        if child.name == "README.md":
            continue
        if child.suffix.lower() in SKIP_SUFFIXES:
            continue
        yield child


def main():
    hits = []
    checked = 0
    for entry in SCAN:
        for path in iter_files(entry):
            rel = path.relative_to(ROOT).as_posix()
            if path.name not in TEXT_NAMES and path.suffix.lower() not in {
                ".py", ".jsx", ".js", ".mjs", ".json", ".html", ".css", ".sh", ".c", ".h",
                ".java", ".yaml", ".yml", ".example", ".txt",
            }:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            checked += 1
            for token in FORBIDDEN:
                if token in text:
                    hits.append(f"{rel}: forbidden legacy token {token!r}")
    if hits:
        print("INDEPENDENCE CHECK FAILED:")
        for hit in hits:
            print("  -", hit)
        return 1
    print(f"INDEPENDENCE CHECK PASSED ({checked} runtime files checked)")
    print("Legacy-only paths not in the default runtime chain:")
    for item in LEGACY_ONLY:
        print("  -", item)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
