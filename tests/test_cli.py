import shutil
import stat

import pytest

from relaptop import cli, initcmd
from relaptop._version import __version__
from relaptop.config import Workdir


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_prints_help(capsys):
    assert cli.main([]) == 2
    assert "relaptop init" in capsys.readouterr().out


def test_commands_need_a_workdir(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RELAPTOP_DIR", raising=False)
    assert cli.main(["status"]) == 2
    assert "relaptop init" in capsys.readouterr().err


def test_install_step_order(tmp_path, monkeypatch, capsys):
    from test_config import make_config
    Workdir(tmp_path).save(make_config())
    assert cli.main(["-C", str(tmp_path), "install", "--from", "setup", "--to", "macos"]) == 2


@pytest.mark.skipif(not shutil.which("ssh-keygen"), reason="needs ssh-keygen")
def test_init_interactive(tmp_path, monkeypatch, capsys):
    answers = iter([
        "192.168.1.50", "Alice",          # address, account
        "HomeAP",                         # SSID
        "",                               # macOS host name -> relaptop
        "",                               # Ubuntu host name -> relaptop-ubuntu
        "",                               # Ubuntu account -> alice
        "Asia/Taipei",                    # time zone
        "y", "y", "y",                    # desktop, VNC, Chewing
        "22",                             # Node.js
        "n",                              # check the Mac now
    ])
    secrets = iter(["macpw", "wifipw", "wifipw", ""])   # mac, wifi + again, ubuntu (= mac)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(secrets))
    target = tmp_path / "mba"
    assert initcmd.run(str(target)) == 0

    wd = Workdir(target)
    cfg = wd.load()
    assert (cfg.target.user, cfg.ubuntu.user, cfg.ubuntu.input_method, cfg.ubuntu.node) == \
        ("Alice", "alice", "chewing", "22")
    s = wd.secrets()
    assert s["MAC_PASSWORD"] == "macpw" and s["UBUNTU_PASSWORD"] == "macpw" and s["WIFI_PASSWORD"] == "wifipw"
    assert len(s["VNC_PASSWORD"]) == 8
    assert stat.S_IMODE(wd.secrets_path.stat().st_mode) == 0o600
    assert wd.key_path.is_file() and wd.key_path.with_suffix(".pub").is_file()
    assert "secrets.env" in (target / ".gitignore").read_text()
    assert (target / ".claude/skills/relaptop/SKILL.md").is_file()
    assert "Read(**/secrets.env)" in (target / ".claude/settings.json").read_text()
    out = capsys.readouterr().out
    assert "csrutil enable --without nvram" in out
    assert "macpw" not in out and "wifipw" not in out


def test_init_refuses_to_overwrite(tmp_path):
    from relaptop.config import ConfigError
    from test_config import make_config
    Workdir(tmp_path).save(make_config())
    with pytest.raises(ConfigError, match="--force"):
        initcmd.run(str(tmp_path))


def test_skill_command(tmp_path, capsys):
    from test_config import make_config
    Workdir(tmp_path).save(make_config())
    assert cli.main(["-C", str(tmp_path), "skill"]) == 0
    assert (tmp_path / ".claude/skills/relaptop/SKILL.md").is_file()


def test_plan_size_is_validated():
    from relaptop import plan
    with pytest.raises(Exception, match="80g"):
        plan.parse_size("eighty")
