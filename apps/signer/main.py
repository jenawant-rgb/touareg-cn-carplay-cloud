"""Separate OTA signing service.

The Ed25519 private key is loaded from a file outside the source tree and never
leaves this process. Build runners submit an unsigned component, receive a
signed OTA tar, and send that package to the cloud API build callback.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
import sys
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))
import ota_release  # noqa: E402


class SignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    component: Literal["cloudtouareg-agent", "CloudTouaregSense.jar"]
    version: str = Field(pattern=r"^\d+(\.\d+){1,3}$", max_length=64)
    artifactBase64: str = Field(min_length=4, max_length=8_500_000)


def load_private_key(key_file):
    path = Path(key_file).expanduser()
    if not path.is_file():
        raise RuntimeError("SIGNER_KEY_FILE is missing or not a file")
    return ota_release.load_private_key(path)


def create_app(
    *,
    token: str | None = None,
    key_file: str | None = None,
):
    configured_token = token if token is not None else os.getenv("SIGNER_API_TOKEN", "")
    configured_key = key_file if key_file is not None else os.getenv("SIGNER_KEY_FILE", "")
    if not configured_token or len(configured_token) < 32:
        raise RuntimeError("Configure a SIGNER_API_TOKEN of at least 32 characters")
    if not configured_key:
        raise RuntimeError("Configure SIGNER_KEY_FILE outside the repository")
    key = load_private_key(configured_key)
    public_key = ota_release.public_hex(key)
    fingerprint = hashlib.sha256(bytes.fromhex(public_key)).hexdigest()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def authorized(authorization: str = Header(default="")):
        expected = "Bearer " + configured_token
        if not hmac.compare_digest(authorization, expected):
            raise HTTPException(401, "Invalid signing service token")

    @app.get("/health")
    def health():
        return {
            "ok": True,
            "publicKey": public_key,
            "fingerprint": fingerprint,
            "components": list(ota_release.COMPONENTS),
        }

    @app.post("/v1/sign", dependencies=[Depends(authorized)])
    def sign(payload: SignRequest):
        try:
            artifact = base64.b64decode(payload.artifactBase64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, "artifactBase64 is not valid base64") from None
        if not 1 <= len(artifact) <= 6 * 1024 * 1024:
            raise HTTPException(422, "artifact must be between 1 byte and 6 MiB")
        try:
            package, signature = ota_release.sign_package(
                artifact, payload.component, payload.version, key
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        return {
            "component": payload.component,
            "version": payload.version,
            "packageBase64": base64.b64encode(package).decode("ascii"),
            "sha256": hashlib.sha256(package).hexdigest(),
            "size": len(package),
            "signatureSha256": hashlib.sha256(signature).hexdigest(),
            "publicKey": public_key,
            "fingerprint": fingerprint,
        }

    return app


def app():
    return create_app()
