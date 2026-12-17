"""The commands that change the Mac: access, macos, install, setup, switch, reset-ubuntu, sudo."""

from __future__ import annotations

import io
import os
import tarfile
import time
from importlib import resources

from . import build as B
from . import doctor
from . import remote as R
from . import ui
from .config import Config, Workdir

INSTALL_STEPS = ("macos", "partition", "fetch", "build", "upload", "ubuntu", "setup")
INSTALL_TIMEOUT = 45 * 60


class FlowError(Exception):
    pass


# --- helpers
def current(wd: Workdir, cfg: Config, tries: int = 3) -> R.Remote | None:
    for i in range(tries):
        r = R.detect(wd, cfg)
        if r:
            return r
        if i < tries - 1:
            time.sleep(5)
    return None


def need(wd: Workdir, cfg: Config, os_name: str) -> R.Remote:
    r = current(wd, cfg)
    if r is None:
        raise FlowError("the Mac does not answer with the relaptop key "
                        "(off? another network? not set up yet: relaptop doctor / relaptop access)")
    if r.os_name != os_name:
        raise FlowError(f"the Mac is running {r.os_name}, this needs {os_name} (relaptop switch {os_name})")
    return r


def wait_for(wd: Workdir, cfg: Config, os_name: str, timeout: int, *, settle: int = 30,
             give_up_on: str | None = None, give_up_after: int = 0) -> tuple[R.Remote, int]:
    """Poll until os_name answers. give_up_on: stop early if that OS answers after give_up_after seconds."""
    start = time.time()
    time.sleep(settle)
    last = ""
    while time.time() - start < timeout:
        r = R.detect(wd, cfg)
        elapsed = int(time.time() - start)
        if r and r.os_name == os_name:
            print(flush=True)
            return r, elapsed
        if r and give_up_on and r.os_name == give_up_on and elapsed > give_up_after:
            print(flush=True)
            raise FlowError(f"{give_up_on} came back instead of {os_name} after {elapsed} s")
        status = r.os_name if r else "offline"
        if status != last:
            print(f"    {elapsed:>4} s: {status}", flush=True)
            last = status
        time.sleep(10)
    raise FlowError(f"{os_name} did not come up within {timeout // 60} min")


def _script(os_name: str, name: str) -> bytes:
    return (resources.files("relaptop") / "remote" / os_name / name).read_bytes()


# --- access
def access(wd: Workdir, cfg: Config) -> None:
    """Log in once with the password: SSH key, passwordless sudo, no sleep."""
    ui.step("Connect to macOS with the password")
    hosts = [h for h in cfg.mac_hosts if R.port_open(h)]
    if not hosts:
        raise FlowError(f"no SSH at {', '.join(cfg.mac_hosts)}. {doctor.REMOTE_LOGIN_HINT}")
    mac = R.mac(wd, cfg, hosts[0])
    password = wd.secrets().get("MAC_PASSWORD") or ui.ask_secret(f"Password of {mac.dest}")
    try:
        mac.run("true", password=password, capture=True)
    except R.RemoteError as e:
        raise FlowError(f"password login to {mac.dest} failed: {e}") from e
    ui.ok(f"{mac.dest} (host key saved as relaptop-macos)")
    mac.push_scripts(cfg, password=password)
    pubkey = wd.key_path.with_suffix(".pub").read_text().strip()
    mac.run("LANG=en_US.UTF-8 bash ~/.relaptop/scripts/access.sh", input=f"{password}\n{pubkey}\n",
            password=password)
    ui.step("Check key login and sudo")
    mac.run("sudo -n true")
    ui.ok(f"key login and passwordless sudo work: {mac.dest}")
    if wd.secrets().get("MAC_PASSWORD"):
        print("    The password is no longer needed: `relaptop forget-password` removes it from secrets.env")


# --- macOS
def macos(wd: Workdir, cfg: Config, steps: list[str]) -> None:
    mac = need(wd, cfg, "macos")
    mac.push_scripts(cfg)
    mac.script("bootstrap.sh", *steps)


