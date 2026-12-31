"""Administrator/release pipeline contracts, independent of owner sessions."""

import io
import base64
import re
import sys
import time
import uuid
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from backend.main import create_app
import backend.admin_api as admin_api_module

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import ota_release  # noqa: E402

OWNER, DEVICE = "o" * 40, "d" * 40
ADMIN_KEY = "admin-test-key-" + "x" * 32
ADMIN_PASSWORD = "release-admin-password"
MANAGER_PASSWORD = "release-manager-password"
APPROVER_PASSWORD = "release-approver-password"
SUPPORT_PASSWORD = "support-password-2026"
ORIGIN = "https://garage.example.com"


def signed_package(tmp_path, component, version, raw):
    unique = uuid.uuid4().hex[:10]
    key = Ed25519PrivateKey.generate()
    key_path = tmp_path / f"key-{component}-{version}-{unique}.pem"
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    artifact = tmp_path / f"raw-{component}-{version}-{unique}"
    artifact.write_bytes(raw)
    output = tmp_path / f"signed-{component}-{version}-{unique}.tar"
    ota_release.make_package(artifact, component, version, key_path, output)
    return output.read_bytes(), ota_release.public_hex(key)


def make_app(tmp_path, keys, *, ca_file=None):
    db = tmp_path / "admin.db"
    return create_app(
        False,
        f"sqlite:///{db}",
        OWNER,
        DEVICE,
        public_origin=ORIGIN,
        admin_key=ADMIN_KEY,
        ota_public_keys=keys,
        install_origin=ORIGIN,
        install_ca_file=str(ca_file) if ca_file else "",
    )


