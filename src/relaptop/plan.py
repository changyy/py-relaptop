"""`relaptop plan`: how to split the disk between macOS and Ubuntu, from the disk size and what macOS uses now.

Only a Mac that still has its original layout (EFI + one APFS container) can be planned: the `partition` step of
`relaptop install` applies `[macos] size`, and after that the split is fixed until `relaptop reset-ubuntu`.
"""

from __future__ import annotations

import json
import math
import re
import sys
from dataclasses import asdict, dataclass

from . import ui
from .config import Config, ConfigError, Workdir

GB = 1000 ** 3
MIN_FREE_GB = 10        # macOS keeps at least this much free after shrinking (updates, swap, caches)
MIN_UBUNTU_GB = 25      # the installer refuses under 20 GiB


@dataclass
class Option:
    key: str
    title: str
    macos_gb: int
    ubuntu_gb: int
    why: str


def _up5(n: float) -> int:
    return int(math.ceil(n / 5) * 5)


def balanced_gb(total_gb: int) -> int:
    """macOS share of the 'balanced' split: enough for a backup system with room for a few apps."""
    if total_gb <= 160:
        return 40
    if total_gb <= 300:
        return 80
    if total_gb <= 600:
        return 150
    return 250


def suggest(total_bytes: int, used_bytes: int, installer_gb: int = 5) -> list[Option]:
    """Split options for an APFS container of total_bytes with used_bytes in use. Empty if Ubuntu cannot fit."""
    total = total_bytes // GB
    used = math.ceil(used_bytes / GB)
    least = _up5(used + MIN_FREE_GB)
    candidates = [
        ("balanced", "Balanced", max(balanced_gb(total), least), "macOS as a backup system with room for apps"),
        ("ubuntu-first", "Ubuntu first", max(least, 35), "macOS only for switching back and updates"),
        ("macos-first", "macOS first", max(_up5(total * 0.6), least), "macOS stays the main system"),
    ]
    out: list[Option] = []
    for key, title, mac, why in candidates:
        ubuntu = total - mac - installer_gb
        if ubuntu < MIN_UBUNTU_GB or any(o.macos_gb == mac for o in out):
            continue
        out.append(Option(key, title, mac, ubuntu, why))
    return out


def check_size(macos_gb: int, total_bytes: int, used_bytes: int, installer_gb: int = 5) -> str | None:
    """Why macos_gb does not work, or None."""
    used = math.ceil(used_bytes / GB)
    if macos_gb < used + MIN_FREE_GB:
        return f"macOS uses {used} GB: keep at least {used + MIN_FREE_GB} GB"
    ubuntu = total_bytes // GB - macos_gb - installer_gb
    if ubuntu < MIN_UBUNTU_GB:
        return f"leaves {ubuntu} GB for Ubuntu (at least {MIN_UBUNTU_GB} GB)"
    return None


def parse_size(text: str) -> int:
    m = re.fullmatch(r"\s*(\d+)\s*(g|gb)?\s*", text.lower())
    if not m:
        raise ConfigError(f"size must look like 80g, not {text!r}")
    return int(m.group(1))


# --- reading the Mac
@dataclass
class Disk:
    state: str              # fresh | partitioned | installed | other
    total_bytes: int = 0    # APFS container
    used_bytes: int = 0
    disk_bytes: int = 0     # the whole disk
    detail: str = ""


def disk_from_probe(kv: dict[str, str], blocks: dict[str, str]) -> Disk:
    from .doctor import container_bytes, disk_layout
    parts = disk_layout(blocks.get("disk0", ""))
    types = [t for _, t, _ in parts]
    disk_bytes = int(kv.get("disk_bytes") or 0)
    if kv.get("installed_marker") or kv.get("ubuntu_on_esp") == "yes" or "Linux Filesystem" in types:
        return Disk("installed", disk_bytes=disk_bytes, detail=", ".join(types))
    if types != ["EFI", "Apple_APFS"]:
        state = "partitioned" if types[:2] == ["EFI", "Apple_APFS"] and len(types) == 3 else "other"
        return Disk(state, disk_bytes=disk_bytes, detail=", ".join(types) or "unknown")
    total = container_bytes(blocks.get("rootinfo", ""), "Container Total Space")
    free = container_bytes(blocks.get("rootinfo", ""), "Container Free Space")
    if total is None or free is None:
        return Disk("other", disk_bytes=disk_bytes, detail="could not read the APFS usage")
    return Disk("fresh", total, total - free, disk_bytes, "EFI + APFS")


