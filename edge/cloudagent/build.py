#!/usr/bin/env python3
"""Build the CloudTouareg agent QNX ARMv7 executable in the local SDK image."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "edge/packages/VW_CT/Update/cloudtouareg-agent"
CA_BUNDLE = ROOT / "edge/cloudagent/ca-bundle.pem"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ota-pubkey-header",
        default=os.environ.get("OTA_PUBKEY_HEADER", ""),
        help="generated product public-key header (private key stays outside the repo)",
    )
    parser.add_argument(
        "--require-ota-key",
        action="store_true",
        default=os.environ.get("OTA_REQUIRE_KEY") == "1",
        help="refuse a release build when no product public-key header is supplied",
    )
    args = parser.parse_args(argv)
    if args.require_ota_key and not args.ota_pubkey_header:
        raise SystemExit("ERROR: --require-ota-key needs --ota-pubkey-header")
    qnx = Path(
        os.environ.get(
            "QNX_TARGET", "/private/tmp/touareg-qnx65/sdp/target/qnx6"
        )
    ).resolve(strict=True)
    image = os.environ.get("QNX_BUILD_IMAGE", "touareg-qnx-build:local")
    version = (
        ROOT / "edge/packages/VW_CT/Update/agent.version"
    ).read_text(encoding="utf-8").strip()
    if not version or any(ch not in "0123456789." for ch in version):
        raise SystemExit(f"invalid agent.version: {version!r}")
    TARGET.parent.mkdir(parents=True, exist_ok=True)

    mounts = [
        "-v", f"{ROOT / 'edge/cloudagent'}:/src:ro",
        "-v", f"{ROOT / 'edge/updater'}:/updater:ro",
        "-v", f"{qnx}:/qnx:ro",
        "-v", f"{TARGET.parent}:/out",
    ]
    key_flags = ""
    key_path = None
    if args.ota_pubkey_header:
        key_path = Path(args.ota_pubkey_header).expanduser().resolve(strict=True)
        if not key_path.is_file() or not key_path.name.replace("_", "").replace("-", "").replace(".", "").isalnum():
            raise SystemExit("invalid OTA public-key header filename")
        mounts += ["-v", f"{key_path.parent}:/keys:ro"]
        key_flags = (
            " -I/keys -Wno-unused-function "
            f'-DCLOUDTOUAREG_OTA_PUBKEY_HEADER=\\"{key_path.name}\\"'
        )

    script = """
set -eu
L=/qnx/armle-v7/lib
CF="--target=armv7a-none-eabi -mfloat-abi=softfp -mfpu=neon -mthumb -fPIC -O2 \
  -D__QNX__ -D__QNXNTO__ -D__ARM__ -D__LITTLEENDIAN__ -nostdinc \
  -isystem $(clang -print-resource-dir)/include -isystem /qnx/usr/include \
  -fno-stack-protector"

M=/src/third_party/mbedtls
mkdir -p /tmp/mb
for f in $M/library/*.c; do
  clang $CF -w -I$M/include -I$M/library -c "$f" -o "/tmp/mb/$(basename "$f" .c).o"
done

clang $CF -Wall -Wextra -Werror -DCLOUDPROBE_TLS \
  -DCLOUDPROBE_AGENT_VERSION=\\"__AGENT_VERSION__\\" __KEY_FLAGS__ \
  -I$M/include -I$M/library -I/updater \
  -c /src/agent.c -o /tmp/agent.o
arm-linux-gnueabi-ld --hash-style=both -o /out/cloudtouareg-agent \
  --dynamic-linker=/usr/lib/ldqnx.so.2 $L/crt1.o $L/crti.o $L/crtbegin.o \
  -L$L /tmp/agent.o /tmp/mb/*.o -lsocket -lc $L/crtend.o $L/crtn.o
arm-linux-gnueabi-strip /out/cloudtouareg-agent
"""
    script = script.replace("__AGENT_VERSION__", version).replace(
        "__KEY_FLAGS__", key_flags
    )
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network=none",
            *mounts,
            image,
            "sh",
            "-ec",
            script,
        ],
        check=True,
    )
    subprocess.run(
        [sys.executable, str(ROOT / "tools/check_qnx_abi.py"), str(TARGET)],
        cwd=ROOT,
        check=True,
    )
    shutil.copy2(CA_BUNDLE, TARGET.parent / "ca-bundle.pem")
    if key_path:
        digest = hashlib.sha256(key_path.read_bytes()).hexdigest()
        print(f"OTA public-key header: {key_path.name} sha256={digest}")
    else:
        print("WARNING: OTA public-key header not supplied; updater ships inert")
    print(TARGET)


if __name__ == "__main__":
    main()