def admin_login(client, email, password):
    response = client.post(
        "/api/admin/session", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return response


def create_admin(super_client, email, password, role):
    response = super_client.post(
        "/api/admin/admins",
        json={"email": email, "password": password, "role": role},
    )
    assert response.status_code == 201, response.text


def upload_signed(client, tmp_path, component, version, raw):
    package, _ = signed_package(tmp_path, component, version, raw)
    return upload_package(client, component, version, package)


def upload_package(client, component, version, package):
    response = client.post(
        "/api/admin/firmware-releases",
        params={"component": component, "version": version},
        content=package,
    )
    assert response.status_code == 201, response.text
    return response.json()["release"]


def seed_catalog(
    tmp_path,
    admin,
    raw_agent=b"agent-release",
    raw_collector=b"jar-release",
    *,
    agent_package=None,
    collector_package=None,
):
    agent = (
        upload_package(admin, "cloudtouareg-agent", "0.2.0", agent_package)
        if agent_package
        else upload_signed(admin, tmp_path, "cloudtouareg-agent", "0.2.0", raw_agent)
    )
    collector = (
        upload_package(admin, "CloudTouaregSense.jar", "0.2.0", collector_package)
        if collector_package
        else upload_signed(admin, tmp_path, "CloudTouaregSense.jar", "0.2.0", raw_collector)
    )
    created = admin.post(
        "/api/admin/release-sets",
        json={
            "version": "2027.01.1",
            "title": "Release under test",
            "notes": "Stable channel integration test",
            "components": {
                "cloudtouareg-agent": agent["id"],
                "CloudTouaregSense.jar": collector["id"],
            },
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["releaseSet"], agent, collector


def test_admin_auth_boundary_rbac_and_audit(tmp_path):
    agent_pkg, agent_pub = signed_package(
        tmp_path, "cloudtouareg-agent", "0.2.0", b"agent-raw"
    )
    collector_pkg, collector_pub = signed_package(
        tmp_path, "CloudTouaregSense.jar", "0.2.0", b"jar-raw"
    )
    app = make_app(tmp_path, [agent_pub, collector_pub])
    with TestClient(app, base_url="https://testserver") as owner, TestClient(
        app, base_url="https://testserver"
    ) as super_client:
        assert owner.post("/api/session", json={"key": OWNER}).is_success
        assert owner.get("/api/admin/me").status_code == 401
        assert owner.post("/api/admin/accounts", json={}).status_code == 401
        # Owner uploads and arbitrary component/version requests are gone.
        assert owner.post(
            "/api/v1/ota/releases",
            params={"component": "cloudtouareg-agent", "version": "0.2.0"},
            content=agent_pkg,
        ).status_code in (404, 405)
        assert owner.get("/api/v1/ota/releases").status_code == 404
        assert owner.post(
            "/api/v1/vehicles/x/ota/commands",
            json={"password": OWNER, "deviceId": "x", "component": "cloudtouareg-agent", "version": "0.2.0"},
        ).status_code in (404, 405)

        wrong = super_client.post(
            "/api/admin/session",
            json={"email": "admin@selfhost.local", "password": "wrong"},
        )
        assert wrong.status_code == 401
        login = admin_login(super_client, "admin@selfhost.local", ADMIN_KEY)
        cookie = login.headers["set-cookie"].lower()
        assert all(part in cookie for part in ("secure", "httponly", "samesite=strict", "path=/api/admin"))
        me = super_client.get("/api/admin/me").json()["admin"]
        assert me["role"] == "super_admin" and "admins.write" in me["permissions"]

        create_admin(super_client, "manager@example.com", MANAGER_PASSWORD, "release_manager")
        create_admin(super_client, "approver@example.com", APPROVER_PASSWORD, "release_approver")
        create_admin(super_client, "support@example.com", SUPPORT_PASSWORD, "support")
        with TestClient(app, base_url="https://testserver") as manager, TestClient(
            app, base_url="https://testserver"
        ) as approver, TestClient(app, base_url="https://testserver") as support:
            admin_login(manager, "manager@example.com", MANAGER_PASSWORD)
            admin_login(approver, "approver@example.com", APPROVER_PASSWORD)
            admin_login(support, "support@example.com", SUPPORT_PASSWORD)
            release_set, agent, collector = seed_catalog(
                tmp_path,
                manager,
                agent_package=agent_pkg,
                collector_package=collector_pkg,
            )

            assert manager.post(
                "/api/admin/firmware-releases",
                params={"component": "CloudtouaregSense.jar", "version": "0.2.1"},
                content=collector_pkg,
            ).status_code == 422  # version does not match the signed manifest

            beta = manager.post(
                f"/api/admin/release-sets/{release_set['id']}/publish",
                json={"channel": "beta"},
            )
            assert beta.status_code == 200, beta.text
            assert manager.post(
                f"/api/admin/release-sets/{release_set['id']}/publish",
                json={"channel": "stable"},
            ).status_code == 403
            assert support.post(
                "/api/admin/firmware-releases",
                params={"component": "cloudtouareg-agent", "version": "0.3.0"},
                content=agent_pkg,
            ).status_code == 403
            stable = approver.post(
                f"/api/admin/release-sets/{release_set['id']}/publish",
                json={"channel": "stable"},
            )
            assert stable.status_code == 200, stable.text
            assert stable.json()["releaseSet"]["channels"] == ["beta", "stable"]

            # Support can manage owner accounts but cannot publish.
            account = support.post(
                "/api/admin/accounts",
                json={
                    "email": "new-owner@example.com",
                    "password": "new-owner-password",
                    "vehicle_name": "Support created car",
                },
            )
            assert account.status_code == 201, account.text
            assert support.post(
                f"/api/admin/release-sets/{release_set['id']}/yank"
            ).status_code == 403
            assert support.get("/api/admin/builds").status_code == 403
            assert approver.post(
                "/api/admin/builds",
                json={"sourceRef": "main", "version": "0.3.0"},
            ).status_code == 403
            assert manager.get("/api/admin/builds").status_code == 200
            audit = super_client.get("/api/admin/audit").json()["events"]
            actions = {event["action"] for event in audit}
            assert {
                "admin.login",
                "admin.created",
                "firmware.imported",
                "release_set.created",
                "release.channel.updated",
                "account.created",
            } <= actions
            assert all("password" not in event["detail"].lower() for event in audit)
            assert all("token=" not in event["detail"] for event in audit)


def test_install_package_enrollment_update_and_yank(tmp_path):
    agent_raw, collector_raw = b"raw-agent-020", b"raw-collector-020"
    agent_pkg, agent_pub = signed_package(
        tmp_path, "cloudtouareg-agent", "0.2.0", agent_raw
    )
    collector_pkg, collector_pub = signed_package(
        tmp_path, "CloudTouaregSense.jar", "0.2.0", collector_raw
    )
    ca = tmp_path / "deployment-ca.pem"
    ca_bytes = b"-----BEGIN CERTIFICATE-----\nSELFTEST-CA\n-----END CERTIFICATE-----\n"
    ca.write_bytes(ca_bytes)
    app = make_app(tmp_path, [agent_pub, collector_pub], ca_file=ca)
    with TestClient(app, base_url="https://testserver") as admin, TestClient(
        app, base_url="https://testserver"
    ) as owner:
        admin_login(admin, "admin@selfhost.local", ADMIN_KEY)
        release_set, agent, collector = seed_catalog(
            tmp_path,
            admin,
            agent_package=agent_pkg,
            collector_package=collector_pkg,
        )
        assert admin.post(
            f"/api/admin/release-sets/{release_set['id']}/publish",
            json={"channel": "stable"},
        ).status_code == 409  # stable requires a beta candidate first
        assert admin.post(
            f"/api/admin/release-sets/{release_set['id']}/publish",
            json={"channel": "beta"},
        ).is_success
        assert admin.post(
            f"/api/admin/release-sets/{release_set['id']}/publish",
            json={"channel": "stable"},
        ).is_success
        vehicles = admin.get("/api/admin/vehicles").json()["vehicles"]
        assert len(vehicles) == 1
        vehicle_id = vehicles[0]["id"]
        before = int(time.time())
        package_response = admin.post(
            f"/api/admin/vehicles/{vehicle_id}/install-packages",
            json={"expiresHours": 48},
        )
        assert package_response.status_code == 201, package_response.text
        package = package_response.json()["package"]
        assert package["releaseVersion"] == "2027.01.1"
        assert package["downloadPath"].startswith("/api/install-packages/")
        assert before + 48 * 3600 - 5 <= package["expiresAt"] <= int(time.time()) + 48 * 3600 + 5
        assert "claim_code" not in package_response.text
        assert "claimCode" not in package_response.text

        listing = admin.get("/api/admin/install-packages").json()["packages"]
        assert listing[0]["id"] == package["id"]
        assert "downloadPath" not in listing[0]
        assert listing[0]["downloadedAt"] is None

        download = owner.get(package["downloadPath"])
        assert download.status_code == 200, download.text
        assert download.headers["content-type"] == "application/zip"
        assert download.headers["x-content-sha256"] == package["sha256"]
        assert owner.get(package["downloadPath"]).status_code == 410

        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            names = set(archive.namelist())
            assert {
                "Mods/VW_CT/Update/cloudtouareg-agent",
                "Mods/VW_CTS/Update/CloudTouaregSense.jar",
            } <= names
            assert any(name.startswith("Data/") for name in names)
            assert any(name.startswith("Meta/") for name in names)
            assert "Mods/VW_CT/Update/agent.conf" in names
            config = archive.read("Mods/VW_CT/Update/agent.conf").decode()
            assert "token=" not in config
            assert f"cloud_host=garage.example.com" in config
            claim_code = re.search(r"^claim_code=(.+)$", config, re.M).group(1)
            assert len(claim_code) >= 16
            assert archive.read("Mods/VW_CT/Update/agent.version") == b"0.2.0\n"
            assert archive.read("Mods/VW_CTS/Update/collector.version") == b"0.2.0\n"
            assert archive.read("Mods/VW_CT/Update/cloudtouareg-agent") == agent_raw
            assert archive.read("Mods/VW_CTS/Update/CloudTouaregSense.jar") == collector_raw
            assert archive.read("Mods/VW_CT/Update/ca-bundle.pem") == ca_bytes

        device_client = TestClient(app, base_url="https://testserver")
        enrolled = device_client.post(
            "/api/v1/devices/enroll",
            json={"code": claim_code, "name": "Install package car"},
        )
        assert enrolled.status_code == 200, enrolled.text
        device = enrolled.json()
        assert device["vehicleId"] == vehicle_id
        twice = TestClient(app, base_url="https://testserver").post(
            "/api/v1/devices/enroll", json={"code": claim_code}
        )
        assert twice.status_code == 409
        headers = {"Authorization": "Bearer " + device["token"]}
        assert device_client.post(
            "/api/v1/device/ota/versions",
            headers=headers,
            json={
                "components": [
                    {"name": "cloudtouareg-agent", "version": "0.1.0"},
                    {"name": "CloudTouaregSense.jar", "version": "0.1.0"},
                ]
            },
        ).is_success

        assert owner.post("/api/session", json={"key": OWNER}).is_success
        available = owner.get(
            f"/api/v1/vehicles/{vehicle_id}/ota/available"
        )
        assert available.status_code == 200, available.text
        view = available.json()
        assert view["releaseSet"]["version"] == "2027.01.1"
        enrolled_view = next(
            item for item in view["devices"] if item["id"] == device["deviceId"]
        )
        assert enrolled_view["hasUpdate"] is True
        assert {item["targetVersion"] for item in enrolled_view["components"]} == {"0.2.0"}

        payload = {
            "password": OWNER,
            "deviceId": device["deviceId"],
            "idempotencyKey": "owner-install-update",
        }
        assert owner.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/update-commands",
            json={**payload, "password": "wrong"},
        ).status_code == 400
        requested = owner.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/update-commands", json=payload
        )
        assert requested.status_code == 201, requested.text
        commands = requested.json()["commands"]
        assert {item["component"] for item in commands} == {
            "cloudtouareg-agent",
            "CloudTouaregSense.jar",
        }
        assert {item["version"] for item in commands} == {"0.2.0"}
        again = owner.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/update-commands", json=payload
        )
        assert again.status_code == 201
        assert {item["id"] for item in again.json()["commands"]} == {
            item["id"] for item in commands
        }

        requested_components = [item["component"] for item in commands]
        for index, expected_component in enumerate(requested_components):
            fetched = owner.get("/api/v1/device/ota/command", headers=headers)
            assert fetched.status_code == 200, fetched.text
            command = fetched.json()["command"]
            assert command is not None
            assert command["component"] == expected_component
            assert command["version"] == "0.2.0"
            archive_response = owner.get(
                f"/api/v1/device/ota/packages/{command['releaseId']}",
                headers=headers,
            )
            assert archive_response.status_code == 200
            expected = agent_pkg if expected_component == "cloudtouareg-agent" else collector_pkg
            assert archive_response.content == expected
            result = owner.post(
                "/api/v1/device/ota/result",
                headers=headers,
                json={"id": command["id"], "status": "applied", "reason": "test"},
            )
            assert result.status_code == 200

        assert owner.get("/api/v1/device/ota/command", headers=headers).json()["command"] is None
        devices = owner.get(f"/api/v1/vehicles/{vehicle_id}/devices").json()["devices"]
        installed = next(item for item in devices if item["id"] == device["deviceId"])
        assert installed["components"] == {
            "cloudtouareg-agent": "0.2.0",
            "CloudTouaregSense.jar": "0.2.0",
        }
        final_view = owner.get(
            f"/api/v1/vehicles/{vehicle_id}/ota/available"
        ).json()
        final_device = next(
            item for item in final_view["devices"] if item["id"] == device["deviceId"]
        )
        assert final_device["hasUpdate"] is False
        assert owner.post(
            f"/api/v1/vehicles/{vehicle_id}/ota/update-commands",
            json={**payload, "idempotencyKey": "nothing-left"},
        ).status_code == 409

        # A yanked stable release disappears for owners, expires commands and
        # invalidates undownloaded installation packages in the same transaction.
        second_package = admin.post(
            f"/api/admin/vehicles/{vehicle_id}/install-packages", json={}
        ).json()["package"]
        yanked = admin.post(f"/api/admin/release-sets/{release_set['id']}/yank")
        assert yanked.status_code == 200, yanked.text
        assert admin.get("/api/admin/channels").json()["channels"] == []
        assert owner.get(package["downloadPath"]).status_code == 404
        after_yank = owner.get(
            f"/api/v1/vehicles/{vehicle_id}/ota/available"
        ).json()
        assert after_yank["releaseSet"] is None
        assert admin.post(
            f"/api/admin/vehicles/{vehicle_id}/install-packages", json={}
        ).status_code == 409


