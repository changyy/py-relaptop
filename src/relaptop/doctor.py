"""`relaptop doctor`: is everything ready? PASS / TODO (relaptop can do it) / WARN / FAIL (you must act) / SKIP."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass

from . import machines as M
from . import remote as R
from .config import Config, Workdir
from .plan import MIN_FREE_GB
from .ui import color

GB = 1000 ** 3
REPORT_HINT = "run `relaptop report` and open an issue with it: https://github.com/changyy/py-relaptop/issues"

NVRAM_HINT = ("At the Mac: shut down, hold Cmd+R while powering on (Recovery), open Utilities > Terminal, run\n"
              "      csrutil enable --without nvram\n"
              "      then restart. macOS needs it to change the boot order; the rest of SIP stays on.")
REMOTE_LOGIN_HINT = ("At the Mac: System Preferences > Sharing > Remote Login (on, for administrators); "
                     "check the address in relaptop.toml")


@dataclass
class Check:
    group: str
    name: str
    status: str            # PASS TODO WARN FAIL SKIP INFO (INFO: a known issue, does not change the result)
    detail: str = ""
    hint: str = ""


# --- parsing (pure functions, tested offline)
def parse_probe(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """KEY=VALUE lines and ---BEGIN name--- ... ---END--- blocks."""
    kv: dict[str, str] = {}
    blocks: dict[str, str] = {}
    current: str | None = None
    lines: list[str] = []
    for line in text.splitlines():
        m = re.fullmatch(r"---BEGIN (\w+)---", line)
        if m:
            current, lines = m.group(1), []
        elif line == "---END---" and current:
            blocks[current] = "\n".join(lines)
            current = None
        elif current:
            lines.append(line)
        elif "=" in line:
            k, v = line.split("=", 1)
            kv[k] = v
    return kv, blocks


def nvram_writable(csrutil: str) -> bool:
    return "NVRAM Protections: disabled" in csrutil or "Protection status: disabled" in csrutil


PARTITION_TYPES = ("Microsoft Basic Data", "Linux Filesystem", "Linux Swap", "Apple_APFS", "Apple_HFS",
                   "Apple_Boot", "EFI")


def disk_layout(diskutil_list: str) -> list[tuple[str, str, str]]:
    """[(number, type, rest)] for partitions 1.. of `diskutil list disk0`.

    Columns are space-aligned and names may be empty, so the type is matched against known types.
    """
    parts = []
    for line in diskutil_list.splitlines():
        m = re.match(r"\s*([1-9]\d*):\s+(.*)$", line)
        if not m:
            continue
        rest = m.group(2).strip()
        ptype = next((t for t in PARTITION_TYPES if rest.startswith(t)), rest.split()[0])
        parts.append((m.group(1), ptype, rest[len(ptype):].strip()))
    return parts


def container_bytes(rootinfo: str, label: str) -> int | None:
    m = re.search(rf"{label}:.*?\((\d+) Bytes\)", rootinfo)
    return int(m.group(1)) if m else None


def model_checks(cfg: Config, kv: dict[str, str]) -> list[Check]:
    """Model and macOS version against machines.MACHINES, with the model's known issues as INFO lines."""
    g = "Mac"
    model = kv.get("model", "")
    m = M.lookup(model)
    if m is None:
        return [Check(g, "model", "FAIL", f"{model or 'unknown'}: not a model relaptop knows", REPORT_HINT)]
    label = f"{model}, {m.name}"
    if m.status == M.VERIFIED:
        out = [Check(g, "model", "PASS", label)]
    elif m.status == M.EXPERIMENTAL and cfg.hardware.allow_experimental:
        out = [Check(g, "model", "WARN", f"{label}: experimental (allowed in relaptop.toml)",
                     "untested: watch the first installation; `relaptop log` shows what the installer did")]
    elif m.status == M.EXPERIMENTAL:
        out = [Check(g, "model", "FAIL", f"{label}: experimental, untested",
                     "read the notes below; to try it anyway set allow_experimental = true in [hardware]")]
    else:
        out = [Check(g, "model", "FAIL", f"{label}: not supported yet", "; ".join(m.blockers))]
    out += [Check(g, "known issue", "INFO", n) for n in m.notes]
    ver = kv.get("macos", "")
    if ver and M.macos_major(ver) == m.macos:
        out.append(Check(g, "macOS", "PASS", ver))
    else:
        out.append(Check(g, "macOS", "WARN", ver or "unknown",
                         f"relaptop expects macOS {m.macos}, the last release for this model"))
    return out


