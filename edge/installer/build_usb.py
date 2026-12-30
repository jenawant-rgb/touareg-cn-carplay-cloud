#!/usr/bin/env python3
"""Build an independent 云·途锐 USB install tree (no old configurator/HUD)."""

import argparse
from pathlib import Path
import shutil
import sys

from cloudagent_configure import CA_FILE, DEFAULT_DEVICE_NAME, render_config, write_config

ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ROOT / "edge" / "packages"


def build_usb(out_dir, url, device_token=None, interval=5, connect_host="",
              claim_code=None, device_name=DEFAULT_DEVICE_NAME, ca_file=CA_FILE):
    out = Path(out_dir).resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError(f"output directory is not empty: {out}")
    # Validate URL/token/interval before creating the output or copying files.
    render_config(
        url, device_token, interval, connect_host=connect_host,
        claim_code=claim_code, device_name=device_name, ca_file=ca_file,
    )
    out.mkdir(parents=True, exist_ok=True)

    base = PACKAGES / "base"
    for name in ("Data", "Meta", "Logs", "Mods"):
        source = base / name
        if not source.is_dir():
            raise ValueError(f"missing base directory: {source}")
        shutil.copytree(source, out / name, dirs_exist_ok=True)
    awk = base / "smartphone_env.awk"
    if not awk.is_file():
        raise ValueError(f"missing base file: {awk}")
    shutil.copy2(awk, out / "smartphone_env.awk")

    for module in ("VW_CT", "VW_CTS"):
        source = PACKAGES / module
        if not source.is_dir():
            raise ValueError(f"missing package: {source}")
        shutil.copytree(
            source, out / "Mods" / module,
            ignore=shutil.ignore_patterns("README.md", "__pycache__", "*.pyc"),
        )

    agent = out / "Mods" / "VW_CT" / "Update" / "cloudtouareg-agent"
    jar = out / "Mods" / "VW_CTS" / "Update" / "CloudTouaregSense.jar"
    if not agent.is_file() or not jar.is_file():
        raise ValueError("agent binary or collector JAR missing from product packages")
    write_config(
        out / "Mods" / "VW_CT", url, device_token, interval,
        connect_host=connect_host, claim_code=claim_code,
        device_name=device_name, ca_file=ca_file,
    )

    licenses = out / "Licenses"
    licenses.mkdir(exist_ok=True)
    shutil.copy2(ROOT / "LICENSE", licenses / "LICENSE")
    shutil.copytree(ROOT / "docs" / "licenses", licenses / "docs-licenses", dirs_exist_ok=True)

    (out / "README.txt").write_text(
        "云·途锐独立安装盘（仅供支持车型）\n"
        "本盘只包含云·途锐自己的采集器、上传代理、安装底座和云配置，不含 HUD/仪表/Siri。\n"
        "安装前请核对 Data/Meta/Mods 位于盘根目录，并先备份车机。\n"
        "agent.conf 含设备上传凭证：不要公开或把整盘发给别人。\n",
        encoding="utf-8",
    )
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, help="new/empty output directory")
    parser.add_argument("--url", required=True, help="HTTPS cloud origin")
    auth = parser.add_mutually_exclusive_group(required=True)
    auth.add_argument("--device-token")
    auth.add_argument("--claim-code")
    parser.add_argument("--device-name", default=DEFAULT_DEVICE_NAME)
    parser.add_argument("--ca-file", default=CA_FILE)
    parser.add_argument("--interval", type=int, default=5)
    parser.add_argument("--connect-host", default="")
    args = parser.parse_args(argv)
    try:
        out = build_usb(
            args.out, args.url, args.device_token, args.interval,
            args.connect_host, claim_code=args.claim_code,
            device_name=args.device_name, ca_file=args.ca_file,
        )
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"USB tree written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
