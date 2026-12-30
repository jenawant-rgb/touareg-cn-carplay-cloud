import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import ota_release  # noqa: E402


def make_keys(tmp_path):
    private = Ed25519PrivateKey.generate()
    key_path = tmp_path / "release-key.pem"
    key_path.write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    key_path.chmod(0o600)
    pub = ota_release.public_hex(private)
    header = tmp_path / "ota_pubkey_provisioned.h"
    header.write_text(ota_release.public_header(pub), encoding="utf-8")
    return private, key_path, pub, header


def test_keygen_header_and_signed_package_apply_to_fake_app(tmp_path):
    private, key_path, pub, header = make_keys(tmp_path)
    assert len(pub) == 64 and pub not in header.read_text()
    # Generated header contains no private material; slot 1 is active.
    assert "1u, 1" in header.read_text() and "PRIVATE" not in header.read_text()
    artifact = tmp_path / "cloudtouareg-agent"
    artifact.write_bytes(b"NEW_AGENT_0_2_0")
    package = tmp_path / "release.tar"
    original = tmp_path / "release-original.tar"
    result = ota_release.make_package(
        artifact, "cloudtouareg-agent", "0.2.0", key_path, package
    )
    assert result["public_key"] == pub
    shutil.copy2(package, original)
    with tarfile.open(package) as archive:
        assert archive.getnames() == [
            "cloudtouareg-agent", "version.txt", "manifest.sha256",
            "manifest.sha256.sig",
        ]
        signature = bytes.fromhex(
            archive.extractfile("manifest.sha256.sig").read().decode().strip()
        )
        manifest = archive.extractfile("manifest.sha256").read()
        private.public_key().verify(signature, manifest)

    app_root = tmp_path / "app"
    app_dir = app_root / "eso/bin/apps/cloudtouareg"
    app_dir.mkdir(parents=True)
    (app_dir / "cloudtouareg-agent").write_bytes(b"OLD_AGENT")
    (app_dir / "ota_version").write_text("0.1.0")
    compiler = shutil.which("cc") or shutil.which("clang")
    if not compiler:
        pytest.skip("no host C compiler")
    helper = tmp_path / "apply"
    compile_cmd = [
        compiler, "-std=c99", "-O2", "-w",
        f"-I{ROOT / 'edge/updater'}",
        f"-I{header.parent}",
        '-DCLOUDTOUAREG_OTA_PUBKEY_HEADER="ota_pubkey_provisioned.h"',
        str(ROOT / "tools/tests/ota_apply_helper.c"),
        "-o", str(helper),
    ]
    compiled = subprocess.run(compile_cmd, capture_output=True, text=True, timeout=120)
    assert compiled.returncode == 0, compiled.stderr
    applied = subprocess.run(
        [str(helper), str(app_root), str(package)],
        capture_output=True, text=True, timeout=30,
    )
    assert applied.returncode == 0, applied.stderr
    assert (app_dir / "cloudtouareg-agent").read_bytes() == b"NEW_AGENT_0_2_0"
    assert (app_dir / "ota_version").read_text().strip() == "0.2.0"

    # Flip one signature byte: the provisioned trust anchor must reject it.
    tampered = tmp_path / "tampered.tar"
    shutil.copy2(original, tampered)
    with tarfile.open(original) as source:
        entries = [(item, source.extractfile(item).read()) for item in source]
    with tarfile.open(tampered, "w", format=tarfile.USTAR_FORMAT) as target:
        for item, body in entries:
            if item.name == "manifest.sha256.sig":
                body = bytearray(body)
                body[0] = ord("0") if body[0] != ord("0") else ord("1")
                body = bytes(body)
            target.addfile(item, __import__("io").BytesIO(body))
    (app_dir / "cloudtouareg-agent").write_bytes(b"OLD_AGENT")
    rejected = subprocess.run(
        [str(helper), str(app_root), str(tampered)],
        capture_output=True, text=True, timeout=30,
    )
    assert rejected.returncode != 0
    assert "签名" in rejected.stderr
    assert (app_dir / "cloudtouareg-agent").read_bytes() == b"OLD_AGENT"


def test_bad_key_inputs_are_not_written(tmp_path, capsys):
    key = tmp_path / "key.pem"
    assert ota_release.main(["keygen", "--private-key", str(key)]) == 0
    assert key.stat().st_mode & 0o777 == 0o600
    assert ota_release.main(["keygen", "--private-key", str(key)]) == 2
    pub = ota_release.public_hex(ota_release.load_private_key(str(key)))
    out = tmp_path / "header.h"
    assert ota_release.main(["public-header", "--public-key", pub, "--out", str(out)]) == 0
    assert " 1u, 1," in out.read_text()
    assert ota_release.main(
        ["public-header", "--public-key", "not-hex", "--out", str(tmp_path / "bad.h")]
    ) == 2
