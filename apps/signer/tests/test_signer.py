"""Separate signing service contract: auth and signed output, no key disclosure."""

import base64
import hashlib
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps/signer"))
sys.path.insert(0, str(ROOT / "apps/api"))
from main import create_app  # noqa: E402
from backend.install_package import verify_signed_package  # noqa: E402
from tools import ota_release  # noqa: E402

TOKEN = "signer-test-token-" + "z" * 32


def make_signer(tmp_path):
    key = Ed25519PrivateKey.generate()
    key_file = tmp_path / "ota-key.pem"
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    key_file.chmod(0o600)
    app = create_app(token=TOKEN, key_file=str(key_file))
    return app, key_file, ota_release.public_hex(key)


def test_signer_auth_and_signed_package(tmp_path):
    app, key_file, public_key = make_signer(tmp_path)
    artifact = b"synthetic-agent-for-signer-test"
    with TestClient(app, base_url="https://signer.internal") as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["publicKey"] == public_key
        assert health.json()["fingerprint"] == hashlib.sha256(
            bytes.fromhex(public_key)
        ).hexdigest()
        payload = {
            "component": "cloudtouareg-agent",
            "version": "0.2.0",
            "artifactBase64": base64.b64encode(artifact).decode("ascii"),
        }
        assert client.post("/v1/sign", json=payload).status_code == 401
        assert client.post(
            "/v1/sign",
            headers={"Authorization": "Bearer wrong"},
            json=payload,
        ).status_code == 401
        signed = client.post(
            "/v1/sign",
            headers={"Authorization": "Bearer " + TOKEN},
            json=payload,
        )
        assert signed.status_code == 200, signed.text
        body = signed.json()
        assert body["component"] == payload["component"]
        assert body["version"] == payload["version"]
        assert body["publicKey"] == public_key
        package = base64.b64decode(body["packageBase64"], validate=True)
        assert verify_signed_package(
            package, payload["component"], payload["version"], [public_key]
        ) == artifact
        assert "PRIVATE KEY" not in signed.text
        assert key_file.read_text() not in signed.text

        bad_base64 = dict(payload, artifactBase64="%%%not-base64%%%")
        assert client.post(
            "/v1/sign",
            headers={"Authorization": "Bearer " + TOKEN},
            json=bad_base64,
        ).status_code == 422
        assert client.post(
            "/v1/sign",
            headers={"Authorization": "Bearer " + TOKEN},
            json={**payload, "version": "not-a-version"},
        ).status_code == 422


def test_signer_requires_configuration(tmp_path):
    key = Ed25519PrivateKey.generate()
    key_file = tmp_path / "key.pem"
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    try:
        create_app(token="short", key_file=str(key_file))
    except RuntimeError as exc:
        assert "SIGNER_API_TOKEN" in str(exc)
    else:
        raise AssertionError("short signer token must be refused")
    try:
        create_app(token=TOKEN, key_file=str(tmp_path / "missing.pem"))
    except RuntimeError as exc:
        assert "SIGNER_KEY_FILE" in str(exc)
    else:
        raise AssertionError("missing signing key must be refused")
