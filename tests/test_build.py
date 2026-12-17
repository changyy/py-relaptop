import json
import re
import shutil
from pathlib import Path

import pytest

from relaptop import build as B
from relaptop.config import Workdir
from test_config import make_config

yaml = pytest.importorskip("yaml")
jsonschema = pytest.importorskip("jsonschema")
SCHEMA = json.loads((Path(__file__).parent / "data" / "autoinstall-schema.json").read_text())


def filled(text: str) -> dict:
    """As early.sh leaves it: SIZE_P1..4 replaced by byte counts."""
    return yaml.safe_load(re.sub(r"SIZE_P\d", "1048576", text))


def test_autoinstall_is_valid_yaml_and_matches_schema():
    cfg = make_config(ubuntu__timezone="Asia/Taipei")
    text = B.autoinstall_yaml(cfg, "$6$salt$hash", "ssh-ed25519 AAAA relaptop@x")
    yaml.safe_load(text)                      # the unfilled file must parse too
    doc = filled(text)["autoinstall"]
    jsonschema.validate(doc, SCHEMA)
    assert doc["identity"] == {"hostname": "relaptop-ubuntu", "username": "alice", "realname": "alice",
                               "password": "$6$salt$hash"}
    assert doc["ssh"]["authorized-keys"] == ["ssh-ed25519 AAAA relaptop@x"]
    assert doc["timezone"] == "Asia/Taipei"
    parts = {c["id"]: c for c in doc["storage"]["config"]}
    assert all(parts[p]["preserve"] for p in ("d0", "p1", "p2", "p3", "f1"))
    assert "preserve" not in parts["p4"]


def test_sizes_are_placeholders_early_sh_can_replace():
    text = B.autoinstall_yaml(make_config(), "h", "k")
    for n in range(1, 5):
        assert f"size: SIZE_P{n}," in text     # early.sh: sed "s/SIZE_P${n},/<bytes>,/"


def test_netplan_with_tricky_wifi_values():
    text = B.netplan_yaml(make_config(), 'Cafe "Free" Wi-Fi', "a:b #c 'd'")
    doc = yaml.safe_load(text)
    ap = doc["network"]["wifis"][B.WIFI_IFACE_PLACEHOLDER]       # wifi_iface = "auto": late.sh fills it in
    assert ap["dhcp-identifier"] == "mac"
    assert ap["access-points"] == {'Cafe "Free" Wi-Fi': {"password": "a:b #c 'd'"}}
    assert "match" not in ap


def test_netplan_with_a_fixed_interface():
    doc = yaml.safe_load(B.netplan_yaml(make_config(hardware__wifi_iface="wlp2s0"), "ap", "pw"))
    assert list(doc["network"]["wifis"]) == ["wlp2s0"]


def test_late_sh_replaces_the_placeholder():
    late = (Path(B.__file__).parent / "remote" / "installer" / "late.sh").read_text()
    assert B.WIFI_IFACE_PLACEHOLDER in late


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")
def test_password_hash():
    assert B.password_hash("secret").startswith("$6$")


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")
def test_build_installer(tmp_path):
    wd = Workdir(tmp_path)
    cfg = make_config()
    wd.save(cfg)
    wd.save_secrets({"WIFI_SSID": "AP", "WIFI_PASSWORD": "pw", "UBUNTU_PASSWORD": "u"})
    wd.key_path.parent.mkdir()
    wd.key_path.with_suffix(".pub").write_text("ssh-ed25519 AAAA test\n")
    debs = B.debs_dir(wd, cfg)
    debs.mkdir(parents=True)
    (debs / "Packages").write_text("")
    out = B.build_installer(wd, cfg)
    names = sorted(p.name for p in out.iterdir())
    assert names == ["60-wifi.yaml", "authorized_keys", "autoinstall.yaml", "debs", "early.sh",
                     "late-outer.sh", "late.sh", "vars.env"]
    assert (out / "autoinstall.yaml").stat().st_mode & 0o077 == 0
    assert (out / "60-wifi.yaml").stat().st_mode & 0o077 == 0
    assert (out / "vars.env").read_text() == "UBUNTU_USER=alice\n"


def test_build_installer_needs_secrets(tmp_path):
    wd = Workdir(tmp_path)
    wd.save_secrets({"WIFI_SSID": "AP"})
    with pytest.raises(B.BuildError, match="WIFI_PASSWORD"):
        B.build_installer(wd, make_config())
