"""`relaptop init DIR`: create a work directory, asking for the Mac's account, Wi-Fi and Ubuntu settings."""

from __future__ import annotations

import os
import secrets as pysecrets
import string
import subprocess
from pathlib import Path

from . import skill, ui
from .config import (CONFIG_FILE, GITIGNORE, HOSTNAME_RE, USERNAME_RE, Config, ConfigError, Workdir)

PREREQUISITES = """\
Before `relaptop access`, at the Mac (MacBook Air 2014, macOS 11 Big Sur):
  1. Power adapter connected.
  2. System Preferences > Sharing > Remote Login: on.
  3. NVRAM writable, once: shut down, hold Cmd+R while powering on (Recovery),
     Utilities > Terminal:  csrutil enable --without nvram   then restart.
     (macOS needs it to change the boot order. It survives macOS reinstalls,
     but not an NVRAM reset with Option+Cmd+P+R.)
"""


def local_timezone() -> str:
    try:
        target = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return "UTC"


def vnc_password() -> str:
    """x11vnc uses only the first 8 characters."""
    alphabet = string.ascii_letters + string.digits
    return "".join(pysecrets.choice(alphabet) for _ in range(8))


def _hostname(v: str) -> str | None:
    return None if HOSTNAME_RE.match(v) else "letters, digits and '-' only"


def _username(v: str) -> str | None:
    return None if USERNAME_RE.match(v) else "lowercase letters, digits, '_' and '-' (starting with a letter)"


def _timezone(v: str) -> str | None:
    zoneinfo = Path("/usr/share/zoneinfo")
    if zoneinfo.is_dir() and not (zoneinfo / v).is_file():
        return f"unknown time zone (see {zoneinfo})"
    return None


def check_now(wd: Workdir, cfg: Config) -> None:
    """doctor, then the disk split if the disk still has its original layout."""
    from . import doctor, plan
    checks, p = doctor.collect(wd, cfg)
    doctor.show(checks)
    if p.kv is None:
        print("\nCould not look at the Mac yet; run `relaptop doctor` once Remote Login is on.")
        return
    disk = plan.disk_from_probe(p.kv, p.blocks or {})
    if disk.state == "fresh":
        print("\nHow should the disk be split? (relaptop plan asks again later)")
        plan.choose(wd, cfg, disk)


def run(path: str, force: bool = False, with_skill: bool = True, check: bool = True) -> int:
    wd = Workdir(Path(path))
    if (wd.path / CONFIG_FILE).exists() and not force:
        raise ConfigError(f"{wd.path / CONFIG_FILE} exists (use --force to overwrite)")
    print(f"relaptop work directory: {wd.path}\n")
    print("Verified: MacBook Air 2014 (MacBookAir6,1 / 6,2). `relaptop doctor` tells what it thinks of other models.\n")
    cfg = Config()

    print("The Mac, as it is now (macOS)")
    cfg.target.address = ui.ask("  Address (IP, or the name.local shown in Sharing)")
    cfg.target.user = ui.ask("  Account (short name, an administrator)")
    mac_pw = ui.ask_secret(f"  Password of {cfg.target.user} (used once by `relaptop access`)")

    print("\nWi-Fi (the Mac has no Ethernet; Ubuntu joins this network on first boot)")
    ssid = ui.ask("  SSID")
    psk = ui.ask_secret("  Password", confirm=True)

    print("\nNames")
    cfg.macos.hostname = ui.ask("  macOS host name", "relaptop", _hostname)
    cfg.ubuntu.hostname = ui.ask("  Ubuntu host name", f"{cfg.macos.hostname}-ubuntu",
                                 lambda v: _hostname(v) or ("must differ from macOS" if v == cfg.macos.hostname else None))

    print("\nUbuntu")
    default_user = cfg.target.user.lower() if USERNAME_RE.match(cfg.target.user.lower()) else ""
    cfg.ubuntu.user = ui.ask("  Account", default_user, _username)
    ubuntu_pw = ui.ask_secret("  Password (for the screen and sudo; SSH uses the key) [Enter = same as macOS]",
                              confirm=True, allow_empty=True) or mac_pw
    cfg.ubuntu.timezone = ui.ask("  Time zone", local_timezone(), _timezone)
    desktop = ui.ask_yes("  Desktop (Xfce, Firefox)?", True)
    cfg.ubuntu.desktop = "xfce" if desktop else "none"
    if desktop:
        cfg.ubuntu.vnc = ui.ask_yes("  VNC remote screen (port 5900, local network only)?", True)
        cfg.ubuntu.input_method = "chewing" if ui.ask_yes("  Chinese input method (fcitx5 + Chewing/Zhuyin)?", False) else "none"
    else:
        cfg.ubuntu.vnc = False
    node = ui.ask("  Node.js major version via nvm (Enter = none)", "-")
    cfg.ubuntu.node = "" if node == "-" else node
    cfg.validate()

    secrets = {"MAC_PASSWORD": mac_pw, "WIFI_SSID": ssid, "WIFI_PASSWORD": psk, "UBUNTU_PASSWORD": ubuntu_pw}
    if cfg.ubuntu.vnc:
        secrets["VNC_PASSWORD"] = vnc_password()

    wd.path.mkdir(parents=True, exist_ok=True)
    wd.save(cfg)
    wd.save_secrets(secrets)
    (wd.path / ".gitignore").write_text(GITIGNORE)
    if not wd.key_path.exists():
        wd.key_path.parent.mkdir(mode=0o700, exist_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"relaptop@{cfg.macos.hostname}",
                        "-f", str(wd.key_path)], check=True)

    print()
    ui.ok(f"{wd.config_path}")
    ui.ok(f"{wd.secrets_path} (mode 600; passwords{', VNC password generated' if cfg.ubuntu.vnc else ''})")
    ui.ok(f"{wd.key_path} (SSH key for this Mac only)")
    if with_skill:
        skill.write(wd)
        ui.ok(f"{wd.path / skill.SKILL_PATH} (Claude Code skill; secrets.env and keys/ are denied to it)")
    print(f"\n{PREREQUISITES}")
    if check and ui.ask_yes("Check the Mac now (read-only: model, Wi-Fi, disk)?", True):
        check_now(wd, cfg)
    print(f"Next:\n  cd {path}\n  relaptop doctor      # what is ready, what is missing\n"
          f"  relaptop access      # log in once with the password\n  relaptop install     # everything else")
    return 0