# --- install
def upload(wd: Workdir, mac: R.Remote) -> None:
    src = B.installer_dir(wd)
    if not (src / "autoinstall.yaml").is_file():
        raise FlowError("nothing to upload: run the build step first")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        tar.add(src, arcname=".")
    dest = "/Volumes/RELAPTOP/relaptop"
    mac.run(f"test -d /Volumes/RELAPTOP && rm -rf {dest} && mkdir -p {dest} && tar -xf - -C {dest} "
            f"&& du -sh {dest} | cut -f1", input=buf.getvalue())


def install(wd: Workdir, cfg: Config, *, start: str = "macos", stop: str = "setup", assume_yes: bool = False) -> int:
    steps = INSTALL_STEPS[INSTALL_STEPS.index(start): INSTALL_STEPS.index(stop) + 1]
    mac_steps = {"macos", "partition", "fetch", "upload", "ubuntu"}
    t0 = time.time()
    mac = None
    if mac_steps & set(steps):
        ui.step("Preflight")
        mac = need(wd, cfg, "macos")
        mac.push_scripts(cfg)
        kv, blocks = doctor.parse_probe(mac.output("LANG=en_US.UTF-8 bash ~/.relaptop/scripts/probe.sh"))
        bad = [c for c in doctor.evaluate_mac(cfg, kv, blocks)
               if c.status == "FAIL" or (c.status == "TODO" and c.name == "passwordless sudo")]
        for c in bad:
            ui.fail(f"{c.name}: {c.detail}" + (f"\n      -> {c.hint}" if c.hint else ""))
        if bad:
            raise FlowError("not ready (relaptop doctor shows the details)")
        installed = kv.get("installed_marker") or kv.get("ubuntu_on_esp") == "yes"
        if installed and {"partition", "ubuntu"} & set(steps):
            raise FlowError("Ubuntu is installed already. Reinstall: relaptop reset-ubuntu, then relaptop install. "
                            "Only set it up again: relaptop install --from setup")
        ui.ok(f"{kv.get('model')} / macOS {kv.get('macos')} / {mac.dest}")

    for s in steps:
        if s == "macos":
            ui.step("[1/7] macOS: host name, power, updates, switch command")
            mac.script("bootstrap.sh")
        elif s == "partition":
            ui.step("[2/7] Partition the disk")
            mac.script("prep.sh", "partition")
        elif s == "fetch":
            ui.step("[3/7] Download the Ubuntu installer on the Mac")
            mac.script("prep.sh", "fetch")
        elif s == "build":
            ui.step("[4/7] Build the installer files (Wi-Fi driver packages, autoinstall)")
            d = B.fetch_debs(wd, cfg)
            ui.ok(f"{len(list(d.glob('*.deb')))} packages in {d}")
            out = B.build_installer(wd, cfg)
            ui.ok(f"{out}")
        elif s == "upload":
            ui.step("[5/7] Copy the installer files to RELAPTOP")
            upload(wd, mac)
        elif s == "ubuntu":
            ui.step("[6/7] Install Ubuntu (unattended, about 15-25 minutes)")
            print("    The Mac restarts into the installer, installs Ubuntu next to macOS, and restarts into Ubuntu.")
            if not ui.confirm("Start the installation now?", assume_yes):
                return 1
            mac.script("prep.sh", "install")
            mac.run("sudo -n shutdown -r now", check=False, capture=True)   # the connection drops: hide the noise
            try:
                r, secs = wait_for(wd, cfg, "ubuntu", INSTALL_TIMEOUT, settle=60,
                                   give_up_on="macos", give_up_after=240)
            except FlowError:
                ui.fail("the installation did not finish; the installer log:")
                m = current(wd, cfg)
                if m and m.os_name == "macos":
                    m.push_scripts(cfg)
                    m.script("prep.sh", "install-log", check=False)
                raise
            ui.ok(f"Ubuntu is up after {secs // 60} min {secs % 60} s: {r.dest}")
        elif s == "setup":
            ui.step("[7/7] Set up Ubuntu")
            setup(wd, cfg, [])
    ui.step(f"Done in {int(time.time() - t0) // 60} min")
    return 0


