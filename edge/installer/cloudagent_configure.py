#!/usr/bin/env python3
"""Write the CloudTouareg agent configuration for an installed module.

This is the standalone provisioning tool for the independent product. It does
not use the old configurator, the old HUD options, or any old cloud domain.
"""

import argparse
import ipaddress
from pathlib import Path
import sys
import urllib.parse

DEFAULT_INTERVAL = 5
DEFAULT_RUN_UID = 1065
DEFAULT_BIND_INTERFACE = "ecm1"
SNAPSHOT_PATH = "/tmp/cloudtouareg_snapshot.json"
TOKEN_FILE = "/mnt/app/eso/bin/apps/cloudtouareg/device.token"
CA_FILE = "/mnt/app/eso/bin/apps/cloudtouareg/ca-bundle.pem"
AGENT_VERSION_FILE = "/mnt/app/eso/bin/apps/cloudtouareg/agent.version"
COLLECTOR_VERSION_FILE = "/mnt/app/eso/hmi/lsd/jars/CloudTouaregSense.version"
DEFAULT_DEVICE_NAME = "CloudTouareg car agent"


def is_ipv4(value):
    try:
        return isinstance(ipaddress.ip_address(value), ipaddress.IPv4Address)
    except ValueError:
        return False


def normalize_origin(raw):
    """Return (host, port); only an HTTPS origin without path/query/userinfo."""
    value = (raw or "").strip()
    if not value:
        raise ValueError("cloud URL is required")
    if any(ch.isspace() for ch in value):
        raise ValueError("cloud URL must not contain whitespace")
    if "://" not in value:
        value = "https://" + value
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme.lower() != "https":
        raise ValueError("cloud URL must use https://")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("cloud URL must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("cloud URL must not contain a query or fragment")
    if parsed.path not in ("", "/"):
        raise ValueError("cloud URL must be an origin without a path")
    host = parsed.hostname
    if not host or len(host) > 120:
        raise ValueError("cloud URL hostname is invalid")
    # The QNX agent resolves IPv4 addresses only.
    if ":" in host:
        raise ValueError("cloud URL must be an IPv4 address or hostname")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("cloud URL port must be 1-65535") from exc
    if port is None:
        port = 443
    if not 1 <= port <= 65535:
        raise ValueError("cloud URL port must be 1-65535")
    return host.lower(), port


def validate_device_token(raw):
    token = (raw or "").strip()
    if not 32 <= len(token) <= 256:
        raise ValueError("device token must be 32-256 characters")
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in token):
        raise ValueError("device token must contain only visible ASCII characters")
    return token


def validate_claim_code(raw):
    code = (raw or "").strip()
    if not 16 <= len(code) <= 256:
        raise ValueError("claim code must be 16-256 characters")
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in code):
        raise ValueError("claim code must contain only visible ASCII characters")
    return code


def validate_device_name(raw):
    name = (raw or "").strip()
    if not 1 <= len(name) <= 120:
        raise ValueError("device name must be 1-120 characters")
    if any(ord(ch) < 32 or ch in "\r\n" for ch in name):
        raise ValueError("device name must not contain control characters")
    return name


def validate_config_path(raw):
    value = (raw or "").strip()
    if not value.startswith("/") or len(value) > 200:
        raise ValueError("configuration file path must be absolute and short")
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in value):
        raise ValueError("configuration file path must be visible ASCII")
    return value


def validate_interval(raw):
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("interval must be an integer between 5 and 3600") from exc
    if not 5 <= value <= 3600:
        raise ValueError("interval must be an integer between 5 and 3600")
    return value


def render_config(url, token=None, interval=DEFAULT_INTERVAL,
                  run_uid=DEFAULT_RUN_UID, bind_interface=DEFAULT_BIND_INTERFACE,
                  connect_host="", claim_code=None, device_name=DEFAULT_DEVICE_NAME,
                  ca_file=CA_FILE):
    host, port = normalize_origin(url)
    if bool(token) == bool(claim_code):
        raise ValueError("provide exactly one of device token or claim code")
    if token:
        token = validate_device_token(token)
    else:
        claim_code = validate_claim_code(claim_code)
    device_name = validate_device_name(device_name)
    ca_file = validate_config_path(ca_file)
    interval = validate_interval(interval)
    if connect_host and not is_ipv4(connect_host):
        raise ValueError("connect host must be an IPv4 address")
    lines = [
        "# CloudTouareg agent endpoint configuration (generated; keep mode 600).",
        "# Contains a one-time claim code or device token: keep it private.",
        f"cloud_host={host}",
        f"cloud_port={port}",
        "use_tls=1",
        f"tls_ca_file={ca_file}",
        f"run_uid={run_uid}",
        (f"token={token}" if token else f"claim_code={claim_code}"),
        f"token_file={TOKEN_FILE}",
        f"device_name={device_name}",
        f"agent_version_file={AGENT_VERSION_FILE}",
        f"collector_version_file={COLLECTOR_VERSION_FILE}",
        f"interval={interval}",
        f"local_snapshot_file={SNAPSHOT_PATH}",
        f"bind_interface={bind_interface}",
    ]
    if connect_host:
        lines.append(f"cloud_connect_host={connect_host}")
    return "\n".join(lines) + "\n"


def write_config(module_dir, url, token=None, interval=DEFAULT_INTERVAL,
                 run_uid=DEFAULT_RUN_UID, bind_interface=DEFAULT_BIND_INTERFACE,
                 connect_host="", claim_code=None, device_name=DEFAULT_DEVICE_NAME,
                 ca_file=CA_FILE):
    module = Path(module_dir).resolve()
    update = module / "Update"
    if not update.is_dir():
        raise ValueError(f"agent module Update directory not found: {update}")
    body = render_config(
        url, token, interval, run_uid, bind_interface, connect_host,
        claim_code=claim_code, device_name=device_name, ca_file=ca_file,
    )
    target = update / "agent.conf"
    target.write_text(body, encoding="utf-8")
    target.chmod(0o600)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module-dir", required=True,
                        help="VW_CT module directory containing Update/")
    parser.add_argument("--url", required=True, help="HTTPS cloud origin")
    auth = parser.add_mutually_exclusive_group(required=True)
    auth.add_argument("--device-token",
                      help="existing per-device upload token (not printed)")
    auth.add_argument("--claim-code",
                      help="one-time enrollment code exchanged by the agent (not printed)")
    parser.add_argument("--device-name", default=DEFAULT_DEVICE_NAME)
    parser.add_argument("--ca-file", default=CA_FILE)
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL)
    parser.add_argument("--connect-host", default="",
                        help="optional IPv4 address to pin the TCP connect")
    args = parser.parse_args(argv)
    try:
        target = write_config(
            args.module_dir, args.url, args.device_token,
            args.interval, connect_host=args.connect_host,
            claim_code=args.claim_code, device_name=args.device_name,
            ca_file=args.ca_file,
        )
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"agent configuration written: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
