"""relaptop command line."""

from __future__ import annotations

import argparse
import sys

from . import build as B
from . import doctor, flow, initcmd, plan, remote, report, skill, ui
from ._version import __version__
from .config import ConfigError, Workdir

DESCRIPTION = """\
Turn a MacBook Air (2014) into a macOS + Ubuntu 24.04 dual-boot machine over SSH.

  relaptop init mba          create a work directory (asks for the Mac's account, Wi-Fi, Ubuntu settings)
  relaptop doctor            what is ready, what is missing (PASS / TODO / WARN / FAIL)
  relaptop plan              how to split the disk between macOS and Ubuntu
  relaptop access            log in once with the password: SSH key, passwordless sudo
  relaptop install           macOS setup, partitions, unattended Ubuntu installation, Ubuntu setup
  relaptop switch ubuntu     restart into the other system (also: macos, and `relaptop status`)
"""

EXIT = "exit codes: 0 OK, 1 failed, 2 could not run (configuration, usage), 3 doctor: TODO steps left"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="relaptop", description=DESCRIPTION, epilog=EXIT,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"relaptop {__version__}")
    p.add_argument("-C", "--dir", help="work directory (default: $RELAPTOP_DIR, or the current directory or a parent)")
    sub = p.add_subparsers(dest="command", metavar="COMMAND")

    s = sub.add_parser("init", help="create a work directory and answer a few questions")
    s.add_argument("path", help="directory to create, e.g. mba")
    s.add_argument("--force", action="store_true", help="overwrite an existing relaptop.toml")
    s.add_argument("--no-skill", action="store_true", help="do not add the Claude Code skill (.claude/)")
    s.add_argument("--no-check", action="store_true", help="do not connect to the Mac at the end")

    s = sub.add_parser("doctor", help="check the control machine and the Mac")
    s.add_argument("--json", action="store_true", help="machine-readable output")

    s = sub.add_parser("plan", help="disk split between macOS and Ubuntu, from the disk size and macOS usage")
    s.add_argument("--size", help="set [macos] size, e.g. 80g (checked against the disk)")
    s.add_argument("--json", action="store_true", help="machine-readable options, changes nothing")

    s = sub.add_parser("report", help="hardware summary without personal data, for a support request")
    s.add_argument("--json", action="store_true", help="machine-readable output")

    sub.add_parser("skill", help="add or refresh the Claude Code skill in the work directory (.claude/)")

    sub.add_parser("access", help="one password login: SSH key, passwordless sudo, no sleep")

    s = sub.add_parser("install", help="everything, from macOS setup to a ready Ubuntu",
                       description="Steps: " + " -> ".join(flow.INSTALL_STEPS))
    s.add_argument("--from", dest="start", choices=flow.INSTALL_STEPS, default="macos", help="start at this step")
    s.add_argument("--to", dest="stop", choices=flow.INSTALL_STEPS, default="setup", help="stop after this step")
    s.add_argument("-y", "--yes", action="store_true", help="do not ask before restarting into the installer")

    s = sub.add_parser("macos", help="(re)run macOS setup steps: hostname power updates switcher")
    s.add_argument("steps", nargs="*")

    s = sub.add_parser("setup", help="(re)run Ubuntu setup steps: cleanup base node desktop vnc switcher")
    s.add_argument("steps", nargs="*")

    s = sub.add_parser("build", help="only build the installer files on this machine")
    s.add_argument("--refresh", action="store_true", help="download the Wi-Fi driver packages again")

    s = sub.add_parser("switch", help="restart into macos or ubuntu (lasts until you switch again)")
    s.add_argument("target", choices=["macos", "ubuntu"])

    sub.add_parser("status", help="which system is running")
    sub.add_parser("verify", help="check the running system's setup")

    s = sub.add_parser("ssh", help="open a shell on the running system (or the one named)")
    s.add_argument("os", nargs="?", choices=["macos", "ubuntu"])

    sub.add_parser("log", help="show what the Ubuntu installer left behind (from macOS)")

    s = sub.add_parser("reset-ubuntu", help="delete Ubuntu (from macOS), to install it again")
    s.add_argument("-y", "--yes", action="store_true", help="no questions")

    s = sub.add_parser("sudo", help="passwordless sudo on the running system")
    s.add_argument("op", choices=["status", "disable"], metavar="{status,disable}")

    sub.add_parser("forget-password", help="remove the macOS password from secrets.env")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2
    try:
        if args.command == "init":
            return initcmd.run(args.path, force=args.force, with_skill=not args.no_skill, check=not args.no_check)
        wd = Workdir.find(args.dir)
        if args.command == "forget-password":
            return flow.forget_password(wd)
        if args.command == "skill":
            for path in skill.write(wd):
                ui.ok(str(path))
            return 0
        cfg = wd.load()
        if args.command == "doctor":
            return doctor.run(wd, cfg, as_json=args.json)
        if args.command == "plan":
            return plan.run(wd, cfg, size=args.size, as_json=args.json)
        if args.command == "report":
            return report.run(wd, cfg, as_json=args.json)
        if args.command == "access":
            flow.access(wd, cfg)
            return 0
        if args.command == "install":
            if flow.INSTALL_STEPS.index(args.start) > flow.INSTALL_STEPS.index(args.stop):
                raise ConfigError("--from comes after --to")
            return flow.install(wd, cfg, start=args.start, stop=args.stop, assume_yes=args.yes)
        if args.command == "macos":
            flow.macos(wd, cfg, args.steps)
            return 0
        if args.command == "setup":
            flow.setup(wd, cfg, args.steps)
            return 0
        if args.command == "build":
            d = B.fetch_debs(wd, cfg, force=args.refresh)
            ui.ok(f"{len(list(d.glob('*.deb')))} packages in {d}")
            ui.ok(str(B.build_installer(wd, cfg)))
            return 0
        if args.command == "switch":
            return flow.switch(wd, cfg, args.target)
        if args.command == "status":
            return flow.status(wd, cfg)
        if args.command == "verify":
            return flow.verify(wd, cfg)
        if args.command == "ssh":
            return flow.ssh(wd, cfg, args.os)
        if args.command == "log":
            return flow.install_log(wd, cfg)
        if args.command == "reset-ubuntu":
            return flow.reset_ubuntu(wd, cfg, args.yes)
        if args.command == "sudo":
            return flow.sudo(wd, cfg, args.op)
    except ConfigError as e:
        ui.fail(str(e))
        return 2
    except (flow.FlowError, remote.RemoteError, B.BuildError) as e:
        ui.fail(str(e))
        return 1
    except KeyboardInterrupt:
        print()
        return 130
    parser.error(f"unknown command {args.command}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