# --- choosing
def show_options(cfg: Config, disk: Disk, options: list[Option]) -> None:
    print(f"\nDisk: {disk.disk_bytes / GB:.0f} GB; macOS (APFS) {disk.total_bytes / GB:.0f} GB, "
          f"{disk.used_bytes / GB:.0f} GB in use")
    for i, o in enumerate(options, 1):
        mark = "  (current)" if f"{o.macos_gb}g" == cfg.macos.size else ""
        print(f"  {i}) {o.title:<13} macOS {o.macos_gb:>4} GB / Ubuntu ~{o.ubuntu_gb:>4} GB   {o.why}{mark}")
    print(f"  {len(options) + 1}) Custom")


def choose(wd: Workdir, cfg: Config, disk: Disk) -> bool:
    """Ask which split to use and save it in relaptop.toml. False if nothing was saved."""
    inst = int(cfg.hardware.installer_size[:-1])
    options = suggest(disk.total_bytes, disk.used_bytes, inst)
    if not options:
        ui.fail(f"not enough room for Ubuntu: macOS uses {disk.used_bytes / GB:.0f} GB of "
                f"{disk.total_bytes / GB:.0f} GB")
        return False
    show_options(cfg, disk, options)

    def pick(v: str) -> str | None:
        if v.isdigit() and 1 <= int(v) <= len(options) + 1:
            return None
        return f"1-{len(options) + 1}"
    n = int(ui.ask("Disk split", "1", pick))
    if n <= len(options):
        size = options[n - 1].macos_gb
    else:
        def custom(v: str) -> str | None:
            try:
                return check_size(parse_size(v), disk.total_bytes, disk.used_bytes, inst)
            except ConfigError as e:
                return str(e)
        size = parse_size(ui.ask("  macOS size, e.g. 60g", validate=custom))
    cfg.macos.size = f"{size}g"
    wd.save(cfg)
    ui.ok(f"[macos] size = \"{cfg.macos.size}\" in {wd.config_path} "
          f"(Ubuntu gets ~{disk.total_bytes // GB - size - inst} GB)")
    return True


def run(wd: Workdir, cfg: Config, size: str | None = None, as_json: bool = False) -> int:
    from .doctor import probe_mac, show
    p = probe_mac(wd, cfg)
    if p.kv is None:
        if as_json:
            print(json.dumps({"error": "macOS not reachable", "running": p.running}))
        else:
            show(p.checks)
            ui.fail("the plan reads the disk from macOS" +
                    (": relaptop switch macos first" if p.running == "ubuntu" else ", which is not reachable"))
        return 1
    disk = disk_from_probe(p.kv, p.blocks or {})
    inst = int(cfg.hardware.installer_size[:-1])
    options = suggest(disk.total_bytes, disk.used_bytes, inst) if disk.state == "fresh" else []
    if as_json:
        print(json.dumps({"state": disk.state, "detail": disk.detail, "disk_gb": disk.disk_bytes // GB,
                          "apfs_gb": disk.total_bytes // GB, "macos_used_gb": math.ceil(disk.used_bytes / GB),
                          "current": cfg.macos.size, "options": [asdict(o) for o in options]}, indent=2))
        return 0
    if disk.state != "fresh":
        print(f"The disk is no longer the original layout ({disk.state}: {disk.detail}); the split is fixed.")
        print("A different split: relaptop reset-ubuntu, then edit [macos] size, then relaptop install.")
        return 0 if disk.state in ("installed", "partitioned") else 1
    if size:
        gb = parse_size(size)
        err = check_size(gb, disk.total_bytes, disk.used_bytes, inst)
        if err:
            raise ConfigError(err)
        cfg.macos.size = f"{gb}g"
        wd.save(cfg)
        ui.ok(f"[macos] size = \"{cfg.macos.size}\" (Ubuntu gets ~{disk.total_bytes // GB - gb - inst} GB)")
        return 0
    if not sys.stdin.isatty():
        show_options(cfg, disk, options)
        print("\nSet one with: relaptop plan --size <N>g")
        return 0
    return 0 if choose(wd, cfg, disk) else 1
