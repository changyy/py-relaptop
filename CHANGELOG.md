# Changelog

## 1.20261217.1234622

- Model profiles (`machines.py`): verified (MacBook Air 2014), experimental (MacBook Pro 2012 / Early 2013, needs
  `[hardware] allow_experimental = true`), not yet (MacBook Pro 2016, with the reasons). doctor shows each model's
  known Linux issues as `INFO` lines and checks macOS against the model's last release. Wi-Fi chips by ID: BCM4360,
  BCM4331, BCM43602.
- `relaptop plan`: disk split options from the disk size and macOS usage (balanced / Ubuntu first / macOS first /
  custom), `--size`, `--json`. `relaptop init` offers it at the end, after a read-only doctor run (`--no-check`).
- `relaptop report`: hardware summary without personal data (Markdown or `--json`), for support requests.
- `relaptop skill` and `relaptop init`: a Claude Code skill in `.claude/skills/relaptop/`, and deny rules in
  `.claude/settings.json` for `secrets.env`, `keys/` and `build/installer/` (`--no-skill`).
- `[hardware] wifi_iface = "auto"` (new default): the installer finds the Wi-Fi interface name in /sys.
- doctor: macOS must keep 10 GB free after shrinking (was 5 GB).

## 1.20261217.1191213

First release, for the MacBook Air 2014 (MacBookAir6,1 / MacBookAir6,2).

- `relaptop init`: a work directory with `relaptop.toml`, `secrets.env` (mode 600), its own SSH key and `.gitignore`.
- `relaptop doctor`: control machine (OpenSSH 8.4+, Docker, secrets), connection (Remote Login, password and key login)
  and the Mac (model, macOS, administrator, passwordless sudo, NVRAM writable, BCM4360, power, sleep, FileVault,
  disk layout and room to shrink APFS). `PASS` / `TODO` / `WARN` / `FAIL`, exit codes 0 / 3 / 1, `--json`.
- `relaptop access`: one password login (through `SSH_ASKPASS`) installs the key, passwordless sudo and no-sleep.
- `relaptop install`: macOS setup, partitioning, ISO download on the Mac, offline Wi-Fi packages (Docker),
  Ubuntu 24.04 autoinstall with a disk safety check, Ubuntu setup (Xfce, VNC, fcitx5 + Chewing, Node.js via nvm,
  all optional). `--from` / `--to` / `--yes`.
- `relaptop switch macos|ubuntu`, `status`, `verify`, `ssh`, `log`, `reset-ubuntu`, `sudo status|disable`,
  `forget-password`. On the Mac: `switch-to-ubuntu`, *Switch to Ubuntu.app*, `switch-to-macos`, an Xfce menu entry.
