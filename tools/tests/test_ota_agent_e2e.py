"""Host-side end-to-end TLS/enrollment/OTA test of the real agent and API.

The agent is compiled for the host (the same C source used by the QNX build),
talked to a real uvicorn HTTPS server with a test CA, and driven through a
claim code, version report, signed release download and updater apply.
This is not a substitute for the on-car coexistence matrix.
"""

import datetime as dt
import ipaddress
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time

import httpx
import pytest
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "edge/installer"))
sys.path.insert(0, str(ROOT / "apps/api"))
import ota_release  # noqa: E402
from backend.main import create_app  # noqa: E402

OWNER, DEVICE = "o" * 40, "d" * 40


def _ca():
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "CloudTouareg Test CA")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=7))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    return key, cert


def _server_cert(ca_key, ca_cert):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(ca_cert.subject).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=2))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"),
                 x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    return key, cert


def _write_cert(path, cert):
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def _write_key(path, key):
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    path.chmod(0o600)


def _free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _compile_host_agent(work, header):
    compiler = shutil.which("cc") or shutil.which("clang")
    if not compiler:
        pytest.skip("no host C compiler")
    binary = work / "cloudtouareg-agent-host"
    mbed = ROOT / "edge/cloudagent/third_party/mbedtls"
    sources = [str(ROOT / "edge/cloudagent/agent.c")]
    sources += [str(path) for path in sorted((mbed / "library").glob("*.c"))]
    result = subprocess.run(
        [
            compiler, "-std=c99", "-O2", "-w",
            "-DCLOUDPROBE_TLS",
            '-DCLOUDPROBE_AGENT_VERSION="0.1.0"',
            f"-I{header.parent}",
            '-DCLOUDTOUAREG_OTA_PUBKEY_HEADER="ota_pubkey_provisioned.h"',
            f"-I{mbed / 'include'}", f"-I{mbed / 'library'}",
            f"-I{ROOT / 'edge/updater'}",
            "-o", str(binary), *sources,
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stderr[-3000:]
    return binary


@pytest.fixture(scope="module")
def host_agent(tmp_path_factory):
    work = tmp_path_factory.mktemp("host-agent")
    key = Ed25519PrivateKey.generate()
    key_path = work / "ota-key.pem"
    _write_key(key_path, key)
    header = work / "ota_pubkey_provisioned.h"
    header.write_text(ota_release.public_header(ota_release.public_hex(key)), encoding="utf-8")
    return {
        "binary": _compile_host_agent(work, header),
        "key_path": key_path,
        "public_key": ota_release.public_hex(key),
        "work": work,
    }


def _agent_config(path, port, ca, claim_code, token_file, snapshot, app_root, name):
    path.write_text(
        "\n".join(
            [
                "cloud_host=localhost",
                f"cloud_port={port}",
                "use_tls=1",
                f"tls_ca_file={ca}",
                f"run_uid={os.geteuid() or 1065}",
                f"claim_code={claim_code}",
                f"token_file={token_file}",
                f"device_name={name}",
                f"agent_version_file={app_root / 'eso/bin/apps/cloudtouareg/agent.version'}",
                f"collector_version_file={app_root / 'eso/hmi/lsd/jars/CloudTouaregSense.version'}",
                "interval=5",
                f"local_snapshot_file={snapshot}",
                "bind_interface=",
                f"spool_dir={path.parent / 'spool'}",
                f"app_root={app_root}",
            ]
        ) + "\n",
        encoding="utf-8",
    )
    path.chmod(0o600)


def _run_agent(binary, config, timeout=90):
    return subprocess.run(
        [str(binary), str(config), "--once"],
        capture_output=True, text=True, timeout=timeout,
    )


def _start_server(app, port, cert, key):
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
        ssl_certfile=str(cert),
        ssl_keyfile=str(key),
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while time.time() < deadline and not server.started:
        time.sleep(0.05)
    if not server.started:
        server.should_exit = True
        thread.join(5)
        pytest.fail("HTTPS test server did not start")
    return server, thread


def test_real_agent_tls_claim_versions_and_signed_ota(tmp_path, host_agent):
    if os.geteuid() == 0:
        pytest.skip("host agent bootstrap test must run as an unprivileged user")
    port = _free_port()
    ca_key, ca_cert = _ca()
    server_key, server_cert = _server_cert(ca_key, ca_cert)
    ca_pem = tmp_path / "ca.pem"
    _write_cert(ca_pem, ca_cert)
    _write_cert(tmp_path / "server.pem", server_cert)
    _write_key(tmp_path / "server.key", server_key)
    other_key, other_cert = _ca()
    wrong_ca = tmp_path / "wrong-ca.pem"
    _write_cert(wrong_ca, other_cert)

    origin = f"https://127.0.0.1:{port}"
    app = create_app(
        False, f"sqlite:///{tmp_path}/e2e.db", OWNER, DEVICE,
        public_origin=origin,
        admin_key="e2e-admin-key-" + "x" * 32,
        ota_public_keys=[host_agent["public_key"]],
    )
    server, thread = _start_server(
        app, port, tmp_path / "server.pem", tmp_path / "server.key"
    )
    try:
        with httpx.Client(
            base_url=origin, verify=str(ca_pem), trust_env=False, timeout=20
        ) as client:
            login = client.post("/api/session", json={"key": OWNER})
            assert login.status_code == 200, login.text
            vehicle_id = login.json()["vehicleId"]
            claim = client.post(
                f"/api/v1/vehicles/{vehicle_id}/enrollment-codes"
            ).json()["code"]

            snapshot = tmp_path / "snapshot.json"
            snapshot.write_text(
                """{
  "dashValid": true, "airOpeningsKnown": true, "trunkKnown": true,
  "doorsOpen": false, "windowsOpen": false, "roofOpen": false, "trunkOpen": false,
  "fuelPct": 50, "rangeKm": 400, "parked": true, "speedKmh": 0, "odoKm": 1000, "locked": true
}""",
                encoding="utf-8",
            )
            app_root = tmp_path / "app"
            app_dir = app_root / "eso/bin/apps/cloudtouareg"
            app_dir.mkdir(parents=True)
            (app_dir / "cloudtouareg-agent").write_bytes(b"OLD_AGENT")
            (app_dir / "agent.version").write_text("0.1.0\n")
            config = tmp_path / "agent.conf"
            _agent_config(
                config, port, ca_pem, claim, tmp_path / "device.token",
                snapshot, app_root, "real-agent-e2e",
            )
            first = _run_agent(host_agent["binary"], config)
            assert first.returncode == 0, (first.stdout + first.stderr)[-3000:]
            assert (tmp_path / "device.token").is_file()
            devices = client.get(
                f"/api/v1/vehicles/{vehicle_id}/devices"
            ).json()["devices"]
            device = next(item for item in devices if item["name"] == "real-agent-e2e")
            assert device["components"]["cloudtouareg-agent"] == "0.1.0"

            artifact = tmp_path / "new-agent"
            artifact.write_bytes(b"NEW_AGENT_0_2_0")
            package = tmp_path / "release.tar"
            ota_release.make_package(
                artifact, "cloudtouareg-agent", "0.2.0",
                host_agent["key_path"], package,
            )
            collector = tmp_path / "collector"
            collector.write_bytes(b"NEW_COLLECTOR_0_2_0")
            collector_package = tmp_path / "collector.tar"
            ota_release.make_package(
                collector, "CloudTouaregSense.jar", "0.2.0",
                host_agent["key_path"], collector_package,
            )
            with httpx.Client(
                base_url=origin, verify=str(ca_pem), trust_env=False, timeout=20
            ) as admin:
                login = admin.post(
                    "/api/admin/session",
                    json={
                        "email": "admin@selfhost.local",
                        "password": "e2e-admin-key-" + "x" * 32,
                    },
                )
                assert login.status_code == 200, login.text
                release_ids = {}
                for component, data in (
                    ("cloudtouareg-agent", package.read_bytes()),
                    ("CloudTouaregSense.jar", collector_package.read_bytes()),
                ):
                    released = admin.post(
                        "/api/admin/firmware-releases",
                        params={"component": component, "version": "0.2.0"},
                        content=data,
                    )
                    assert released.status_code == 201, released.text
                    release_ids[component] = released.json()["release"]["id"]
                created = admin.post(
                    "/api/admin/release-sets",
                    json={
                        "version": "2027.02.1",
                        "title": "E2E release",
                        "notes": "Signed OTA end-to-end",
                        "components": release_ids,
                    },
                )
                assert created.status_code == 201, created.text
                release_set_id = created.json()["releaseSet"]["id"]
                for channel in ("beta", "stable"):
                    published = admin.post(
                        f"/api/admin/release-sets/{release_set_id}/publish",
                        json={"channel": channel},
                    )
                    assert published.status_code == 200, published.text
            command = client.post(
                f"/api/v1/vehicles/{vehicle_id}/ota/update-commands",
                json={
                    "password": OWNER,
                    "deviceId": device["id"],
                    "idempotencyKey": "agent-e2e-update",
                },
            )
            assert command.status_code == 201, command.text
            original_snapshot = snapshot.read_text(encoding="utf-8")
            snapshot.write_text(
                original_snapshot.replace('"parked": true', '"parked": false')
                .replace('"speedKmh": 0', '"speedKmh": 30'),
                encoding="utf-8",
            )
            driving = _run_agent(host_agent["binary"], config)
            assert driving.returncode == 0, (driving.stdout + driving.stderr)[-3000:]
            assert (app_dir / "cloudtouareg-agent").read_bytes() == b"OLD_AGENT"
            still_delivered = next(
                item
                for item in client.get(
                    f"/api/v1/vehicles/{vehicle_id}/ota/commands"
                ).json()["commands"]
                if item["component"] == "cloudtouareg-agent"
            )
            assert still_delivered["status"] == "delivered"
            snapshot.write_text(original_snapshot, encoding="utf-8")
            second = _run_agent(host_agent["binary"], config)
            assert second.returncode == 0, (second.stdout + second.stderr)[-3000:]
            assert (app_dir / "cloudtouareg-agent").read_bytes() == b"NEW_AGENT_0_2_0", (
                second.stdout + second.stderr
            )[-3000:]
            assert (app_dir / "agent.version").read_text().strip() == "0.2.0"
            states = client.get(
                f"/api/v1/vehicles/{vehicle_id}/ota/commands"
            ).json()["commands"]
            agent_state = next(
                item for item in states
                if item["component"] == "cloudtouareg-agent"
            )
            assert agent_state["status"] == "applied", agent_state

            # Untrusted CA and hostname mismatch must fail before device enrollment.
            claim2 = client.post(
                f"/api/v1/vehicles/{vehicle_id}/enrollment-codes"
            ).json()["code"]
            bad_ca_config = tmp_path / "agent-bad-ca.conf"
            _agent_config(
                bad_ca_config, port, wrong_ca, claim2,
                tmp_path / "bad-ca.token", snapshot, app_root, "bad-ca",
            )
            bad = _run_agent(host_agent["binary"], bad_ca_config)
            assert bad.returncode == 4, (bad.stdout + bad.stderr)[-2000:]
            assert not (tmp_path / "bad-ca.token").exists()

            claim3 = client.post(
                f"/api/v1/vehicles/{vehicle_id}/enrollment-codes"
            ).json()["code"]
            mismatch_config = tmp_path / "agent-mismatch.conf"
            _agent_config(
                mismatch_config, port, ca_pem, claim3,
                tmp_path / "mismatch.token", snapshot, app_root, "mismatch",
            )
            text = mismatch_config.read_text(encoding="utf-8").replace(
                "cloud_host=localhost", "cloud_host=example.com\ncloud_connect_host=127.0.0.1"
            )
            mismatch_config.write_text(text, encoding="utf-8")
            mismatch = _run_agent(host_agent["binary"], mismatch_config)
            assert mismatch.returncode == 4, (mismatch.stdout + mismatch.stderr)[-2000:]
            assert not (tmp_path / "mismatch.token").exists()
    finally:
        server.should_exit = True
        thread.join(10)
