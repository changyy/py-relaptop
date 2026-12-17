# Changelog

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
