# relaptop

[![PyPI](https://img.shields.io/pypi/v/relaptop.svg)](https://pypi.org/project/relaptop/)
[![Python](https://img.shields.io/pypi/pyversions/relaptop.svg)](https://pypi.org/project/relaptop/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

**Give a MacBook Air (2014) a second life: Ubuntu 24.04 next to macOS, installed and set up from another
computer over SSH, with one command to switch between them.** The Mac keeps macOS Big Sur as a backup system.
Ubuntu boots by default, joins your Wi-Fi on first boot, and comes up with SSH and optionally an Xfce desktop and VNC.

```bash
uvx relaptop init mba && cd mba && uvx relaptop doctor
```

> **Supported hardware: MacBook Air 2014 only** (model identifiers `MacBookAir6,1` and `MacBookAir6,2`).
> relaptop checks the model and refuses any other Mac. It depends on this machine's details: the Broadcom
> BCM4360 Wi-Fi (no Ethernet port, so the driver must be installed offline), the disk layout, and how its
> firmware chooses what to boot. The Mid-2013 MacBook Air has the same model identifiers but has not been tested.

---

## Features

| # | Feature | How |
|---|---------|-----|
| 1 | Hands-off Ubuntu installation | Ubuntu Server 24.04 autoinstall, started from macOS; no USB stick, no keyboard |
| 2 | macOS stays | APFS shrinks to `[macos] size` (default 40 GB); Ubuntu gets the rest |
| 3 | Wi-Fi from the first boot | The Broadcom `wl` driver and its dependencies are built into the installer (offline) |
| 4 | Checks before it changes anything | `relaptop doctor`: model, Remote Login, passwordless sudo, NVRAM, disk, power: `PASS` / `TODO` / `WARN` / `FAIL` |
| 5 | Switch systems remotely | `relaptop switch macos` / `ubuntu` (about 40-50 s), plus `switch-to-ubuntu` / `switch-to-macos` on the Mac itself, a macOS app and an Xfce menu entry |
| 6 | Desktop, optional | Xfce, Firefox, VNC of the real screen (x11vnc), fcitx5 + Chewing (Zhuyin) input |
| 7 | Always on | No sleep, no hibernation, closing the lid does nothing, no automatic restarts for updates |
| 8 | Same address in both systems | DHCP by MAC address in Ubuntu too, so one router reservation covers both |
| 9 | Safe to run again | Every step is idempotent; `--from STEP` resumes; `reset-ubuntu` removes Ubuntu to start over |
| 10 | No dependencies | Python standard library and the system `ssh`; Docker once, to download the Wi-Fi packages |

## How it works

```
disk0 (121 GB)                                    UEFI BootOrder (NVRAM)
 1  EFI          200 MB   shared ESP               Boot0000  ubuntu   \EFI\ubuntu\shimx64.efi
 2  APFS          40 GB   macOS Big Sur            Boot0080  Mac OS X  ...\boot.efi (APFS)
 3  RELAPTOP       5 GB   FAT32, Ubuntu installer
 4  ext4         ~76 GB   Ubuntu 24.04             relaptop switch = reorder BootOrder, restart
```

1. `relaptop install` shrinks APFS, adds the `RELAPTOP` partition and unpacks the Ubuntu ISO onto it (the Mac
   downloads it itself and checks it against Ubuntu's SHA256SUMS).
2. On your computer it builds the installer files: an autoinstall configuration, the Wi-Fi settings, your SSH key,
   and an offline repository with `broadcom-sta-dkms` and what it needs (downloaded once in an amd64 Ubuntu container).
3. macOS starts the installer once (`bless --nextonly`). A safety check stops the installer unless the disk looks
   exactly as relaptop left it. Ubuntu goes into the free space; partitions 1-3 are preserved.
4. Ubuntu boots, joins the Wi-Fi, and relaptop sets it up over SSH.

**Why BootOrder:** once Ubuntu is installed, this Mac's firmware follows the UEFI `BootOrder` only. It ignores
`BootNext` and Apple's `efi-boot-next`. So a switch lasts until the next switch, and survives power loss. If the
first entry cannot boot, the firmware falls back to the next one. Holding **Option** at power-on still shows the
boot picker for a one-time choice.

---

## Before you start

**The control machine** (your computer): macOS or Linux, Python 3.11+, OpenSSH 8.4+, and
[Docker](https://www.docker.com/) for one download (`relaptop doctor` checks all three). Same network as the Mac.

**The Mac**, once, in front of it:

| | What | Why |
|-|------|-----|
| 1 | macOS 11 Big Sur with an administrator account (a clean install: Option+Cmd+R at power-on) | relaptop logs in as this account |
| 2 | Power adapter connected, on the same Wi-Fi | the installation takes 20-40 minutes |
| 3 | **System Preferences > Sharing > Remote Login: on** | SSH |
| 4 | **Recovery (hold Cmd+R at power-on) > Utilities > Terminal: `csrutil enable --without nvram`**, then restart | macOS may then write the boot order (`BootOrder`). The rest of SIP stays on. It survives macOS reinstalls, but not an NVRAM reset (Option+Cmd+P+R) |
| 5 | FileVault off (recommended) | untested with FileVault on |
| 6 | A backup of anything you want to keep | partitioning keeps macOS data, but no disk change is risk-free |

Everything else (the SSH key, passwordless sudo, no sleep) relaptop does in `relaptop access`.

## Install

Run it without installing (needs [uv](https://docs.astral.sh/uv/)):

```bash
uvx relaptop --help
```

Or install it as a command:

```bash
uv tool install relaptop      # or: pip install relaptop
relaptop --version
```

## Usage

### 1. Create a work directory

```bash
relaptop init mba
```

It asks for:

- the Mac as it is now: address (IP, or the `name.local` shown in Sharing), account and password;
- the Wi-Fi network (SSID and password) Ubuntu joins on first boot;
- host names (default `relaptop` and `relaptop-ubuntu`), the Ubuntu account and password (default: the macOS ones);
- time zone, desktop, VNC, Chinese input, Node.js.

```
mba/
├── relaptop.toml     settings (safe to commit)
├── secrets.env       passwords, mode 600, in .gitignore
├── keys/id_ed25519   an SSH key for this Mac only
├── known_hosts       host keys of macOS and Ubuntu (relaptop-macos, relaptop-ubuntu)
└── build/            Wi-Fi packages and installer files
```

Run the other commands inside this directory (or pass `-C mba`, or set `RELAPTOP_DIR`).

### 2. Check

```bash
relaptop doctor
```

```
Control machine
  PASS  ssh                  OpenSSH_10.0p2
  PASS  docker               running
  PASS  secrets.env          complete
  PASS  SSH key              /Users/me/mba/keys/id_ed25519

Connection
  PASS  Remote Login         192.168.1.50:22 open
  PASS  password login       alice@192.168.1.50
  TODO  SSH key login        not set up yet
        -> run: relaptop access

Mac
  PASS  model                MacBookAir6,2 (MacBook Air 13-inch (2013/2014))
  PASS  macOS                11.7.11
  PASS  administrator        alice
  TODO  passwordless sudo    asks for a password
        -> run: relaptop access
  FAIL  NVRAM writable       SIP protects NVRAM
        -> At the Mac: shut down, hold Cmd+R while powering on (Recovery), ...
  PASS  Wi-Fi chip           Broadcom BCM4360
  PASS  power                AC power, battery 100%
  ...
```

`TODO` is something relaptop does for you. `FAIL` needs you. Exit codes: `0` ready, `3` ready after the TODO steps,
`1` not ready. `--json` prints the same checks as JSON.

### 3. Log in once with the password

```bash
relaptop access
```

It installs the SSH key, turns on passwordless sudo (`/etc/sudoers.d/relaptop`, checked with `visudo`) and turns off sleep.
From then on relaptop uses the key only. `relaptop forget-password` removes the macOS password from `secrets.env`.

### 4. Install

```bash
relaptop install
```

| Step | Where | What |
|------|-------|------|
| `macos` | Mac | host name, no sleep, no automatic updates, `switch-to-ubuntu` and *Switch to Ubuntu.app* |
| `partition` | Mac | APFS to `[macos] size`, add `RELAPTOP` (FAT32, 5 GB) |
| `fetch` | Mac | download and verify the Ubuntu Server ISO, unpack it onto `RELAPTOP` |
| `build` | here | Wi-Fi packages (Docker, once: about 10-15 min on Apple silicon, which emulates amd64), autoinstall, Wi-Fi settings, key |
| `upload` | Mac | copy the installer files to `RELAPTOP` |
| `ubuntu` | Mac | asks, restarts into the installer, waits for Ubuntu (15-25 min) |
| `setup` | Ubuntu | remove secrets from `RELAPTOP`, updates, desktop, input method, VNC, `switch-to-macos`, then `verify` |

`--from STEP` / `--to STEP` run part of it; `--yes` skips the question before the restart. If the installer fails,
the Mac comes back to macOS by itself and relaptop shows the installer log (`relaptop log` shows it again).

### 5. Switch

```bash
relaptop status            # which system is running
relaptop switch macos      # about 50 s
relaptop switch ubuntu     # about 40 s
```

On the Mac itself: `switch-to-ubuntu` in macOS (or **Switch to Ubuntu** in Applications / Spotlight), and
`switch-to-macos` in Ubuntu (or **Applications > System > Switch to macOS**). Each asks before restarting.

### 6. Day to day

```bash
relaptop verify                    # check the running system
relaptop ssh                       # a shell on the running system
relaptop setup desktop vnc         # run Ubuntu setup steps again (cleanup base node desktop vnc switcher)
relaptop macos power               # run macOS setup steps again (hostname power updates switcher)
relaptop sudo disable              # turn passwordless sudo off on the running system
relaptop reset-ubuntu              # from macOS: delete Ubuntu (asks you to type its host name), then install again
```

VNC: `vnc://relaptop-ubuntu.local:5900`, password `VNC_PASSWORD` in `secrets.env` (only 8 characters count).
VNC is not encrypted; use it on your own network only.

**A fixed address:** reserve an IP for the Mac's Wi-Fi MAC address in your router. Both systems use it
(Ubuntu identifies itself to DHCP by MAC address). The host keys differ, and relaptop keeps them apart
(`HostKeyAlias`), so relaptop works with an IP as `[target] address` too.

## relaptop.toml

```toml
[target]                  # how to reach the Mac the first time (macOS)
address = "192.168.1.50"
user = "alice"

[macos]
hostname = "relaptop"     # -> relaptop.local
size = "40g"              # APFS after shrinking

[ubuntu]
hostname = "relaptop-ubuntu"
user = "alice"
series = "24.04"
timezone = "Asia/Taipei"
locale = "en_US.UTF-8"
keyboard = "us"
desktop = "xfce"          # or "none": a server
autologin = false
input_method = "none"     # or "chewing"
vnc = true
node = ""                 # e.g. "22": Node.js 22 via nvm

[hardware]                # MacBook Air 2014; change only if you know why
wifi_iface = "wlp3s0"
installer_size = "5g"
```

`secrets.env`: `MAC_PASSWORD` (until `forget-password`), `WIFI_SSID`, `WIFI_PASSWORD`, `UBUNTU_PASSWORD`, `VNC_PASSWORD`.

## Security

- Passwords stay in `secrets.env` (mode 600). The macOS password is passed to `ssh` through `SSH_ASKPASS`, and
  to `sudo` on stdin, never in a command line. The Ubuntu password goes to the installer only as a SHA-512 hash.
- The Wi-Fi password and the password hash are on the `RELAPTOP` partition only during installation; `setup`
  deletes them and restores the installer's original boot menu.
- Ubuntu accepts SSH keys only (`PasswordAuthentication no`). Both systems get passwordless sudo for the account,
  which is what makes remote management possible; `relaptop sudo disable` removes it.
- `csrutil enable --without nvram` lowers one SIP protection (NVRAM) so macOS can change the boot order.
- Do not publish your work directory: `build/` contains your Wi-Fi password and packages (one of them,
  `broadcom-sta`, is a proprietary driver from Ubuntu's multiverse).

## Troubleshooting

| Symptom | Cause | What to do |
|---------|-------|------------|
| `doctor`: no SSH | Remote Login off, or another network | Sharing > Remote Login; check `[target] address` |
| `bless` / `nvram` fails | SIP protects NVRAM | Recovery > `csrutil enable --without nvram` |
| macOS came back after the installer | the installer stopped | `relaptop log`; fix, then `relaptop install --from upload` |
| Ubuntu does not answer after installing | Wi-Fi password wrong, or an access point out of range | at the Mac: log in, `ip -br a`, `sudo cat /etc/netplan/60-wifi.yaml` |
| switching does nothing | the old system was still busy, or NVRAM protection came back (NVRAM reset) | `relaptop status`; Option at power-on; repeat step 4 of *Before you start* |
| the Mac is off the network | asleep, or a hung restart | press the power button; hold Option for the boot picker |

## Roadmap

| | |
|------|-----|
| An Ubuntu Desktop (GNOME) option next to Xfce | ⬜ |
| Run your own app after setup (`[app]`: a git repository, a start command, a systemd service) | ⬜ |
| A one-time switch to macOS that returns to Ubuntu on the next restart (a LaunchDaemon in macOS) | ⬜ |
| Ubuntu as the only system (no macOS) | ⬜ |
| Other old Macs, one tested model at a time | ⬜ |

---

What changed in each release: [CHANGELOG.md](./CHANGELOG.md).

## Develop

```bash
uv run --group dev pytest -q          # offline: configuration, installer files, doctor rules, shell syntax
```

The real test is a MacBook Air 2014: `relaptop install`, then `relaptop switch` back and forth a few times.

**Versions** are `1.YYYYmmdd.1HHmmss`: the release date and time (the `1` before the time keeps it from starting
with 0). The version lives in `src/relaptop/_version.py` only. To release:

1. set `__version__` to the current date and time, and add a `## <version>` section at the top of `CHANGELOG.md`;
2. commit, then create a GitHub release whose tag is the version itself, **without a `v`** (e.g. `1.20261218.1093005`);
3. the publish workflow checks that the tag, `_version.py` and `CHANGELOG.md` agree, runs the tests and uploads to PyPI.

## License

[MIT](./LICENSE). relaptop is not affiliated with Apple or Canonical. Mac, MacBook Air and macOS are trademarks
of Apple Inc.; Ubuntu is a trademark of Canonical Ltd.
