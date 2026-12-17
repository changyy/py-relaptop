import json

from relaptop import machines as M
from relaptop import report, skill


def test_every_planned_model_says_why():
    for model, m in M.MACHINES.items():
        assert m.status in (M.VERIFIED, M.EXPERIMENTAL, M.PLANNED), model
        assert (m.status == M.PLANNED) == bool(m.blockers), model


def test_wifi_ids():
    assert M.le_hex_to_id("a0430000") == "0x43a0"
    assert M.le_hex_to_id("e4140000") == "0x14e4"
    assert M.WIFI_CHIPS["a0430000"].driver == "wl"


def test_macos_major():
    assert M.macos_major("10.15.7") == "10.15"
    assert M.macos_major("11.7.11") == "11"


def test_report_has_no_personal_data():
    kv = {"model": "MacBookPro13,3", "macos": "12.7.6", "user": "alice", "hostname": "alices-mac",
          "wifi_vendor": "e4140000", "wifi_device": "ba430000", "ram": str(16 * 1024 ** 3),
          "disk_bytes": "251000193024", "disk_protocol": "PCI-Express", "disk_ssd": "Yes"}
    info = report.summarize(kv, {})
    text = report.markdown(info) + json.dumps(info)
    assert "alice" not in text
    assert info["support"] == "planned"
    assert "BCM43602" in info["wifi"] and info["ram"] == "16 GB" and info["disk"].startswith("251 GB")


def test_skill_settings_merge_keeps_existing_rules():
    existing = json.dumps({"permissions": {"allow": ["Bash(ls)"], "deny": ["Read(**/secrets.env)"]}, "x": 1})
    data = json.loads(skill.merged_settings(existing))
    assert data["x"] == 1 and data["permissions"]["allow"] == ["Bash(ls)"]
    assert data["permissions"]["deny"].count("Read(**/secrets.env)") == 1
    assert "Edit(**/keys/**)" in data["permissions"]["deny"]


def test_skill_text():
    text = skill.skill_text()
    assert text.startswith("---\nname: relaptop\n")
    assert "secrets.env" in text and "reset-ubuntu" in text
