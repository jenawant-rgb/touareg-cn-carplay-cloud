from pathlib import Path
import os
import sys

import pytest

EDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDGE))
import build_usb  # noqa: E402

TOKEN = "b" * 64


def test_build_usb_contains_only_new_product_modules(tmp_path):
    out = build_usb.build_usb(str(tmp_path / "usb"), "https://garage.example.com", TOKEN)
    assert (out / "Data").is_dir()
    assert (out / "Meta").is_dir()
    assert (out / "Mods" / "VW_CT" / "Update" / "cloudtouareg-agent").is_file()
    assert (out / "Mods" / "VW_CTS" / "Update" / "CloudTouaregSense.jar").is_file()
    assert not (out / "Mods" / "VW_CloudProbe").exists()
    assert not (out / "Mods" / "VW_CloudSense").exists()
    config = out / "Mods" / "VW_CT" / "Update" / "agent.conf"
    assert "cloud_host=garage.example.com" in config.read_text()
    assert "local_snapshot_file=/tmp/cloudtouareg_snapshot.json" in config.read_text()
    assert "tls_ca_file=/mnt/app/eso/bin/apps/cloudtouareg/ca-bundle.pem" in config.read_text()
    assert (out / "Mods" / "VW_CT" / "Update" / "ca-bundle.pem").is_file()
    assert (out / "Mods" / "VW_CT" / "Update" / "agent.version").is_file()
    assert (out / "Mods" / "VW_CTS" / "Update" / "collector.version").is_file()
    assert "VoiceClimate" not in config.read_text()
    assert os.stat(config).st_mode & 0o777 == 0o600
    assert (out / "Licenses" / "LICENSE").is_file()
    assert (out / "Licenses" / "docs-licenses" / "THIRD_PARTY_NOTICES.md").is_file()


def test_build_usb_refuses_non_empty_output(tmp_path):
    out = tmp_path / "usb"
    out.mkdir()
    (out / "existing").write_text("x")
    with pytest.raises(ValueError):
        build_usb.build_usb(str(out), "https://garage.example.com", TOKEN)


def test_build_usb_can_bootstrap_with_claim_code(tmp_path):
    code = "e" * 32
    out = build_usb.build_usb(
        str(tmp_path / "usb"), "https://garage.example.com",
        claim_code=code, device_name="USB car",
    )
    config = (out / "Mods" / "VW_CT" / "Update" / "agent.conf").read_text()
    assert f"claim_code={code}" in config
    assert "token=" not in config
    assert "device_name=USB car" in config


def test_build_usb_validates_url_before_writing(tmp_path):
    with pytest.raises(ValueError):
        build_usb.build_usb(str(tmp_path / "usb"), "http://garage.example.com", TOKEN)
    assert not (tmp_path / "usb").exists()
