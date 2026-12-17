"""The work directory: relaptop.toml (settings), secrets.env (passwords), keys/ (SSH key), build/."""

from __future__ import annotations

import os
import re
import shlex
import stat
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

CONFIG_FILE = "relaptop.toml"
SECRETS_FILE = "secrets.env"
KEY_FILE = "keys/id_ed25519"
KNOWN_HOSTS = "known_hosts"
BUILD_DIR = "build"

SECRET_KEYS = ("MAC_PASSWORD", "WIFI_SSID", "WIFI_PASSWORD", "UBUNTU_PASSWORD", "VNC_PASSWORD")

GITIGNORE = """\
# written by relaptop init: never commit passwords, the SSH key or downloaded packages
secrets.env
keys/
known_hosts
build/
"""

USERNAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
HOSTNAME_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


class ConfigError(Exception):
    """The work directory is missing or a setting is invalid."""


@dataclass
class Target:
    address: str = ""          # how to reach the Mac the first time: IP or <name>.local
    user: str = ""             # macOS account (an administrator)


@dataclass
class MacOS:
    hostname: str = "relaptop"  # ComputerName / LocalHostName -> <hostname>.local
    size: str = "40g"           # APFS container size after shrinking


@dataclass
class Ubuntu:
    hostname: str = "relaptop-ubuntu"
    user: str = ""
    series: str = "24.04"
    timezone: str = "UTC"
    locale: str = "en_US.UTF-8"
    keyboard: str = "us"
    desktop: str = "xfce"       # xfce | none
    autologin: bool = False
    input_method: str = "none"  # none | chewing
    vnc: bool = True
    node: str = ""              # "" = do not install; otherwise a Node.js major version, e.g. "22"


@dataclass
class Hardware:
    wifi_iface: str = "auto"    # Wi-Fi interface in Ubuntu; auto = found during installation (wlp3s0 on the MBA 2014)
    installer_size: str = "5g"  # FAT32 partition holding the Ubuntu installer
    allow_experimental: bool = False  # install on models marked experimental (relaptop doctor shows the notes)


@dataclass
class Config:
    target: Target = field(default_factory=Target)
    macos: MacOS = field(default_factory=MacOS)
    ubuntu: Ubuntu = field(default_factory=Ubuntu)
    hardware: Hardware = field(default_factory=Hardware)

    def validate(self) -> None:
        if not self.target.address:
            raise ConfigError("[target] address is empty")
        if not self.target.user:
            raise ConfigError("[target] user is empty")
        for name in (self.macos.hostname, self.ubuntu.hostname):
            if not HOSTNAME_RE.match(name):
                raise ConfigError(f"invalid hostname: {name!r} (letters, digits and '-')")
        if self.macos.hostname == self.ubuntu.hostname:
            raise ConfigError("[macos] and [ubuntu] hostname must differ")
        if not USERNAME_RE.match(self.ubuntu.user):
            raise ConfigError(f"invalid Ubuntu user name: {self.ubuntu.user!r} (lowercase, digits, '_' and '-')")
        if self.ubuntu.desktop not in ("xfce", "none"):
            raise ConfigError(f"[ubuntu] desktop must be 'xfce' or 'none', not {self.ubuntu.desktop!r}")
        if self.ubuntu.input_method not in ("none", "chewing"):
            raise ConfigError(f"[ubuntu] input_method must be 'none' or 'chewing', not {self.ubuntu.input_method!r}")
        if self.ubuntu.node and not self.ubuntu.node.isdigit():
            raise ConfigError(f"[ubuntu] node must be a major version such as \"22\", or empty")
        if self.hardware.wifi_iface != "auto" and not re.fullmatch(r"wl[A-Za-z0-9]{1,13}", self.hardware.wifi_iface):
            raise ConfigError(f"[hardware] wifi_iface must be 'auto' or a name like wlp3s0, not {self.hardware.wifi_iface!r}")
        for k, v in (("[macos] size", self.macos.size), ("[hardware] installer_size", self.hardware.installer_size)):
            if not re.fullmatch(r"\d+g", v):
                raise ConfigError(f"{k} must look like 40g, not {v!r}")

    # --- hosts
    @property
    def mac_hosts(self) -> list[str]:
        """Addresses to try for macOS: the name relaptop gives it, then the address from init."""
        return _unique([f"{self.macos.hostname}.local", self.target.address])

    @property
    def ubuntu_hosts(self) -> list[str]:
        return _unique([f"{self.ubuntu.hostname}.local", self.target.address])

    def remote_env(self) -> str:
        """Non-secret settings for the scripts on the Mac, as shell assignments."""
        u = self.ubuntu
        values = {
            "MAC_HOSTNAME": self.macos.hostname,
            "MACOS_SIZE": self.macos.size,
            "INST_SIZE": self.hardware.installer_size,
            "UBUNTU_HOSTNAME": u.hostname,
            "UBUNTU_USER": u.user,
            "UBUNTU_SERIES": u.series,
            "DESKTOP": u.desktop,
            "DESKTOP_AUTOLOGIN": "true" if u.autologin else "false",
            "INPUT_METHOD": u.input_method,
            "VNC": "true" if u.vnc else "false",
            "NODE_VERSION": u.node,
            "NVM_VERSION": "v0.40.1",
            "WIFI_IFACE": self.hardware.wifi_iface,
        }
        return "".join(f"{k}={shlex.quote(v)}\n" for k, v in values.items())