def evaluate_mac(cfg: Config, kv: dict[str, str], blocks: dict[str, str]) -> list[Check]:
    g = "Mac"
    out: list[Check] = []
    out += model_checks(cfg, kv)
    if kv.get("admin") == "yes":
        out.append(Check(g, "administrator", "PASS", kv.get("user", "")))
    else:
        out.append(Check(g, "administrator", "FAIL", kv.get("user", ""), "the account in [target] user must be an administrator"))
    if kv.get("sudo") == "yes":
        out.append(Check(g, "passwordless sudo", "PASS", "OK"))
    else:
        out.append(Check(g, "passwordless sudo", "TODO", "asks for a password", "run: relaptop access"))
    if nvram_writable(blocks.get("csrutil", "")):
        out.append(Check(g, "NVRAM writable", "PASS", "csrutil: NVRAM protections disabled"))
    else:
        out.append(Check(g, "NVRAM writable", "FAIL", "SIP protects NVRAM", NVRAM_HINT))
    dev = kv.get("wifi_device", "")
    chip = M.WIFI_CHIPS.get(dev)
    if chip and chip.driver == "wl":
        out.append(Check(g, "Wi-Fi chip", "PASS", f"{chip.name} (wl driver)"))
    elif chip:
        out.append(Check(g, "Wi-Fi chip", "WARN", f"{chip.name} ({chip.driver} driver)",
                         "relaptop installs only the Broadcom wl driver"))
    else:
        out.append(Check(g, "Wi-Fi chip", "WARN", f"device-id {M.le_hex_to_id(dev)}",
                         "unknown chip: relaptop installs only the Broadcom wl driver (BCM4360 / BCM4331)"))
    power = kv.get("power", "")
    if power == "AC Power":
        out.append(Check(g, "power", "PASS", f"AC power, battery {kv.get('battery', '?')}"))
    else:
        out.append(Check(g, "power", "WARN", power or "unknown", "connect the power adapter before installing"))
    if kv.get("sleep") == "0" and kv.get("sleep_disabled") == "1":
        out.append(Check(g, "no sleep", "PASS", "sleep 0, SleepDisabled 1"))
    else:
        out.append(Check(g, "no sleep", "TODO", f"sleep {kv.get('sleep', '?')}", "relaptop access / relaptop macos set it"))
    fv = kv.get("filevault", "")
    out.append(Check(g, "FileVault", "PASS" if "Off" in fv else "WARN", fv or "unknown",
                     "" if "Off" in fv else "untested with FileVault on; turning it off is recommended"))
    out.append(disk_check(cfg, kv, blocks))
    return out


def disk_check(cfg: Config, kv: dict[str, str], blocks: dict[str, str]) -> Check:
    parts = disk_layout(blocks.get("disk0", ""))
    types = [t for _, t, _ in parts]
    text = blocks.get("disk0", "")
    if kv.get("installed_marker"):
        return Check("Disk", "layout", "PASS", f"Ubuntu installed ({kv['installed_marker']})")
    if kv.get("ubuntu_on_esp") == "yes":
        return Check("Disk", "layout", "PASS", "Ubuntu installed (boot loader on the EFI partition)")
    if types[:2] == ["EFI", "Apple_APFS"] and len(parts) == 2:
        total = container_bytes(blocks.get("rootinfo", ""), "Container Total Space")
        free = container_bytes(blocks.get("rootinfo", ""), "Container Free Space")
        want = int(cfg.macos.size[:-1]) * GB
        if total is None or free is None:
            return Check("Disk", "layout", "WARN", "EFI + APFS; could not read the APFS usage")
        used = total - free
        if used + MIN_FREE_GB * GB > want:
            return Check("Disk", "layout", "FAIL", f"macOS uses {used / GB:.0f} GB",
                         f"[macos] size = {cfg.macos.size} leaves under {MIN_FREE_GB} GB free; "
                         "relaptop plan suggests a size (or delete files)")
        return Check("Disk", "layout", "TODO",
                     f"EFI + APFS {total / GB:.0f} GB, macOS uses {used / GB:.0f} GB; will shrink to {cfg.macos.size}",
                     "relaptop install partitions it; relaptop plan changes the split")
    if len(parts) >= 3 and types[:2] == ["EFI", "Apple_APFS"] and ("RELAPTOP" in text or "UBUNTUINST" in text):
        if len(parts) == 3:
            return Check("Disk", "layout", "PASS", "EFI + APFS + RELAPTOP, free space for Ubuntu")
        return Check("Disk", "layout", "WARN", "a 4th partition exists but Ubuntu is not marked installed",
                     "a failed install? relaptop log; relaptop reset-ubuntu removes it")
    return Check("Disk", "layout", "FAIL", ", ".join(types) or "unknown",
                 "expected EFI + APFS (a single macOS); Boot Camp or other layouts are not supported")


