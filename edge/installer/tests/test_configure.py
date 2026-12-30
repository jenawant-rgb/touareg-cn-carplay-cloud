import os
from pathlib import Path
import subprocess
import sys

import pytest

EDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDGE))
import cloudagent_configure as conf  # noqa: E402

TOKEN = "a" * 64


@pytest.mark.parametrize(
    "value, expected",
    [
        ("https://garage.example.com", ("garage.example.com", 443)),
        ("garage.example.com", ("garage.example.com", 443)),
        ("https://garage.example.com:8443/", ("garage.example.com", 8443)),
        ("https://203.0.113.10", ("203.0.113.10", 443)),
    ],
)
def test_normalize_origin(value, expected):
    assert conf.normalize_origin(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "http://garage.example.com",
        "https://user:pass@garage.example.com",
        "https://garage.example.com/path",
        "https://garage.example.com?x=1",
        "https://garage.example.com#x",
        "https://garage.example.com:bad",
        "https://[2001:db8::1]",
        "garage example.com",
    ],
)
def test_normalize_origin_rejects_bad_inputs(value):
    with pytest.raises(ValueError):
        conf.normalize_origin(value)


def test_render_has_only_new_agent_fields():
    body = conf.render_config("https://garage.example.com", TOKEN)
    assert "cloud_host=garage.example.com" in body
    assert "cloud_port=443" in body
    assert "use_tls=1" in body
    assert "tls_ca_file=/mnt/app/eso/bin/apps/cloudtouareg/ca-bundle.pem" in body
    assert "token_file=/mnt/app/eso/bin/apps/cloudtouareg/device.token" in body
    assert "agent_version_file=/mnt/app/eso/bin/apps/cloudtouareg/agent.version" in body
    assert "collector_version_file=/mnt/app/eso/hmi/lsd/jars/CloudTouaregSense.version" in body
    assert "local_snapshot_file=/tmp/cloudtouareg_snapshot.json" in body
    assert "bind_interface=ecm1" in body
    for old in ("cloudsense", "local_host", "local_port", "mytouareg", "probe.conf"):
        assert old not in body
    assert body.count(TOKEN) == 1


def test_render_claim_bootstrap_has_no_static_token():
    code = "c" * 32
    body = conf.render_config(
        "https://garage.example.com", claim_code=code,
        device_name="Test car",
    )
    assert f"claim_code={code}" in body
    assert "token=" not in body
    assert "device_name=Test car" in body
    with pytest.raises(ValueError):
        conf.render_config(
            "https://garage.example.com", token=TOKEN, claim_code=code
        )


def test_claim_code_name_and_ca_validation():
    with pytest.raises(ValueError):
        conf.validate_claim_code("short")
    with pytest.raises(ValueError):
        conf.validate_device_name("bad\nname")
    with pytest.raises(ValueError):
        conf.validate_config_path("relative.pem")
    with pytest.raises(ValueError):
        conf.validate_config_path("/tmp/bad path.pem")


def test_token_and_interval_validation():
    with pytest.raises(ValueError):
        conf.validate_device_token("short")
    with pytest.raises(ValueError):
        conf.validate_device_token("a" * 31 + " ")
    with pytest.raises(ValueError):
        conf.validate_interval(4)
    with pytest.raises(ValueError):
        conf.validate_interval("nope")
    assert conf.validate_interval("5") == 5


def test_write_config_only_touches_agent_conf(tmp_path):
    module = tmp_path / "VW_CT"
    (module / "Update").mkdir(parents=True)
    (module / "Update" / "keep.bin").write_bytes(b"keep")
    target = conf.write_config(str(module), "https://garage.example.com", TOKEN)
    assert target == module / "Update" / "agent.conf"
    assert target.read_text(encoding="utf-8").endswith("\n")
    assert (module / "Update" / "keep.bin").read_bytes() == b"keep"
    assert os.stat(target).st_mode & 0o777 == 0o600


def test_write_config_requires_agent_update_dir(tmp_path):
    with pytest.raises(ValueError):
        conf.write_config(str(tmp_path), "https://garage.example.com", TOKEN)


def test_cli_does_not_print_token(tmp_path):
    module = tmp_path / "VW_CT"
    (module / "Update").mkdir(parents=True)
    result = subprocess.run(
        [sys.executable, str(EDGE / "cloudagent_configure.py"),
         "--module-dir", str(module), "--url", "https://garage.example.com",
         "--device-token", TOKEN],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )
    assert result.returncode == 0, result.stdout
    assert TOKEN not in result.stdout
    assert (module / "Update" / "agent.conf").is_file()


def test_cli_claim_code_is_not_printed(tmp_path):
    module = tmp_path / "VW_CT"
    (module / "Update").mkdir(parents=True)
    code = "d" * 32
    result = subprocess.run(
        [sys.executable, str(EDGE / "cloudagent_configure.py"),
         "--module-dir", str(module), "--url", "https://garage.example.com",
         "--claim-code", code],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )
    assert result.returncode == 0, result.stdout
    assert code not in result.stdout
    assert f"claim_code={code}" in (module / "Update" / "agent.conf").read_text()
