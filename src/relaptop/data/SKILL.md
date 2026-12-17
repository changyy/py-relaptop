---
name: relaptop
description: Turn an old Intel Mac laptop into a macOS + Ubuntu 24.04 dual-boot machine over SSH with the `relaptop` CLI, and manage it afterwards. Use when the user asks whether an old MacBook can run Ubuntu, wants to check, install, set up, switch, verify or troubleshoot the Mac configured in this work directory, or asks about its disk split, Wi-Fi, boot order or supported models.
---

# relaptop

This directory is a relaptop work directory: `relaptop.toml` describes one Mac and how Ubuntu is installed next to
macOS. Every command below runs on this computer and reaches the Mac over SSH. Run them from this directory.
Run `relaptop`, or `uvx relaptop` if it is not on PATH.

## Rules

1. **Never read or print `secrets.env`, `keys/`, or `build/installer/`.** They hold passwords, the Wi-Fi key and the
   SSH private key. To learn whether a secret is set, use `relaptop doctor`. Never put a password on a command line.
   If a password is missing or wrong, ask the user to edit `secrets.env` themselves.
2. **Look before you change anything.** Start with `relaptop status` or `relaptop doctor --json`.
3. **Ask the user first, every time**, before:
   - `relaptop install` (repartitions the disk, restarts the Mac, installs Ubuntu), and `install --from <step>`;
   - `relaptop reset-ubuntu` (deletes Ubuntu and its data);
   - `relaptop switch` (restarts the Mac; someone may be using it);
   - `relaptop plan --size`, or editing `relaptop.toml`;
   - setting `allow_experimental = true`.
   Say what will happen and how long it takes, then wait for a clear yes.
4. Never pass `--yes` unless the user asked for an unattended run.
5. Commands that wait for a restart take minutes. Run them in the background, or with a long timeout.
6. Things only a person at the Mac can do. Explain these instead of trying a workaround:
   - turning on Remote Login;
   - running `csrutil` in Recovery;
   - plugging in the power adapter;
   - holding Option at power-on to pick a system.

## Is this Mac suitable? (start here with a new Mac)

1. `relaptop doctor --json`. Read `checks`: `status` is PASS, TODO (relaptop does it), WARN, FAIL (someone must
   act), INFO (a known issue of this model) or SKIP. The exit code is 0 when ready, 3 when only TODOs are left,
   and 1 when something FAILed.
2. Check the model:
   - `PASS`: verified.
   - `WARN` or `FAIL` mentioning "experimental": untested but likely to work. Tell the user the INFO notes and the
     risk. Only they decide whether to set `[hardware] allow_experimental = true`.
   - "not supported yet": relaptop cannot install it. Explain the blockers.
   - Unknown model: suggest `relaptop report` and an issue at https://github.com/changyy/py-relaptop/issues
     (the report contains no personal data).
3. Check the disk: `relaptop plan --json` lists the possible splits (`macos_gb`, `ubuntu_gb`). Recommend one based on
   what the user wants the Mac for, and apply it with `relaptop plan --size <N>g` only after they agree.
4. If a check FAILs, quote its `hint` to the user.

## Install

`relaptop access` logs in once with the password. It installs this directory's SSH key and sets up passwordless
sudo.

`relaptop install` runs these steps in order: macos, partition, fetch, build, upload, ubuntu, setup. The ubuntu step
restarts into the installer and takes 15-25 minutes. Docker is needed once, on this computer.

- If it stopped partway: `relaptop install --from <step>`.
- If the installer failed: the Mac returns to macOS. `relaptop log` shows why.
- To set Ubuntu up again without reinstalling: `relaptop setup` (or `relaptop setup <step>`).

## Day to day

| Command | What it does |
|---|---|
| `relaptop status` | Which system is running and where. Exit code 1 means offline |
| `relaptop verify` | Checks the running system's setup |
| `relaptop switch macos` / `relaptop switch ubuntu` | Restarts into the other system. Takes about 40-60 s; the choice lasts until the next switch |
| `relaptop ssh [macos\|ubuntu]` | Opens an interactive shell. For a single command, prefer one of the other commands |
| `relaptop macos [steps]` | Runs macOS setup steps again: hostname, power, updates, switcher |
| `relaptop setup [steps]` | Runs Ubuntu setup steps again: cleanup, base, node, desktop, vnc, switcher |
| `relaptop sudo status` | Shows whether passwordless sudo is on |
| `relaptop skill` | Refreshes this skill after upgrading relaptop |

## Troubleshooting

- **No answer:** the Mac may be off, asleep on the login screen, or on another network. Check with
  `relaptop status`. Both systems should get the same address. If they do not, suggest a DHCP reservation for the
  Mac's Wi-Fi MAC address on the router.
- **The switch went to the wrong system:** the NVRAM is protected. `doctor` shows `NVRAM writable` FAIL. Fix it in
  Recovery with `csrutil enable --without nvram`.
- **Ubuntu has no Wi-Fi:** run `relaptop log` from macOS. The Wi-Fi interface is set in `[hardware] wifi_iface`
  (auto = detected during installation).
- `relaptop --help` and `relaptop <command> --help` list every option.