# --- running the checks
def local_checks(wd: Workdir, cfg: Config) -> list[Check]:
    g = "Control machine"
    out: list[Check] = []
    ssh = shutil.which("ssh")
    if not ssh:
        out.append(Check(g, "ssh", "FAIL", "not found", "install OpenSSH 8.4 or later"))
    else:
        v = subprocess.run(["ssh", "-V"], capture_output=True, text=True).stderr.strip()
        m = re.search(r"OpenSSH_(\d+)\.(\d+)", v)
        good = m and (int(m.group(1)), int(m.group(2))) >= (8, 4)
        out.append(Check(g, "ssh", "PASS" if good else "FAIL", v.split(",")[0],
                         "" if good else "OpenSSH 8.4+ is needed (SSH_ASKPASS_REQUIRE)"))
    from .build import debs_dir
    if (debs_dir(wd, cfg) / "Packages").is_file():
        out.append(Check(g, "docker", "PASS", "not needed: Wi-Fi packages already downloaded"))
    elif not shutil.which("docker"):
        out.append(Check(g, "docker", "FAIL", "not found", "install Docker (used once to download the Wi-Fi driver packages)"))
    elif subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
        out.append(Check(g, "docker", "FAIL", "not running", "start Docker"))
    else:
        out.append(Check(g, "docker", "PASS", "running"))
    secrets = wd.secrets()
    need = ["WIFI_SSID", "WIFI_PASSWORD", "UBUNTU_PASSWORD"] + (["VNC_PASSWORD"] if cfg.ubuntu.vnc else [])
    missing = [k for k in need if not secrets.get(k)]
    out.append(Check(g, "secrets.env", "FAIL" if missing else "PASS",
                     f"missing {', '.join(missing)}" if missing else "complete",
                     f"edit {wd.secrets_path}" if missing else ""))
    out.append(Check(g, "SSH key", "PASS" if wd.key_path.is_file() else "FAIL", str(wd.key_path)))
    return out


@dataclass
class Probe:
    """What doctor found out about the Mac: connection checks, and the probe.sh output if macOS answered."""
    checks: list[Check]
    kv: dict[str, str] | None = None
    blocks: dict[str, str] | None = None
    running: str = ""              # macos | ubuntu | "" (not reached)


def probe_mac(wd: Workdir, cfg: Config) -> Probe:
    """Reach macOS with the key, or with MAC_PASSWORD before `relaptop access`, and run probe.sh (read-only)."""
    g = "Connection"
    out: list[Check] = []
    running = R.detect(wd, cfg)
    if running and running.os_name == "ubuntu":
        out.append(Check(g, "running", "PASS", f"Ubuntu at {running.host}",
                         "macOS checks skipped; `relaptop verify` checks Ubuntu, `relaptop switch macos` goes back"))
        return Probe(out, running="ubuntu")
    password = None
    if running:
        mac = running
        out.append(Check(g, "SSH key login", "PASS", f"{mac.dest}"))
    else:
        reachable = [h for h in cfg.mac_hosts if R.port_open(h)]
        if not reachable:
            out.append(Check(g, "Remote Login", "FAIL", f"no SSH at {', '.join(cfg.mac_hosts)}", REMOTE_LOGIN_HINT))
            return Probe(out)
        mac = R.mac(wd, cfg, reachable[0])
        out.append(Check(g, "Remote Login", "PASS", f"{reachable[0]}:22 open"))
        password = wd.secrets().get("MAC_PASSWORD") or None
        if not password:
            out.append(Check(g, "SSH key login", "TODO", "key not installed, no MAC_PASSWORD to check with",
                             "run: relaptop access"))
            return Probe(out)
        try:
            mac.run("true", password=password, capture=True)
        except R.RemoteError:
            out.append(Check(g, "password login", "FAIL", mac.dest, "wrong account or password in relaptop.toml / secrets.env"))
            return Probe(out)
        out.append(Check(g, "password login", "PASS", mac.dest))
        out.append(Check(g, "SSH key login", "TODO", "not set up yet", "run: relaptop access"))
    try:
        mac.push_scripts(cfg, password=password)
        text = mac.run("LANG=en_US.UTF-8 bash ~/.relaptop/scripts/probe.sh", capture=True,
                       password=password).stdout.decode(errors="replace")
    except R.RemoteError as e:
        out.append(Check(g, "probe", "FAIL", str(e)))
        return Probe(out)
    kv, blocks = parse_probe(text)
    return Probe(out, kv, blocks, "macos")


def collect(wd: Workdir, cfg: Config) -> tuple[list[Check], Probe]:
    p = probe_mac(wd, cfg)
    checks = local_checks(wd, cfg) + p.checks
    if p.kv is not None:
        checks += evaluate_mac(cfg, p.kv, p.blocks or {})
    return checks, p


def exit_code(checks: list[Check]) -> int:
    statuses = {c.status for c in checks}
    return 1 if "FAIL" in statuses else 3 if "TODO" in statuses else 0


def show(checks: list[Check]) -> int:
    code = exit_code(checks)
    group = None
    for c in checks:
        if c.group != group:
            group = c.group
            print(f"\n{group}")
        print(f"  {color(f'{c.status:<4}', c.status)}  {c.name:<20} {c.detail}")
        if c.hint and c.status != "PASS":
            print(f"        -> {c.hint}")
    summary = {0: "ready", 3: "ready after the TODO steps", 1: "not ready: fix the FAIL items"}[code]
    print(f"\n{summary}")
    return code


def run(wd: Workdir, cfg: Config, as_json: bool = False) -> int:
    checks, p = collect(wd, cfg)
    code = exit_code(checks)
    if as_json:
        from ._version import __version__
        print(json.dumps({"version": __version__, "exit": code, "running": p.running,
                          "checks": [asdict(c) for c in checks]}, indent=2))
        return code
    return show(checks)
