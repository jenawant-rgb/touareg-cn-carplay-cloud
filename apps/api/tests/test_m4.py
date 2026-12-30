"""M4 hardening: leases, privacy operations, limits and recovery."""

import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update

from backend.main import create_app
from backend.outbox import (
    OPS_DB,
    claim,
    complete,
    enqueue,
    outbox_events,
)

ROOT = Path(__file__).resolve().parents[3]
OWNER, DEVICE = "o" * 40, "d" * 40
AUTH = {"Authorization": "Bearer " + DEVICE}


def snapshot(t, **changes):
    data = {
        "dashValid": True,
        "airOpeningsKnown": True,
        "trunkKnown": True,
        "doorsOpen": False,
        "windowsOpen": False,
        "roofOpen": False,
        "trunkOpen": False,
        "fuelPct": 55,
        "rangeKm": 420,
        "parked": True,
        "speedKmh": 0,
        "odoKm": 1000,
        "locked": True,
        "private": "never-stored",
    }
    data.update(changes)
    return {"captured": t, "snapshot": data}


def test_outbox_lease_is_disjoint_and_survives_restart(tmp_path):
    db = tmp_path / "outbox.db"
    engine = create_engine(f"sqlite:///{db}")
    OPS_DB.create_all(engine)
    with engine.begin() as conn:
        first = enqueue(conn, "v1", "demo", "a", {"value": 1})
        again = enqueue(conn, "v1", "demo", "a", {"value": 99})
        enqueue(conn, "v1", "demo", "b", {"value": 2})
        enqueue(conn, "v1", "demo", "c", {"value": 3})
    assert first == again

    # A new process/engine sees the same durable job rather than in-memory state.
    engine.dispose()
    new_engine = create_engine(f"sqlite:///{db}")
    first_claim = claim(new_engine, "worker-a", limit=2, kind="demo")
    assert {row["dedupe_key"] for row in first_claim} == {"a", "b"}
    # A second worker gets a disjoint job while the first lease is active.
    second_claim = claim(new_engine, "worker-b", limit=2, kind="demo")
    assert [row["dedupe_key"] for row in second_claim] == ["c"]
    assert claim(new_engine, "worker-c", limit=2, kind="demo") == []

    # Expire the lease of worker-a: the unfinished jobs become claimable again.
    with new_engine.begin() as conn:
        conn.execute(
            update(outbox_events)
            .where(outbox_events.c.claimed_by == "worker-a")
            .values(lease_until=0)
        )
    reclaimed = claim(new_engine, "worker-d", limit=2, kind="demo")
    assert {row["dedupe_key"] for row in reclaimed} == {"a", "b"}
    assert complete(new_engine, first_claim[0]["id"], "worker-a") is False
    assert complete(new_engine, reclaimed[0]["id"], "worker-d") is True
    assert complete(new_engine, reclaimed[1]["id"], "worker-d") is True
    assert claim(new_engine, "worker-e", limit=10, kind="demo") == []


def test_login_is_rate_limited_in_the_database(tmp_path):
    app = create_app(False, f"sqlite:///{tmp_path}/limit.db", OWNER, DEVICE)
    with TestClient(app, base_url="https://testserver") as client:
        for _ in range(10):
            assert client.post(
                "/api/session",
                json={"email": "nobody@example.com", "password": "wrong-pass"},
            ).status_code == 401
        limited = client.post(
            "/api/session",
            json={"email": "nobody@example.com", "password": "wrong-pass"},
        )
        assert limited.status_code == 429
        assert "retry-after" in limited.headers


def test_vehicle_timezone_drives_daily_analytics(tmp_path):
    db = tmp_path / "timezone.db"
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    now = int(time.time())
    shanghai_day = datetime.fromtimestamp(now, ZoneInfo("Asia/Shanghai")).date()
    zone_name = next(
        name
        for name in ("Pacific/Kiritimati", "Pacific/Honolulu", "Pacific/Pago_Pago")
        if datetime.fromtimestamp(now, ZoneInfo(name)).date() != shanghai_day
    )
    with TestClient(app, base_url="https://testserver") as client:
        login = client.post("/api/session", json={"key": OWNER})
        assert login.is_success
        with sqlite3.connect(db) as conn:
            conn.execute(
                "UPDATE vehicles SET timezone = ? WHERE id = ?",
                (zone_name, login.json()["vehicleId"]),
            )
        assert client.post(
            "/api/snapshots", json=snapshot(now), headers=AUTH
        ).is_success
        dashboard = client.get("/api/dashboard").json()
    expected = datetime.fromtimestamp(now, ZoneInfo(zone_name)).date().isoformat()
    assert expected != shanghai_day.isoformat()
    assert any(day["day"] == expected for day in dashboard["analytics"]["days"])


