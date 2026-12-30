"""Cloud OTA command, release and device-authorization contracts."""

import sqlite3
import time

from fastapi.testclient import TestClient

from backend.main import create_app

OWNER, DEVICE = "o" * 40, "d" * 40
AUTH = {"Authorization": "Bearer " + DEVICE}


def enroll(app, client, vehicle_id):
    code = client.post(
        f"/api/v1/vehicles/{vehicle_id}/enrollment-codes"
    ).json()["code"]
    response = TestClient(app, base_url="https://testserver").post(
        "/api/v1/devices/enroll", json={"code": code, "name": "OTA test car"}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_ota_release_command_download_and_applied_result(tmp_path):
    db = tmp_path / "ota.db"
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    with TestClient(app, base_url="https://testserver") as owner:
        login = owner.post("/api/session", json={"key": OWNER})
        assert login.is_success
        vehicle_id = login.json()["vehicleId"]
        release = owner.post(
            "/api/v1/ota/releases",
            params={"component": "cloudtouareg-agent", "version": "0.2.0"},
            content=b"signed-package-bytes",
        )
        assert release.status_code == 201, release.text
        assert owner.post(
            "/api/v1/ota/releases",
            params={"component": "cloudtouareg-agent", "version": "0.2.0"},
            content=b"again",
        ).status_code == 409
        assert owner.post(
            "/api/v1/ota/releases",
            params={"component": "cloudtouareg-agent", "version": "0.1.0"},
            content=b"older-package",
        ).is_success
        releases = owner.get("/api/v1/ota/releases").json()["releases"]
        assert {item["version"] for item in releases} == {"0.1.0", "0.2.0"}

        device = enroll(app, owner, vehicle_id)
        headers = {"Authorization": "Bearer " + device["token"]}
        assert owner.get("/api/v1/ota/releases", headers=headers).status_code == 401
        assert owner.post(
            "/api/v1/device/ota/versions",
            headers=headers,
            json={
                "components": [
                    {"name": "cloudtouareg-agent", "version": "0.1.0"}
                ]
            },
        ).is_success
        payload = {
            "password": OWNER,
            "deviceId": device["deviceId"],
            "component": "cloudtouareg-agent",
            "version": "0.2.0",
            "idempotencyKey": "command-key-1",
        }
        assert owner.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands",
            json={**payload, "password": "wrong"},
        ).status_code == 400
        created = owner.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands", json=payload
        )
        assert created.status_code == 201, created.text
        same = owner.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands", json=payload
        )
        assert same.status_code == 201 and same.json()["id"] == created.json()["id"]
        assert owner.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands",
            json={**payload, "idempotencyKey": "command-key-2"},
        ).status_code == 409
        # A downgrade request is refused even before another command is created.
        assert owner.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands",
            json={
                **payload,
                "version": "0.1.0",
                "idempotencyKey": "command-key-3",
            },
        ).status_code == 409

        command = created.json()
        fetched = owner.get("/api/v1/device/ota/command", headers=headers)
        assert fetched.status_code == 200
        current = fetched.json()["command"]
        assert current["id"] == command["id"]
        assert current["status"] == "delivered"
        assert current["sha256"] == release.json()["sha256"]
        # A second poll resumes the same delivered command until it is finished.
        assert owner.get("/api/v1/device/ota/command", headers=headers).json()[
            "command"
        ]["id"] == command["id"]
        package = owner.get(
            f"/api/v1/device/ota/packages/{command['releaseId']}", headers=headers
        )
        assert package.status_code == 200
        assert package.content == b"signed-package-bytes"
        assert package.headers["x-content-sha256"] == release.json()["sha256"]
        result = owner.post(
            "/api/v1/device/ota/result",
            headers=headers,
            json={"id": command["id"], "status": "applied", "reason": "installed"},
        )
        assert result.status_code == 200
        again = owner.post(
            "/api/v1/device/ota/result",
            headers=headers,
            json={"id": command["id"], "status": "applied", "reason": "installed"},
        )
        assert again.status_code == 200
        assert owner.post(
            "/api/v1/device/ota/result",
            headers=headers,
            json={"id": command["id"], "status": "failed", "reason": "different"},
        ).status_code == 409
        devices = owner.get(f"/api/v1/vehicles/{vehicle_id}/devices").json()["devices"]
        row = next(item for item in devices if item["id"] == device["deviceId"])
        assert row["components"]["cloudtouareg-agent"] == "0.2.0"
        assert row["agentVersion"] == "0.2.0"
        assert owner.get(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands"
        ).json()["commands"][0]["status"] == "applied"


def test_ota_expiry_and_cross_tenant_denial(tmp_path):
    db = tmp_path / "expiry.db"
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    with TestClient(app, base_url="https://testserver") as owner:
        login = owner.post("/api/session", json={"key": OWNER})
        vehicle_id = login.json()["vehicleId"]
        assert owner.post(
            "/api/v1/ota/releases",
            params={"component": "CloudTouaregSense.jar", "version": "0.2.0"},
            content=b"signed-collector",
        ).is_success
        device = enroll(app, owner, vehicle_id)
        headers = {"Authorization": "Bearer " + device["token"]}
        created = owner.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands",
            json={
                "password": OWNER,
                "deviceId": device["deviceId"],
                "component": "CloudTouaregSense.jar",
                "version": "0.2.0",
                "ttlSeconds": 60,
            },
        )
        assert created.status_code == 201
        command_id = created.json()["id"]
        with sqlite3.connect(db) as conn:
            conn.execute(
                "UPDATE ota_commands SET expires_at = ? WHERE id = ?",
                (int(time.time()) - 1, command_id),
            )
        assert owner.get(
            "/api/v1/device/ota/command", headers=headers
        ).json()["command"] is None
        assert owner.get(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands"
        ).json()["commands"][0]["status"] == "expired"
        assert owner.get(
            f"/api/v1/device/ota/packages/{created.json()['releaseId']}",
            headers=headers,
        ).status_code == 410
        assert owner.post(
            "/api/v1/device/ota/result",
            headers=headers,
            json={"id": command_id, "status": "applied", "reason": "late"},
        ).status_code == 409

        other = TestClient(app, base_url="https://testserver")
        assert other.post(
            "/api/v1/accounts",
            json={"email": "other@example.com", "password": "correct-horse-123"},
        ).is_success
        assert other.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands",
            json={
                "password": "correct-horse-123",
                "deviceId": device["deviceId"],
                "component": "CloudTouaregSense.jar",
                "version": "0.2.0",
            },
        ).status_code == 404
        assert other.get(
            f"/api/v1/vehicles/{vehicle_id}/ota/commands"
        ).status_code == 404
