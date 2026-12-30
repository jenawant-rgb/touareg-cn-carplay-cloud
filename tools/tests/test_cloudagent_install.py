"""Filesystem-isolation tests for the CloudTouareg agent package scripts."""

from pathlib import Path
import shutil
import os
import subprocess

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "edge" / "packages" / "VW_CT"
INSTALL = PACKAGE / "Update" / "install.sh"
UNINSTALL = PACKAGE / "Update" / "uninstall.sh"


def prepare(tmp_path):
    app = tmp_path / "app"
    (app / "eso" / "bin").mkdir(parents=True, exist_ok=True)
    (app / "eso" / "bin" / "apps").mkdir(parents=True, exist_ok=True)
    ota = tmp_path / "ota"
    (ota / "modkit" / "Mods").mkdir(parents=True, exist_ok=True)
    # A pre-existing unrelated module and a legacy cloud module must survive.
    (ota / "modkit" / "Mods" / "VW_HUD_2_ClusterNav" / "Persist").mkdir(parents=True, exist_ok=True)
    (ota / "modkit" / "Mods" / "VW_HUD_2_ClusterNav" / "Persist" / "install.sh").write_text("hud")
    (ota / "modkit" / "Mods" / "VW_CloudProbe" / "Persist").mkdir(parents=True, exist_ok=True)
    (ota / "modkit" / "Mods" / "VW_CloudProbe" / "Persist" / "install.sh").write_text("old")
    module = tmp_path / "module"
    shutil.copytree(PACKAGE, module)
    (module / "Update" / "agent.conf").write_text(
        "token=" + "a" * 64 + "\ncloud_host=cloud.example.com\n"
    )
    env = dict(os.environ)
    env.update({
        "CT_APP_ROOT": str(app),
        "CT_OTA_ROOT": str(ota),
        "MOD_PATH": str(module / "Update"),
        "RELEASE_VERSION": "test",
    })
    return env, app, ota


def invoke(script, env):
    return subprocess.run(
        ["/bin/ksh", str(script)], env=env, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )


def run(script, tmp_path):
    env, app, ota = prepare(tmp_path)
    return invoke(script, env), app, ota


def test_install_writes_only_own_files_and_keeps_foreign_modules(tmp_path):
    result, app, ota = run(INSTALL, tmp_path)
    assert result.returncode == 0, result.stdout
    target = app / "eso" / "bin" / "apps" / "cloudtouareg"
    assert (target / "cloudtouareg-agent").read_bytes() == (PACKAGE / "Update" / "cloudtouareg-agent").read_bytes()
    assert "token=" + "a" * 64 in (target / "agent.conf").read_text()
    assert (target / "ca-bundle.pem").read_bytes() == (
        PACKAGE / "Update" / "ca-bundle.pem"
    ).read_bytes()
    assert (target / "agent.version").read_text().strip() == "0.1.0"
    assert oct((target / "agent.conf").stat().st_mode & 0o777) == "0o600"
    assert oct((target / "ca-bundle.pem").stat().st_mode & 0o777) == "0o644"
    assert oct((target / "cloudtouareg-agent").stat().st_mode & 0o777) == "0o755"
    assert (ota / "modkit" / "Mods" / "VW_CT" / "Persist" / "install.sh").is_file()
    assert (ota / "modkit" / "Mods" / "VW_HUD_2_ClusterNav" / "Persist" / "install.sh").read_text() == "hud"
    assert (ota / "modkit" / "Mods" / "VW_CloudProbe" / "Persist" / "install.sh").read_text() == "old"


def test_uninstall_removes_only_own_files(tmp_path):
    env, app, ota = prepare(tmp_path)
    assert invoke(INSTALL, env).returncode == 0
    result = invoke(UNINSTALL, env)
    assert result.returncode == 0, result.stdout
    assert not (app / "eso" / "bin" / "apps" / "cloudtouareg").exists()
    assert not (ota / "modkit" / "Mods" / "VW_CT").exists()
    assert (ota / "modkit" / "Mods" / "VW_HUD_2_ClusterNav" / "Persist" / "install.sh").read_text() == "hud"
    assert (ota / "modkit" / "Mods" / "VW_CloudProbe" / "Persist" / "install.sh").read_text() == "old"


def test_missing_agent_files_fails_before_writing(tmp_path):
    app = tmp_path / "app"
    (app / "eso" / "bin" / "apps").mkdir(parents=True, exist_ok=True)
    ota = tmp_path / "ota"
    (ota / "modkit" / "Mods").mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, CT_APP_ROOT=str(app), CT_OTA_ROOT=str(ota),
               MOD_PATH=str(tmp_path / "missing"), RELEASE_VERSION="test")
    result = subprocess.run(["/bin/ksh", str(INSTALL)], env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert result.returncode != 0
    assert "missing" in result.stdout
    assert not (app / "eso" / "bin" / "apps" / "cloudtouareg").exists()
