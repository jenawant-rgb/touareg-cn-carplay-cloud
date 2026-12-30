"""M3 tenant, enrollment and isolation tests."""

import json
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, select

from backend.main import create_app
from backend.tenancy import TenantScopeError, install_tenant_guard, request_scope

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
        "fuelPct": 50,
        "rangeKm": 400,
        "parked": True,
        "speedKmh": 0,
        "odoKm": 1000,
        "locked": True,
        "private": "never-stored",
    }
    data.update(changes)
    return {"captured": t, "snapshot": data}


def account(app, email):
    client = TestClient(app, base_url="https://testserver")
    response = client.post(
        "/api/v1/accounts", json={"email": email, "password": "correct-horse-123"}
    )
    assert response.status_code == 200, response.text
    return client, response.json()


def enrollment(app, client, vehicle_id):
    response = client.post(f"/api/v1/vehicles/{vehicle_id}/enrollment-codes")
    assert response.status_code == 201, response.text
    return response.json()["code"]


def enroll(app, code):
    response = TestClient(app, base_url="https://testserver").post(
        "/api/v1/devices/enroll", json={"code": code, "name": "test car"}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_m3_vertical_slice_and_cross_tenant_isolation(tmp_path):
    app = create_app(False, f"sqlite:///{tmp_path}/saas.db", OWNER, DEVICE)
    with TestClient(app, base_url="https://testserver") as _lifespan:
        a, a_account = account(app, "a@example.com")
        b, b_account = account(app, "b@example.com")
        a_vehicle = a_account["vehicleId"]
        b_vehicle = b_account["vehicleId"]

        code = enrollment(app, a, a_vehicle)
        device = enroll(app, code)
        assert device["vehicleId"] == a_vehicle
        token = device["token"]
        assert token and token not in json.dumps(a.post(f"/api/v1/vehicles/{a_vehicle}/devices").json())
        # Codes are one-time and cannot be claimed after a successful exchange.
        assert (
            TestClient(app, base_url="https://testserver")
            .post("/api/v1/devices/enroll", json={"code": code})
            .status_code
            == 409
        )

        now = int(time.time())
        # Same capture second in two vehicles must coexist via composite keys.
        assert a.post(
            "/api/snapshots", json=snapshot(now, fuelPct=70), headers={"Authorization": "Bearer " + token}
        ).is_success
        b_code = enrollment(app, b, b_vehicle)
        b_device = enroll(app, b_code)
        assert b.post(
            "/api/snapshots",
            json=snapshot(now, fuelPct=20),
            headers={"Authorization": "Bearer " + b_device["token"]},
        ).is_success

        a_dash = a.get("/api/dashboard").json()
        b_dash = b.get("/api/dashboard").json()
        assert len(a_dash["history"]) == 1 and a_dash["history"][0]["data"]["fuelPct"] == 70
        assert len(b_dash["history"]) == 1 and b_dash["history"][0]["data"]["fuelPct"] == 20
        assert a.get("/api/dashboard").json()["relay"]["lastContact"] is not None

        # Device credentials are write-only: they cannot create a viewer session.
        assert a.get("/api/dashboard", headers={"Authorization": "Bearer " + token}).status_code == 401
        assert a.post("/api/session", json={"key": token}).status_code == 401

        # Cross-tenant routes resolve membership, never a client-supplied tenant.
        assert b.post(f"/api/v1/vehicles/{a_vehicle}/enrollment-codes").status_code == 404
        assert b.post("/api/v1/vehicles/" + a_vehicle + "/select").status_code == 404
        assert b.get(f"/api/v1/vehicles/{a_vehicle}/devices").status_code == 404
        assert (
            b.post(
                f"/api/v1/vehicles/{a_vehicle}/devices/{device['deviceId']}/revoke"
            ).status_code
            == 404
        )
        assert (
            b.post(
                f"/api/v1/vehicles/{a_vehicle}/members",
                json={"email": "b@example.com"},
            ).status_code
            == 404
        )

        # Cross-tenant UPDATE/DELETE affects zero B rows and returns 404.
        assert a.post(
            "/api/maintenance/records",
            json={"serviceDate": "2026-12-30", "odoKm": 1000, "items": ["oil_filter"]},
        ).is_success
        record = a.get("/api/maintenance/records").json()["records"][0]
        assert b.put(
            f"/api/maintenance/records/{record['id']}",
            json={"serviceDate": "2026-12-30", "odoKm": 1000, "items": ["oil_filter"]},
        ).status_code == 404
        assert b.delete(f"/api/maintenance/records/{record['id']}").status_code == 404
        assert len(a.get("/api/maintenance/records").json()["records"]) == 1
        assert b.get("/api/maintenance/records").json()["records"] == []

        # A read-only member may read one vehicle but cannot mutate it.
        assert a.post(
            f"/api/v1/vehicles/{a_vehicle}/members",
            json={"email": "b@example.com"},
        ).is_success
        assert b.post(f"/api/v1/vehicles/{a_vehicle}/select").is_success
        assert b.get("/api/dashboard").json()["history"][0]["data"]["fuelPct"] == 70
        assert b.post("/api/maintenance", json={"lastOdoKm": 1000, "intervalKm": 5000}).status_code == 403
        assert (
            b.request("DELETE", "/api/parking-place", json={"lat": 1, "lon": 2}).status_code
            == 403
        )

        # Removing the member immediately removes access, without touching their own car.
        assert a.delete(f"/api/v1/vehicles/{a_vehicle}/members/{b_account['accountId']}").is_success
        assert b.post(f"/api/v1/vehicles/{a_vehicle}/select").status_code == 404
        assert b.get("/api/dashboard").json()["history"][0]["data"]["fuelPct"] == 20

        # Revocation is immediate and does not erase already received data.
        assert a.post(
            f"/api/v1/vehicles/{a_vehicle}/devices/{device['deviceId']}/revoke"
        ).is_success
        assert a.post(
            "/api/snapshots",
            json=snapshot(now + 1, fuelPct=71),
            headers={"Authorization": "Bearer " + token},
        ).status_code == 401
        assert len(a.get("/api/dashboard").json()["history"]) == 1
        assert a.get("/api/dashboard").json()["history"][0]["data"]["fuelPct"] == 70


def test_invite_gate_and_one_time_invite(tmp_path):
    app = create_app(
        False,
        f"sqlite:///{tmp_path}/invite.db",
        OWNER,
        DEVICE,
        invite_required=True,
    )
    with TestClient(app, base_url="https://testserver") as bootstrap:
        anonymous = TestClient(app, base_url="https://testserver")
        assert anonymous.post(
            "/api/v1/accounts",
            json={"email": "no-invite@example.com", "password": "correct-horse-123"},
        ).status_code == 403
        assert bootstrap.post("/api/session", json={"key": OWNER}).is_success
        invite = bootstrap.post("/api/v1/invites", json={"max_uses": 1})
        assert invite.status_code == 201, invite.text
        code = invite.json()["code"]
        assert anonymous.post(
            "/api/v1/accounts",
            json={
                "email": "wrong@example.com",
                "password": "correct-horse-123",
                "invite_code": "wrong-code",
            },
        ).status_code == 403
        assert anonymous.post(
            "/api/v1/accounts",
            json={
                "email": "first@example.com",
                "password": "correct-horse-123",
                "invite_code": code,
            },
        ).status_code == 200
        assert anonymous.post(
            "/api/v1/accounts",
            json={
                "email": "second@example.com",
                "password": "correct-horse-123",
                "invite_code": code,
            },
        ).status_code == 403


def test_legacy_database_migration_preserves_data_and_assigns_default_vehicle(tmp_path):
    db = tmp_path / "legacy.db"
    now = int(time.time())
    snap = snapshot(now - 10)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE snapshots (captured BIGINT PRIMARY KEY, "
            "received BIGINT NOT NULL, data JSON NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE settings (key VARCHAR(40) PRIMARY KEY, value VARCHAR(500) NOT NULL)"
        )
        conn.execute(
            "INSERT INTO snapshots VALUES (?, ?, ?)",
            (now - 10, now - 10, json.dumps(snap["snapshot"])),
        )
        conn.execute(
            "INSERT INTO settings VALUES ('trip_recording_enabled', '1')"
        )
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    with TestClient(app, base_url="https://testserver") as client:
        login = client.post("/api/session", json={"key": OWNER})
        assert login.is_success
        dashboard = client.get("/api/dashboard").json()
        assert len(dashboard["history"]) == 1
        assert dashboard["history"][0]["captured"] == now - 10
        assert dashboard["history"][0]["data"]["fuelPct"] == 50
        assert dashboard["tripRecording"]["enabled"] is True
        assert client.post(
            "/api/snapshots", json=snapshot(now), headers=AUTH
        ).is_success
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(snapshots)")}
        assert "vehicle_id" in columns
        assert conn.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 2
        assert not conn.execute(
            "SELECT name FROM sqlite_master WHERE name = 'legacy__snapshots'"
        ).fetchone()


def test_database_guard_fails_closed_and_scopes_inserts_and_selects():
    engine = create_engine("sqlite://")
    metadata = MetaData()
    table = Table(
        "scoped",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("vehicle_id", String(36), nullable=False),
        Column("value", String(20), nullable=False),
    )
    metadata.create_all(engine)
    install_tenant_guard(engine, {"scoped"})

    with pytest.raises(TenantScopeError):
        with engine.begin() as conn:
            conn.execute(select(table)).all()
    with request_scope(None, "vehicle-a"):
        with engine.begin() as conn:
            conn.execute(table.insert().values(value="a"))
        with request_scope(None, "vehicle-b"):
            with engine.begin() as conn:
                conn.execute(table.insert().values(value="b"))
        with engine.connect() as conn:
            rows = conn.execute(select(table)).mappings().all()
    assert [row["value"] for row in rows] == ["a"]
    with engine.begin() as conn:
        rows = conn.exec_driver_sql("SELECT value FROM scoped ORDER BY value").all()
    assert [row[0] for row in rows] == ["a", "b"]