def test_account_disable_reset_and_no_owner_cookie_reuse(tmp_path):
    _, agent_pub = signed_package(
        tmp_path, "cloudtouareg-agent", "0.2.0", b"agent-raw"
    )
    _, collector_pub = signed_package(
        tmp_path, "CloudTouaregSense.jar", "0.2.0", b"jar-raw"
    )
    app = make_app(tmp_path, [agent_pub, collector_pub])
    with TestClient(app, base_url="https://testserver") as admin, TestClient(
        app, base_url="https://testserver"
    ) as owner:
        admin_login(admin, "admin@selfhost.local", ADMIN_KEY)
        created = admin.post(
            "/api/admin/accounts",
            json={
                "email": "managed-owner@example.com",
                "password": "managed-owner-password",
                "vehicle_name": "Managed car",
            },
        )
        assert created.status_code == 201, created.text
        account_id = created.json()["id"]
        assert owner.post(
            "/api/session",
            json={"email": "managed-owner@example.com", "password": "managed-owner-password"},
        ).is_success
        assert owner.get("/api/dashboard").is_success
        assert admin.post(f"/api/admin/accounts/{account_id}/disable").is_success
        assert owner.get("/api/dashboard").status_code == 401
        assert owner.post(
            "/api/session",
            json={"email": "managed-owner@example.com", "password": "managed-owner-password"},
        ).status_code == 401
        assert admin.post(f"/api/admin/accounts/{account_id}/enable").is_success
        assert owner.post(
            "/api/session",
            json={"email": "managed-owner@example.com", "password": "managed-owner-password"},
        ).is_success
        assert admin.post(
            f"/api/admin/accounts/{account_id}/reset-password",
            json={"password": "new-managed-password"},
        ).is_success
        assert owner.get("/api/dashboard").status_code == 401
        assert owner.post(
            "/api/session",
            json={"email": "managed-owner@example.com", "password": "managed-owner-password"},
        ).status_code == 401
        assert owner.post(
            "/api/session",
            json={"email": "managed-owner@example.com", "password": "new-managed-password"},
        ).is_success


