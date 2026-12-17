"""Files for the unattended Ubuntu installation, built on the control machine into <workdir>/build/."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from importlib import resources
from pathlib import Path

from .config import Config, Workdir


class BuildError(Exception):
    pass


def debs_dir(wd: Workdir, cfg: Config) -> Path:
    return wd.build / f"debs-{cfg.ubuntu.series}"


def installer_dir(wd: Workdir) -> Path:
    return wd.build / "installer"


def fetch_debs(wd: Workdir, cfg: Config, force: bool = False) -> Path:
    """Offline packages for the Wi-Fi driver, downloaded in an amd64 Ubuntu container (needs Docker)."""
    out = debs_dir(wd, cfg)
    if (out / "Packages").is_file() and not force:
        return out
    if not shutil.which("docker"):
        raise BuildError("docker not found: it is needed once to download the Wi-Fi driver packages")
    tmp = out.with_name(out.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    script = resources.files("relaptop") / "remote" / "docker" / "fetch-debs.sh"
    script_copy = tmp.parent / "fetch-debs.sh"
    script_copy.write_bytes(script.read_bytes())
    cmd = ["docker", "run", "--rm", "--platform", "linux/amd64",
           "-e", f"OWNER={os.getuid()}:{os.getgid()}",
           "-v", f"{tmp}:/out", "-v", f"{script_copy}:/fetch-debs.sh:ro",
           f"ubuntu:{cfg.ubuntu.series}", "bash", "/fetch-debs.sh"]
    if subprocess.run(cmd).returncode != 0:
        raise BuildError("downloading the Wi-Fi driver packages failed (is Docker running?)")
    script_copy.unlink()
    shutil.rmtree(out, ignore_errors=True)
    tmp.rename(out)
    return out


def password_hash(password: str) -> str:
    """SHA-512 crypt hash for autoinstall `identity.password`, made by `openssl passwd -6`."""
    cp = subprocess.run(["openssl", "passwd", "-6", "-stdin"], input=password.encode(),
                        capture_output=True)
    out = cp.stdout.decode().strip()
    if cp.returncode != 0 or not out.startswith("$6$"):
        raise BuildError("openssl passwd -6 failed (needs OpenSSL 1.1.1+ or LibreSSL 3.x)")
    return out


def autoinstall_yaml(cfg: Config, pw_hash: str, pubkey: str) -> str:
    """Subiquity autoinstall. SIZE_P1..4 are filled in by early.sh on the Mac, from the real partitions.

    Values are written as JSON strings, which are valid YAML scalars, so no value needs escaping by hand.
    """
    j = json.dumps
    u = cfg.ubuntu
    return f"""#cloud-config
# Written by relaptop. SIZE_P1..4 are filled in by early.sh during installation.
autoinstall:
  version: 1
  refresh-installer:
    update: false
  locale: {j(u.locale)}
  keyboard:
    layout: {j(u.keyboard)}
  timezone: {j(u.timezone)}
  network:
    version: 2
    ethernets: {{}}
  apt:
    geoip: false
    fallback: offline-install
  kernel:
    package: linux-generic
  identity:
    hostname: {j(u.hostname)}
    username: {j(u.user)}
    realname: {j(u.user)}
    password: {j(pw_hash)}
  ssh:
    install-server: true
    allow-pw: false
    authorized-keys:
      - {j(pubkey)}
  codecs:
    install: false
  drivers:
    install: false
  updates: security
  packages:
    - linux-headers-generic
    - wpasupplicant
  storage:
    swap:
      size: 4G
    config:
      - {{type: disk, id: d0, path: /dev/sda, ptable: gpt, preserve: true}}
      - {{type: partition, id: p1, device: d0, number: 1, size: SIZE_P1, preserve: true, flag: boot, grub_device: true}}
      - {{type: partition, id: p2, device: d0, number: 2, size: SIZE_P2, preserve: true}}
      - {{type: partition, id: p3, device: d0, number: 3, size: SIZE_P3, preserve: true}}
      - {{type: partition, id: p4, device: d0, number: 4, size: SIZE_P4, flag: linux, wipe: superblock}}
      - {{type: format, id: f1, volume: p1, fstype: fat32, preserve: true}}
      - {{type: format, id: f4, volume: p4, fstype: ext4}}
      - {{type: mount, id: m1, device: f1, path: /boot/efi}}
      - {{type: mount, id: m4, device: f4, path: /}}
  early-commands:
    - sh /cdrom/relaptop/early.sh
  late-commands:
    - sh /cdrom/relaptop/late-outer.sh
  # On failure: keep the logs on RELAPTOP and restart; the one-time installer boot is over, so macOS comes back.
  error-commands:
    - sh -c 'mount -o remount,rw /cdrom; mkdir -p /cdrom/relaptop/install-log; cp -r /var/log/installer /cdrom/relaptop/install-log/ 2>/dev/null; date -u > /cdrom/relaptop/install-log/ERROR; sync'
    - sh -c 'sleep 10; reboot -f'
  shutdown: reboot
"""


WIFI_IFACE_PLACEHOLDER = "RELAPTOP_WIFI_IFACE"


def netplan_yaml(cfg: Config, ssid: str, psk: str) -> str:
    """Wi-Fi for the new system. networkd cannot use `match:` for Wi-Fi, so the interface is named.

    With wifi_iface = "auto", late.sh replaces the placeholder with the name it finds in /sys (wlp3s0 on the MBA 2014).
    """
    j = json.dumps
    iface = WIFI_IFACE_PLACEHOLDER if cfg.hardware.wifi_iface == "auto" else cfg.hardware.wifi_iface
    return f"""# Written by relaptop: Broadcom Wi-Fi (wl driver)
network:
  version: 2
  wifis:
    {iface}:
      dhcp4: true
      # Identify by MAC address, like macOS (networkd defaults to a DUID): a router reservation by MAC
      # then gives macOS and Ubuntu the same address.
      dhcp-identifier: mac
      access-points:
        {j(ssid)}:
          password: {j(psk)}
"""


def build_installer(wd: Workdir, cfg: Config) -> Path:
    """build/installer/: everything copied to RELAPTOP/relaptop/ on the Mac."""
    secrets = wd.secrets()
    for k in ("WIFI_SSID", "WIFI_PASSWORD", "UBUNTU_PASSWORD"):
        if not secrets.get(k):
            raise BuildError(f"{k} is missing in {wd.secrets_path}")
    debs = debs_dir(wd, cfg)
    if not (debs / "Packages").is_file():
        raise BuildError("Wi-Fi driver packages are missing (relaptop build downloads them)")
    pub = wd.key_path.with_suffix(".pub")
    pubkey = pub.read_text().strip()

    out = installer_dir(wd)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    shutil.copytree(debs, out / "debs")

    def secret_file(name: str, text: str) -> None:
        p = out / name
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(text)

    secret_file("autoinstall.yaml", autoinstall_yaml(cfg, password_hash(secrets["UBUNTU_PASSWORD"]), pubkey))
    secret_file("60-wifi.yaml", netplan_yaml(cfg, secrets["WIFI_SSID"], secrets["WIFI_PASSWORD"]))
    (out / "authorized_keys").write_text(pubkey + "\n")
    (out / "vars.env").write_text(f"UBUNTU_USER={cfg.ubuntu.user}\n")
    root = resources.files("relaptop") / "remote" / "installer"
    for name in ("early.sh", "late-outer.sh", "late.sh"):
        (out / name).write_bytes((root / name).read_bytes())
    return out
