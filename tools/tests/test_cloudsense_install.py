"""Registry-isolation tests for the CloudTouaregSense OSGi installer."""

from pathlib import Path
import os
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
UPDATE = ROOT / "edge" / "packages" / "VW_CTS" / "Update"
INSTALL = UPDATE / "install.sh"
UNINSTALL = UPDATE / "uninstall.sh"
JAR = "CloudTouaregSense.jar"
NAME = "CloudTouaregSense"
ACT = "cloudtouareg.sense.Activator"

BASE = """\
Bundle.Startup.Lateload = 61,62,95,97,98,99,100,101
Bundle.Name.97 = VWClusterNav
Bundle.Activator.97 = vwcn.Activator
Bundle.Name.98 = VWPopupFilter
Bundle.Activator.98 = vwpopup.Activator
Bundle.Name.99 = VWVoiceClimate
Bundle.Activator.99 = vwvc.Activator
Bundle.Name.100 = VWCloudSense
Bundle.Activator.100 = vwcs.Activator
Bundle.Name.101 = ESOOnlineJXELoader
Bundle.Activator.101 = eom.OriginalLoader
"""


def run(script, tmp_path):
    env = dict(os.environ)
    env.update({
        "CT_BUNDLE_REG": str(tmp_path / "bundles.properties"),
        "CT_JAR_DIR": str(tmp_path / "jars"),
        "MOD_PATH": str(UPDATE),
        "RELEASE_VERSION": "test",
    })
    return subprocess.run(
        ["/bin/ksh", str(script)], env=env, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )


def setup(tmp_path, text=BASE):
    reg = tmp_path / "bundles.properties"
    reg.write_text(text, encoding="utf-8")
    return reg


def own_slots(text):
    return sorted(
        int(line.split("=", 1)[0].split(".")[-1].strip())
        for line in text.splitlines()
        if line.startswith("Bundle.Name.") and line.split("=", 1)[1].strip() == NAME
    )


def test_install_reuses_free_slot_and_preserves_foreign_entries(tmp_path):
    reg = setup(tmp_path)
    first = run(INSTALL, tmp_path)
    assert first.returncode == 0, first.stdout
    text = reg.read_text(encoding="utf-8")
    assert own_slots(text) == [102]
    assert f"Bundle.Activator.102 = {ACT}" in text
    # Existing HUD, popup, Siri and old cloud entries are byte-for-byte intact.
    for line in BASE.splitlines()[1:]:
        assert line in text
    lateload = next(line for line in text.splitlines() if line.startswith("Bundle.Startup.Lateload"))
    assert "102" in lateload.split("=", 1)[1].split(",")
    assert (tmp_path / "jars" / JAR).is_file()
    assert (tmp_path / "jars" / "CloudTouaregSense.version").read_text().strip() == "0.1.0"


def test_second_install_reuses_own_slot_and_is_idempotent(tmp_path):
    reg = setup(tmp_path)
    assert run(INSTALL, tmp_path).returncode == 0
    once = reg.read_text(encoding="utf-8")
    second = run(INSTALL, tmp_path)
    assert second.returncode == 0, second.stdout
    assert reg.read_text(encoding="utf-8") == once
    assert own_slots(once) == [102]


def test_uninstall_removes_only_own_entries(tmp_path):
    reg = setup(tmp_path)
    assert run(INSTALL, tmp_path).returncode == 0
    removed = run(UNINSTALL, tmp_path)
    assert removed.returncode == 0, removed.stdout
    text = reg.read_text(encoding="utf-8")
    assert NAME not in text
    assert ACT not in text
    assert "102" not in next(
        line for line in text.splitlines() if line.startswith("Bundle.Startup.Lateload")
    ).split("=", 1)[1].split(",")
    for line in BASE.splitlines()[1:]:
        assert line in text
    assert not (tmp_path / "jars" / JAR).exists()
    assert not (tmp_path / "jars" / "CloudTouaregSense.version").exists()


def test_preexisting_owned_slot_is_reused(tmp_path):
    text = BASE + f"\nBundle.Name.110 = {NAME}\nBundle.Activator.110 = {ACT}\n"
    reg = setup(tmp_path, text)
    result = run(INSTALL, tmp_path)
    assert result.returncode == 0, result.stdout
    data = reg.read_text(encoding="utf-8")
    assert own_slots(data) == [110]
    assert "Bundle.Name.102" not in data
    assert "102" not in next(
        line for line in data.splitlines() if line.startswith("Bundle.Startup.Lateload")
    ).split("=", 1)[1].split(",")


def test_slot_exhaustion_fails_without_touching_registry(tmp_path):
    slots = list(range(102, 120))
    text = BASE + "".join(
        f"Bundle.Name.{slot} = Foreign{slot}\nBundle.Activator.{slot} = foreign.{slot}\n"
        for slot in slots
    )
    reg = setup(tmp_path, text)
    result = run(INSTALL, tmp_path)
    assert result.returncode != 0
    assert "no free OSGi slot" in result.stdout
    assert reg.read_text(encoding="utf-8") == text


def test_name_with_foreign_activator_is_refused(tmp_path):
    text = BASE + f"\nBundle.Name.110 = {NAME}\nBundle.Activator.110 = other.Activator\n"
    reg = setup(tmp_path, text)
    result = run(INSTALL, tmp_path)
    assert result.returncode != 0
    assert "activator" in result.stdout
    assert reg.read_text(encoding="utf-8") == text


def test_uninstall_does_not_remove_legacy_cloudsense(tmp_path):
    reg = setup(tmp_path)
    assert run(INSTALL, tmp_path).returncode == 0
    assert run(UNINSTALL, tmp_path).returncode == 0
    text = reg.read_text(encoding="utf-8")
    assert "Bundle.Name.100 = VWCloudSense" in text
    assert "Bundle.Activator.100 = vwcs.Activator" in text
    assert "Bundle.Name.99 = VWVoiceClimate" in text
