"""Assemble a per-vehicle USB ZIP from already signed official OTA artifacts.

This module intentionally does not compile or sign anything. The two build
artifacts are verified against the configured OTA Ed25519 trust roots, then
combined with the static installer base and a fresh, one-time enrollment code.
A long-lived device token is never written into the package.
"""

from __future__ import annotations

import hashlib
import io
import re
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

COMPONENTS = ("cloudtouareg-agent", "CloudTouaregSense.jar")
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_VERSION = re.compile(r"^\d+(\.\d+){1,3}$")
MAX_PACKAGE_BYTES = 6 * 1024 * 1024


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def parse_public_keys(value: str | list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    """Accept a comma-separated setting or a list of 32-byte hex public keys."""
    if value is None:
        return ()
    items = value if isinstance(value, (list, tuple)) else str(value).split(",")
    result = []
    for item in items:
        key = str(item).strip().lower()
        if not key:
            continue
        if not _HEX64.fullmatch(key):
            raise ValueError("each OTA public key must be 32-byte hex")
        result.append(key)
    return tuple(dict.fromkeys(result))


def verify_signed_package(
    data: bytes,
    component: str,
    version: str,
    public_keys,
    *,
    max_bytes: int = MAX_PACKAGE_BYTES,
) -> bytes:
    """Verify the signed manifest and return the raw component bytes.

    The signature covers the manifest; the manifest covers both the component
    and version.txt. Only the four canonical, regular tar members accepted by
    the updater are allowed. Any ambiguity is rejected rather than guessed.
    """
    if component not in COMPONENTS:
        raise ValueError("unsupported OTA component")
    if not _VERSION.fullmatch(version or ""):
        raise ValueError("invalid OTA version")
    keys = parse_public_keys(public_keys)
    if not keys:
        raise ValueError("no OTA public keys configured")
    if not data or len(data) > max_bytes:
        raise ValueError("OTA package size is outside the accepted range")

    entries: dict[str, bytes] = {}
    expected_members = {
        component,
        "version.txt",
        "manifest.sha256",
        "manifest.sha256.sig",
    }
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
            members = archive.getmembers()
            if len(members) != len(expected_members):
                raise ValueError("OTA package has unexpected members")
            for member in members:
                if (
                    not member.isfile()
                    or member.issym()
                    or member.islnk()
                    or member.name not in expected_members
                    or member.name in entries
                    or member.size < 0
                    or member.size > max_bytes
                ):
                    raise ValueError("OTA package has unsafe or duplicate members")
                source = archive.extractfile(member)
                if source is None:
                    raise ValueError("OTA package member cannot be read")
                entries[member.name] = source.read(max_bytes + 1)
                if len(entries[member.name]) != member.size:
                    raise ValueError("OTA package member is truncated")
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise ValueError("OTA package is not a valid tar archive") from exc

    if set(entries) != expected_members:
        raise ValueError("OTA package is missing required members")
    try:
        manifest = entries["manifest.sha256"]
        signature = bytes.fromhex(
            entries["manifest.sha256.sig"].decode("ascii").strip()
        )
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("OTA package manifest signature is malformed") from exc
    if len(signature) != 64:
        raise ValueError("OTA package manifest signature is malformed")
    verified = False
    for key in keys:
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
                signature, manifest
            )
            verified = True
            break
        except (InvalidSignature, ValueError):
            continue
    if not verified:
        raise ValueError("OTA package signature is not trusted")

    try:
        lines = manifest.decode("ascii").splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError("OTA manifest is malformed") from exc
    if len(lines) != 2:
        raise ValueError("OTA manifest is malformed")
    expected = {
        "version.txt": hashlib.sha256((version + "\n").encode("ascii")).hexdigest()
    }
    expected[component] = None
    seen = set()
    for line in lines:
        try:
            digest, name = line.split("  ", 1)
        except ValueError as exc:
            raise ValueError("OTA manifest is malformed") from exc
        if name not in expected or not _HEX64.fullmatch(digest):
            raise ValueError("OTA manifest names an unexpected member")
        if name in seen:
            raise ValueError("OTA manifest names a member more than once")
        seen.add(name)
        if digest.lower() != hashlib.sha256(entries[name]).hexdigest():
            raise ValueError("OTA package content does not match its manifest")
    if seen != {"version.txt", component}:
        raise ValueError("OTA manifest does not cover the component and version")
    if entries["version.txt"] != (version + "\n").encode("ascii"):
        raise ValueError("OTA package version does not match the release")
    return entries[component]


def _installer_module():
    """Load the existing standalone installer without duplicating its logic."""
    installer_dir = repo_root() / "edge" / "installer"
    if not (installer_dir / "build_usb.py").is_file():
        raise ValueError("installer assets are not installed on this server")
    if str(installer_dir) not in sys.path:
        sys.path.insert(0, str(installer_dir))
    import build_usb  # type: ignore  # local standalone script, not a package

    return build_usb


def _read_ca(configured_path: str | Path | None, fallback: Path) -> bytes:
    path = Path(configured_path).expanduser() if configured_path else fallback
    if not path.is_file():
        raise ValueError("configured installation CA bundle is missing")
    data = path.read_bytes()
    if not data or len(data) > 1024 * 1024:
        raise ValueError("installation CA bundle is empty or too large")
    if b"-----BEGIN CERTIFICATE-----" not in data:
        raise ValueError("installation CA bundle is not PEM")
    return data


def build_install_zip(
    *,
    origin: str,
    claim_code: str,
    device_name: str,
    agent_package: bytes,
    agent_version: str,
    collector_package: bytes,
    collector_version: str,
    public_keys,
    ca_file: str | Path | None = None,
) -> bytes:
    """Return a USB-root ZIP containing the verified release and fresh config."""
    agent = verify_signed_package(
        agent_package, "cloudtouareg-agent", agent_version, public_keys
    )
    collector = verify_signed_package(
        collector_package, "CloudTouaregSense.jar", collector_version, public_keys
    )
    build_usb = _installer_module()
    ca = _read_ca(
        ca_file,
        repo_root() / "edge" / "packages" / "VW_CT" / "Update" / "ca-bundle.pem",
    )
    with tempfile.TemporaryDirectory(prefix="cloudtouareg-package-") as work:
        out = Path(work) / "usb"
        build_usb.build_usb(
            out,
            origin,
            interval=5,
            claim_code=claim_code,
            device_name=device_name,
        )
        update_agent = out / "Mods" / "VW_CT" / "Update"
        update_collector = out / "Mods" / "VW_CTS" / "Update"
        (update_agent / "cloudtouareg-agent").write_bytes(agent)
        (update_agent / "ca-bundle.pem").write_bytes(ca)
        (update_agent / "agent.version").write_text(
            agent_version + "\n", encoding="ascii"
        )
        (update_collector / "CloudTouaregSense.jar").write_bytes(collector)
        (update_collector / "collector.version").write_text(
            collector_version + "\n", encoding="ascii"
        )
        (out / "README.txt").write_text(
            "云·途锐安装盘\n\n"
            "1. 解压本压缩包，把 Data、Meta、Mods 等目录放到 U 盘根目录。\n"
            "2. 按车辆安装说明在车机上安装。\n"
            "3. 首次联网必须使用安装包内的一次性安装码；无需输入域名、令牌或版本号。\n"
            "4. 后续在车主 PWA 的设置中检测并安装更新。\n\n"
            "安装码只能使用一次且有有效期。请勿公开 agent.conf 或把安装包转发给他人。\n",
            encoding="utf-8",
        )
        target = Path(work) / "package.zip"
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(out.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(out).as_posix())
        return target.read_bytes()


def package_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