def test_export_and_account_deletion_cover_vehicle_rows(tmp_path):
    db = tmp_path / "privacy.db"
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    with TestClient(app, base_url="https://testserver") as client:
        login = client.post("/api/session", json={"key": OWNER})
        assert login.is_success
        assert client.post(
            "/api/snapshots", json=snapshot(int(time.time())), headers=AUTH
        ).is_success
        assert client.post(
            "/api/maintenance/records",
            json={"serviceDate": "2026-12-30", "odoKm": 1000, "items": ["oil_filter"]},
        ).is_success

        exported = client.get("/api/v1/export")
        assert exported.status_code == 200
        assert "attachment;" in exported.headers["content-disposition"]
        payload = exported.json()
        assert payload["account"]["email"] == "owner@selfhost.local"
        assert len(payload["vehicles"]) == 1
        vehicle = payload["vehicles"][0]
        assert len(vehicle["snapshots"]) == 1
        assert len(vehicle["maintenanceRecords"]) == 1
        assert "token_hash" not in json.dumps(payload)
        assert "password_hash" not in json.dumps(payload)
        assert "private" not in json.dumps(payload)
        assert DEVICE not in json.dumps(payload)

        # The sole vehicle cannot be deleted; account deletion handles all data.
        assert client.delete(f"/api/v1/vehicles/{vehicle['id']}").status_code == 409
        assert client.request(
            "DELETE", "/api/v1/account", json={"password": "wrong"}
        ).status_code == 400
        assert client.request(
            "DELETE", "/api/v1/account", json={"password": OWNER}
        ).is_success
        assert client.get("/api/v1/me").status_code == 401

    with sqlite3.connect(db) as conn:
        for table in (
            "accounts",
            "vehicles",
            "vehicle_members",
            "devices",
            "snapshots",
            "maintenance_records",
            "viewer_sessions",
            "settings",
            "outbox_events",
            "audit_events",
        ):
            assert conn.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0] == 0


def test_worker_process_heartbeat_and_clean_exit(tmp_path):
    db = tmp_path / "worker.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db}"
    env["VAPID_PRIVATE_KEY"] = ""
    result = subprocess.run(
        [sys.executable, str(ROOT / "apps/worker/worker.py"), "--once"],
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    with sqlite3.connect(db) as conn:
        rows = conn.execute(
            "SELECT heartbeat_at, stopped_at FROM worker_heartbeats"
        ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] is not None and rows[0][1] is not None


def test_backup_restore_drill_keeps_account_device_session_and_vehicle(tmp_path):
    db = tmp_path / "backup.db"
    backup = tmp_path / "backup-copy.db"
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    now = int(time.time())
    with TestClient(app, base_url="https://testserver") as owner:
        login = owner.post("/api/session", json={"key": OWNER})
        assert login.is_success
        vehicle_id = login.json()["vehicleId"]
        code = owner.post(
            f"/api/v1/vehicles/{vehicle_id}/enrollment-codes"
        ).json()["code"]
        device = TestClient(app, base_url="https://testserver").post(
            "/api/v1/devices/enroll", json={"code": code, "name": "drill car"}
        ).json()
        device_token = device["token"]
        assert owner.post(
            "/api/snapshots",
            json=snapshot(now),
            headers={"Authorization": "Bearer " + device_token},
        ).is_success

        member = TestClient(app, base_url="https://testserver")
        assert member.post(
            "/api/v1/accounts",
            json={"email": "member@example.com", "password": "correct-horse-123"},
        ).is_success
        assert owner.post(
            f"/api/v1/vehicles/{vehicle_id}/members",
            json={"email": "member@example.com"},
        ).is_success
        assert member.post(f"/api/v1/vehicles/{vehicle_id}/select").is_success
        member_cookie = member.cookies.get("viewer")
        assert member_cookie

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db}"
    tool = str(ROOT / "tools/backup_restore.py")
    made = subprocess.run(
        [sys.executable, tool, "backup", "--database-url", env["DATABASE_URL"], "--output", str(backup)],
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert made.returncode == 0, made.stderr
    assert (backup.stat().st_mode & 0o777) == 0o600

    # Simulate loss of the live database, then perform a checked restore.
    db.unlink()
    rejected = subprocess.run(
        [sys.executable, tool, "restore", "--database-url", env["DATABASE_URL"], "--input", str(backup)],
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert rejected.returncode != 0
    restored = subprocess.run(
        [
            sys.executable,
            tool,
            "restore",
            "--database-url",
            env["DATABASE_URL"],
            "--input",
            str(backup),
            "--force",
        ],
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert restored.returncode == 0, restored.stderr

    restarted = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    with TestClient(restarted, base_url="https://testserver") as owner:
        assert owner.post("/api/session", json={"key": OWNER}).is_success
        dashboard = owner.get("/api/dashboard").json()
        assert len(dashboard["history"]) == 1
        assert dashboard["history"][0]["data"]["fuelPct"] == 55
        # The per-device credential survived the restore and still writes only this car.
        assert owner.post(
            "/api/snapshots",
            json=snapshot(now + 1, fuelPct=56),
            headers={"Authorization": "Bearer " + device_token},
        ).is_success
        # The member's DB session and membership survived as well.
        restored_member = TestClient(restarted, base_url="https://testserver")
        restored_member.cookies.set("viewer", member_cookie)
        assert restored_member.get("/api/dashboard").json()["history"][0]["data"]["fuelPct"] == 56
        assert restored_member.post(
            "/api/maintenance", json={"lastOdoKm": 1000, "intervalKm": 5000}
        ).status_code == 403