# --- Ubuntu
def setup(wd: Workdir, cfg: Config, steps: list[str]) -> None:
    u = need(wd, cfg, "ubuntu")
    u.push_scripts(cfg)
    secrets = wd.secrets()
    stdin = f"VNC_PASSWORD={secrets.get('VNC_PASSWORD', '')}\n"
    u.script("bootstrap.sh", *steps, stdin=stdin)
    if not steps:
        ui.step("Verify")
        u.script("verify.sh", check=False)


def verify(wd: Workdir, cfg: Config) -> int:
    r = current(wd, cfg)
    if r is None:
        raise FlowError("the Mac does not answer (relaptop status)")
    r.push_scripts(cfg)
    return r.script("verify.sh", check=False).returncode


# --- switching
def switch(wd: Workdir, cfg: Config, target: str, timeout: int = 600) -> int:
    r = current(wd, cfg)
    if r is None:
        raise FlowError("the Mac does not answer (relaptop status)")
    if r.os_name == target:
        ui.ok(f"already running {target} ({r.dest})")
        return 0
    ui.step(f"{r.os_name} -> {target}")
    t0 = time.time()
    if target == "macos":
        r.run("sudo -n bash -s -- --yes --no-reboot", input=_script("ubuntu", "switch-to-macos.sh"))
        r.run("sudo -n systemctl reboot -i", check=False, capture=True)   # the connection drops: hide the noise
    else:
        r.run("sudo -n bash -s -- --yes --no-reboot", input=_script("macos", "switch-to-ubuntu.sh"))
        r.run("sudo -n shutdown -r now", check=False, capture=True)   # the connection drops: hide the noise
    new, _ = wait_for(wd, cfg, target, timeout)
    ui.ok(f"running {target} after {int(time.time() - t0)} s: {new.dest}")
    return 0


def status(wd: Workdir, cfg: Config) -> int:
    r = R.detect(wd, cfg)
    if r is None:
        print("offline (or the relaptop key is not installed: relaptop doctor)")
        return 1
    print(f"{r.os_name}  {r.dest}")
    return 0


# --- maintenance
def install_log(wd: Workdir, cfg: Config) -> int:
    mac = need(wd, cfg, "macos")
    mac.push_scripts(cfg)
    return mac.script("prep.sh", "install-log", check=False).returncode


def reset_ubuntu(wd: Workdir, cfg: Config, assume_yes: bool) -> int:
    mac = need(wd, cfg, "macos")
    ui.step("Delete Ubuntu")
    print(f"    Deletes the Ubuntu partition and all data on it ({cfg.ubuntu.hostname}). macOS stays.")
    if not assume_yes:
        if not ui.confirm("Delete Ubuntu?", False):
            return 1
        typed = input(f"    Type the Ubuntu host name ({cfg.ubuntu.hostname}) to confirm: ").strip()
        if typed != cfg.ubuntu.hostname:
            ui.fail("did not match; nothing deleted")
            return 1
    mac.push_scripts(cfg)
    mac.script("prep.sh", "reset-ubuntu", "--yes")
    return 0


def sudo(wd: Workdir, cfg: Config, action: str) -> int:
    r = current(wd, cfg)
    if r is None:
        raise FlowError("the Mac does not answer")
    if action == "disable":
        print(f"    relaptop needs passwordless sudo; `relaptop access` (macOS) turns it on again.")
        r.run("sudo -n rm -f /etc/sudoers.d/relaptop", check=False)
    cp = r.run("sudo -k; sudo -n true", check=False, capture=True)
    print(f"{r.os_name}: passwordless sudo {'on' if cp.returncode == 0 else 'off'}")
    return 0


def forget_password(wd: Workdir) -> int:
    s = wd.secrets()
    if s.pop("MAC_PASSWORD", None) is None:
        print("no MAC_PASSWORD in secrets.env")
        return 0
    wd.save_secrets(s)
    ui.ok("MAC_PASSWORD removed from secrets.env")
    return 0


def ssh(wd: Workdir, cfg: Config, os_name: str | None) -> int:
    if os_name:
        r = need(wd, cfg, os_name)
    else:
        r = current(wd, cfg)
        if r is None:
            raise FlowError("the Mac does not answer")
    args = ["ssh", *r.ssh_opts(), r.dest]
    os.execvp("ssh", args)
    return 0  # not reached
