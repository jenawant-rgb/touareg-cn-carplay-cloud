#!/usr/bin/env python3
"""Self-hosted build runner helper for OTA signing and callback publication.

The runner never receives the signing private key. It sends raw component bytes
to the separate signing service, receives already-signed OTA tars, and forwards
those tars to the cloud API's authenticated build callback.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import re
import sys

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ota_release  # noqa: E402

COMPONENTS = ("cloudtouareg-agent", "CloudTouaregSense.jar")
HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")


def fetch_public_key(signer_url):
    with httpx.Client(base_url=signer_url.rstrip("/"), timeout=20) as client:
        response = client.get("/health")
    if response.status_code != 200:
        raise RuntimeError(f"signer health failed: HTTP {response.status_code}")
    public_key = response.json().get("publicKey", "")
    if not HEX64.fullmatch(public_key):
        raise RuntimeError("signer returned an invalid public key")
    return public_key.lower()


def sign_component(signer_url, signer_token, component, version, data):
    if not signer_token:
        raise RuntimeError("signer token is required")
    if not data or len(data) > 6 * 1024 * 1024:
        raise RuntimeError("component artifact must be 1 byte to 6 MiB")
    payload = {
        "component": component,
        "version": version,
        "artifactBase64": base64.b64encode(data).decode("ascii"),
    }
    with httpx.Client(
        base_url=signer_url.rstrip("/"),
        timeout=60,
        headers={"Authorization": "Bearer " + signer_token},
    ) as client:
        response = client.post("/v1/sign", json=payload)
    if response.status_code != 200:
        raise RuntimeError(f"signing failed: HTTP {response.status_code}")
    result = response.json()
    try:
        package = base64.b64decode(result["packageBase64"], validate=True)
    except Exception as exc:
        raise RuntimeError("signing service returned an invalid package") from exc
    if result.get("component") != component or result.get("version") != version:
        raise RuntimeError("signing service returned a mismatched component or version")
    return package


def complete_build(api_url, build_id, callback_token, version, source_sha, packages):
    if not callback_token:
        raise RuntimeError("build callback token is required")
    components = []
    for component in COMPONENTS:
        data = packages[component]
        components.append(
            {
                "component": component,
                "version": version,
                "packageBase64": base64.b64encode(data).decode("ascii"),
            }
        )
    with httpx.Client(base_url=api_url.rstrip("/"), timeout=90) as client:
        response = client.post(
            f"/api/build-callback/builds/{build_id}",
            headers={"X-Build-Token": callback_token},
            json={"sourceSha": source_sha, "components": components},
        )
    if response.status_code != 200:
        raise RuntimeError(
            f"build callback failed: HTTP {response.status_code}: {response.text[:300]}"
        )
    return response.json()


def report_failure(api_url, build_id, callback_token, message):
    if not callback_token:
        raise RuntimeError("build callback token is required")
    with httpx.Client(base_url=api_url.rstrip("/"), timeout=30) as client:
        response = client.post(
            f"/api/build-callback/builds/{build_id}/fail",
            headers={"X-Build-Token": callback_token},
            json={"error": message[:1000]},
        )
    if response.status_code != 200:
        raise RuntimeError(
            f"build failure callback failed: HTTP {response.status_code}"
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    key = sub.add_parser("fetch-public-key", help="write the OTA public-key C header")
    key.add_argument("--signer-url", required=True)
    key.add_argument("--out", required=True)

    publish = sub.add_parser("publish", help="sign built components and complete the build")
    publish.add_argument("--api-url", required=True)
    publish.add_argument("--build-id", required=True)
    publish.add_argument("--signer-url", required=True)
    publish.add_argument("--signer-token", default=os.getenv("CLOUD_SIGNER_TOKEN", ""))
    publish.add_argument(
        "--callback-token", default=os.getenv("CLOUD_BUILD_CALLBACK_TOKEN", "")
    )
    publish.add_argument("--version", required=True)
    publish.add_argument("--source-sha", required=True)
    publish.add_argument("--agent", required=True)
    publish.add_argument("--collector", required=True)

    failure = sub.add_parser("report-failure", help="mark the build failed")
    failure.add_argument("--api-url", required=True)
    failure.add_argument("--build-id", required=True)
    failure.add_argument(
        "--callback-token", default=os.getenv("CLOUD_BUILD_CALLBACK_TOKEN", "")
    )
    failure.add_argument("--error", default="GitHub Actions build job failed")

    args = parser.parse_args(argv)
    try:
        if args.command == "fetch-public-key":
            key_hex = fetch_public_key(args.signer_url)
            out = Path(args.out)
            out.write_text(ota_release.public_header(key_hex), encoding="utf-8")
            out.chmod(0o644)
            print("OTA public-key header written")
            print("public_key=" + key_hex)
        elif args.command == "publish":
            ota_release.validate_version(args.version)
            if not re.fullmatch(r"[0-9a-f]{40}", args.source_sha):
                raise ValueError("source_sha must be a full lowercase commit SHA")
            files = {
                "cloudtouareg-agent": Path(args.agent),
                "CloudTouaregSense.jar": Path(args.collector),
            }
            packages = {}
            for component in COMPONENTS:
                data = files[component].read_bytes()
                packages[component] = sign_component(
                    args.signer_url,
                    args.signer_token,
                    component,
                    args.version,
                    data,
                )
            result = complete_build(
                args.api_url,
                args.build_id,
                args.callback_token,
                args.version,
                args.source_sha,
                packages,
            )
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        else:
            report_failure(
                args.api_url, args.build_id, args.callback_token, args.error
            )
            print("build failure recorded")
    except (OSError, ValueError, RuntimeError, httpx.HTTPError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
