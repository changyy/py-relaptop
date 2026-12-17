from relaptop import doctor as D
from test_config import make_config

DISK_FRESH = """\
/dev/disk0 (internal, physical):
   #:                       TYPE NAME                    SIZE       IDENTIFIER
   0:      GUID_partition_scheme                        *121.3 GB   disk0
   1:                        EFI EFI                     209.7 MB   disk0s1
   2:                 Apple_APFS Container disk1         121.1 GB   disk0s2
"""
DISK_PARTITIONED = DISK_FRESH.replace("121.1 GB   disk0s2", "40.0 GB    disk0s2") + \
    "   3:       Microsoft Basic Data RELAPTOP                5.0 GB     disk0s3\n"
DISK_INSTALLED = DISK_PARTITIONED + "   4:           Linux Filesystem                         76.1 GB    disk0s4\n"
ROOTINFO = """\
   Container Total Space:     121.1 GB (121123069952 Bytes) (exactly 236568496 512-Byte-Units)
   Container Free Space:      100.0 GB (100000000000 Bytes) (exactly 195312500 512-Byte-Units)
"""
CSRUTIL_OK = """\
System Integrity Protection status: unknown (Custom Configuration).

Configuration:
	Apple Internal: disabled
	Kext Signing: enabled
	Filesystem Protections: enabled
	Debugging Restrictions: enabled
	DTrace Restrictions: enabled
	NVRAM Protections: disabled
	BaseSystem Verification: enabled
"""
CSRUTIL_ON = "System Integrity Protection status: enabled.\n"

GOOD = {"model": "MacBookAir6,2", "macos": "11.7.11", "admin": "yes", "user": "alice", "sudo": "yes",
        "wifi_device": "a0430000", "power": "AC Power", "battery": "100%", "sleep": "0", "sleep_disabled": "1",
        "filevault": "FileVault is Off.", "installed_marker": ""}


def probe_text(kv, blocks):
    out = [f"{k}={v}" for k, v in kv.items()]
    for name, body in blocks.items():
        out += [f"---BEGIN {name}---", body.rstrip("\n"), "---END---"]
    return "\n".join(out) + "\n"


def statuses(kv, blocks):
    return {c.name: c.status for c in D.evaluate_mac(make_config(), kv, blocks)}


def test_parse_probe_roundtrip():
    kv, blocks = D.parse_probe(probe_text(GOOD, {"disk0": DISK_FRESH, "csrutil": CSRUTIL_OK}))
    assert kv["model"] == "MacBookAir6,2"
    assert "NVRAM Protections: disabled" in blocks["csrutil"]
    assert blocks["disk0"].splitlines()[0] == "/dev/disk0 (internal, physical):"


def test_disk_layout():
    assert [t for _, t, _ in D.disk_layout(DISK_INSTALLED)] == \
        ["EFI", "Apple_APFS", "Microsoft Basic Data", "Linux Filesystem"]


def test_all_good_fresh_mac():
    s = statuses(GOOD, {"disk0": DISK_FRESH, "csrutil": CSRUTIL_OK, "rootinfo": ROOTINFO})
    assert s.pop("layout") == "TODO"          # partitioning is relaptop's job
    assert set(s.values()) == {"PASS"}


def test_other_model_fails():
    assert statuses({**GOOD, "model": "MacBookPro11,1"}, {})["model"] == "FAIL"


def test_nvram_protected_fails_with_recovery_hint():
    checks = D.evaluate_mac(make_config(), GOOD, {"csrutil": CSRUTIL_ON})
    nv = next(c for c in checks if c.name == "NVRAM writable")
    assert nv.status == "FAIL"
    assert "csrutil enable --without nvram" in nv.hint


def test_sudo_and_sleep_are_todo():
    s = statuses({**GOOD, "sudo": "no", "sleep": "10", "sleep_disabled": "0"}, {})
    assert s["passwordless sudo"] == "TODO"
    assert s["no sleep"] == "TODO"


def test_disk_too_full():
    full = ROOTINFO.replace("100000000000", "10000000000")   # 111 GB used, cannot shrink to 40g
    assert statuses(GOOD, {"disk0": DISK_FRESH, "rootinfo": full})["layout"] == "FAIL"


def test_disk_partitioned_and_installed():
    assert statuses(GOOD, {"disk0": DISK_PARTITIONED})["layout"] == "PASS"
    assert statuses(GOOD, {"disk0": DISK_INSTALLED})["layout"] == "WARN"
    assert statuses({**GOOD, "installed_marker": "Thu Dec 17"}, {"disk0": DISK_INSTALLED})["layout"] == "PASS"
    assert statuses({**GOOD, "ubuntu_on_esp": "yes"}, {"disk0": DISK_INSTALLED})["layout"] == "PASS"
    legacy = DISK_PARTITIONED.replace("RELAPTOP  ", "UBUNTUINST")
    assert statuses(GOOD, {"disk0": legacy})["layout"] == "PASS"


def test_bootcamp_layout_fails():
    bootcamp = DISK_FRESH + "   3:       Microsoft Basic Data BOOTCAMP                40.0 GB    disk0s3\n"
    assert statuses(GOOD, {"disk0": bootcamp})["layout"] == "FAIL"
