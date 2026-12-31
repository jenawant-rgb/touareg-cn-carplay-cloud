"""Build runner helper -> separate signer -> authenticated cloud callback."""

import importlib.util
from pathlib import Path
import sys

from fastapi.testclient import TestClient

import backend.admin_api as admin_api_module
from test_admin import ADMIN_KEY, admin_login, make_app

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import build_pipeline  # noqa: E402
import ota_release  # noqa: E402

spec = importlib.util.spec_from_file_location(
    "touareg_signer_main", ROOT / "apps/signer/main.py"
)
signer_main = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = signer_main
spec.loader.exec_module(signer_main)

SIGNER_TOKEN = "pipeline-signer-token-" + "s" * 32
CALLBACK_TOKEN = "pipeline-callback-token-" + "b" * 32


class RoutedClient:
    """A tiny httpx-compatible client routing to two in-process ASGI apps."""

    def __init__(self, signer_client, api_client):
        self.signer_client = signer_client
        self.api_client = api_client
        self.base = ""
        self.headers = {}

    def __call__(self, base_url="", headers=None, **kwargs):
        self.base = base_url
        self.headers = headers or {}
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def _select(self):
        return self.signer_client if "signer" in self.base else self.api_client

    def get(self, path):
        return self._select().get(path)

    def post(self, path, json=None, headers=None):
        return self._select().post(
            path, json=json, headers=self.headers if headers is None else headers
        )


def test_build_pipeline_produces_a_callback_release(tmp_path, monkeypatch):
    key = ota_release.load_private_key(
        # Reuse the test-only generator while keeping the key outside the repo.
        _write_test_key(tmp_path)
    )
    public_key = ota_release.public_hex(key)
    signer = signer_main.create_app(
        token=SIGNER_TOKEN, key_file=str(tmp_path / "signer-key.pem")
    )
    api = make_app(tmp_path, [public_key])
    monkeypatch.setenv("GITHUB_REPOSITORY", "example/cloud-touareg")
    monkeypatch.setenv("GITHUB_TOKEN", "github-test-token")
    monkeypatch.setenv("GITHUB_WORKFLOW_FILE", "release-build.yml")
    monkeypatch.setenv("GITHUB_WORKFLOW_REF", "main")
    monkeypatch.setenv("BUILD_CALLBACK_TOKEN", CALLBACK_TOKEN)
    monkeypatch.setattr(admin_api_module, "resolve_github_ref", lambda *args: "a" * 40)
    monkeypatch.setattr(admin_api_module, "dispatch_github_workflow", lambda *args: None)

    with TestClient(api, base_url="https://testserver") as admin, TestClient(
        signer, base_url="https://signer.internal"
    ) as signer_client, TestClient(api, base_url="https://api.internal") as api_client:
        admin_login(admin, "admin@selfhost.local", ADMIN_KEY)
        created = admin.post(
            "/api/admin/builds",
            json={"sourceRef": "main", "version": "0.5.0", "title": "Pipeline test"},
        )
        assert created.status_code == 201, created.text
        build_id = created.json()["build"]["id"]

        routed = RoutedClient(signer_client, api_client)
        real_httpx = build_pipeline.httpx
        monkeypatch.setattr(
            build_pipeline,
            "httpx",
            type(
                "HttpxProxy",
                (),
                {"Client": routed, "HTTPError": real_httpx.HTTPError},
            ),
        )
        assert build_pipeline.fetch_public_key("https://signer.internal") == public_key
        packages = {
            "cloudtouareg-agent": build_pipeline.sign_component(
                "https://signer.internal",
                SIGNER_TOKEN,
                "cloudtouareg-agent",
                "0.5.0",
                b"pipeline-agent",
            ),
            "CloudTouaregSense.jar": build_pipeline.sign_component(
                "https://signer.internal",
                SIGNER_TOKEN,
                "CloudTouaregSense.jar",
                "0.5.0",
                b"pipeline-collector",
            ),
        }
        result = build_pipeline.complete_build(
            "https://api.internal",
            build_id,
            CALLBACK_TOKEN,
            "0.5.0",
            "a" * 40,
            packages,
        )
        assert result["ok"] is True
        assert set(result["releaseIds"]) == {
            "cloudtouareg-agent",
            "CloudTouaregSense.jar",
        }
        builds = admin.get("/api/admin/builds").json()["builds"]
        job = next(item for item in builds if item["id"] == build_id)
        assert job["status"] == "succeeded"
        assert job["sourceSha"] == "a" * 40
        releases = admin.get("/api/admin/firmware-releases").json()["releases"]
        assert {(item["component"], item["version"]) for item in releases} == {
            ("cloudtouareg-agent", "0.5.0"),
            ("CloudTouaregSense.jar", "0.5.0"),
        }


def _write_test_key(tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    path = tmp_path / "signer-key.pem"
    path.write_bytes(
        Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    path.chmod(0o600)
    return path
