#!/usr/bin/env python3
"""Backup and restore Cloud Touareg databases.

SQLite backups use SQLite's online backup API. PostgreSQL backups use
pg_dump's custom format and pg_restore. Restore is destructive and therefore
requires --force; stop the API/worker first. Credentials are passed through
environment variables for PostgreSQL and are never printed.

Examples:
  python tools/backup_restore.py backup --database-url "$DATABASE_URL" \
      --output /var/backups/cloud-touareg-2026-12-30.db
  python tools/backup_restore.py restore --database-url "$DATABASE_URL" \
      --input /var/backups/cloud-touareg-2026-12-30.db --force
"""

import argparse
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

try:
    from sqlalchemy.engine import make_url
except ImportError:  # allow the tool to report a useful error without SQLAlchemy
    make_url = None


def _url(value):
    if make_url is None:
        raise SystemExit("SQLAlchemy is required to parse DATABASE_URL")
    try:
        return make_url(value)
    except Exception as exc:
        raise SystemExit(f"invalid database URL: {exc}") from None


def _sqlite_path(parsed):
    if not parsed.drivername.startswith("sqlite"):
        raise SystemExit("not a SQLite database URL")
    if not parsed.database or parsed.database == ":memory:":
        raise SystemExit("SQLite backup requires a file-backed database")
    return Path(parsed.database).expanduser().resolve()


def _chmod_private(path):
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def backup_sqlite(source_path, output_path, force=False):
    if not source_path.is_file():
        raise SystemExit(f"source database not found: {source_path}")
    output_path = output_path.expanduser().resolve()
    if output_path.exists() and not force:
        raise SystemExit(f"output already exists (use --force): {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=".cloud-touareg-backup-", dir=str(output_path.parent)
    )
    os.close(fd)
    temporary = Path(temporary)
    try:
        with sqlite3.connect(f"file:{quote(str(source_path))}?mode=ro", uri=True) as source:
            with sqlite3.connect(temporary) as target:
                source.backup(target)
        with sqlite3.connect(temporary) as check:
            result = check.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise SystemExit("backup integrity check failed")
        _chmod_private(temporary)
        os.replace(temporary, output_path)
    finally:
        if temporary.exists():
            temporary.unlink()
    _chmod_private(output_path)
    return output_path


def restore_sqlite(backup_path, target_path, force=False):
    if not force:
        raise SystemExit("restore is destructive; pass --force after stopping services")
    backup_path = backup_path.expanduser().resolve()
    if not backup_path.is_file():
        raise SystemExit(f"backup not found: {backup_path}")
    target_path = target_path.expanduser().resolve()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f"file:{quote(str(backup_path))}?mode=ro", uri=True) as check:
        result = check.execute("PRAGMA integrity_check").fetchone()
    if not result or result[0] != "ok":
        raise SystemExit("backup integrity check failed")
    fd, temporary = tempfile.mkstemp(
        prefix=".cloud-touareg-restore-", dir=str(target_path.parent)
    )
    os.close(fd)
    temporary = Path(temporary)
    try:
        shutil.copyfile(backup_path, temporary)
        _chmod_private(temporary)
        os.replace(temporary, target_path)
        # A stale WAL belonging to the replaced database must not be replayed.
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(target_path) + suffix)
            if sidecar.exists():
                sidecar.unlink()
    finally:
        if temporary.exists():
            temporary.unlink()
    _chmod_private(target_path)
    return target_path


def _pg_env(parsed):
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = str(parsed.password)
    return env


def _pg_args(parsed):
    args = []
    if parsed.host:
        args += ["--host", str(parsed.host)]
    if parsed.port:
        args += ["--port", str(parsed.port)]
    if parsed.username:
        args += ["--username", str(parsed.username)]
    if parsed.database:
        args += ["--dbname", str(parsed.database)]
    return args


def backup_postgres(parsed, output_path, force=False):
    output_path = output_path.expanduser().resolve()
    if output_path.exists() and not force:
        raise SystemExit(f"output already exists (use --force): {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=".cloud-touareg-backup-", dir=str(output_path.parent)
    )
    os.close(fd)
    try:
        subprocess.run(
            [
                "pg_dump",
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                "--file",
                temporary,
                *_pg_args(parsed),
            ],
            check=True,
            env=_pg_env(parsed),
        )
        _chmod_private(temporary)
        os.replace(temporary, output_path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    _chmod_private(output_path)
    return output_path


def restore_postgres(parsed, backup_path, force=False):
    if not force:
        raise SystemExit("restore is destructive; pass --force after stopping services")
    backup_path = backup_path.expanduser().resolve()
    if not backup_path.is_file():
        raise SystemExit(f"backup not found: {backup_path}")
    subprocess.run(
        [
            "pg_restore",
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            *_pg_args(parsed),
            str(backup_path),
        ],
        check=True,
        env=_pg_env(parsed),
    )
    return backup_path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Cloud Touareg backup/restore")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("backup", "restore"):
        command = sub.add_parser(name)
        command.add_argument(
            "--database-url", default=os.getenv("DATABASE_URL", "")
        )
        command.add_argument("--output" if name == "backup" else "--input", required=True)
        command.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    if not args.database_url:
        raise SystemExit("--database-url or DATABASE_URL is required")
    parsed = _url(args.database_url)
    if parsed.drivername.startswith("sqlite"):
        path = _sqlite_path(parsed)
        if args.command == "backup":
            result = backup_sqlite(path, Path(args.output), args.force)
        else:
            result = restore_sqlite(Path(args.input), path, args.force)
    elif parsed.drivername.startswith("postgresql"):
        if args.command == "backup":
            result = backup_postgres(parsed, Path(args.output), args.force)
        else:
            result = restore_postgres(parsed, Path(args.input), args.force)
    else:
        raise SystemExit("only SQLite and PostgreSQL URLs are supported")
    print(
        f"{args.command} ok: {Path(result).expanduser().resolve()} "
        f"sha256={_digest(Path(result))}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
