#!/usr/bin/env python3
"""Keep only the cloud-product import paths in a NUL-delimited `git ls-tree -r -z` stream."""
import sys

PREFIXES = (
    "cloud/",
    "src/cloudsense/",
    "src/cloudprobe/",
    "USB/未选模块/VW_CloudProbe/",
    "USB/未选模块/VW_CloudSense/",
    "USB/Data/",
    "USB/Meta/",
    "tools/cloudtouareg/",
    "tools/cloud-check/",
    "tools/shortcuts/",
    "docs/10-",
    "docs/11-",
    "docs/12-",
    "docs/13-",
    "docs/14-",
    "docs/15-",
    "docs/16-",
    "docs/17-",
    "docs/18-",
    "docs/19-",
    "docs/licenses/",
    "docs/reference/R1-",
    "docs/reference/R3-",
)
EXACT = {
    "USB/smartphone_env.awk",
    "tools/configurator/cloud.go",
    "tools/configurator/cloud_config_test.go",
    "tools/configurator/cloud_feature_test.go",
    "src/touareg_netd/ota_util.h",
    "src/touareg_netd/ota_plan.h",
    "src/touareg_netd/ota_pubkey.h",
    "src/touareg_netd/ed25519_verify.h",
    "tools/tests/test_ota.c",
    "tools/tests/test_ota_pair.c",
    "tools/tests/test_ota_pair.py",
    "tools/tests/test_snapshot_check.py",
    "tools/check_qnx_abi.py",
    "tools/check_qnx_sh.py",
    "tools/check_j9_jar.py",
    "docs/01-调试环境与工具.md",
    "LICENSE",
}


def keep(path: str) -> bool:
    return path in EXACT or path.startswith(PREFIXES)


def main() -> None:
    data = sys.stdin.buffer.read()
    out = bytearray()
    for entry in data.split(b"\0"):
        if not entry:
            continue
        _, path = entry.split(b"\t", 1)
        if keep(path.decode("utf-8", "surrogateescape")):
            out += entry + b"\0"
    sys.stdout.buffer.write(out)


if __name__ == "__main__":
    main()
