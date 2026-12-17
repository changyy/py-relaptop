"""`relaptop report`: a hardware summary of the Mac, to ask for (or add) support for another model.

It contains no account, host name, address, serial number, MAC address or password, so it can be pasted into a
public issue as is.
"""

from __future__ import annotations

import json

from . import machines as M
from .doctor import disk_layout, nvram_writable, probe_mac, show
from .plan import GB



def summarize(kv: dict[str, str], blocks: dict[str, str]) -> dict[str, str]:
    from ._version import __version__
    model = kv.get("model", "")
    m = M.lookup(model)
    chip = M.WIFI_CHIPS.get(kv.get("wifi_device", ""))
    wifi = f"vendor {M.le_hex_to_id(kv.get('wifi_vendor', ''))}, device {M.le_hex_to_id(kv.get('wifi_device', ''))}"
    if chip:
        wifi += f" ({chip.name}, {chip.driver})"
    ram = kv.get("ram", "")
    disk_bytes = int(kv.get("disk_bytes") or 0)
    ssd = {"Yes": "SSD", "No": "HDD"}.get(kv.get("disk_ssd", ""), "?")
    return {
        "relaptop": __version__,
        "model": f"{model} ({m.name})" if m else model or "unknown",
        "support": m.status if m else "unknown",
        "macos": kv.get("macos", ""),
        "cpu": kv.get("cpu", ""),
        "ram": f"{int(ram) // 1024 ** 3} GB" if ram.isdigit() else "?",
        "gpu": kv.get("gpu", ""),
        "firmware": kv.get("firmware", ""),
        "wifi": wifi,
        "disk": f"{disk_bytes / GB:.0f} GB, {kv.get('disk_protocol', '?')}, {ssd}",
        "nvram_writable": "yes" if nvram_writable(blocks.get("csrutil", "")) else "no",
        "layout": ", ".join(t for _, t, _ in disk_layout(blocks.get("disk0", ""))) or "unknown",
    }


def markdown(info: dict[str, str]) -> str:
    lines = ["### relaptop hardware report", "", "| | |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in info.items()]
    return "\n".join(lines) + "\n"


def run(wd, cfg, as_json: bool = False) -> int:
    p = probe_mac(wd, cfg)
    if p.kv is None:
        show(p.checks)
        print("The report reads the hardware from macOS" +
              (": relaptop switch macos first." if p.running == "ubuntu" else ", which is not reachable."))
        return 1
    info = summarize(p.kv, p.blocks or {})
    print(json.dumps(info, indent=2) if as_json else markdown(info), end="" if not as_json else "\n")
    return 0
