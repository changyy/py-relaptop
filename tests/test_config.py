import os

import pytest

from relaptop.config import (Config, ConfigError, Workdir, dumps, format_secrets, loads, parse_secrets)


def make_config(**over) -> Config:
    cfg = Config()
    cfg.target.address = "192.168.1.50"
    cfg.target.user = "Alice"
    cfg.ubuntu.user = "alice"
    for k, v in over.items():
        section, name = k.split("__")
        setattr(getattr(cfg, section), name, v)
    return cfg


def test_roundtrip():
    cfg = make_config(ubuntu__node="22", ubuntu__vnc=False, macos__hostname='mba"x')
    text = dumps(cfg)
    again = loads(text)
    assert again == cfg


def test_validate_ok():
    make_config().validate()


@pytest.mark.parametrize("over,msg", [
    ({"target__address": ""}, "address"),
    ({"ubuntu__user": "Alice"}, "Ubuntu user"),
    ({"macos__hostname": "bad_name"}, "hostname"),
    ({"ubuntu__hostname": "relaptop"}, "must differ"),
    ({"ubuntu__desktop": "gnome"}, "desktop"),
    ({"ubuntu__input_method": "pinyin"}, "input_method"),
    ({"ubuntu__node": "lts"}, "node"),
    ({"macos__size": "40GB"}, "40g"),
])
def test_validate_errors(over, msg):
    with pytest.raises(ConfigError, match=msg):
        make_config(**over).validate()


def test_unknown_keys_rejected():
    with pytest.raises(ConfigError, match="unknown setting"):
        loads('[target]\naddress = "x"\ncolour = "red"\n')
    with pytest.raises(ConfigError, match="unknown section"):
        loads('[extra]\na = "b"\n')
    with pytest.raises(ConfigError, match="true or false"):
        loads('[ubuntu]\nvnc = "yes"\n')


def test_hosts_prefer_mdns_names():
    cfg = make_config()
    assert cfg.mac_hosts == ["relaptop.local", "192.168.1.50"]
    assert cfg.ubuntu_hosts == ["relaptop-ubuntu.local", "192.168.1.50"]
    cfg.target.address = "relaptop.local"
    assert cfg.mac_hosts == ["relaptop.local"]


def test_remote_env_is_shell_quoted():
    cfg = make_config(ubuntu__timezone="Asia/Taipei")
    env = cfg.remote_env()
    assert "UBUNTU_USER=alice\n" in env
    assert "VNC=true\n" in env
    assert "NODE_VERSION=''\n" in env


def test_secrets_roundtrip_with_special_characters():
    values = {"WIFI_SSID": "My Home 5G", "WIFI_PASSWORD": "p'a\"s$s w`ord", "UBUNTU_PASSWORD": "x"}
    assert parse_secrets(format_secrets(values)) == values


def test_secrets_accepts_handwritten_file():
    assert parse_secrets('# c\nWIFI_SSID="AP"\nWIFI_PASSWORD=abc\n\nEMPTY=\n') == \
        {"WIFI_SSID": "AP", "WIFI_PASSWORD": "abc", "EMPTY": ""}


def test_workdir_secrets_mode(tmp_path):
    wd = Workdir(tmp_path)
    wd.save_secrets({"WIFI_SSID": "AP"})
    assert oct(os.stat(wd.secrets_path).st_mode & 0o777) == "0o600"
    assert wd.secrets() == {"WIFI_SSID": "AP"}
    os.chmod(wd.secrets_path, 0o644)
    with pytest.raises(ConfigError, match="chmod 600"):
        wd.secrets()


def test_workdir_find(tmp_path, monkeypatch):
    wd = Workdir(tmp_path)
    wd.save(make_config())
    sub = tmp_path / "build" / "x"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    monkeypatch.delenv("RELAPTOP_DIR", raising=False)
    assert Workdir.find().path == tmp_path.resolve()
    assert Workdir.find(str(tmp_path)).load().target.user == "Alice"
    with pytest.raises(ConfigError):
        Workdir.find(str(sub))