def test_github_build_dispatch_signing_callback_and_release(tmp_path, monkeypatch):
    agent_pkg, agent_pub = signed_package(
        tmp_path, "cloudtouareg-agent", "0.3.0", b"built-agent-030"
    )
    collector_pkg, collector_pub = signed_package(
        tmp_path, "CloudTouaregSense.jar", "0.3.0", b"built-collector-030"
    )
    app = make_app(tmp_path, [agent_pub, collector_pub])
    callback_token = "callback-token-" + "c" * 40
    monkeypatch.setenv("GITHUB_REPOSITORY", "example/cloud-touareg")
    monkeypatch.setenv("GITHUB_TOKEN", "github-test-token")
    monkeypatch.setenv("GITHUB_WORKFLOW_FILE", "release-build.yml")
    monkeypatch.setenv("GITHUB_WORKFLOW_REF", "main")
    monkeypatch.setenv("BUILD_CALLBACK_TOKEN", callback_token)
    dispatched = []

    def fake_resolve(repo, token, ref):
        assert repo == "example/cloud-touareg"
        assert token == "github-test-token"
        assert ref == "main"
        return "a" * 40

    def fake_dispatch(repo, token, workflow, workflow_ref, inputs):
        dispatched.append((repo, token, workflow, workflow_ref, inputs))

    monkeypatch.setattr(admin_api_module, "resolve_github_ref", fake_resolve)
    monkeypatch.setattr(admin_api_module, "dispatch_github_workflow", fake_dispatch)
    with TestClient(app, base_url="https://testserver") as admin:
        admin_login(admin, "admin@selfhost.local", ADMIN_KEY)
        created = admin.post(
            "/api/admin/builds",
            json={"sourceRef": "main", "version": "0.3.0", "title": "Built release"},
        )
        assert created.status_code == 201, created.text
        build = created.json()["build"]
        assert build["status"] == "dispatched"
        assert build["sourceSha"] == "a" * 40
        assert len(dispatched) == 1
        repo, token, workflow, workflow_ref, inputs = dispatched[0]
        assert repo == "example/cloud-touareg"
        assert workflow == "release-build.yml" and workflow_ref == "main"
        assert inputs == {
            "build_id": build["id"],
            "source_sha": "a" * 40,
            "version": "0.3.0",
            "title": "Built release",
        }

        callback = {
            "sourceSha": "a" * 40,
            "components": [
                {
                    "component": "cloudtouareg-agent",
                    "version": "0.3.0",
                    "packageBase64": base64.b64encode(agent_pkg).decode(),
                },
                {
                    "component": "CloudTouaregSense.jar",
                    "version": "0.3.0",
                    "packageBase64": base64.b64encode(collector_pkg).decode(),
                },
            ]
        }
        url = f"/api/build-callback/builds/{build['id']}"
        assert admin.post(url, json=callback).status_code == 401
        assert admin.post(
            url, headers={"X-Build-Token": "wrong"}, json=callback
        ).status_code == 401
        assert admin.post(
            url,
            headers={"X-Build-Token": callback_token},
            json={**callback, "sourceSha": "b" * 40},
        ).status_code == 422
        completed = admin.post(
            url, headers={"X-Build-Token": callback_token}, json=callback
        )
        assert completed.status_code == 200, completed.text
        release_ids = completed.json()["releaseIds"]
        assert set(release_ids) == {"cloudtouareg-agent", "CloudTouaregSense.jar"}
        again = admin.post(
            url, headers={"X-Build-Token": callback_token}, json=callback
        )
        assert again.status_code == 200 and again.json()["idempotent"] is True
        releases = admin.get("/api/admin/firmware-releases").json()["releases"]
        assert {(item["component"], item["version"]) for item in releases} == {
            ("cloudtouareg-agent", "0.3.0"),
            ("CloudTouaregSense.jar", "0.3.0"),
        }

        release_set = admin.post(
            "/api/admin/release-sets",
            json={
                "version": "2027.03.1",
                "title": "Built release",
                "notes": "From self-hosted runner",
                "components": release_ids,
            },
        )
        assert release_set.status_code == 201, release_set.text
        assert admin.post(
            f"/api/admin/release-sets/{release_set.json()['releaseSet']['id']}/publish",
            json={"channel": "beta"},
        ).is_success
        builds = admin.get("/api/admin/builds").json()
        assert builds["configuration"]["ready"] is True
        assert builds["builds"][0]["artifacts"]
        assert builds["builds"][0]["status"] == "succeeded"

        # A later job may not publish the same component version again.
        second = admin.post(
            "/api/admin/builds",
            json={"sourceRef": "main", "version": "0.3.0"},
        )
        assert second.status_code == 201
        second_id = second.json()["build"]["id"]
        duplicate = admin.post(
            f"/api/build-callback/builds/{second_id}",
            headers={"X-Build-Token": callback_token},
            json=callback,
        )
        assert duplicate.status_code == 409
        jobs = admin.get("/api/admin/builds").json()["builds"]
        failed_job = next(item for item in jobs if item["id"] == second_id)
        assert failed_job["status"] == "failed"
        assert "already exists" in failed_job["error"]

        # Failure hook records a safe status without requiring admin cookies.
        third = admin.post(
            "/api/admin/builds",
            json={"sourceRef": "main", "version": "0.3.1"},
        ).json()["build"]
        failed = admin.post(
            f"/api/build-callback/builds/{third['id']}/fail",
            headers={"X-Build-Token": callback_token},
            json={"error": "QNX toolchain unavailable"},
        )
        assert failed.status_code == 200
        jobs = admin.get("/api/admin/builds").json()["builds"]
        failed_job = next(item for item in jobs if item["id"] == third["id"])
        assert failed_job["status"] == "failed"
        assert failed_job["error"] == "QNX toolchain unavailable"
        actions = {item["action"] for item in admin.get("/api/admin/audit").json()["events"]}
        assert {"build.requested", "build.dispatched", "build.completed", "build.failed"} <= actions