def _unique(items: list[str]) -> list[str]:
    out: list[str] = []
    for i in items:
        if i and i not in out:
            out.append(i)
    return out


# --- TOML (read with tomllib; written by hand: only strings and booleans)
SECTION_COMMENTS = {
    "target": "How to reach the Mac the first time (macOS). After `relaptop macos` it is also <macos.hostname>.local",
    "macos": "macOS (kept as the backup system)",
    "ubuntu": "Ubuntu (installed next to macOS, boots by default)",
    "hardware": "Model specifics; change only if you know why",
}


def _toml_value(v: object) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


def dumps(cfg: Config) -> str:
    out = ["# relaptop settings. Passwords are in secrets.env, not here.\n"]
    for section in fields(cfg):
        obj = getattr(cfg, section.name)
        out.append(f"\n# {SECTION_COMMENTS[section.name]}\n[{section.name}]\n")
        for f in fields(obj):
            out.append(f"{f.name} = {_toml_value(getattr(obj, f.name))}\n")
    return "".join(out)


def loads(text: str) -> Config:
    data = tomllib.loads(text)
    cfg = Config()
    for section in fields(cfg):
        values = data.pop(section.name, {})
        obj = getattr(cfg, section.name)
        known = {f.name: f for f in fields(obj)}
        for k, v in values.items():
            if k not in known:
                raise ConfigError(f"unknown setting [{section.name}] {k}")
            default = getattr(obj, k)
            if isinstance(default, bool) and not isinstance(v, bool):
                raise ConfigError(f"[{section.name}] {k} must be true or false")
            if isinstance(default, str) and not isinstance(v, str):
                raise ConfigError(f"[{section.name}] {k} must be a string")
            setattr(obj, k, v)
    if data:
        raise ConfigError(f"unknown section(s): {', '.join(sorted(data))}")
    return cfg


# --- secrets.env: KEY="value" lines, mode 600
def parse_secrets(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        parts = shlex.split(v, posix=True) if v.strip() else [""]
        out[k.strip()] = parts[0] if parts else ""
    return out


def format_secrets(values: dict[str, str]) -> str:
    out = ["# relaptop secrets: keep this file private (mode 600, listed in .gitignore)\n"]
    for k in SECRET_KEYS:
        if k in values:
            out.append(f"{k}={shlex.quote(values[k])}\n")
    return "".join(out)


class Workdir:
    def __init__(self, path: Path):
        self.path = path.resolve()

    @classmethod
    def find(cls, explicit: str | None = None) -> "Workdir":
        """--dir, $RELAPTOP_DIR, or the current directory (or a parent) holding relaptop.toml."""
        start = explicit or os.environ.get("RELAPTOP_DIR")
        if start:
            wd = cls(Path(start))
            if not (wd.path / CONFIG_FILE).is_file():
                raise ConfigError(f"no {CONFIG_FILE} in {wd.path} (run `relaptop init {start}`)")
            return wd
        here = Path.cwd().resolve()
        for d in (here, *here.parents):
            if (d / CONFIG_FILE).is_file():
                return cls(d)
        raise ConfigError(f"no {CONFIG_FILE} here or in a parent directory (run `relaptop init DIR` first)")

    # paths
    @property
    def config_path(self) -> Path:
        return self.path / CONFIG_FILE

    @property
    def secrets_path(self) -> Path:
        return self.path / SECRETS_FILE

    @property
    def key_path(self) -> Path:
        return self.path / KEY_FILE

    @property
    def known_hosts(self) -> Path:
        return self.path / KNOWN_HOSTS

    @property
    def build(self) -> Path:
        return self.path / BUILD_DIR

    def load(self) -> Config:
        cfg = loads(self.config_path.read_text())
        cfg.validate()
        return cfg

    def save(self, cfg: Config) -> None:
        cfg.validate()
        self.config_path.write_text(dumps(cfg))

    def secrets(self) -> dict[str, str]:
        p = self.secrets_path
        if not p.is_file():
            return {}
        mode = stat.S_IMODE(p.stat().st_mode)
        if mode & 0o077:
            raise ConfigError(f"{p} is readable by others (mode {mode:o}); run: chmod 600 {p}")
        return parse_secrets(p.read_text())

    def save_secrets(self, values: dict[str, str]) -> None:
        p = self.secrets_path
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(format_secrets(values))
        os.chmod(p, 0o600)

    def require_secret(self, key: str) -> str:
        v = self.secrets().get(key, "")
        if not v:
            raise ConfigError(f"{key} is missing in {self.secrets_path}")
        return v
