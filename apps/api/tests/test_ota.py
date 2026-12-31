"""Stable-only OTA queue, expiry and cross-tenant contracts."""

import sqlite3
import time

from fastapi.testclient import TestClient

from test_admin import (
    ADMIN_KEY,
    OWNER,
    admin_login,
    make_app,
    seed_catalog,
    signed_package,
)


def test_ota_expiry_and_cross_tenant_denial(tmp_path):
    agent_pkg, owner_pub = signed_package(
        tmp_path, "cloudtouareg-agent", "0.2.0", b"agent-raw"
    )
    collector_pkg, collector_pub = signed_package(
        tmp_path, "CloudTouaregSense.jar", "0.2.0", b"jar-raw"
    )
    app = make_app(tmp_path, [owner_pub, collector_pub])
    # make_app uses its own database path; point this test at a predictable file
    # by checking the first connection through lifespan.
    with TestClient(app, base_url="https://testserver") as admin, TestClient(
        app, base_url="https://testserver"
    ) as owner:
        admin_login(admin, "admin@selfhost.local", ADMIN_KEY)
        release_set, _, _ = seed_catalog(
            tmp_path,
            admin,
            agent_package=agent_pkg,
            collector_package=collector_pkg,
        )
        for channel in ("beta", "stable"):
            assert admin.post(
                f"/api/admin/release-sets/{release_set['id']}/publish",
                json={"channel": channel},
            ).is_success
        login = owner.post("/api/session", json={"key": OWNER})
        vehicle_id = login.json()["vehicleId"]
        claim = owner.post(
            f"/api/v1/vehicles/{vehicle_id}/enrollment-codes"
        ).json()["code"]
        device = TestClient(app, base_url="https://testserver").post(
            "/api/v1/devices/enroll",
            json={"code": claim, "name": "OTA expiry car"},
        ).json()
        headers = {"Authorization": "Bearer " + device["token"]}
        created = owner.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/update-commands",
            json={
                "password": OWNER,
                "deviceId": device["deviceId"],
                "idempotencyKey": "expiry-test",
            },
        )
        assert created.status_code == 201, created.text
        commands = created.json()["commands"]
        assert len(commands) == 2
        assert {item["version"] for item in commands} == {"0.2.0"}
        # Both components may be queued, but the device receives only the first.
        delivered = owner.get("/api/v1/device/ota/command", headers=headers)
        assert delivered.status_code == 200
        first = delivered.json()["command"]
        assert first["component"] == "cloudtouareg-agent"
        path = tmp_path / "admin.db"
        assert path.is_file()
        with sqlite3.connect(path) as conn:
            conn.execute(
                "UPDATE ota_commands SET expires_at = ?",
                (int(time.time()) - 1,),
            )
        assert owner.get(
            "/api/v1/device/ota/command", headers=headers
        ).json()["command"] is None
        listed = owner.get(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands"
        ).json()["commands"]
        assert {item["status"] for item in listed} == {"expired"}
        for command in commands:
            assert owner.get(
                f"/api/v1/device/ota/packages/{command['releaseId']}",
                headers=headers,
            ).status_code == 410
            assert owner.post(
                "/api/v1/device/ota/result",
                headers=headers,
                json={
                    "id": command["id"],
                    "status": "applied",
                    "reason": "late",
                },
            ).status_code == 409

        other = TestClient(app, base_url="https://testserver")
        assert other.post(
            "/api/v1/accounts",
            json={"email": "other@example.com", "password": "correct-horse-123"},
        ).is_success
        assert other.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/update-commands",
            json={
                "password": "correct-horse-123",
                "deviceId": device["deviceId"],
            },
        ).status_code == 404
        assert other.get(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands"
        ).status_code == 404
        assert other.get(
            f"/api/v1/vehicles/{vehicle_id}/ota/available"
        ).status_code == 404
