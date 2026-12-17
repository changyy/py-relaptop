"""The shell scripts shipped in the package."""

import io
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from relaptop.remote import scripts_tar

ROOT = Path(__file__).parent.parent / "src" / "relaptop" / "remote"
SCRIPTS = sorted(ROOT.rglob("*.sh"))


def test_scripts_found():
    names = {p.relative_to(ROOT).as_posix() for p in SCRIPTS}
    assert {"macos/prep.sh", "macos/switch-to-ubuntu.sh", "ubuntu/switch-to-macos.sh",
            "installer/early.sh", "installer/late.sh", "docker/fetch-debs.sh"} <= names


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_syntax(path):
    shell = "sh" if path.read_text().startswith("#!/bin/sh") else "bash"
    subprocess.run([shell, "-n", str(path)], check=True)


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_no_variable_glued_to_non_ascii(path):
    """bash 3.2 (macOS) in a non-UTF-8 locale reads `$var✓` as part of the name: write ${var}."""
    bad = re.findall(r"\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7f]", path.read_text())
    assert not bad


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_only_ascii_besides_marks(path):
    """Messages are English; only the ✓ ✗ marks are non-ASCII."""
    extra = set(re.findall(r"[^\x00-\x7f]", path.read_text())) - set("✓✗")
    assert not extra


@pytest.mark.skipif(not shutil.which("shellcheck"), reason="shellcheck not installed")
@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_shellcheck(path):
    subprocess.run(["shellcheck", "-S", "error", str(path)], check=True)


def test_scripts_tar_is_flat_and_executable():
    data = scripts_tar("macos", "A=1\n")
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        members = {m.name: m for m in tar.getmembers()}
        assert "relaptop.env" in members
        assert "prep.sh" in members and members["prep.sh"].mode == 0o755
        assert all("/" not in n for n in members)
        assert tar.extractfile("relaptop.env").read() == b"A=1\n"


def test_switch_scripts_are_self_contained():
    """Installed alone in /usr/local/bin: they must not source anything."""
    for p in (ROOT / "macos" / "switch-to-ubuntu.sh", ROOT / "ubuntu" / "switch-to-macos.sh"):
        text = p.read_text()
        assert "source " not in text and "\n. " not in text


def test_hex_helpers_roundtrip():
    """The BootOrder conversions used on macOS, run with the local bash."""
    lib = ROOT / "macos" / "lib.sh"
    out = subprocess.run(["bash", "-c", f'source "{lib}"; e="$(hex_to_entries 00008000)"; echo "$e"; '
                          'entries_to_nvram "$e"'], capture_output=True, text=True, check=True).stdout
    assert out == "0000 0080\n%00%00%80%00\n"
