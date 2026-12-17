import pytest

from relaptop import plan as P
from test_doctor import DISK_FRESH, DISK_INSTALLED, DISK_PARTITIONED, GOOD, ROOTINFO

GB = P.GB


def keys(options):
    return {o.key: (o.macos_gb, o.ubuntu_gb) for o in options}


def test_128g_like_the_mba():
    opts = keys(P.suggest(121 * GB, 21 * GB))
    assert opts["balanced"] == (40, 76)
    assert opts["ubuntu-first"] == (35, 81)
    assert opts["macos-first"][0] == 75


def test_256g_gives_macos_more():
    opts = keys(P.suggest(250 * GB, 30 * GB))
    assert opts["balanced"] == (80, 165)
    assert opts["ubuntu-first"] == (40, 205)


def test_full_mac_gets_a_bigger_floor():
    opts = P.suggest(121 * GB, 60 * GB)
    assert all(o.macos_gb >= 70 for o in opts)
    assert all(o.ubuntu_gb >= P.MIN_UBUNTU_GB for o in opts)


def test_no_room():
    assert P.suggest(121 * GB, 100 * GB) == []


@pytest.mark.parametrize("gb,ok", [(30, False), (35, True), (95, False), (60, True)])
def test_check_size(gb, ok):
    assert (P.check_size(gb, 121 * GB, 21 * GB) is None) == ok


def test_parse_size():
    assert P.parse_size("80g") == P.parse_size("80") == P.parse_size(" 80GB ") == 80


def test_disk_states():
    assert P.disk_from_probe(GOOD, {"disk0": DISK_FRESH, "rootinfo": ROOTINFO}).state == "fresh"
    assert P.disk_from_probe(GOOD, {"disk0": DISK_PARTITIONED}).state == "partitioned"
    assert P.disk_from_probe(GOOD, {"disk0": DISK_INSTALLED}).state == "installed"
    assert P.disk_from_probe({**GOOD, "ubuntu_on_esp": "yes"}, {"disk0": DISK_FRESH}).state == "installed"
    d = P.disk_from_probe(GOOD, {"disk0": DISK_FRESH, "rootinfo": ROOTINFO})
    assert d.total_bytes == 121123069952 and d.used_bytes == 21123069952


def test_same_size_is_listed_once():
    opts = P.suggest(121 * GB, 28 * GB)          # least = 40 = balanced
    sizes = [o.macos_gb for o in opts]
    assert len(sizes) == len(set(sizes))
