"""SSH to the Mac (macOS or Ubuntu) with the system `ssh`, no Python dependencies.

- Each OS has its own host key alias (relaptop-macos / relaptop-ubuntu), stored in <workdir>/known_hosts. Both OSes
  can answer on the same IP without "REMOTE HOST IDENTIFICATION HAS CHANGED".
- Key login uses <workdir>/keys/id_ed25519 only (IdentitiesOnly), never the user's agent or ~/.ssh keys.
- Password login (only for `relaptop access`) goes through SSH_ASKPASS, so the password never appears in a
  command line or a terminal prompt.
"""

from __future__ import annotations

import io
import os
import socket
import subprocess
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from .config import Config, Workdir

REMOTE_DIR = ".relaptop"           # on the Mac, in the user's home
OS_NAMES = ("macos", "ubuntu")


class RemoteError(Exception):
    pass


def port_open(host: str, port: int = 22, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def scripts_tar(os_name: str, env: str) -> bytes:
    """remote/<os_name>/*.sh plus relaptop.env, flattened into one directory."""
    buf = io.BytesIO()
    root = resources.files("relaptop") / "remote" / os_name
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for entry in sorted(root.iterdir(), key=lambda p: p.name):
            if not entry.name.endswith(".sh"):
                continue
            data = entry.read_bytes()
            info = tarfile.TarInfo(entry.name)
            info.size, info.mode = len(data), 0o755
            tar.addfile(info, io.BytesIO(data))
        data = env.encode()
        info = tarfile.TarInfo("relaptop.env")
        info.size, info.mode = len(data), 0o644
        tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@dataclass
class Remote:
    wd: Workdir
    os_name: str        # macos | ubuntu
    host: str
    user: str

    @property
    def dest(self) -> str:
        return f"{self.user}@{self.host}"

    def ssh_opts(self, password: bool = False, timeout: int = 10) -> list[str]:
        opts = [
            "-o", f"ConnectTimeout={timeout}",
            "-o", f"HostKeyAlias=relaptop-{self.os_name}",
            "-o", f"UserKnownHostsFile={self.wd.known_hosts}",
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=4",
            "-o", "LogLevel=ERROR",
        ]
        if password:
            opts += ["-o", "PubkeyAuthentication=no",
                     "-o", "PreferredAuthentications=keyboard-interactive,password",
                     "-o", "NumberOfPasswordPrompts=1"]
        else:
            opts += ["-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-i", str(self.wd.key_path)]
        return opts

    def run(self, command: str, *, input: bytes | str | None = None, capture: bool = False,
            check: bool = True, password: str | None = None, tty: bool = False,
            timeout: float | None = None) -> subprocess.CompletedProcess:
        """Run a shell command on the Mac. The remote shell is the user's login shell (zsh / bash)."""
        args = ["ssh", *self.ssh_opts(password=password is not None)]
        if tty:
            args.append("-t")
        args += [self.dest, command]
        env = None
        askpass_dir = None
        if password is not None:
            askpass_dir = tempfile.mkdtemp(prefix="relaptop-")
            script = Path(askpass_dir) / "askpass"
            script.write_text('#!/bin/sh\nprintf "%s\\n" "$RELAPTOP_ASKPASS_SECRET"\n')
            script.chmod(0o700)
            env = {**os.environ, "SSH_ASKPASS": str(script), "SSH_ASKPASS_REQUIRE": "force",
                   "DISPLAY": os.environ.get("DISPLAY", ":0"), "RELAPTOP_ASKPASS_SECRET": password}
        if isinstance(input, str):
            input = input.encode()
        try:
            cp = subprocess.run(args, input=input, env=env, timeout=timeout,
                                stdout=subprocess.PIPE if capture else None,
                                stderr=subprocess.PIPE if capture else None,
                                stdin=None if input is not None else subprocess.DEVNULL)
        finally:
            if askpass_dir:
                for p in Path(askpass_dir).iterdir():
                    p.unlink()
                os.rmdir(askpass_dir)
        if check and cp.returncode != 0:
            detail = (cp.stderr or b"").decode(errors="replace").strip() if capture else ""
            raise RemoteError(f"{self.dest} ({self.os_name}): command failed (exit {cp.returncode})"
                              + (f": {detail}" if detail else ""))
        return cp

    def output(self, command: str, **kw) -> str:
        return self.run(command, capture=True, **kw).stdout.decode(errors="replace")

    def push_scripts(self, cfg: Config, password: str | None = None) -> str:
        """Copy the scripts for this OS to ~/.relaptop/scripts on the Mac; returns that path."""
        path = f"~/{REMOTE_DIR}/scripts"
        self.run(f"rm -rf {path} && mkdir -p {path} && tar -xf - -C {path}",
                 input=scripts_tar(self.os_name, cfg.remote_env()), password=password)
        return path

    def script(self, name: str, *args: str, stdin: str | None = None, check: bool = True,
               capture: bool = False) -> subprocess.CompletedProcess:
        """Run one of the pushed scripts: LANG is set so bash 3.2 on macOS handles UTF-8 output."""
        argv = " ".join(_q(a) for a in args)
        loc = "en_US.UTF-8" if self.os_name == "macos" else "C.UTF-8"   # Ubuntu Server has no en_US.UTF-8
        env = f"LANG={loc} LC_ALL={loc} "
        if stdin is not None:
            env += "RELAPTOP_SECRETS_STDIN=1 "
        return self.run(f"{env}bash ~/{REMOTE_DIR}/scripts/{name} {argv}".rstrip(),
                        input=stdin, check=check, capture=capture)


def _q(s: str) -> str:
    import shlex
    return shlex.quote(s)


def mac(wd: Workdir, cfg: Config, host: str | None = None) -> Remote:
    return Remote(wd, "macos", host or cfg.mac_hosts[0], cfg.target.user)


def ubuntu(wd: Workdir, cfg: Config, host: str | None = None) -> Remote:
    return Remote(wd, "ubuntu", host or cfg.ubuntu_hosts[0], cfg.ubuntu.user)


def _probe(wd: Workdir, os_name: str, host: str, user: str) -> str | None:
    """Which OS answers at host with our key? Host keys are not checked here: this only runs `uname -s`."""
    args = ["ssh", "-o", "ConnectTimeout=5", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-i", str(wd.key_path), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
            "-o", "LogLevel=ERROR", f"{user}@{host}", "uname -s"]
    try:
        cp = subprocess.run(args, capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return None
    if cp.returncode != 0:
        return None
    return {"Darwin": "macos", "Linux": "ubuntu"}.get(cp.stdout.decode().strip())


def detect(wd: Workdir, cfg: Config) -> Remote | None:
    """The OS the Mac is running now, reachable with our key; None if neither answers."""
    candidates = [("ubuntu", h, cfg.ubuntu.user) for h in cfg.ubuntu_hosts] + \
                 [("macos", h, cfg.target.user) for h in cfg.mac_hosts]
    with ThreadPoolExecutor(max_workers=len(candidates)) as pool:
        results = list(pool.map(lambda c: _probe(wd, *c), candidates))
    for (want, host, user), got in zip(candidates, results):
        if got == want:
            return Remote(wd, want, host, user)
    return None
