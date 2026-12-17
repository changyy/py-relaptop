"""Mac models relaptop knows about, and how far each one is supported.

- verified:     installed and tested end to end.
- experimental: should work with what relaptop does today (same Wi-Fi driver, SATA disk), but nobody has tested it.
                `[hardware] allow_experimental = true` lets relaptop install it.
- planned:      relaptop cannot install it yet; `blockers` says why. doctor still reports what it found.

The notes are known Linux issues of each model, not test results.
"""

from __future__ import annotations

from dataclasses import dataclass

VERIFIED, EXPERIMENTAL, PLANNED = "verified", "experimental", "planned"


@dataclass(frozen=True)
class WifiChip:
    name: str
    driver: str          # wl (broadcom-sta, installed offline by relaptop) | brcmfmac (in the kernel)


# ioreg "device-id" of the ARPT device, as probe.sh reads it: little-endian bytes (0x43a0 -> a0430000)
WIFI_CHIPS = {
    "a0430000": WifiChip("Broadcom BCM4360", "wl"),
    "31430000": WifiChip("Broadcom BCM4331", "wl"),
    "ba430000": WifiChip("Broadcom BCM43602", "brcmfmac"),
}


@dataclass(frozen=True)
class Machine:
    name: str
    status: str
    macos: str                       # last macOS release for the model (major version)
    disk: str = "sata"               # sata (/dev/sda in Ubuntu) | nvme (/dev/nvme0n1)
    notes: tuple[str, ...] = ()
    blockers: tuple[str, ...] = ()


_MBP2012 = ("Wi-Fi: Broadcom BCM4331, the same wl driver relaptop installs for the MacBook Air",)
_NVIDIA = ("NVIDIA GeForce GT 650M next to the Intel HD 4000: Ubuntu uses nouveau; Xfce on the Intel GPU is fine",)
_HDD = ("may have a hard disk instead of an SSD: everything works, slowly; an SSD is recommended",)
_MBP2016 = (
    "built-in speakers: no sound without an out-of-tree driver (Cirrus CS8409)",
    "suspend and resume are unreliable (relaptop turns sleep off anyway)",
    "keyboard and trackpad: the applespi driver in Ubuntu's kernel",
)
_MBP2016_BLOCKERS = (
    "NVMe SSD: relaptop's installer expects the disk at /dev/sda",
    "Wi-Fi BCM43602 uses brcmfmac; relaptop installs only the wl driver",
)
_TOUCHBAR = ("Touch Bar: blank without an out-of-tree driver, so no Esc or F-keys on the built-in keyboard",)

MACHINES: dict[str, Machine] = {
    "MacBookAir6,1": Machine("MacBook Air 11-inch (Mid 2013 / Early 2014)", VERIFIED, "11"),
    "MacBookAir6,2": Machine("MacBook Air 13-inch (Mid 2013 / Early 2014)", VERIFIED, "11"),
    "MacBookPro9,1": Machine("MacBook Pro 15-inch (Mid 2012)", EXPERIMENTAL, "10.15", notes=_MBP2012 + _NVIDIA + _HDD),
    "MacBookPro9,2": Machine("MacBook Pro 13-inch (Mid 2012)", EXPERIMENTAL, "10.15", notes=_MBP2012 + _HDD),
    "MacBookPro10,1": Machine("MacBook Pro 15-inch Retina (Mid 2012 / Early 2013)", EXPERIMENTAL, "10.15",
                              notes=_MBP2012 + _NVIDIA),
    "MacBookPro10,2": Machine("MacBook Pro 13-inch Retina (Late 2012 / Early 2013)", EXPERIMENTAL, "10.15",
                              notes=_MBP2012),
    "MacBookPro13,1": Machine("MacBook Pro 13-inch (2016, two Thunderbolt 3 ports)", PLANNED, "12", "nvme",
                              notes=_MBP2016, blockers=_MBP2016_BLOCKERS),
    "MacBookPro13,2": Machine("MacBook Pro 13-inch (2016, Touch Bar)", PLANNED, "12", "nvme",
                              notes=_MBP2016 + _TOUCHBAR, blockers=_MBP2016_BLOCKERS),
    "MacBookPro13,3": Machine("MacBook Pro 15-inch (2016, Touch Bar)", PLANNED, "12", "nvme",
                              notes=_MBP2016 + _TOUCHBAR + ("AMD Radeon Pro 450/455/460 next to the Intel GPU (amdgpu)",),
                              blockers=_MBP2016_BLOCKERS),
}


def lookup(model: str) -> Machine | None:
    return MACHINES.get(model)


def macos_major(version: str) -> str:
    """'10.15.7' -> '10.15', '11.7.11' -> '11'."""
    parts = version.split(".")
    return ".".join(parts[:2]) if parts[0] == "10" else parts[0]


def le_hex_to_id(le: str) -> str:
    """ioreg little-endian 'e4140000' -> '0x14e4'."""
    try:
        return f"0x{int.from_bytes(bytes.fromhex(le), 'little'):04x}"
    except ValueError:
        return le or "unknown"
